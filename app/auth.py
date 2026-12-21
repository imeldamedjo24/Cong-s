from functools import wraps

from flask import abort, redirect, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from app.db import get_db

# Hachage factice : sert à dépenser le même temps de calcul quand l'e-mail est inconnu.
HASH_FACTICE = generate_password_hash("mot de passe factice")


def utilisateur_courant():
    """L'utilisateur choisi en session, ou None."""
    utilisateur_id = session.get("utilisateur_id")
    if utilisateur_id is None:
        return None
    return get_db().execute(
        "SELECT * FROM utilisateurs WHERE id = ?", (utilisateur_id,)
    ).fetchone()


def verifier_identifiants(email, mot_de_passe):
    """L'utilisateur dont l'e-mail et le mot de passe correspondent, ou None."""
    utilisateur = get_db().execute(
        "SELECT * FROM utilisateurs WHERE email = ?", (email.strip().lower(),)
    ).fetchone()
    if utilisateur is None:
        # On vérifie quand même un hachage factice, pour que la durée de la
        # réponse ne révèle pas si l'e-mail existe.
        check_password_hash(HASH_FACTICE, mot_de_passe)
        return None
    if not check_password_hash(utilisateur["mot_de_passe_hash"], mot_de_passe):
        return None
    return utilisateur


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
