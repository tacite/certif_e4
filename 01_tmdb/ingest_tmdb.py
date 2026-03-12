import json
import logging
import os
import sys
import time

import psycopg2
from psycopg2.extras import execute_values
import requests

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("ingest_tmdb")

TMDB_BASE    = "https://api.themoviedb.org/3"
TMDB_IMG_BASE = "https://image.tmdb.org/t/p/w500"
API_KEY      = os.environ.get("TMDB_API_KEY", "")
NB_PAGES     = int(os.environ.get("TMDB_NB_PAGES", 5))
DELAY        = 0.25

def get_conn():
    return psycopg2.connect(
        host=os.environ["DB_HOST"],
        port=int(os.environ.get("DB_PORT", 5432)),
        dbname=os.environ["DB_NAME"],
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
    )


def tmdb_get(endpoint: str, params: dict = None) -> dict | None:
    if not API_KEY:
        log.error("TMDB_API_KEY non définie")
        return None

    url = f"{TMDB_BASE}{endpoint}"
    p   = {"api_key": API_KEY, "language": "fr-FR", **(params or {})}

    for attempt in range(3):
        try:
            resp = requests.get(url, params=p, timeout=10)
            if resp.status_code == 200:
                return resp.json()
            if resp.status_code == 429:
                wait = int(resp.headers.get("Retry-After", 10))
                log.warning("Rate limit TMDb — attente %d s", wait)
                time.sleep(wait)
                continue
            log.warning("HTTP %d sur %s", resp.status_code, endpoint)
            return None
        except requests.RequestException as exc:
            log.warning("Tentative %d échouée : %s", attempt + 1, exc)
            time.sleep(2 ** attempt)

    return None


def recuperer_films_populaires(nb_pages: int) -> list[dict]:
    films = []
    for page in range(1, nb_pages + 1):
        data = tmdb_get("/movie/popular", {"page": page})
        if data:
            films.extend(data.get("results", []))
            log.info("Page %d/%d — %d films au total", page, nb_pages, len(films))
        time.sleep(DELAY)
    return films


def recuperer_details(id_tmdb: int) -> dict | None:
    time.sleep(DELAY)
    return tmdb_get(f"/movie/{id_tmdb}")


def recuperer_credits(id_tmdb: int) -> dict | None:
    time.sleep(DELAY)
    return tmdb_get(f"/movie/{id_tmdb}/credits")

def annee_depuis_date(date_str: str | None) -> int | None:
    if date_str and len(date_str) >= 4:
        try:
            return int(date_str[:4])
        except ValueError:
            pass
    return None


def extraire_realisateurs(credits: dict) -> list[str]:
    if not credits:
        return []
    return [
        p["name"]
        for p in credits.get("crew", [])
        if p.get("job") == "Director"
    ]

def extraire_acteurs(credits: dict, max_acteurs: int = 5) -> list[str]:
    if not credits:
        return []
    cast = credits.get("cast", [])
    return [p["name"] for p in cast[:max_acteurs]]

def charger_staging(conn, enregistrements: list[dict]) -> None:
    with conn.cursor() as cur:
        cur.execute("TRUNCATE staging.stg_tmdb")
        execute_values(cur, """
            INSERT INTO staging.stg_tmdb (
                id_tmdb, titre, titre_original, annee_sortie, duree_min,
                langue_originale, synopsis, budget_usd, revenus_monde_usd,
                note_tmdb, nb_votes_tmdb, affiche_url,
                genres, realisateurs, acteurs_principaux
            ) VALUES %s
            ON CONFLICT (id_tmdb) DO UPDATE SET
                note_tmdb        = EXCLUDED.note_tmdb,
                nb_votes_tmdb    = EXCLUDED.nb_votes_tmdb,
                _ingested_at     = NOW()
        """, [(
            r["id_tmdb"], r["titre"], r["titre_original"], r["annee_sortie"],
            r["duree_min"], r["langue_originale"], r["synopsis"],
            r["budget_usd"], r["revenus_monde_usd"],
            r["note_tmdb"], r["nb_votes_tmdb"], r["affiche_url"],
            json.dumps(r["genres"], ensure_ascii=False),
            json.dumps(r["realisateurs"], ensure_ascii=False),
            json.dumps(r["acteurs_principaux"], ensure_ascii=False),
        ) for r in enregistrements])
    conn.commit()
    log.info("Staging : %d films dans staging.stg_tmdb", len(enregistrements))


if __name__ == "__main__":
    log.info("=== Ingestion API TMDb (C8) ===")
    log.info("Pages : %d | Films attendus : ~%d", NB_PAGES, NB_PAGES * 20)

    if not API_KEY:
        log.error("Variable TMDB_API_KEY non définie — arrêt")
        sys.exit(1)

    try:
        conn = get_conn()
        log.info("Connexion base cible établie")
    except Exception as exc:
        log.error("Connexion échouée : %s", exc)
        sys.exit(1)

    films_populaires = recuperer_films_populaires(NB_PAGES)
    log.info("%d films populaires récupérés depuis TMDb", len(films_populaires))

    enregistrements = []
    for i, film in enumerate(films_populaires, 1):
        id_tmdb = film["id"]
        details = recuperer_details(id_tmdb)
        credits = recuperer_credits(id_tmdb)

        if not details:
            log.warning("[%d/%d] Film %d ignoré (détails indisponibles)", i, len(films_populaires), id_tmdb)
            continue

        genres_noms     = [g["name"] for g in details.get("genres", [])]
        realisateurs    = extraire_realisateurs(credits or {})
        acteurs         = extraire_acteurs(credits or {})
        affiche_path    = details.get("poster_path")

        enregistrements.append({
            "id_tmdb":          id_tmdb,
            "titre":            details.get("title", film.get("title", "")),
            "titre_original":   details.get("original_title"),
            "annee_sortie":     annee_depuis_date(details.get("release_date")),
            "duree_min":        details.get("runtime"),
            "langue_originale": details.get("original_language"),
            "synopsis":         details.get("overview"),
            "budget_usd":       details.get("budget") or None,
            "revenus_monde_usd":details.get("revenue") or None,
            "note_tmdb":        details.get("vote_average"),
            "nb_votes_tmdb":    details.get("vote_count"),
            "affiche_url":      f"{TMDB_IMG_BASE}{affiche_path}" if affiche_path else None,
            "genres":           genres_noms,
            "realisateurs":     realisateurs,
            "acteurs_principaux": acteurs,
        })

        if i % 10 == 0:
            log.info("  Progression : %d/%d films traités", i, len(films_populaires))

    seen = {}
    for r in enregistrements:
        seen[r["id_tmdb"]] = r
    enregistrements = list(seen.values())
    log.info("Films valides à charger (après dédup) : %d", len(enregistrements))

    try:
        charger_staging(conn, enregistrements)

        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM staging.stg_tmdb")
            nb_stg = cur.fetchone()[0]
            cur.execute("SELECT ROUND(AVG(note_tmdb),2) FROM staging.stg_tmdb")
            note_moy = cur.fetchone()[0]
        log.info("Contrôle — stg_tmdb : %d films | note moyenne : %s", nb_stg, note_moy)

        log.info("=== Ingestion TMDb terminée ===")

    except Exception as exc:
        log.error("Erreur pipeline : %s", exc)
        conn.rollback()
        sys.exit(1)
    finally:
        conn.close()
