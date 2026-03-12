#!/usr/bin/env bash
# run_all.sh — Pipeline d'ingestion CinéData (E4)
# Usage : ./run_all.sh

set -euo pipefail

# ── Config ───────────────────────────────────────────────────
SCRAPING_DIR="02_scraping"

# ── Helpers ──────────────────────────────────────────────────
log()  { echo "[$(date +%H:%M:%S)] $*"; }
ok()   { echo "  ✓ $*"; }
warn() { echo "  ⚠ $*"; }

run_ingest() {
    log "Ingestion : $2"
    docker compose run --rm "$1" && ok "$2" || warn "$2 échoué — pipeline continue"
}

wait_healthy() {
    local elapsed=0
    until docker inspect --format='{{.State.Health.Status}}' "$1" 2>/dev/null | grep -q healthy; do
        sleep 2; elapsed=$((elapsed + 2))
        [[ $elapsed -ge 60 ]] && { log "ERREUR : $1 non prêt après 60s"; exit 1; }
    done
    ok "$1 prêt"
}

# ── Prérequis ────────────────────────────────────────────────
[[ -f .env ]] || { log "ERREUR : .env manquant (cp .env.example .env)"; exit 1; }
set -a; source .env; set +a
[[ -n "${TMDB_API_KEY:-}" ]] || { log "ERREUR : TMDB_API_KEY non défini dans .env"; exit 1; }


# ── 1. Bases PostgreSQL ──────────────────────────────────────
log "Démarrage des bases PostgreSQL"
docker compose up -d postgres_source postgres_cinedata
wait_healthy "cinedata_source"
wait_healthy "cinedata_target"

# ── 2. Ingestions Docker ─────────────────────────────────────
run_ingest ingest_sql    "SQL — catalogue streaming (C10)"
run_ingest ingest_tmdb   "API TMDb (C8)"
run_ingest ingest_csv    "CSV box-office (C12)"

run_ingest ingest_parquet "Parquet MovieLens (C12)"

# ── 3. Scraping AlloCiné (host uniquement) ───────────────────
log "Scraping AlloCiné (C9)"
python3 -m venv "$SCRAPING_DIR/.venv"
source "$SCRAPING_DIR/.venv/bin/activate"
pip install -q -r "$SCRAPING_DIR/requirements.txt"
python3 "$SCRAPING_DIR/ingest_allocine.py" && ok "Scraping AlloCiné terminé" || warn "Scraping AlloCiné échoué — pipeline continue"
deactivate

# ── 4. API ───────────────────────────────────────────────────
log "Démarrage API FastAPI"
docker compose up -d api
sleep 3
ok "API : http://localhost:8000 | Docs : http://localhost:8000/docs"

log "Pipeline terminé"
