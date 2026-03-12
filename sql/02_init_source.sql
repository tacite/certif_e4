CREATE TABLE IF NOT EXISTS catalogue (
    id_film             SERIAL          PRIMARY KEY,
    titre               VARCHAR(500)    NOT NULL,
    annee               INTEGER,
    date_ajout          DATE,
    nb_vues_30j         INTEGER,
    score_popularite    NUMERIC(6,2),
    type_abonnement     VARCHAR(20)     CHECK (type_abonnement IN ('basic','standard','premium')),
    disponible          BOOLEAN         DEFAULT TRUE
);

COMMENT ON TABLE catalogue IS
    'Catalogue de la plateforme CinéStream — source pour extraction SQL (C10)';

-- ── 50 films populaires avec métriques streaming fictives ────
INSERT INTO catalogue (titre, annee, date_ajout, nb_vues_30j, score_popularite, type_abonnement, disponible)
VALUES
    -- Blockbusters récents (premium)
    ('Oppenheimer',                  2023, '2024-01-15',  982000, 97.4, 'premium',  TRUE),
    ('Barbie',                       2023, '2024-01-20',  874000, 95.1, 'standard', TRUE),
    ('Avengers: Endgame',            2019, '2020-03-01', 1245000, 99.2, 'premium',  TRUE),
    ('The Batman',                   2022, '2022-06-10',  621000, 88.7, 'standard', TRUE),
    ('Top Gun: Maverick',            2022, '2022-10-05',  759000, 92.3, 'standard', TRUE),
    ('Spider-Man: No Way Home',      2021, '2022-03-22',  889000, 96.8, 'premium',  TRUE),
    ('Doctor Strange in the MU',     2022, '2022-08-17',  543000, 84.2, 'standard', TRUE),
    ('Thor: Love and Thunder',       2022, '2022-09-08',  412000, 78.5, 'basic',    TRUE),
    ('Black Panther: Wakanda Forever',2022,'2023-02-01',  587000, 86.9, 'standard', TRUE),
    ('Guardians of the Galaxy 3',    2023, '2023-09-05',  634000, 89.4, 'standard', TRUE),

    -- Classiques du cinéma (basic)
    ('Le Parrain',                   1972, '2019-06-01',  245000, 78.3, 'basic',    TRUE),
    ('Pulp Fiction',                 1994, '2019-06-01',  312000, 82.6, 'basic',    TRUE),
    ('Le Silence des agneaux',       1991, '2019-07-01',  198000, 74.9, 'basic',    TRUE),
    ('Schindler''s List',            1993, '2019-07-01',  156000, 71.2, 'basic',    TRUE),
    ('2001 : L''Odyssée de l''espace',1968,'2020-01-01',   89000, 62.4, 'basic',    TRUE),
    ('Apocalypse Now',               1979, '2020-02-01',  104000, 65.8, 'basic',    TRUE),
    ('Blade Runner',                 1982, '2019-11-01',  178000, 73.1, 'basic',    TRUE),
    ('E.T. l''extra-terrestre',      1982, '2020-03-01',  143000, 69.7, 'basic',    TRUE),
    ('Star Wars IV',                 1977, '2019-06-15',  287000, 80.4, 'basic',    TRUE),
    ('Indiana Jones : les Aventuriers', 1981, '2019-08-01', 201000, 75.6, 'basic', TRUE),

    -- Films français (standard)
    ('Intouchables',                 2011, '2021-01-10',  423000, 85.3, 'standard', TRUE),
    ('Amélie Poulain',               2001, '2020-05-01',  356000, 83.1, 'standard', TRUE),
    ('La Haine',                     1995, '2020-09-01',  189000, 74.2, 'standard', TRUE),
    ('Les Choristes',                2004, '2021-02-01',  267000, 79.8, 'standard', TRUE),
    ('Bienvenue chez les Ch''tis',   2008, '2021-03-01',  398000, 84.6, 'standard', TRUE),
    ('Le Fabuleux Destin',           2001, '2020-05-01',  287000, 81.2, 'standard', TRUE),
    ('OSS 117',                      2006, '2021-06-01',  234000, 77.9, 'standard', TRUE),
    ('Astérix & Obélix : Mission Cléopâtre', 2002, '2021-07-01', 312000, 82.4, 'standard', TRUE),
    ('Lupin III',                    2004, '2021-04-01',  198000, 75.1, 'standard', TRUE),
    ('Le Dîner de cons',             1998, '2020-11-01',  267000, 80.3, 'standard', TRUE),

    -- Films d'animation (basic)
    ('Le Roi Lion',                  1994, '2019-08-01',  445000, 86.7, 'basic',    TRUE),
    ('Toy Story',                    1995, '2019-08-01',  389000, 84.5, 'basic',    TRUE),
    ('Shrek',                        2001, '2019-09-01',  412000, 85.9, 'basic',    TRUE),
    ('Le Monde de Nemo',             2003, '2020-01-01',  356000, 83.7, 'basic',    TRUE),
    ('WALL-E',                       2008, '2020-04-01',  298000, 81.4, 'basic',    TRUE),
    ('Ratatouille',                  2007, '2020-03-01',  334000, 82.8, 'basic',    TRUE),
    ('Coco',                         2017, '2020-06-01',  378000, 84.1, 'basic',    TRUE),
    ('Soul',                         2020, '2021-01-15',  423000, 85.6, 'basic',    TRUE),
    ('Encanto',                      2021, '2022-01-10',  389000, 84.3, 'basic',    TRUE),
    ('Luca',                         2021, '2021-08-20',  312000, 81.9, 'basic',    TRUE),

    -- Thrillers / Science-fiction (premium)
    ('Inception',                    2010, '2021-05-01',  567000, 88.4, 'premium',  TRUE),
    ('Interstellar',                 2014, '2021-06-01',  612000, 89.7, 'premium',  TRUE),
    ('The Dark Knight',              2008, '2021-05-01',  698000, 91.3, 'premium',  TRUE),
    ('Matrix',                       1999, '2019-10-01',  489000, 87.2, 'premium',  TRUE),
    ('Parasite',                     2019, '2020-07-01',  523000, 87.8, 'premium',  TRUE),
    ('Dune',                         2021, '2022-01-05',  634000, 90.1, 'premium',  TRUE),
    ('Everything Everywhere',        2022, '2022-08-01',  445000, 86.3, 'premium',  TRUE),
    ('The Whale',                    2022, '2023-03-01',  234000, 77.4, 'premium',  TRUE),
    ('Tár',                          2022, '2023-02-01',  198000, 74.8, 'premium',  FALSE),
    ('Babylon',                      2022, '2023-04-01',  187000, 73.2, 'premium',  TRUE);
