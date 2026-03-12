import logging
import os
import random
import re
import sys
import time

import psycopg2
from psycopg2.extras import execute_values
import requests
from bs4 import BeautifulSoup

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("ingest_allocine")

BASE_URL        = "https://www.allocine.fr"
AUTOCOMPLETE_URL = "https://www.allocine.fr/_/autocomplete/"
MIN_DELAY   = 2.0
MAX_DELAY   = 4.0
MAX_RETRIES = 3

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/17.2 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64; rv:121.0) Gecko/20100101 Firefox/121.0",
]


# ── Session HTTP ─────────────────────────────────────────────

def creer_session() -> requests.Session:
    s = requests.Session()
    s.headers.update({
        "Accept":          "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8",
        "Accept-Encoding": "gzip, deflate, br",
        "DNT":             "1",
        "Referer":         "https://www.allocine.fr/",
        "Origin":          "https://www.allocine.fr",
    })
    return s


def get_page(session: requests.Session, url: str) -> BeautifulSoup | None:
    for attempt in range(MAX_RETRIES):
        session.headers["User-Agent"] = random.choice(USER_AGENTS)
        time.sleep(random.uniform(MIN_DELAY, MAX_DELAY))
        try:
            resp = session.get(url, timeout=15)
            if resp.status_code == 200:
                return BeautifulSoup(resp.text, "html.parser")
            if resp.status_code == 429:
                wait = int(resp.headers.get("Retry-After", 30))
                log.warning("Rate limit AlloCiné — attente %d s", wait)
                time.sleep(wait)
            elif resp.status_code == 404:
                return None
            else:
                log.warning("HTTP %d sur %s", resp.status_code, url)
        except requests.RequestException as exc:
            wait = 2 ** attempt
            log.warning("Tentative %d échouée (%s) — retry dans %ds", attempt + 1, exc, wait)
            time.sleep(wait)
    return None

def rechercher_url_film(session: requests.Session, titre: str, annee: int | None) -> str | None:
    import urllib.parse
    query = urllib.parse.quote(titre)
    time.sleep(random.uniform(MIN_DELAY, MAX_DELAY))
    session.headers["User-Agent"] = random.choice(USER_AGENTS)

    try:
        resp = session.get(
            f"{AUTOCOMPLETE_URL}{query}",
            timeout=15,
            headers={"Accept": "application/json, text/javascript, */*; q=0.01",
                     "X-Requested-With": "XMLHttpRequest"},
        )
        if resp.status_code != 200 or not resp.text.strip():
            log.warning("Autocomplete vide (HTTP %d) pour '%s'", resp.status_code, titre)
            return None
        data = resp.json()
    except Exception as exc:
        log.warning("Autocomplete échoué pour '%s' : %s", titre, exc)
        return None

    movies = [r for r in data.get("results", []) if r.get("entity_type") == "movie"]
    if not movies:
        return None

    # Prendre le premier résultat, vérifier l'année si disponible
    for movie in movies[:3]:
        entity_id = movie.get("entity_id")
        if not entity_id:
            continue
        # Vérification optionnelle par année
        if annee and movie.get("data", {}).get("year"):
            try:
                if abs(int(movie["data"]["year"]) - annee) > 2:
                    continue
            except (ValueError, TypeError):
                pass
        return f"{BASE_URL}/film/fichefilm_gen_cfilm={entity_id}.html"

    return None


# ── Parsing de la fiche film ──────────────────────────────────

def scraper_fiche(session: requests.Session, url: str, titre: str, annee: int | None) -> dict | None:
    soup = get_page(session, url)
    if not soup:
        return None

    note_spectateurs = None
    nb_spectateurs   = None
    note_presse      = None
    nb_critiques     = None

    for script in soup.find_all("script", type="application/ld+json"):
        try:
            import json
            data = json.loads(script.string or "")
            if data.get("@type") == "Movie" and "aggregateRating" in data:
                ar = data["aggregateRating"]
                val = ar.get("ratingValue", "").replace(",", ".")
                note_spectateurs = float(val) if val else None
                nb_spectateurs   = int(ar.get("ratingCount", 0)) or None
                break
        except Exception:
            pass

    spans = soup.find_all("span")
    note_candidates = []
    for span in spans:
        txt = span.get_text(strip=True)
        m = re.fullmatch(r"(\d)[,\.](\d)", txt)
        if m:
            try:
                note_candidates.append((float(txt.replace(",", ".")), span))
            except ValueError:
                pass

    for note_val, span in note_candidates:
        parent_text = span.parent.get_text(separator=" ", strip=True) if span.parent else ""
        if "critique" in parent_text.lower() or "presse" in parent_text.lower():
            note_presse = note_val
            nb_match = re.search(r"(\d+)\s*critique", parent_text, re.IGNORECASE)
            if nb_match:
                nb_critiques = int(nb_match.group(1))
            break

    visa_cnc = None
    for span in spans:
        txt = span.get_text(strip=True)
        if re.match(r"Tous publics|Interdit|Avertissement|Déconseillé", txt, re.IGNORECASE):
            visa_cnc = txt[:50]
            break

    if note_spectateurs is None and note_presse is None:
        log.warning("Aucune note extraite pour '%s' (%s)", titre, url)
        return None

    return {
        "titre":                 titre,
        "annee":                 annee,
        "note_presse":           note_presse,
        "note_spectateurs":      note_spectateurs,
        "nb_critiques_presse":   nb_critiques,
        "nb_votes_spectateurs":  nb_spectateurs,
        "visa_cnc":              visa_cnc,
        "url_allocine":          url,
    }

def get_conn():
    return psycopg2.connect(
        host=os.environ["DB_HOST"],
        port=int(os.environ.get("DB_PORT", 5432)),
        dbname=os.environ["DB_NAME"],
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
    )

def charger_staging(conn, resultats: list[dict]) -> None:
    if not resultats:
        return
    with conn.cursor() as cur:
        cur.execute("TRUNCATE staging.stg_allocine")
        execute_values(cur, """
            INSERT INTO staging.stg_allocine
                (titre, annee, note_presse, note_spectateurs,
                 nb_critiques_presse, nb_votes_spectateurs, visa_cnc, url_allocine)
            VALUES %s
        """, [(
            r["titre"], r["annee"], r["note_presse"], r["note_spectateurs"],
            r["nb_critiques_presse"], r["nb_votes_spectateurs"],
            r["visa_cnc"], r["url_allocine"],
        ) for r in resultats])
    conn.commit()
    log.info("Staging : %d films dans staging.stg_allocine", len(resultats))

if __name__ == "__main__":
    log.info("=== Ingestion Scraping AlloCiné (C9) ===")

    try:
        conn = get_conn()
        log.info("Connexion base cible établie")
    except Exception as exc:
        log.error("Connexion échouée : %s", exc)
        sys.exit(1)

    with conn.cursor() as cur:
        cur.execute("SELECT id_tmdb, titre, annee_sortie FROM staging.stg_tmdb ORDER BY id_tmdb")
        films = [{"id_film": r[0], "titre": r[1], "annee": r[2]} for r in cur.fetchall()]

    log.info("%d films à rechercher sur AlloCiné", len(films))

    session   = creer_session()
    resultats = []
    nb_ok = nb_ko = 0

    for i, film in enumerate(films, 1):
        titre = film["titre"]
        annee = film["annee"]
        log.info("[%d/%d] Scraping : %s (%s)", i, len(films), titre, annee or "?")

        url = rechercher_url_film(session, titre, annee)
        if not url:
            log.warning("  → Film non trouvé sur AlloCiné : %s", titre)
            nb_ko += 1
            continue

        data = scraper_fiche(session, url, titre, annee)
        if data:
            resultats.append(data)
            log.info("  → Presse: %s/5 | Spectateurs: %s/5",
                     data["note_presse"], data["note_spectateurs"])
            nb_ok += 1
        else:
            log.warning("  → Parsing échoué : %s", titre)
            nb_ko += 1

    log.info("Résultat scraping : %d succès, %d échecs", nb_ok, nb_ko)

    try:
        charger_staging(conn, resultats)
        log.info("=== Ingestion AlloCiné terminée ===")
    except Exception as exc:
        log.error("Erreur chargement : %s", exc)
        conn.rollback()
        sys.exit(1)
    finally:
        conn.close()
