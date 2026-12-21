import sqlite3

from flask import current_app, g

UTILISATEURS_INITIAUX = [
    ("Alice", "salarie", 25, 10),
    ("Bruno", "salarie", 25, 10),
    ("Marc", "manager", 0, 0),
]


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
        return
    with current_app.open_resource("schema.sql") as fichier:
        db.executescript(fichier.read().decode("utf-8"))
    db.executemany(
        "INSERT INTO utilisateurs (nom, role, solde_conges_payes, solde_rtt)"
        " VALUES (?, ?, ?, ?)",
        UTILISATEURS_INITIAUX,
    )
    db.commit()
