import csv
import logging
import os
import sys
from pathlib import Path

import psycopg2
from psycopg2.extras import execute_values

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("ingest_csv")

CSV_PATH = Path(__file__).parent / "data" / "boxoffice.csv"

def get_conn():
    return psycopg2.connect(
        host=os.environ["DB_HOST"],
        port=int(os.environ.get("DB_PORT", 5432)),
        dbname=os.environ["DB_NAME"],
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
    )

def lire_csv(path: Path) -> list[dict]:
    if not path.exists():
        log.error("Fichier CSV introuvable : %s", path)
        sys.exit(1)

    rows = []
    with open(path, encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for ligne in reader:
            try:
                rows.append({
                    "rang_france":         int(ligne["rang_france"]),
                    "titre":               ligne["titre"].strip(),
                    "annee":               int(ligne["annee"]),
                    "recettes_france_eur": int(ligne["recettes_france_eur"]),
                    "recettes_monde_usd":  int(ligne["recettes_monde_usd"]),
                    "rang_monde":          int(ligne["rang_monde"]),
                })
            except (ValueError, KeyError) as exc:
                log.warning("Ligne ignorée (erreur : %s) : %s", exc, ligne)

    log.info("CSV lu : %d lignes valides dans %s", len(rows), path.name)
    return rows

def charger_staging(conn, rows: list[dict]) -> None:
    with conn.cursor() as cur:
        cur.execute("TRUNCATE staging.stg_boxoffice")
        execute_values(cur, """
            INSERT INTO staging.stg_boxoffice
                (rang_france, titre, annee, recettes_france_eur,
                 recettes_monde_usd, rang_monde)
            VALUES %s
        """, [(
            r["rang_france"], r["titre"], r["annee"],
            r["recettes_france_eur"], r["recettes_monde_usd"], r["rang_monde"],
        ) for r in rows])
    conn.commit()
    log.info("Staging : %d lignes dans staging.stg_boxoffice", len(rows))


if __name__ == "__main__":
    log.info("=== Ingestion CSV box-office (C12) ===")
    log.info("Fichier source : %s", CSV_PATH)

    try:
        conn = get_conn()
        log.info("Connexion base cible établie")
    except Exception as exc:
        log.error("Connexion échouée : %s", exc)
        sys.exit(1)

    try:
        rows = lire_csv(CSV_PATH)

        charger_staging(conn, rows)
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM staging.stg_boxoffice")
            nb_stg = cur.fetchone()[0]
            cur.execute("SELECT MAX(recettes_monde_usd), ROUND(AVG(recettes_france_eur),0) FROM staging.stg_boxoffice")
            stats = cur.fetchone()
        log.info("Contrôle — stg_boxoffice : %d films | recettes max monde: %s$ | recettes moy France: %s€",
                 nb_stg, stats[0], stats[1])

        log.info("=== Ingestion CSV terminée ===")

    except Exception as exc:
        log.error("Erreur pipeline : %s", exc)
        conn.rollback()
        sys.exit(1)
    finally:
        conn.close()
