CREATE SCHEMA IF NOT EXISTS staging;

-- ── 2.1 Staging TMDb (API REST) ──────────────────────────────
CREATE TABLE IF NOT EXISTS staging.stg_tmdb (
    id_tmdb             INTEGER         PRIMARY KEY,
    titre               VARCHAR(500),
    titre_original      VARCHAR(500),
    annee_sortie        INTEGER,
    duree_min           INTEGER,
    langue_originale    VARCHAR(10),
    synopsis            TEXT,
    budget_usd          BIGINT,
    revenus_monde_usd   BIGINT,
    note_tmdb           NUMERIC(4,2),
    nb_votes_tmdb       INTEGER,
    affiche_url         VARCHAR(500),
    genres              JSONB,              -- ["Action", "Drama", ...]
    realisateurs        JSONB,              -- ["Christopher Nolan", ...]
    acteurs_principaux  JSONB,              -- ["Leonardo DiCaprio", ...]
    _ingested_at        TIMESTAMP           DEFAULT NOW()
);

COMMENT ON TABLE staging.stg_tmdb IS
    'Données brutes API TMDb REST';

-- ── 2.2 Staging AlloCiné (Scraping) ──────────────────────────
CREATE TABLE IF NOT EXISTS staging.stg_allocine (
    id                          SERIAL          PRIMARY KEY,
    titre                       VARCHAR(500),
    annee                       INTEGER,
    note_presse                 NUMERIC(3,1),
    note_spectateurs            NUMERIC(3,1),
    nb_critiques_presse         INTEGER,
    nb_votes_spectateurs        INTEGER,
    visa_cnc                    VARCHAR(20),
    url_allocine                VARCHAR(500),
    _ingested_at                TIMESTAMP       DEFAULT NOW()
);

COMMENT ON TABLE staging.stg_allocine IS
    'Données brutes scraping AlloCiné';

-- ── 2.3 Staging Streaming (source SQL PostgreSQL) ─────────────
CREATE TABLE IF NOT EXISTS staging.stg_streaming (
    id_film_source      INTEGER,
    titre               VARCHAR(500),
    annee               INTEGER,
    date_ajout          DATE,
    nb_vues_30j         INTEGER,
    score_popularite    NUMERIC(6,2),
    type_abonnement     VARCHAR(20),
    disponible          BOOLEAN,
    _ingested_at        TIMESTAMP           DEFAULT NOW()
);

COMMENT ON TABLE staging.stg_streaming IS
    'Données brutes catalogue streaming extrait depuis PostgreSQL source';

-- ── 2.4 Staging Box-Office (fichiers CSV) ─────────────────────
CREATE TABLE IF NOT EXISTS staging.stg_boxoffice (
    id                  SERIAL          PRIMARY KEY,
    rang_france         INTEGER,
    titre               VARCHAR(500),
    annee               INTEGER,
    recettes_france_eur BIGINT,
    recettes_monde_usd  BIGINT,
    rang_monde          INTEGER,
    _ingested_at        TIMESTAMP       DEFAULT NOW()
);

COMMENT ON TABLE staging.stg_boxoffice IS
    'Données brutes CSV box-office France + monde';

-- ── 2.5 Staging MovieLens (Parquet Kaggle) ────────────────────
CREATE TABLE IF NOT EXISTS staging.stg_movielens (
    id_film_ml          INTEGER         PRIMARY KEY,
    titre_ml            VARCHAR(500),
    annee_ml            INTEGER,
    note_moyenne        NUMERIC(4,2),
    nb_ratings          INTEGER,
    _ingested_at        TIMESTAMP       DEFAULT NOW()
);

COMMENT ON TABLE staging.stg_movielens IS
    'Données brutes MovieLens agrégées depuis Parquet Kaggle (20M ratings)';


-- ============================================================
-- PARTIE 3 — INDEX (performance des vues et de l'API)
-- ============================================================

CREATE INDEX IF NOT EXISTS idx_stg_tmdb_titre       ON staging.stg_tmdb(titre);
CREATE INDEX IF NOT EXISTS idx_stg_tmdb_note        ON staging.stg_tmdb(note_tmdb DESC);
CREATE INDEX IF NOT EXISTS idx_stg_tmdb_annee       ON staging.stg_tmdb(annee_sortie);
CREATE INDEX IF NOT EXISTS idx_stg_allocine_titre   ON staging.stg_allocine(titre);
CREATE INDEX IF NOT EXISTS idx_stg_streaming_vues   ON staging.stg_streaming(nb_vues_30j DESC);
CREATE INDEX IF NOT EXISTS idx_stg_streaming_titre  ON staging.stg_streaming(titre);
CREATE INDEX IF NOT EXISTS idx_stg_boxoffice_titre  ON staging.stg_boxoffice(titre);
CREATE INDEX IF NOT EXISTS idx_stg_movielens_note   ON staging.stg_movielens(note_moyenne DESC);


-- ============================================================
-- PARTIE 4 — VUES D'AGRÉGATION (cross-sources pour l'API)
-- ============================================================

-- ── 4.1 Note agrégée multi-sources ───────────────────────────
-- Croise TMDb + AlloCiné pour calculer une note pondérée
CREATE OR REPLACE VIEW staging.vue_note_agregee AS
SELECT
    t.id_tmdb,
    t.titre,
    t.annee_sortie,
    t.affiche_url,
    t.note_tmdb,
    t.nb_votes_tmdb,
    a.note_presse           AS note_allocine_presse,
    a.note_spectateurs      AS note_allocine_spectateurs,
    a.nb_votes_spectateurs,
    t.genres,
    t.realisateurs,
    -- Note agrégée pondérée /10 :
    --   Si AlloCiné disponible : TMDb 40% + AlloCiné spectateurs 60%
    --   Sinon : note TMDb seule
    ROUND((
        COALESCE(t.note_tmdb, 0) * 0.4
        + COALESCE(a.note_spectateurs, 0) * 2 * 0.6
    ) / GREATEST(
        CASE WHEN t.note_tmdb IS NOT NULL THEN 0.4 ELSE 0 END
        + CASE WHEN a.note_spectateurs IS NOT NULL THEN 1.2 ELSE 0 END,
        0.001
    ), 2) AS note_agregee
FROM staging.stg_tmdb t
LEFT JOIN staging.stg_allocine a ON a.titre ILIKE t.titre
ORDER BY note_agregee DESC NULLS LAST;

COMMENT ON VIEW staging.vue_note_agregee IS
    'Note agrégée pondérée : TMDb 40% + AlloCiné spectateurs 60%';

-- ── 4.2 Statistiques par genre ────────────────────────────────
-- Agrège stg_tmdb par genre (déplié depuis le tableau JSONB)
CREATE OR REPLACE VIEW staging.vue_stats_genre AS
SELECT
    genre,
    COUNT(*)                            AS nb_films,
    ROUND(AVG(note_tmdb), 2)            AS note_moyenne,
    ROUND(AVG(nb_votes_tmdb), 0)        AS votes_moyens,
    ROUND(AVG(duree_min), 0)            AS duree_moyenne_min,
    SUM(revenus_monde_usd)              AS recettes_totales_usd
FROM staging.stg_tmdb,
     jsonb_array_elements_text(genres) AS genre
WHERE genres IS NOT NULL
  AND jsonb_array_length(genres) > 0
GROUP BY genre
ORDER BY note_moyenne DESC NULLS LAST;

COMMENT ON VIEW staging.vue_stats_genre IS
    'Stats agrégées par genre — déplie le JSONB genres de stg_tmdb';

-- ── 4.3 ROI cinématographique ─────────────────────────────────
-- Films les plus rentables proportionnellement (revenus / budget)
CREATE OR REPLACE VIEW staging.vue_roi AS
SELECT
    titre,
    annee_sortie,
    budget_usd,
    revenus_monde_usd,
    (revenus_monde_usd - budget_usd)            AS benefice_usd,
    ROUND(
        (revenus_monde_usd - budget_usd)::NUMERIC
        / NULLIF(budget_usd, 0) * 100,
    1)                                          AS roi_pct
FROM staging.stg_tmdb
WHERE budget_usd > 0
  AND revenus_monde_usd > 0
ORDER BY roi_pct DESC;

COMMENT ON VIEW staging.vue_roi IS
    'ROI cinématographique = (revenus - budget) / budget * 100 — source stg_tmdb';

-- ── 4.4 Désaccord TMDb vs AlloCiné ───────────────────────────
-- Films où la note TMDb et la note spectateurs AlloCiné divergent le plus
-- Croise stg_tmdb (C8) et stg_allocine (C9)
CREATE OR REPLACE VIEW staging.vue_desaccord_sources AS
SELECT
    t.titre,
    t.annee_sortie,
    ROUND(t.note_tmdb / 2, 2)               AS note_tmdb_sur5,
    a.note_spectateurs                       AS note_allocine_sur5,
    ROUND(ABS(t.note_tmdb / 2 - a.note_spectateurs), 2) AS ecart,
    CASE
        WHEN t.note_tmdb / 2 > a.note_spectateurs THEN 'TMDb plus favorable'
        ELSE 'AlloCiné plus favorable'
    END                                      AS favori,
    t.affiche_url
FROM staging.stg_tmdb t
JOIN staging.stg_allocine a ON a.titre ILIKE t.titre
WHERE t.note_tmdb IS NOT NULL
  AND a.note_spectateurs IS NOT NULL
ORDER BY ecart DESC;

COMMENT ON VIEW staging.vue_desaccord_sources IS
    'Désaccord entre note TMDb et note spectateurs AlloCiné — croise C8 et C9';

-- ── 4.5 Classement réalisateurs ──────────────────────────────
-- Agrège stg_tmdb par réalisateur (déplié depuis le tableau JSONB)
CREATE OR REPLACE VIEW staging.vue_top_realisateurs AS
SELECT
    realisateur,
    COUNT(*)                    AS nb_films,
    ROUND(AVG(note_tmdb), 2)    AS note_moyenne,
    SUM(revenus_monde_usd)      AS recettes_totales_usd
FROM staging.stg_tmdb,
     jsonb_array_elements_text(realisateurs) AS realisateur
WHERE realisateurs IS NOT NULL
  AND jsonb_array_length(realisateurs) > 0
GROUP BY realisateur
ORDER BY note_moyenne DESC NULLS LAST, nb_films DESC;

COMMENT ON VIEW staging.vue_top_realisateurs IS
    'Classement réalisateurs par note moyenne — déplie le JSONB realisateurs de stg_tmdb (C8)';

-- ── 4.6 Audit des sources ingérées ───────────────────────────
CREATE OR REPLACE VIEW staging.vue_catalogue_sources AS
SELECT 'staging.stg_tmdb'      AS table_source, 'API TMDb REST'    AS source, COUNT(*) AS nb_lignes FROM staging.stg_tmdb
UNION ALL
SELECT 'staging.stg_allocine',  'Scraping AlloCiné', COUNT(*) FROM staging.stg_allocine
UNION ALL
SELECT 'staging.stg_streaming', 'PostgreSQL source', COUNT(*) FROM staging.stg_streaming
UNION ALL
SELECT 'staging.stg_boxoffice', 'CSV box-office',  COUNT(*) FROM staging.stg_boxoffice
UNION ALL
SELECT 'staging.stg_movielens', 'Parquet MovieLens', COUNT(*) FROM staging.stg_movielens;

COMMENT ON VIEW staging.vue_catalogue_sources IS
    'Audit des 5 sources ingérées — vérifie que chaque pipeline a alimenté la base';
