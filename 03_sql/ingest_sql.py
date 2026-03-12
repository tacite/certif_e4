import logging
import os
import sys

import psycopg2
from psycopg2.extras import execute_values

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("ingest_sql")

def get_src_conn():
    return psycopg2.connect(
        host=os.environ["SRC_HOST"],
        port=int(os.environ.get("SRC_PORT", 5432)),
        dbname=os.environ["SRC_DB"],
        user=os.environ["SRC_USER"],
        password=os.environ["SRC_PASSWORD"],
    )

def get_dst_conn():
    return psycopg2.connect(
        host=os.environ["DB_HOST"],
        port=int(os.environ.get("DB_PORT", 5432)),
        dbname=os.environ["DB_NAME"],
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
    )

def extraire_catalogue(src_conn) -> list[dict]:
    with src_conn.cursor() as cur:
        cur.execute("""
            SELECT id_film, titre, annee, date_ajout,
                   nb_vues_30j, score_popularite,
                   type_abonnement, disponible
            FROM catalogue
            ORDER BY id_film
        """)
        cols = [d[0] for d in cur.description]
        rows = [dict(zip(cols, row)) for row in cur.fetchall()]
    log.info("Extraction source : %d films récupérés", len(rows))
    return rows


def extraire_agregats_abonnement(src_conn) -> list[dict]:
    with src_conn.cursor() as cur:
        cur.execute("""
            SELECT
                type_abonnement,
                COUNT(*)                        AS nb_films,
                SUM(nb_vues_30j)                AS vues_total_30j,
                ROUND(AVG(score_popularite), 2) AS score_popularite_moyen
            FROM catalogue
            WHERE disponible = TRUE
            GROUP BY type_abonnement
            ORDER BY vues_total_30j DESC
        """)
        cols = [d[0] for d in cur.description]
        rows = [dict(zip(cols, row)) for row in cur.fetchall()]
    log.info("Agrégation abonnements : %s", rows)
    return rows

def charger_staging(dst_conn, rows: list[dict]) -> None:
    if not rows:
        return
    with dst_conn.cursor() as cur:
        cur.execute("TRUNCATE staging.stg_streaming")
        execute_values(cur, """
            INSERT INTO staging.stg_streaming
                (id_film_source, titre, annee, date_ajout,
                 nb_vues_30j, score_popularite, type_abonnement, disponible)
            VALUES %s
        """, [(
            r["id_film"], r["titre"], r["annee"], r["date_ajout"],
            r["nb_vues_30j"], r["score_popularite"],
            r["type_abonnement"], r["disponible"],
        ) for r in rows])
    dst_conn.commit()
    log.info("Staging : %d lignes dans staging.stg_streaming", len(rows))

def controle(dst_conn) -> None:
    with dst_conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM staging.stg_streaming")
        nb_stg = cur.fetchone()[0]
        cur.execute("SELECT ROUND(AVG(nb_vues_30j),0), MAX(nb_vues_30j) FROM staging.stg_streaming")
        stats = cur.fetchone()
    log.info("Contrôle — stg_streaming : %d films | vues moy: %s | vues max: %s",
             nb_stg, stats[0], stats[1])


if __name__ == "__main__":
    log.info("=== Ingestion SQL (C10) — CatalogueStreaming → CinéData ===")

    try:
        src_conn = get_src_conn()
        dst_conn = get_dst_conn()
        log.info("Connexions établies (source + cible)")
    except Exception as exc:
        log.error("Erreur de connexion : %s", exc)
        sys.exit(1)

    try:
        rows = extraire_catalogue(src_conn)
        extraire_agregats_abonnement(src_conn)
        charger_staging(dst_conn, rows)
        controle(dst_conn)
        log.info("=== Ingestion SQL terminée avec succès ===")

    except Exception as exc:
        log.error("Erreur pipeline : %s", exc)
        dst_conn.rollback()
        sys.exit(1)

    finally:
        src_conn.close()
        dst_conn.close()
