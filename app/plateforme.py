"""Base « plateforme » : la liste des entreprises et l'annuaire des e-mails.

L'annuaire dit à quelle entreprise appartient une adresse : c'est lui qui permet de se
connecter avec son seul e-mail, sans choisir son entreprise. Une adresse n'appartient
qu'à une seule entreprise sur tout le site (contrainte UNIQUE)."""
import os
import shutil
import sqlite3
from datetime import datetime

from flask import current_app, g
from werkzeug.security import generate_password_hash

from app import db as base
from app.regles import RegleViolee

MESSAGE_EMAIL_PRIS = "Cet e-mail est déjà utilisé."

SCHEMA = """
CREATE TABLE IF NOT EXISTS entreprises (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nom TEXT NOT NULL,
    cree_le TEXT NOT NULL,
    actif INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS annuaire (
    email TEXT PRIMARY KEY,            -- en minuscules, sans espaces autour
    entreprise_id INTEGER NOT NULL REFERENCES entreprises(id)
);
"""

COLONNES_REQUISES = {
    "entreprises": ["id", "nom", "cree_le", "actif"],
    "annuaire": ["email", "entreprise_id"],
}


def _normaliser(email: str) -> str:
    return email.strip().lower()


def get_plateforme() -> sqlite3.Connection:
    """Connexion à plateforme.db pour la requête en cours (fermée en fin de requête)."""
    if "plateforme" not in g:
        chemin = os.path.join(current_app.config["DOSSIER_DONNEES"], "plateforme.db")
        g.plateforme = sqlite3.connect(chemin)
        g.plateforme.row_factory = sqlite3.Row
    return g.plateforme


def close_plateforme(erreur=None):
    connexion = g.pop("plateforme", None)
    if connexion is not None:
        connexion.close()


def init_plateforme():
    """Prépare plateforme.db au démarrage, vérifie chaque base d'entreprise, et crée la
    démo si le site n'a encore aucune entreprise."""
    dossier = current_app.config["DOSSIER_DONNEES"]
    # Une seule base conges.db à la racine : c'est l'ancienne version mono-entreprise.
    if os.path.exists(os.path.join(dossier, "conges.db")):
        raise RuntimeError(base.MESSAGE_ANCIENNE_VERSION)
    plateforme = get_plateforme()
    plateforme.executescript(SCHEMA)
    base.verifier_colonnes(plateforme, COLONNES_REQUISES, base.MESSAGE_ANCIENNE_VERSION)
    ids = [ligne["id"] for ligne in plateforme.execute("SELECT id FROM entreprises")]
    if not ids:
        _creer_demo()
        return
    for entreprise_id in ids:
        base.utiliser_entreprise(entreprise_id)
        base.init_db()  # base existante : vérifie seulement son schéma


def get_entreprise(entreprise_id):
    """La ligne de l'entreprise, ou None si ce numéro n'existe pas."""
    return get_plateforme().execute(
        "SELECT * FROM entreprises WHERE id = ?", (entreprise_id,)).fetchone()


def entreprise_active(entreprise_id) -> bool:
    entreprise = get_entreprise(entreprise_id)
    return entreprise is not None and bool(entreprise["actif"])


def creer_entreprise(nom: str) -> int:
    """Crée l'entreprise, son dossier et sa base (schéma et données de base).

    L'entreprise créée devient l'entreprise courante. En cas d'échec, rien ne reste :
    ni ligne dans la plateforme, ni dossier."""
    plateforme = get_plateforme()
    with plateforme:
        entreprise_id = plateforme.execute(
            "INSERT INTO entreprises (nom, cree_le) VALUES (?, ?)",
            (nom, datetime.now().isoformat(timespec="seconds")),
        ).lastrowid
    dossier = base.dossier_entreprise(entreprise_id)
    try:
        os.makedirs(os.path.join(dossier, "uploads"), exist_ok=True)
        base.utiliser_entreprise(entreprise_id)
        base.init_db()
    except Exception:
        base.close_db()
        shutil.rmtree(dossier, ignore_errors=True)
        with plateforme:
            plateforme.execute("DELETE FROM entreprises WHERE id = ?", (entreprise_id,))
        raise
    return entreprise_id


def _creer_demo():
    """Entreprise n° 1 « Démo », avec les comptes de démonstration du README."""
    creer_entreprise("Démo")
    db = base.get_db()
    entreprise_id = base.entreprise_courante()
    for nom, email, mot_de_passe, role, solde_cp, solde_rtt in base.UTILISATEURS_INITIAUX:
        db.execute(
            "INSERT INTO utilisateurs"
            " (nom, email, mot_de_passe_hash, role, solde_conges_payes, solde_rtt)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (nom, email, generate_password_hash(mot_de_passe) if mot_de_passe else None,
             role, solde_cp, solde_rtt),
        )
        inscrire_email(email, entreprise_id)
    db.commit()


def entreprise_de_l_email(email: str):
    """Le numéro de l'entreprise de cette adresse, ou None si elle est inconnue."""
    ligne = get_plateforme().execute(
        "SELECT entreprise_id FROM annuaire WHERE email = ?", (_normaliser(email),)
    ).fetchone()
    return ligne["entreprise_id"] if ligne else None


def inscrire_email(email: str, entreprise_id: int) -> None:
    """Réserve l'adresse pour cette entreprise ; lève RegleViolee si elle est déjà prise."""
    try:
        with get_plateforme() as plateforme:
            plateforme.execute(
                "INSERT INTO annuaire (email, entreprise_id) VALUES (?, ?)",
                (_normaliser(email), entreprise_id),
            )
    except sqlite3.IntegrityError:
        raise RegleViolee(MESSAGE_EMAIL_PRIS) from None


def retirer_email(email: str) -> None:
    with get_plateforme() as plateforme:
        plateforme.execute("DELETE FROM annuaire WHERE email = ?", (_normaliser(email),))
