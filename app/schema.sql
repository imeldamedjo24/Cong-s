CREATE TABLE utilisateurs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nom TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('salarie', 'manager')),
    solde_conges_payes INTEGER NOT NULL,
    solde_rtt INTEGER NOT NULL
);

CREATE TABLE demandes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    utilisateur_id INTEGER NOT NULL REFERENCES utilisateurs(id),
    type TEXT NOT NULL,
    date_debut TEXT NOT NULL,
    date_fin TEXT NOT NULL,
    nb_jours INTEGER NOT NULL,
    motif TEXT,
    statut TEXT NOT NULL CHECK (statut IN ('en_attente', 'acceptee', 'refusee', 'annulee')),
    commentaire TEXT,
    justificatif_chemin TEXT,
    justificatif_nom TEXT,
    cree_le TEXT NOT NULL
);
