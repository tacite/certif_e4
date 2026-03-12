import logging
import os
import sys
from pathlib import Path

import duckdb
import psycopg2
from psycopg2.extras import execute_values

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("ingest_parquet")

PARQUET_PATH = Path("/app/data/ratings.parquet")
MIN_RATINGS  = int(os.environ.get("ML_MIN_RATINGS", 50))

def get_conn():
    return psycopg2.connect(
        host=os.environ["DB_HOST"],
        port=int(os.environ.get("DB_PORT", 5432)),
        dbname=os.environ["DB_NAME"],
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
    )

def agreger_movielens(parquet_path: Path, min_ratings: int) -> list[dict]:
    log.info("Lecture Parquet via DuckDB : %s", parquet_path)
    log.info("Filtre : films avec >= %d ratings", min_ratings)
    con = duckdb.connect()
    total = con.execute(
        f"SELECT COUNT(*) FROM read_parquet('{parquet_path}')"
    ).fetchone()[0]
    log.info("Total lignes dans le Parquet : %s", f"{total:,}")

    result = con.execute(f"""
        SELECT
            movieId                         AS id_film_ml,
            ROUND(AVG(rating), 2)           AS note_moyenne,
            COUNT(*)                        AS nb_ratings
        FROM read_parquet('{parquet_path}')
        GROUP BY movieId
        HAVING COUNT(*) >= {min_ratings}
        ORDER BY nb_ratings DESC
    """).fetchall()

    con.close()

    rows = [
        {"id_film_ml": r[0], "note_moyenne": float(r[1]), "nb_ratings": int(r[2])}
        for r in result
    ]
    log.info("Films agrégés (>= %d ratings) : %d", min_ratings, len(rows))
    return rows

def charger_staging(conn, rows: list[dict]) -> None:
    with conn.cursor() as cur:
        cur.execute("TRUNCATE staging.stg_movielens")
        execute_values(cur, """
            INSERT INTO staging.stg_movielens
                (id_film_ml, note_moyenne, nb_ratings)
            VALUES %s
            ON CONFLICT (id_film_ml) DO UPDATE SET
                note_moyenne = EXCLUDED.note_moyenne,
                nb_ratings   = EXCLUDED.nb_ratings,
                _ingested_at = NOW()
        """, [(r["id_film_ml"], r["note_moyenne"], r["nb_ratings"]) for r in rows])
    conn.commit()
    log.info("Staging : %d lignes dans staging.stg_movielens", len(rows))

if __name__ == "__main__":
    log.info("=== Ingestion Big Data MovieLens Parquet (C12) ===")

    if not PARQUET_PATH.exists():
        log.error("Fichier Parquet introuvable : %s", PARQUET_PATH)
        log.error("Télécharger MovieLens 25M depuis Kaggle :")
        log.error("  https://www.kaggle.com/datasets/grouplens/movielens-25m-dataset")
        log.error("Convertir ratings.csv → ratings.parquet et placer dans 05_parquet/data/")
        sys.exit(1)

    try:
        conn = get_conn()
        log.info("Connexion base cible établie")
    except Exception as exc:
        log.error("Connexion échouée : %s", exc)
        sys.exit(1)

    try:
        rows = agreger_movielens(PARQUET_PATH, MIN_RATINGS)

        charger_staging(conn, rows)

        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM staging.stg_movielens")
            nb_stg = cur.fetchone()[0]
            cur.execute("SELECT MAX(nb_ratings), MIN(nb_ratings), ROUND(AVG(note_moyenne), 2) "
                        "FROM staging.stg_movielens")
            stats = cur.fetchone()
        log.info("Contrôle — stg_movielens : %d films agrégés", nb_stg)
        log.info("Stats ratings — max: %s | min: %s | note moy: %s", *stats)

        log.info("=== Ingestion MovieLens terminée ===")

    except Exception as exc:
        log.error("Erreur pipeline : %s", exc)
        conn.rollback()
        sys.exit(1)
    finally:
        conn.close()
