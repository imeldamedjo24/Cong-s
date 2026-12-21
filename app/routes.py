from flask import Blueprint, abort, redirect, render_template, session, url_for

from app.auth import role_requis, utilisateur_courant
from app.db import get_db

bp = Blueprint("routes", __name__)


@bp.route("/")
def accueil():
    utilisateurs = get_db().execute("SELECT * FROM utilisateurs ORDER BY id").fetchall()
    return render_template("accueil.html", utilisateurs=utilisateurs)


@bp.route("/choisir/<int:id>", methods=["POST"])
def choisir(id):
    utilisateur = get_db().execute(
        "SELECT * FROM utilisateurs WHERE id = ?", (id,)
    ).fetchone()
    if utilisateur is None:
        abort(404)
    session.clear()
    session["utilisateur_id"] = utilisateur["id"]
    return redirect(url_for("routes." + utilisateur["role"]))


@bp.route("/deconnexion")
def deconnexion():
    session.clear()
    return redirect(url_for("routes.accueil"))


# Vues provisoires, remplacées aux tâches 5 et 6.
@bp.route("/salarie")
@role_requis("salarie")
def salarie():
    return "Espace salarié"


@bp.route("/manager")
@role_requis("manager")
def manager():
    return "Espace manager"
