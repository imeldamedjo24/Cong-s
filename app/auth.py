from functools import wraps

from flask import abort, redirect, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from app.db import get_db
from app.regles import RegleViolee

# Hachage factice : sert à dépenser le même temps de calcul quand l'e-mail est inconnu.
HASH_FACTICE = generate_password_hash("mot de passe factice")


def utilisateur_courant():
    """L'utilisateur choisi en session, ou None (session vidée si le compte est désactivé)."""
    utilisateur_id = session.get("utilisateur_id")
    if utilisateur_id is None:
        return None
    utilisateur = get_db().execute(
        "SELECT * FROM utilisateurs WHERE id = ?", (utilisateur_id,)
    ).fetchone()
    if utilisateur is not None and not utilisateur["actif"]:
        session.clear()
        return None
    return utilisateur


def verifier_identifiants(email, mot_de_passe):
    """L'utilisateur dont l'e-mail et le mot de passe correspondent, ou None.

    Un compte désactivé ou pas encore activé est refusé comme un mot de passe faux."""
    utilisateur = get_db().execute(
        "SELECT * FROM utilisateurs WHERE email = ?", (email.strip().lower(),)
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
