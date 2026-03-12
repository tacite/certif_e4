# CinéData — Pipeline d'ingestion E4

**RNCP 37638 Data Engineer | Bloc 2 — Collecte & Stockage | Compétences C8, C9, C10, C12**

Pipeline d'ingestion multi-sources de données cinématographiques vers une base PostgreSQL, exposées via une API REST.

---

## Architecture

```
API TMDb       (C8)  ──┐
Scraping AlloCiné (C9) ──┤
PostgreSQL source  (C10) ──┼──► staging (PostgreSQL) ──► API FastAPI
CSV box-office    (C12) ──┤         5 tables + 6 vues
Parquet MovieLens (C12) ──┘
```

| Pipeline | Source | Compétence | Technologie |
|---|---|---|---|
| `01_tmdb` | API REST TMDb | C8 | requests |
| `02_scraping` | Scraping AlloCiné | C9 | BeautifulSoup4, brotli |
| `03_sql` | PostgreSQL catalogue streaming | C10 | psycopg2 |
| `04_csv` | CSV box-office France & Monde | C12 | csv, psycopg2 |
| `05_parquet` | Parquet MovieLens 20M ratings | C12 | DuckDB |

---

## Prérequis

- Docker + Docker Compose
- Python 3.12+ (pour le scraping AlloCiné, exécuté sur le host)
- Clé API TMDb gratuite : https://www.themoviedb.org/settings/api
- Fichier `ratings.parquet` dans `05_parquet/data/`

---

## Installation

### 1. Configuration

```bash
cp .env.example .env
# Renseigner TMDB_API_KEY dans .env
```

| Variable | Défaut | Description |
|---|---|---|
| `TMDB_API_KEY` | — | Clé API TMDb (obligatoire) |
| `TMDB_NB_PAGES` | `5` | Pages populaires à ingérer (1 page = 20 films) |
| `ML_MIN_RATINGS` | `50` | Seuil minimum de ratings MovieLens |
| `DB_HOST` | `127.0.0.1` | Hôte PostgreSQL cible (pour le scraping) |
| `DB_PORT` | `5432` | Port PostgreSQL cible |

### 2. Préparer le fichier MovieLens (Parquet)

```bash
# Télécharger MovieLens 20M depuis Kaggle, puis convertir le CSV :
pip install duckdb
python3 -c "
import duckdb
duckdb.sql(\"COPY (SELECT * FROM read_csv_auto('rating.csv')) TO 'ratings.parquet' (FORMAT PARQUET)\")
"
cp ratings.parquet 05_parquet/data/
```

### 3. Lancer le pipeline complet

```bash
chmod +x run_all.sh
./run_all.sh
```

Le script orchestre dans l'ordre : bases PostgreSQL → ingestions Docker → scraping host → API.

---

## Schéma de base de données

Schéma unique `staging` avec 5 tables brutes et 6 vues d'agrégation cross-sources.

**Tables :**

| Table | Source | Lignes |
|---|---|---|
| `stg_tmdb` | API TMDb | ~100 |
| `stg_allocine` | Scraping AlloCiné | ~65 |
| `stg_streaming` | PostgreSQL source | 50 |
| `stg_boxoffice` | CSV | 100 |
| `stg_movielens` | Parquet 20M ratings | 10 524 |

**Vues d'agrégation :**

| Vue | Description |
|---|---|
| `vue_note_agregee` | Note pondérée TMDb (40%) + AlloCiné spectateurs (60%) |
| `vue_desaccord_sources` | Films où TMDb et AlloCiné divergent le plus |
| `vue_roi` | ROI cinématographique (revenus / budget) |
| `vue_stats_genre` | Agrégats par genre (JSONB unnest) |
| `vue_top_realisateurs` | Classement réalisateurs (JSONB unnest) |
| `vue_catalogue_sources` | Audit des 5 sources ingérées |

---

## API REST

Accessible sur `http://localhost:8000` — Documentation : `http://localhost:8000/docs`

| Endpoint | Description |
|---|---|
| `GET /` | Santé + compteurs des 5 sources |
| `GET /sources` | Audit des 5 sources ingérées |
| `GET /films` | Liste paginée avec filtres (genre, année, note min) |
| `GET /films/top-rated` | Top films par note agrégée pondérée |
| `GET /films/roi` | Films les plus rentables (ROI budget/revenus) |
| `GET /films/desaccord` | Films où TMDb et AlloCiné divergent |
| `GET /genres/stats` | Statistiques agrégées par genre |
| `GET /realisateurs/top` | Classement des réalisateurs |

---

## Structure du projet

```
certif_e4/
├── 01_tmdb/              # Ingestion API TMDb (C8)
│   ├── ingest_tmdb.py
│   ├── Dockerfile
│   └── requirements.txt
├── 02_scraping/          # Scraping AlloCiné (C9) — exécuté sur le host
│   ├── ingest_allocine.py
│   └── requirements.txt
├── 03_sql/               # Extraction SQL PostgreSQL source (C10)
│   ├── ingest_sql.py
│   ├── Dockerfile
│   └── requirements.txt
├── 04_csv/               # Ingestion CSV box-office (C12)
│   ├── ingest_csv.py
│   ├── data/boxoffice.csv
│   ├── Dockerfile
│   └── requirements.txt
├── 05_parquet/           # Ingestion Parquet MovieLens (C12)
│   ├── ingest_parquet.py
│   ├── data/ratings.parquet   ← à placer manuellement
│   ├── Dockerfile
│   └── requirements.txt
├── api/                  # API FastAPI
│   ├── main.py
│   ├── Dockerfile
│   └── requirements.txt
├── sql/
│   ├── 01_ddl_cinedata.sql    # DDL complet (staging + vues)
│   └── 02_init_source.sql     # Données catalogue streaming source
├── docker-compose.yml
├── run_all.sh
├── .env.example
├── RGPD.md
└── .gitignore
```

---

## Robustesse

- **Rate limiting** : délai 2–4s entre requêtes AlloCiné, 0.25s entre appels TMDb
- **Retry** : 3 tentatives avec backoff exponentiel (AlloCiné)
- **Rotation User-Agent** : 3 profils navigateur (AlloCiné)
- **Idempotence** : `TRUNCATE` avant chaque chargement — pipeline relançable sans duplication
- **Brotli** : décompression native des réponses AlloCiné (Cloudflare)

---

## Conformité RGPD

Voir [RGPD.md](./RGPD.md) — registre des 5 traitements, analyse des risques, mesures de sécurité.
