#!/usr/bin/env bash
# Commande du site alwaysdata (type « Programme utilisateur ») :
#   /home/<compte>/pea-radar/deploy/alwaysdata/start.sh --host $IP --port $PORT
# alwaysdata fournit l'adresse IPv6 et le port d'écoute ; il termine le HTTPS en amont et
# transmet l'adresse du visiteur dans X-Forwarded-For, d'où --proxy-headers (sinon la limite
# de tentatives de connexion compterait tous les visiteurs comme une seule adresse).
# Un seul processus : limiteur de débit, cache et planificateur sont prévus pour une instance.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/../../backend"
exec .venv/bin/uvicorn app.main:app \
    --proxy-headers --forwarded-allow-ips "*" --no-server-header "$@"
