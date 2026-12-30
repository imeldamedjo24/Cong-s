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
    jeton_expire_le TEXT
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
