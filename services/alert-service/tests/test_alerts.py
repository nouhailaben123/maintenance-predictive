"""Tests du service d'alertes : ni RabbitMQ ni PostgreSQL.
La table `alerts` est simulée en mémoire (FakeDB) : les tests vérifient le comportement
(ouverture, escalade, résolution, cooldown...), pas le texte du SQL."""
import types
import uuid
from datetime import datetime, timedelta, timezone

import psycopg2
import pytest
from pydantic import ValidationError

import main

T0 = datetime(2026, 11, 29, 12, 0, 0, tzinfo=timezone.utc)


# ---------------------------------------------------------------- faux PostgreSQL
class FakeDB:
    def __init__(self):
        self.rows = []
        self.now = 0.0            # horloge simulée (secondes)
        self.connections = 0      # nombre d'accès à la base
        self._next_id = 1

    def connect(self):
        self.connections += 1
        return FakeConn(self)

    def active(self, machine, atype):
        for r in self.rows:
            if r["machine_id"] == machine and r["type"] == atype and r["status"] == "active":
                return r
        return None

    def by_id(self, row_id):
        return next(r for r in self.rows if r["id"] == row_id)


class FakeConn:
    def __init__(self, db):
        self.db = db

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def cursor(self):
        return FakeCursor(self.db)


class FakeCursor:
    def __init__(self, db):
        self.db = db
        self.rowcount = 0
        self._res = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def fetchone(self):
        return self._res[0] if self._res else None

    def fetchall(self):
        return list(self._res)

    def execute(self, sql, params=()):
        q = " ".join(sql.split()).lower()
        db = self.db
        self._res, self.rowcount = [], 0

        if q.startswith("update alerts set status='resolved'"):
            machine = params[0]
            only = params[1] if len(params) > 1 else None
            for r in db.rows:
                if (r["machine_id"] == machine and r["status"] == "active"
                        and (only is None or r["type"] == only)):
                    r["status"], r["resolved_at"] = "resolved", db.now
                    self._res.append((r["type"], r["severity"]))
            self.rowcount = len(self._res)

        elif q.startswith("select id, severity from alerts"):
            machine, atype = params
            row = db.active(machine, atype)
            self._res = [(row["id"], row["severity"])] if row else []

        elif q.startswith("select id from alerts"):
            machine, atype, cooldown = params
            cands = [r for r in db.rows
                     if r["machine_id"] == machine and r["type"] == atype
                     and r["status"] == "resolved"
                     and r["resolved_at"] > db.now - cooldown]
            cands.sort(key=lambda r: r["resolved_at"], reverse=True)
            self._res = [(cands[0]["id"],)] if cands else []

        elif q.startswith("update alerts set severity"):
            sev, event_id, row_id = params
            db.by_id(row_id).update(severity=sev, last_event_id=event_id)

        elif q.startswith("update alerts set status='active'"):
            sev, event_id, row_id = params
            db.by_id(row_id).update(status="active", resolved_at=None,
                                    severity=sev, last_event_id=event_id)

        elif q.startswith("insert into alerts"):
            machine, atype, sev, event_id = params
            if db.active(machine, atype):          # index unique partiel
                self.rowcount = 0
            else:
                db.rows.append({"id": db._next_id, "machine_id": machine, "type": atype,
                                "severity": sev, "status": "active",
                                "last_event_id": event_id, "resolved_at": None})
                db._next_id += 1
                self.rowcount = 1
        else:
            raise AssertionError(f"requête inattendue : {q}")


# ---------------------------------------------------------------- fixtures et outils
@pytest.fixture
def env(monkeypatch):
    fake = FakeDB()
    notes = []
    monkeypatch.setattr(main, "db", lambda: fake.connect())
    monkeypatch.setattr(main, "notify", lambda kind, m, t, s: notes.append((kind, m, t, s)))
    monkeypatch.setattr(main, "MIN_WARN_SEC", 8)
    monkeypatch.setattr(main, "COOLDOWN_SEC", 30)
    main.last_state.clear()
    main.warn_since.clear()
    yield types.SimpleNamespace(db=fake, notes=notes)
    main.last_state.clear()
    main.warn_since.clear()


DEFAULT_REASONS = {"OK": [], "WARN": ["temperature_warn"],
                   "CRIT": ["temperature_crit"], "SILENT": ["no_data>15s"]}
SCORES = {"OK": 90, "WARN": 60, "CRIT": 20, "SILENT": 0}


def ev(state, reasons=None, t=0, machine="M-01"):
    """Événement de santé ; `reasons=None` prend la raison habituelle de l'état."""
    return main.HealthEvent(
        event_id=uuid.uuid4(), machine_id=machine,
        window_end=T0 + timedelta(seconds=t), health_score=SCORES[state],
        state=state, reasons=DEFAULT_REASONS[state] if reasons is None else reasons,
        samples=60)


def open_warn(machine="M-01"):
    """Un WARN assez long (10 s > MIN_WARN_SEC) pour ouvrir une alerte."""
    main.process(ev("WARN", t=0, machine=machine))
    main.process(ev("WARN", t=10, machine=machine))


class FakeChannel:
    def __init__(self):
        self.calls = []

    def basic_ack(self, tag):
        self.calls.append(("ack", tag))

    def basic_nack(self, tag, requeue=True):
        self.calls.append(("nack", tag, requeue))


METHOD = types.SimpleNamespace(delivery_tag=7)


# ---------------------------------------------------------------- type d'alerte
@pytest.mark.parametrize("reasons, expected", [
    (["temperature_crit"], "temperature"),
    (["temperature_warn"], "temperature"),
    (["vibration_zscore>3.5"], "vibration"),
    (["power_warn"], "power"),
    (["rpm_crit"], "rpm"),
    (["no_data>15s"], "no_data"),
    ([], "unknown"),
])
def test_alert_type_from_first_reason(reasons, expected):
    assert main.alert_type(reasons) == expected


# ---------------------------------------------------------------- validation
@pytest.mark.parametrize("changes", [
    {"state": "BROKEN"},
    {"window_end": "2026-11-29T12:00:00"},          # sans fuseau
    {"health_score": 150},
    {"machine_id": ""},
    {"event_id": "pas-un-uuid"},
])
def test_invalid_event_is_rejected(changes):
    payload = {"event_id": str(uuid.uuid4()), "machine_id": "M-01",
               "window_end": "2026-11-29T12:00:00Z", "health_score": 50,
               "state": "WARN", "reasons": ["temperature_warn"], "samples": 60}
    payload.update(changes)
    with pytest.raises(ValidationError):
        main.HealthEvent.model_validate(payload)


def test_unreadable_message_goes_to_dead_letter(env):
    ch = FakeChannel()
    main.on_message(ch, METHOD, None, b"ce n'est pas du json")
    assert ch.calls == [("nack", 7, False)]         # nack sans remise -> q.dead
    assert env.db.connections == 0


def test_valid_message_is_acked_after_processing(env):
    ch = FakeChannel()
    main.on_message(ch, METHOD, None, ev("CRIT").model_dump_json().encode())
    assert ch.calls == [("ack", 7)]
    assert len(env.db.rows) == 1


# ---------------------------------------------------------------- création
def test_crit_opens_critical_alert_immediately(env):
    main.process(ev("CRIT"))
    assert len(env.db.rows) == 1
    row = env.db.rows[0]
    assert (row["machine_id"], row["type"], row["severity"], row["status"]) == \
           ("M-01", "temperature", "critical", "active")
    assert env.notes == [("NOUVELLE", "M-01", "temperature", "critical")]


def test_warn_opens_warning_alert_after_min_duration(env):
    main.process(ev("WARN", t=0))
    main.process(ev("WARN", t=5))
    assert env.db.rows == []                         # 5 s < MIN_WARN_SEC : rien
    assert env.db.connections == 0
    main.process(ev("WARN", t=10))
    assert len(env.db.rows) == 1
    assert env.db.rows[0]["severity"] == "warning"
    assert env.notes == [("NOUVELLE", "M-01", "temperature", "warning")]


def test_isolated_warn_spike_creates_no_alert(env):
    main.process(ev("WARN", t=0))
    main.process(ev("OK", t=5))                      # le pic a duré moins de 8 s
    assert env.db.rows == []
    assert env.notes == []
    assert main.warn_since == {}


def test_warn_without_reason_creates_no_alert(env):
    main.process(ev("WARN", reasons=[], t=0))
    main.process(ev("WARN", reasons=[], t=10))
    assert env.db.rows == []
    assert env.notes == []


def test_silent_opens_no_data_alert_immediately(env):
    main.process(ev("SILENT"))
    row = env.db.rows[0]
    assert (row["type"], row["severity"], row["status"]) == ("no_data", "critical", "active")
    assert env.notes == [("NOUVELLE", "M-01", "no_data", "critical")]


# ---------------------------------------------------------------- anti-tempête
def test_repeated_heartbeats_do_not_touch_the_database(env):
    main.process(ev("CRIT", t=0))
    assert env.db.connections == 1
    for i in range(1, 6):                            # 5 battements identiques
        main.process(ev("CRIT", t=5 * i))
    assert env.db.connections == 1                   # aucun accès supplémentaire
    assert len(env.db.rows) == 1
    assert len(env.notes) == 1


# ---------------------------------------------------------------- escalade et résolution
def test_severity_escalates_on_the_same_alert(env):
    open_warn()
    main.process(ev("CRIT", t=15))
    assert len(env.db.rows) == 1                     # une seule ligne pour l'incident
    assert env.db.rows[0]["severity"] == "critical"
    assert env.notes[-1] == ("CHANGEMENT", "M-01", "temperature", "critical")


def test_severity_goes_back_down_on_the_same_alert(env):
    main.process(ev("CRIT", t=0))
    main.process(ev("WARN", t=5))                    # CRIT -> WARN : pas de filtre de durée
    assert len(env.db.rows) == 1
    assert env.db.rows[0]["severity"] == "warning"
    assert env.notes[-1][0] == "CHANGEMENT"


def test_warn_without_reason_keeps_the_active_alert(env):
    main.process(ev("CRIT", t=0))
    main.process(ev("WARN", reasons=[], t=5))        # fin d'incident : pas de nouvelle alerte
    assert len(env.db.rows) == 1
    assert env.db.rows[0]["status"] == "active"
    assert env.db.rows[0]["severity"] == "critical"


def test_ok_resolves_active_alerts(env):
    main.process(ev("CRIT", t=0))
    main.process(ev("OK", t=30))
    assert env.db.rows[0]["status"] == "resolved"
    assert env.notes[-1] == ("RESOLUE", "M-01", "temperature", "critical")


def test_resume_after_silent_resolves_no_data_alert(env):
    main.process(ev("SILENT", t=0))
    main.process(ev("OK", t=30))
    assert env.db.rows[0]["type"] == "no_data"
    assert env.db.rows[0]["status"] == "resolved"


def test_silent_then_crit_resolves_no_data_and_opens_new_alert(env):
    main.process(ev("SILENT", t=0))
    main.process(ev("CRIT", t=20))
    by_type = {r["type"]: r["status"] for r in env.db.rows}
    assert by_type == {"no_data": "resolved", "temperature": "active"}


# ---------------------------------------------------------------- cooldown
def test_recently_resolved_alert_is_reopened_without_new_notification(env):
    main.process(ev("CRIT", t=0))
    first_id = env.db.rows[0]["id"]
    env.db.now = 100
    main.process(ev("OK", t=5))
    env.db.now = 110                                 # 10 s < COOLDOWN_SEC (30)
    main.process(ev("CRIT", t=10))

    assert len(env.db.rows) == 1                     # même ligne, pas de doublon
    assert env.db.rows[0]["id"] == first_id
    assert env.db.rows[0]["status"] == "active"
    kinds = [n[0] for n in env.notes]
    assert kinds == ["NOUVELLE", "RESOLUE"]          # pas de 2e NOUVELLE


def test_old_resolved_alert_is_not_reopened(env):
    main.process(ev("CRIT", t=0))
    env.db.now = 100
    main.process(ev("OK", t=5))
    env.db.now = 200                                 # 100 s > COOLDOWN_SEC
    main.process(ev("CRIT", t=10))

    assert len(env.db.rows) == 2
    assert [r["status"] for r in env.db.rows] == ["resolved", "active"]
    assert [n[0] for n in env.notes].count("NOUVELLE") == 2


# ---------------------------------------------------------------- machines indépendantes
def test_machines_are_independent(env):
    main.process(ev("CRIT", machine="M-01"))
    main.process(ev("CRIT", machine="M-02"))         # même état, autre machine : pas ignoré
    assert {r["machine_id"] for r in env.db.rows} == {"M-01", "M-02"}

    main.process(ev("OK", machine="M-01", t=30))
    status = {r["machine_id"]: r["status"] for r in env.db.rows}
    assert status == {"M-01": "resolved", "M-02": "active"}


def test_warn_filter_is_per_machine(env):
    main.process(ev("WARN", t=0, machine="M-01"))    # en attente
    open_warn(machine="M-02")                        # M-02 ouvre son alerte
    assert [r["machine_id"] for r in env.db.rows] == ["M-02"]


# ---------------------------------------------------------------- pannes de la base
def test_database_down_requeues_message_and_keeps_memory_clean(env, monkeypatch):
    monkeypatch.setattr(main.time, "sleep", lambda s: None)
    attempts = {"n": 0}

    def flaky_db():
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise psycopg2.OperationalError("base arrêtée")
        return env.db.connect()

    monkeypatch.setattr(main, "db", flaky_db)
    body = ev("CRIT").model_dump_json().encode()

    ch = FakeChannel()
    main.on_message(ch, METHOD, None, body)
    assert ch.calls == [("nack", 7, True)]           # erreur transitoire : remis en file
    assert main.last_state == {}                     # état non mémorisé après un échec
    assert env.db.rows == []

    main.on_message(ch, METHOD, None, body)          # la base est revenue : redistribution
    assert ch.calls[-1] == ("ack", 7)
    assert len(env.db.rows) == 1                     # exactement une alerte
    assert [n[0] for n in env.notes] == ["NOUVELLE"]


def test_unexpected_error_goes_to_dead_letter(env, monkeypatch):
    def boom(event):
        raise RuntimeError("bug")

    monkeypatch.setattr(main, "process", boom)
    ch = FakeChannel()
    main.on_message(ch, METHOD, None, ev("CRIT").model_dump_json().encode())
    assert ch.calls == [("nack", 7, False)]          # erreur définitive : q.dead
