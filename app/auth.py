from functools import wraps

from flask import abort, redirect, session, url_for

from app.db import get_db


def utilisateur_courant():
    """L'utilisateur choisi en session, ou None."""
    utilisateur_id = session.get("utilisateur_id")
    if utilisateur_id is None:
        return None
    return get_db().execute(
        "SELECT * FROM utilisateurs WHERE id = ?", (utilisateur_id,)
    ).fetchone()


def connexion_requise(vue):
    @wraps(vue)
    def vue_protegee(*args, **kwargs):
        if utilisateur_courant() is None:
            return redirect(url_for("routes.accueil"))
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
