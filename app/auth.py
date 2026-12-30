from functools import wraps

from flask import abort, redirect, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from app.db import get_db, utiliser_entreprise
from app.plateforme import entreprise_active, entreprise_de_l_email
from app.regles import RegleViolee

# Hachage factice : sert à dépenser le même temps de calcul quand l'e-mail est inconnu.
HASH_FACTICE = generate_password_hash("mot de passe factice")


def utilisateur_courant():
    """L'utilisateur de la session, ou None.

    La session garde l'entreprise et l'utilisateur. Si l'entreprise n'existe plus ou est
    désactivée, ou si le compte est désactivé, la session est vidée : retour à la connexion."""
    entreprise_id = session.get("entreprise_id")
    utilisateur_id = session.get("utilisateur_id")
    if entreprise_id is None or utilisateur_id is None:
        return None
    if not entreprise_active(entreprise_id):
        session.clear()
        return None
    utiliser_entreprise(entreprise_id)
    utilisateur = get_db().execute(
        "SELECT * FROM utilisateurs WHERE id = ?", (utilisateur_id,)
    ).fetchone()
    if utilisateur is None or not utilisateur["actif"]:
        session.clear()
        return None
    return utilisateur


def verifier_identifiants(email, mot_de_passe):
    """L'utilisateur dont l'e-mail et le mot de passe correspondent, ou None.

    L'annuaire donne l'entreprise de l'adresse, qui devient l'entreprise courante.
    Un compte désactivé ou pas encore activé est refusé comme un mot de passe faux."""
    email = email.strip().lower()
    entreprise_id = entreprise_de_l_email(email)
    utilisateur = None
    if entreprise_id is not None and entreprise_active(entreprise_id):
        utiliser_entreprise(entreprise_id)
        utilisateur = get_db().execute(
            "SELECT * FROM utilisateurs WHERE email = ?", (email,)
        ).fetchone()
    if utilisateur is None or utilisateur["mot_de_passe_hash"] is None:
        # On vérifie quand même un hachage factice, pour que la durée de la
        # réponse ne révèle pas si l'e-mail existe.
        check_password_hash(HASH_FACTICE, mot_de_passe)
        return None
    if not check_password_hash(utilisateur["mot_de_passe_hash"], mot_de_passe):
        return None
    if not utilisateur["actif"]:
        return None
    return utilisateur


def verifier_nouveau_mot_de_passe(nouveau: str, confirmation: str) -> None:
    """Règles d'un mot de passe choisi ; lève RegleViolee."""
    if len(nouveau) < 8:
        raise RegleViolee("Le nouveau mot de passe doit contenir au moins 8 caractères.")
    if nouveau != confirmation:
        raise RegleViolee("La confirmation ne correspond pas au nouveau mot de passe.")


def changer_mot_de_passe(db, utilisateur_id: int, actuel: str, nouveau: str,
                         confirmation: str) -> None:
    """Remplace le mot de passe après vérification de l'actuel ; lève RegleViolee."""
    utilisateur = db.execute(
        "SELECT mot_de_passe_hash FROM utilisateurs WHERE id = ?", (utilisateur_id,)
    ).fetchone()
    if not check_password_hash(utilisateur["mot_de_passe_hash"], actuel):
        raise RegleViolee("Mot de passe actuel incorrect.")
    verifier_nouveau_mot_de_passe(nouveau, confirmation)
    with db:
        db.execute(
            "UPDATE utilisateurs SET mot_de_passe_hash = ?,"
            " jeton_activation = NULL, jeton_expire_le = NULL WHERE id = ?",
            (generate_password_hash(nouveau), utilisateur_id),
        )


def connexion_requise(vue):
    @wraps(vue)
    def vue_protegee(*args, **kwargs):
        if utilisateur_courant() is None:
            return redirect(url_for("routes.connexion"))
        return vue(*args, **kwargs)

    return vue_protegee


def role_requis(role):
    def decorateur(vue):
        @wraps(vue)
        @connexion_requise
        def vue_protegee(*args, **kwargs):
            if utilisateur_courant()["role"] != role:
                abort(403)
            return vue(*args, **kwargs)

        return vue_protegee

    return decorateur
