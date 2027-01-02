import os
import sqlite3
from pathlib import Path

from flask import current_app, g
from werkzeug.routing import IntegerConverter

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

# Plus grand entier que SQLite sait stocker : au-delà, une requête planterait (erreur 500).
ID_MAX = 2**63 - 1


def id_valide(numero: int) -> bool:
    return 0 < numero <= ID_MAX


class ConvertisseurId(IntegerConverter):
    """`<id:...>` dans une route : un entier de 1 à ID_MAX, sinon la page est introuvable."""

    def __init__(self, url_map):
        super().__init__(url_map, min=1, max=ID_MAX)


MESSAGE_ANCIENNE_VERSION = ("Base de données d'une ancienne version : "
                            "supprimez le dossier instance/ puis relancez l'application.")

# Toutes les colonnes de schema.sql : s'il en manque une, la base vient d'une ancienne version.
COLONNES_REQUISES = {
    "utilisateurs": [
        "id", "nom", "email", "mot_de_passe_hash", "role", "actif", "solde_conges_payes",
        "solde_rtt", "derniere_visite", "jeton_activation", "jeton_expire_le",
        "notifications",
    ],
    "demandes": [
        "id", "utilisateur_id", "type", "date_debut", "date_fin", "nb_jours",
        "debut_apres_midi", "fin_matin", "motif", "statut", "commentaire",
        "justificatif_chemin", "justificatif_nom", "cree_le", "decide_le",
    ],
    "parametres": ["id", "nom", "solde_conges_payes", "solde_rtt", "zone"],
    "fermetures": ["id", "date", "libelle"],
    "types_conge": ["code", "libelle", "couleur", "justificatif", "decompte",
                    "passe_autorise", "actif", "ordre"],
}


def dossier_entreprise(entreprise_id: int) -> str:
    """Dossier des fichiers d'une entreprise : sa base, ses justificatifs, son logo."""
    return os.path.join(current_app.config["DOSSIER_DONNEES"], "entreprises",
                        str(int(entreprise_id)))


def dossier_uploads() -> str:
    """Dossier des justificatifs de l'entreprise courante."""
    return os.path.join(dossier_entreprise(entreprise_courante()), "uploads")


def utiliser_entreprise(entreprise_id: int) -> None:
    """Choisit l'entreprise dont get_db() ouvrira la base pendant cette requête.

    Si une base d'une autre entreprise était ouverte, on la ferme : une connexion ne
    sert jamais à deux entreprises."""
    if g.get("entreprise_id") != entreprise_id:
        close_db()
        g.entreprise_id = entreprise_id


def entreprise_courante() -> int:
    """Le numéro de l'entreprise courante ; RuntimeError s'il n'y en a pas."""
    entreprise_id = g.get("entreprise_id")
    if entreprise_id is None:
        raise RuntimeError("Aucune entreprise courante : appelez utiliser_entreprise().")
    return entreprise_id


def chemin_base(entreprise_id: int) -> str:
    return os.path.join(dossier_entreprise(entreprise_id), "conges.db")


def get_db():
    """Connexion SQLite à la base de l'entreprise courante (ouverte à la demande).

    C'est la seule façon d'ouvrir une base d'entreprise : les données d'une entreprise
    ne peuvent donc pas se mélanger avec celles d'une autre."""
    if "db" not in g:
        # mode=rw : une base absente est une erreur, jamais une base vide créée en silence.
        # Seule la création d'une entreprise crée le fichier.
        chemin = Path(chemin_base(entreprise_courante())).absolute().as_uri()
        g.db = sqlite3.connect(f"{chemin}?mode=rw", uri=True)
        g.db.row_factory = sqlite3.Row
    return g.db


def close_db(erreur=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def verifier_colonnes(connexion, colonnes_requises, message) -> None:
    """Lève RuntimeError(message) s'il manque une colonne : la base est trop ancienne."""
    for nom_table, requises in colonnes_requises.items():
        colonnes = [c["name"] for c in connexion.execute(f"PRAGMA table_info({nom_table})")]
        if not set(requises) <= set(colonnes):
            raise RuntimeError(message)


def _completer_les_utilisateurs(db) -> None:
    """Base d'une version précédente : ajoute les colonnes manquantes. Les comptes déjà
    créés reçoivent les notifications."""
    colonnes = [c["name"] for c in db.execute("PRAGMA table_info(utilisateurs)")]
    if "notifications" not in colonnes:
        with db:
            db.execute("ALTER TABLE utilisateurs"
                       " ADD COLUMN notifications INTEGER NOT NULL DEFAULT 1")


def init_db():
    """Crée le schéma de l'entreprise courante si sa base est vide, sinon le vérifie.

    Sert à la création d'une entreprise (démo, inscription) et au démarrage."""
    db = get_db()
    table = db.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'utilisateurs'"
    ).fetchone()
    if table is not None:
        _completer_les_utilisateurs(db)
        verifier_colonnes(db, COLONNES_REQUISES, MESSAGE_ANCIENNE_VERSION)
        return
    with current_app.open_resource("schema.sql") as fichier:
        db.executescript(fichier.read().decode("utf-8"))
    db.commit()
