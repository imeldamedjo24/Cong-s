"""Gestion des comptes par l'administrateur : données et validations."""
import math
import re
import sqlite3
from contextlib import nullcontext
from datetime import datetime

from app.db import entreprise_courante
from app.plateforme import MESSAGE_EMAIL_PRIS, inscrire_email, retirer_email
from app.regles import RegleViolee

ROLES = {"salarie": "Salarié", "manager": "Manager", "admin": "Administrateur"}

# Plafond : au-delà, c'est une erreur de saisie (et la page salarié dessine un rond par jour).
SOLDE_MAXIMUM = 365

LONGUEUR_NOM_MAXIMUM = 100

MESSAGE_SOLDES = "Les soldes doivent être des nombres positifs, par demi-journées (ex. 12,5)."
MESSAGE_PLAFOND = f"Les soldes ne peuvent pas dépasser {SOLDE_MAXIMUM} jours."

# Une seule adresse : ni espace, ni séparateur, qui désigneraient plusieurs destinataires.
FORMAT_EMAIL = re.compile(r"[^@\s,;<>]+@[^@\s,;<>]+")


def email_valide(email: str) -> bool:
    return FORMAT_EMAIL.fullmatch(email) is not None


def lire_solde(texte: str) -> float:
    """Le nombre saisi, avec une virgule ou un point ; lève RegleViolee."""
    try:
        return float(texte.strip().replace(",", "."))
    except ValueError:
        raise RegleViolee(MESSAGE_SOLDES) from None


def verifier_solde(solde: float) -> None:
    """Un nombre positif, par demi-journées, sous le plafond ; lève RegleViolee."""
    if not (math.isfinite(solde) and solde >= 0 and solde * 2 % 1 == 0):
        raise RegleViolee(MESSAGE_SOLDES)
    if solde > SOLDE_MAXIMUM:
        raise RegleViolee(MESSAGE_PLAFOND)


def lister_comptes(db):
    return db.execute("SELECT * FROM utilisateurs ORDER BY nom COLLATE NOCASE, id").fetchall()


def comptes_a_inviter(db):
    """Comptes actifs jamais activés dont le lien manque ou a expiré."""
    maintenant = datetime.now().isoformat(timespec="seconds")
    return db.execute(
        "SELECT * FROM utilisateurs WHERE actif = 1 AND mot_de_passe_hash IS NULL"
        " AND (jeton_expire_le IS NULL OR jeton_expire_le <= ?)"
        " ORDER BY nom COLLATE NOCASE, id", (maintenant,)).fetchall()


def get_compte(db, compte_id):
    return db.execute("SELECT * FROM utilisateurs WHERE id = ?", (compte_id,)).fetchone()


def verifier_identite(nom: str, email: str) -> tuple[str, str]:
    """Le nom et l'e-mail normalisés ; lève RegleViolee."""
    # Sauts de ligne et espaces répétés deviennent un seul espace.
    nom, email = " ".join(nom.split()), email.strip().lower()
    if not nom:
        raise RegleViolee("Le nom est obligatoire.")
    if len(nom) > LONGUEUR_NOM_MAXIMUM:
        raise RegleViolee(f"Le nom ne doit pas dépasser {LONGUEUR_NOM_MAXIMUM} caractères.")
    if not email:
        raise RegleViolee("L'e-mail est obligatoire.")
    if not email_valide(email):
        raise RegleViolee("Adresse e-mail invalide.")
    return nom, email


def _verifier(db, compte_id, nom, email, role, solde_cp, solde_rtt):
    """Valide les champs communs ; renvoie le nom et l'e-mail normalisés."""
    nom, email = verifier_identite(nom, email)
    autre = db.execute(
        "SELECT 1 FROM utilisateurs WHERE email = ? AND id IS NOT ?", (email, compte_id)
    ).fetchone()
    if autre is not None:
        raise RegleViolee(MESSAGE_EMAIL_PRIS)
    if role not in ROLES:
        raise RegleViolee("Rôle inconnu.")
    verifier_solde(solde_cp)
    verifier_solde(solde_rtt)
    return nom, email


def _transaction(db, valider: bool):
    """`with db` valide la transaction en sortant ; valider=False laisse l'appelant le faire
    (l'import enregistre tout le fichier en une seule fois)."""
    return db if valider else nullcontext()


def creer_compte(db, nom, email, role, solde_cp: float, solde_rtt: float,
                 valider: bool = True) -> int:
    """Crée un compte actif, sans mot de passe, et renvoie son id ; lève RegleViolee.

    Avec valider=False, l'adresse est réservée dans l'annuaire mais le compte n'est pas
    encore validé : si l'appelant annule, il doit retirer l'adresse (retirer_email)."""
    nom, email = _verifier(db, None, nom, email, role, solde_cp, solde_rtt)
    # L'annuaire d'abord : il refuse une adresse déjà prise, même par une autre entreprise.
    inscrire_email(email, entreprise_courante())
    try:
        with _transaction(db, valider):
            curseur = db.execute(
                "INSERT INTO utilisateurs"
                " (nom, email, role, solde_conges_payes, solde_rtt)"
                " VALUES (?, ?, ?, ?, ?)",
                (nom, email, role, solde_cp, solde_rtt),
            )
    except Exception as erreur:
        # Le compte n'existe pas : l'adresse redevient libre.
        retirer_email(email, entreprise_courante())
        if isinstance(erreur, sqlite3.IntegrityError):  # même e-mail enregistré entre-temps
            raise RegleViolee(MESSAGE_EMAIL_PRIS) from None
        raise
    return curseur.lastrowid


def modifier_compte(db, compte_id, admin_id, nom, email, role, solde_cp, solde_rtt,
                    actif: bool,
                    solde_cp_initial: float | None = None,
                    solde_rtt_initial: float | None = None,
                    valider: bool = True) -> None:
    """Met à jour un compte ; lève RegleViolee.

    Un solde égal à sa valeur initiale (celle affichée dans le formulaire) n'est pas
    réécrit : un débit survenu entre-temps est conservé.
    """
    compte = get_compte(db, compte_id)
    if compte is None:
        raise RegleViolee("Compte introuvable.")
    nom, email = _verifier(db, compte_id, nom, email, role, solde_cp, solde_rtt)
    # Sans cette règle, l'application pourrait se retrouver sans administrateur.
    if compte_id == admin_id and (not actif or role != compte["role"]):
        raise RegleViolee(
            "Vous ne pouvez pas désactiver votre compte ni changer votre propre rôle.")
    # None : COALESCE garde alors la valeur en base.
    nouveau_cp = None if solde_cp == solde_cp_initial else solde_cp
    nouveau_rtt = None if solde_rtt == solde_rtt_initial else solde_rtt
    ancien_email = compte["email"]
    if email != ancien_email:
        # Nouvelle adresse réservée d'abord ; l'ancienne n'est libérée qu'après la mise à jour.
        inscrire_email(email, entreprise_courante())
    try:
        with _transaction(db, valider):
            db.execute(
                "UPDATE utilisateurs SET nom = ?, email = ?, role = ?,"
                " solde_conges_payes = COALESCE(?, solde_conges_payes),"
                " solde_rtt = COALESCE(?, solde_rtt), actif = ?,"
                # La désactivation ou un changement d'e-mail annule le lien en attente.
                # (À droite des « = », email désigne encore l'ancienne adresse.)
                " jeton_activation = CASE WHEN ? AND email = ? THEN jeton_activation END,"
                " jeton_expire_le = CASE WHEN ? AND email = ? THEN jeton_expire_le END"
                " WHERE id = ?",
                (nom, email, role, nouveau_cp, nouveau_rtt, actif,
                 actif, email, actif, email, compte_id),
            )
    except Exception as erreur:
        if email != ancien_email:
            retirer_email(email, entreprise_courante())
        if isinstance(erreur, sqlite3.IntegrityError):
            raise RegleViolee(MESSAGE_EMAIL_PRIS) from None
        raise
    if email != ancien_email:
        retirer_email(ancien_email, entreprise_courante())
