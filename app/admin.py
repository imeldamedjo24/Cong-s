"""Gestion des comptes par l'administrateur : données et validations."""
import math
import sqlite3

from werkzeug.security import generate_password_hash

from app.regles import RegleViolee

ROLES = {"salarie": "Salarié", "manager": "Manager", "admin": "Administrateur"}

# Plafond : au-delà, c'est une erreur de saisie (et la page salarié dessine un rond par jour).
SOLDE_MAXIMUM = 365

MESSAGE_SOLDES = "Les soldes doivent être des nombres positifs, par demi-journées (ex. 12,5)."
MESSAGE_EMAIL_PRIS = "Cet e-mail est déjà utilisé."


def lire_solde(texte: str) -> float:
    """Le nombre saisi, avec une virgule ou un point ; lève RegleViolee."""
    try:
        return float(texte.strip().replace(",", "."))
    except ValueError:
        raise RegleViolee(MESSAGE_SOLDES) from None


def lister_comptes(db):
    return db.execute("SELECT * FROM utilisateurs ORDER BY nom COLLATE NOCASE, id").fetchall()


def get_compte(db, compte_id):
    return db.execute("SELECT * FROM utilisateurs WHERE id = ?", (compte_id,)).fetchone()


def _verifier(db, compte_id, nom, email, role, solde_cp, solde_rtt):
    """Valide les champs communs ; renvoie le nom et l'e-mail normalisés."""
    nom, email = nom.strip(), email.strip().lower()
    if not nom:
        raise RegleViolee("Le nom est obligatoire.")
    if not email:
        raise RegleViolee("L'e-mail est obligatoire.")
    autre = db.execute(
        "SELECT 1 FROM utilisateurs WHERE email = ? AND id IS NOT ?", (email, compte_id)
    ).fetchone()
    if autre is not None:
        raise RegleViolee(MESSAGE_EMAIL_PRIS)
    if role not in ROLES:
        raise RegleViolee("Rôle inconnu.")
    for solde in (solde_cp, solde_rtt):
        if not (math.isfinite(solde) and 0 <= solde <= SOLDE_MAXIMUM and solde * 2 % 1 == 0):
            raise RegleViolee(MESSAGE_SOLDES)
    return nom, email


def _verifier_mot_de_passe(mot_de_passe):
    if len(mot_de_passe) < 8:
        raise RegleViolee("Le mot de passe doit contenir au moins 8 caractères.")


def creer_compte(db, nom, email, role, mot_de_passe, solde_cp: float, solde_rtt: float) -> int:
    """Crée un compte actif et renvoie son id ; lève RegleViolee."""
    nom, email = _verifier(db, None, nom, email, role, solde_cp, solde_rtt)
    _verifier_mot_de_passe(mot_de_passe)
    try:
        with db:
            curseur = db.execute(
                "INSERT INTO utilisateurs"
                " (nom, email, mot_de_passe_hash, role, solde_conges_payes, solde_rtt)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (nom, email, generate_password_hash(mot_de_passe), role, solde_cp, solde_rtt),
            )
    except sqlite3.IntegrityError:  # même e-mail enregistré entre-temps
        raise RegleViolee(MESSAGE_EMAIL_PRIS) from None
    return curseur.lastrowid


def modifier_compte(db, compte_id, admin_id, nom, email, role, solde_cp, solde_rtt,
                    actif: bool, nouveau_mot_de_passe: str = "") -> None:
    """Met à jour un compte ; mot de passe inchangé s'il est vide. Lève RegleViolee."""
    compte = get_compte(db, compte_id)
    if compte is None:
        raise RegleViolee("Compte introuvable.")
    nom, email = _verifier(db, compte_id, nom, email, role, solde_cp, solde_rtt)
    # Sans cette règle, l'application pourrait se retrouver sans administrateur.
    if compte_id == admin_id and (not actif or role != compte["role"]):
        raise RegleViolee(
            "Vous ne pouvez pas désactiver votre compte ni changer votre propre rôle.")
    mot_de_passe_hash = compte["mot_de_passe_hash"]
    if nouveau_mot_de_passe:
        _verifier_mot_de_passe(nouveau_mot_de_passe)
        mot_de_passe_hash = generate_password_hash(nouveau_mot_de_passe)
    try:
        with db:
            db.execute(
                "UPDATE utilisateurs SET nom = ?, email = ?, role = ?, solde_conges_payes = ?,"
                " solde_rtt = ?, actif = ?, mot_de_passe_hash = ? WHERE id = ?",
                (nom, email, role, solde_cp, solde_rtt, actif, mot_de_passe_hash, compte_id),
            )
    except sqlite3.IntegrityError:
        raise RegleViolee(MESSAGE_EMAIL_PRIS) from None
