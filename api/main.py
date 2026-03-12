import logging
import os

import psycopg2
import psycopg2.extras
from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel

# ── Logging ──────────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("cinedata_api")


# ── App FastAPI ───────────────────────────────────────────────

app = FastAPI(
    title="CinéData API",
    description=(
        "API REST exposant les données cinématographiques collectées depuis 5 sources :\n"
        "TMDb (API REST), AlloCiné (scraping), PostgreSQL catalogue streaming (SQL), "
        "CSV box-office, Parquet MovieLens 20M.\n\n"
        "**E4 — RNCP 37638 Data Engineer | Bloc 2 — C8 à C12**"
    ),
    version="2.0.0",
    contact={"name": "CinéData — E4 RNCP 37638"},
)


# ── Connexion DB ──────────────────────────────────────────────

def get_conn():
    return psycopg2.connect(
        host=os.environ["DB_HOST"],
        port=int(os.environ.get("DB_PORT", 5432)),
        dbname=os.environ["DB_NAME"],
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        cursor_factory=psycopg2.extras.RealDictCursor,
    )


def query(sql: str, params=None) -> list[dict]:
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return [dict(r) for r in cur.fetchall()]
    finally:
        conn.close()


def query_one(sql: str, params=None) -> dict | None:
    rows = query(sql, params)
    return rows[0] if rows else None


class SourceAudit(BaseModel):
    table_source: str
    source: str
    competence: str
    nb_lignes: int


class FilmTmdb(BaseModel):
    id_tmdb: int
    titre: str
    annee_sortie: int | None
    note_tmdb: float | None
    nb_votes_tmdb: int | None
    genres: list | None
    realisateurs: list | None
    duree_min: int | None
    langue_originale: str | None
    affiche_url: str | None


class NoteAgregee(BaseModel):
    id_tmdb: int
    titre: str
    annee_sortie: int | None
    note_tmdb: float | None
    note_allocine_presse: float | None
    note_allocine_spectateurs: float | None
    note_agregee: float | None
    affiche_url: str | None


class ROIFilm(BaseModel):
    titre: str
    annee_sortie: int | None
    budget_usd: int | None
    revenus_monde_usd: int | None
    benefice_usd: int | None
    roi_pct: float | None


class DesaccordSource(BaseModel):
    titre: str
    annee_sortie: int | None
    note_tmdb_sur5: float | None
    note_allocine_sur5: float | None
    ecart: float | None
    favori: str | None
    affiche_url: str | None


class StatGenre(BaseModel):
    genre: str
    nb_films: int
    note_moyenne: float | None
    votes_moyens: float | None
    duree_moyenne_min: float | None
    recettes_totales_usd: int | None


class TopRealisateur(BaseModel):
    realisateur: str
    nb_films: int
    note_moyenne: float | None
    recettes_totales_usd: int | None


# ── Endpoints ─────────────────────────────────────────────────

@app.get("/", summary="Santé de l'API et statistiques globales")
def health():
    try:
        stats = query_one("""
            SELECT
                (SELECT COUNT(*) FROM staging.stg_tmdb)      AS nb_films_tmdb,
                (SELECT COUNT(*) FROM staging.stg_allocine)  AS nb_films_allocine,
                (SELECT COUNT(*) FROM staging.stg_streaming) AS nb_films_streaming,
                (SELECT COUNT(*) FROM staging.stg_boxoffice) AS nb_films_boxoffice,
                (SELECT COUNT(*) FROM staging.stg_movielens) AS nb_films_movielens
        """)
        return {
            "status": "ok",
            "service": "CinéData API",
            "version": "2.0.0",
            "sources": stats,
        }
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Base indisponible : {exc}")


@app.get("/sources", response_model=list[SourceAudit], summary="Audit des 5 sources ingérées")
def audit_sources():
    return query("SELECT * FROM staging.vue_catalogue_sources ORDER BY competence, table_source")


@app.get("/films", response_model=list[FilmTmdb], summary="Liste des films depuis stg_tmdb")
def liste_films(
    genre:    str   = Query(None, description="Filtrer par genre (ex: Action)"),
    annee:    int   = Query(None, description="Filtrer par année"),
    note_min: float = Query(None, description="Note TMDb minimale"),
    limit:    int   = Query(20,   ge=1, le=100),
    offset:   int   = Query(0,    ge=0),
):
    """Liste paginée des films issus de l'API TMDb (stg_tmdb), avec filtres optionnels."""
    conditions = []
    params: list = []

    if genre:
        conditions.append("genres::text ILIKE %s")
        params.append(f"%{genre}%")
    if annee:
        conditions.append("annee_sortie = %s")
        params.append(annee)
    if note_min is not None:
        conditions.append("note_tmdb >= %s")
        params.append(note_min)

    where = ("WHERE " + " AND ".join(conditions)) if conditions else ""
    params += [limit, offset]

    return query(f"""
        SELECT id_tmdb, titre, annee_sortie, note_tmdb, nb_votes_tmdb,
               genres, realisateurs, duree_min, langue_originale, affiche_url
        FROM staging.stg_tmdb
        {where}
        ORDER BY note_tmdb DESC NULLS LAST
        LIMIT %s OFFSET %s
    """, params)


@app.get("/films/top-rated", response_model=list[NoteAgregee], summary="Note agrégée multi-sources")
def top_rated(
    limit: int = Query(20, ge=1, le=100),
):
    return query("""
        SELECT id_tmdb, titre, annee_sortie, note_tmdb,
               note_allocine_presse, note_allocine_spectateurs,
               note_agregee, affiche_url
        FROM staging.vue_note_agregee
        WHERE note_agregee IS NOT NULL
        LIMIT %s
    """, [limit])


@app.get("/films/roi", response_model=list[ROIFilm], summary="Films les plus rentables (ROI)")
def top_roi(
    limit: int = Query(20, ge=1, le=100),
):
    return query("""
        SELECT titre, annee_sortie, budget_usd, revenus_monde_usd,
               benefice_usd, roi_pct
        FROM staging.vue_roi
        LIMIT %s
    """, [limit])


@app.get("/films/desaccord", response_model=list[DesaccordSource], summary="Désaccord TMDb vs AlloCiné")
def desaccord_sources(
    limit: int = Query(20, ge=1, le=100),
):
    return query("""
        SELECT titre, annee_sortie, note_tmdb_sur5, note_allocine_sur5,
               ecart, favori, affiche_url
        FROM staging.vue_desaccord_sources
        LIMIT %s
    """, [limit])


@app.get("/genres/stats", response_model=list[StatGenre], summary="Statistiques par genre")
def stats_genres():
    return query("SELECT * FROM staging.vue_stats_genre")


@app.get("/realisateurs/top", response_model=list[TopRealisateur], summary="Classement réalisateurs")
def top_realisateurs(
    limit: int = Query(20, ge=1, le=100),
):
    return query("""
        SELECT realisateur, nb_films, note_moyenne, recettes_totales_usd
        FROM staging.vue_top_realisateurs
        LIMIT %s
    """, [limit])
