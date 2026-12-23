#!/bin/sh
# Hämtar senaste versionen och startar om. Databasen ligger i datamappen och kopieras innan appen startar.
set -e
cd "$(dirname "$0")"
git pull --ff-only
docker compose up -d --build
