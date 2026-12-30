import sqlite3

from flask import current_app, g
from werkzeug.security import generate_password_hash

UTILISATEURS_INITIAUX = [
    # (nom, e-mail, mot de passe de démo, rôle, solde CP, solde RTT)
    ("Alice", "alice@conges.local", "alice2026", "salarie", 25, 10),
    ("Bruno", "bruno@conges.local", "bruno2026", "salarie", 25, 10),
    ("Marc", "marc@conges.local", "marc2026", "manager", 0, 0),
    ("Sophie", "sophie@conges.local", "sophie2026", "admin", 0, 0),
    # Sans mot de passe : Sophie leur envoie l'invitation depuis la gestion des comptes.
    ("Inès", "ines@conges.local", None, "salarie", 25, 10),
    ("Karim", "karim@conges.local", None, "salarie", 25, 10),
    ("Léa", "lea@conges.local", None, "salarie", 25, 10),
    ("Thomas", "thomas@conges.local", None, "salarie", 25, 10),
]


# Toutes les colonnes de schema.sql : s'il en manque une, la base vient d'une ancienne version.
COLONNES_REQUISES = {
    "utilisateurs": [
        "id", "nom", "email", "mot_de_passe_hash", "role", "actif", "solde_conges_payes",
        "solde_rtt", "derniere_visite", "jeton_activation", "jeton_expire_le",
    ],
    "demandes": [
        "id", "utilisateur_id", "type", "date_debut", "date_fin", "nb_jours",
        "debut_apres_midi", "fin_matin", "motif", "statut", "commentaire",
        "justificatif_chemin", "justificatif_nom", "cree_le", "decide_le",
    ],
}


def get_db():
    """Connexion SQLite de la requête en cours (ouverte à la demande)."""
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
    return g.db


def close_db(erreur=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    """Crée le schéma et les utilisateurs initiaux si la base est vide."""
    db = get_db()
    table = db.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'utilisateurs'"
    ).fetchone()
    if table is not None:
        for nom_table, requises in COLONNES_REQUISES.items():
            colonnes = [c["name"] for c in db.execute(f"PRAGMA table_info({nom_table})")]
            if not set(requises) <= set(colonnes):
                raise RuntimeError(
                    "Base de données d'une ancienne version : "
                    "supprimez le dossier instance/ puis relancez l'application."
                )
        return
    with current_app.open_resource("schema.sql") as fichier:
        db.executescript(fichier.read().decode("utf-8"))
    for nom, email, mot_de_passe, role, solde_cp, solde_rtt in UTILISATEURS_INITIAUX:
        db.execute(
            "INSERT INTO utilisateurs"
            " (nom, email, mot_de_passe_hash, role, solde_conges_payes, solde_rtt)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (nom, email, generate_password_hash(mot_de_passe) if mot_de_passe else None,
             role, solde_cp, solde_rtt),
        )
    db.commit()
