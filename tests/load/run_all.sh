#!/usr/bin/env bash
# Campagne complète : 1, 2 puis 3 instances du storage.
#  - débits modérés (100, 500 mes/s) : 50 utilisateurs virtuels, latences représentatives
#  - saturation (1000 mes/s)         : 150 utilisateurs virtuels
# Prérequis : docker compose up -d, environnement Python avec locust activé.
set -e
cd "$(dirname "$0")/../.."
rm -f docs/tests/RESULTATS.md docs/tests/results/*
for n in 1 2 3; do
  docker compose up -d --scale storage-service=$n
  docker compose stop machine-simulator   # 'up' le relance : on le coupe pour ne pas fausser la mesure
  sleep 10
  if [ "$n" = "1" ]; then LOW="100 500"; else LOW="500"; fi
  python tests/load/run_load.py --rates $LOW --duration 60 --users 50 --label storage-x$n-u50
  python tests/load/run_load.py --rates 1000 --duration 60 --users 150 --label storage-x$n-u150
done
docker compose up -d --scale storage-service=1   # remet 1 instance et relance le simulateur
echo "Terminé. Résultats : docs/tests/RESULTATS.md"