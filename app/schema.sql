CREATE TABLE utilisateurs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nom TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    mot_de_passe_hash TEXT,            -- NULL tant que le compte n'est pas activé
    role TEXT NOT NULL CHECK (role IN ('salarie', 'manager', 'admin')),
    actif INTEGER NOT NULL DEFAULT 1,
    solde_conges_payes REAL NOT NULL,
    solde_rtt REAL NOT NULL,
    derniere_visite TEXT,
    jeton_activation TEXT,             -- empreinte SHA-256 du lien d'activation
    jeton_expire_le TEXT,
    notifications INTEGER NOT NULL DEFAULT 1  -- 0 : pas de notifications par e-mail
);

CREATE TABLE demandes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    utilisateur_id INTEGER NOT NULL REFERENCES utilisateurs(id),
    type TEXT NOT NULL,
    date_debut TEXT NOT NULL,
    date_fin TEXT NOT NULL,
    nb_jours REAL NOT NULL,
    debut_apres_midi INTEGER NOT NULL DEFAULT 0,
    fin_matin INTEGER NOT NULL DEFAULT 0,
    motif TEXT,
    statut TEXT NOT NULL CHECK (statut IN ('en_attente', 'acceptee', 'refusee', 'annulee')),
    commentaire TEXT,
    justificatif_chemin TEXT,
    justificatif_nom TEXT,
    cree_le TEXT NOT NULL,
    decide_le TEXT
);

-- Une seule ligne, créée avec l'entreprise.
CREATE TABLE parametres (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    nom TEXT NOT NULL,                 -- nom affiché dans l'en-tête
    solde_conges_payes REAL NOT NULL DEFAULT 25,
    solde_rtt REAL NOT NULL DEFAULT 10,
    zone TEXT NOT NULL DEFAULT 'metropole' CHECK (zone IN ('metropole', 'alsace_moselle'))
);

CREATE TABLE fermetures (
    id INTEGER PRIMARY KEY,
    date TEXT NOT NULL UNIQUE,
    libelle TEXT NOT NULL
);

-- Types de congé de l'entreprise. Le code est fixé à la création ; `couleur` est un nom de
-- la palette (app/types_conge.py) ; `decompte` dit quel solde le type consomme.
CREATE TABLE types_conge (
    code TEXT PRIMARY KEY,
    libelle TEXT NOT NULL,
    couleur TEXT NOT NULL,
    justificatif INTEGER NOT NULL,
    decompte TEXT NOT NULL CHECK (decompte IN ('conges_payes', 'rtt', 'aucun')),
    passe_autorise INTEGER NOT NULL,
    actif INTEGER NOT NULL DEFAULT 1,
    ordre INTEGER NOT NULL
);

INSERT INTO types_conge (code, libelle, couleur, justificatif, decompte, passe_autorise, ordre)
VALUES
    ('conges_payes', 'Congés payés', 'soleil', 0, 'conges_payes', 0, 1),
    ('rtt', 'RTT', 'lagon', 0, 'rtt', 0, 2),
    ('maladie', 'Maladie', 'corail', 1, 'aucun', 1, 3),
    ('evenement_familial', 'Événement familial', 'indigo', 1, 'aucun', 1, 4);
