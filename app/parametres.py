"""Paramètres de l'entreprise courante : réglages, jours de fermeture et logo."""
import os
import sqlite3
import tempfile
from datetime import date

from app.admin import verifier_solde
from app.justificatifs import SIGNATURES
from app.regles import ZONES, RegleViolee

LONGUEUR_MAXIMUM = 100  # nom de l'entreprise et libellé d'une fermeture
LOGO_TAILLE_MAX = 1024 * 1024
# Extension acceptée -> nom du fichier sur le disque.
FICHIERS_LOGO = {".png": "logo.png", ".jpg": "logo.jpg", ".jpeg": "logo.jpg"}

MESSAGE_LOGO_TROP_GROS = "Le logo dépasse 1 Mo."


def _texte_court(texte: str, sujet: str) -> str:
    """Le texte sans espaces superflus, obligatoire et limité ; lève RegleViolee."""
    texte = " ".join(texte.split())
    if not texte:
        raise RegleViolee(f"{sujet} est obligatoire.")
    if len(texte) > LONGUEUR_MAXIMUM:
        raise RegleViolee(f"{sujet} ne doit pas dépasser {LONGUEUR_MAXIMUM} caractères.")
    return texte


def verifier_nom_entreprise(nom: str) -> str:
    return _texte_court(nom, "Le nom de l'entreprise")


def get_parametres(db):
    return db.execute("SELECT * FROM parametres WHERE id = 1").fetchone()


def enregistrer_parametres(db, nom: str, solde_cp: float, solde_rtt: float,
                           zone: str) -> None:
    """Lève RegleViolee."""
    nom = verifier_nom_entreprise(nom)
    verifier_solde(solde_cp)
    verifier_solde(solde_rtt)
    if zone not in ZONES:
        raise RegleViolee("Zone de jours fériés inconnue.")
    with db:
        db.execute("UPDATE parametres SET nom = ?, solde_conges_payes = ?, solde_rtt = ?,"
                   " zone = ? WHERE id = 1", (nom, solde_cp, solde_rtt, zone))


def lister_fermetures(db):
    return db.execute("SELECT * FROM fermetures ORDER BY date").fetchall()


def ajouter_fermeture(db, jour: str, libelle: str) -> None:
    """Lève RegleViolee."""
    try:
        jour = date.fromisoformat(jour).isoformat()
    except ValueError:
        raise RegleViolee("Date invalide.") from None
    libelle = _texte_court(libelle, "Le libellé")
    try:
        with db:
            db.execute("INSERT INTO fermetures (date, libelle) VALUES (?, ?)", (jour, libelle))
    except sqlite3.IntegrityError:
        raise RegleViolee("Ce jour de fermeture existe déjà.") from None


def supprimer_fermeture(db, fermeture_id: int) -> bool:
    """Faux si ce numéro n'existe pas."""
    with db:
        return db.execute("DELETE FROM fermetures WHERE id = ?",
                          (fermeture_id,)).rowcount == 1


def trouver_logo(dossier: str) -> str | None:
    """Le nom du fichier du logo dans le dossier de l'entreprise, ou None."""
    for nom in ("logo.png", "logo.jpg"):
        if os.path.isfile(os.path.join(dossier, nom)):
            return nom
    return None


def enregistrer_logo(dossier: str, nom: str, contenu: bytes) -> None:
    """Vérifie l'image et remplace l'ancien logo ; lève RegleViolee."""
    if not nom or not contenu:
        raise RegleViolee("Choisissez une image PNG ou JPG.")
    extension = os.path.splitext(nom)[1].lower()
    if extension not in FICHIERS_LOGO or not contenu.startswith(SIGNATURES[extension]):
        raise RegleViolee("Le logo doit être une image PNG ou JPG.")
    if len(contenu) > LOGO_TAILLE_MAX:
        raise RegleViolee(MESSAGE_LOGO_TROP_GROS)
    fichier = FICHIERS_LOGO[extension]
    # Écrit à côté puis renommé : /logo ne sert jamais une image à moitié écrite.
    descripteur, provisoire = tempfile.mkstemp(dir=dossier)
    try:
        with os.fdopen(descripteur, "wb") as f:
            f.write(contenu)
        os.replace(provisoire, os.path.join(dossier, fichier))
    except BaseException:
        _retirer(provisoire)
        raise
    for autre in set(FICHIERS_LOGO.values()) - {fichier}:
        _retirer(os.path.join(dossier, autre))


def supprimer_logo(dossier: str) -> None:
    for fichier in set(FICHIERS_LOGO.values()):
        _retirer(os.path.join(dossier, fichier))


def _retirer(chemin: str) -> None:
    try:
        os.remove(chemin)
    except FileNotFoundError:
        pass
