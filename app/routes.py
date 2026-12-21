from datetime import date

from flask import (Blueprint, abort, current_app, flash, redirect, render_template,
                   request, session, url_for)

from app.auth import role_requis, utilisateur_courant
from app.db import get_db
from app.demandes import annuler, creer_demande, demandes_de, soldes
from app.regles import TYPES, RegleViolee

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


# Vues provisoires, remplacées à la tâche 6.
@bp.route("/manager")
@role_requis("manager")
def manager():
    return "Espace manager"


STATUTS = {
    "en_attente": "⏳ En attente",
    "acceptee": "✅ Acceptée",
    "refusee": "❌ Refusée",
    "annulee": "Annulée",
}


def _page_salarie(statut=200, erreur=None, saisie=None):
    db = get_db()
    uid = utilisateur_courant()["id"]
    return render_template(
        "salarie.html",
        types=TYPES,
        statuts=STATUTS,
        soldes=soldes(db, uid),
        demandes=demandes_de(db, uid),
        erreur=erreur,
        saisie=saisie or {},
    ), statut


@bp.route("/salarie")
@role_requis("salarie")
def salarie():
    return _page_salarie()


@bp.route("/salarie/demandes", methods=["POST"])
@role_requis("salarie")
def nouvelle_demande():
    saisie = {
        "type": request.form.get("type", ""),
        "date_debut": request.form.get("date_debut", ""),
        "date_fin": request.form.get("date_fin", ""),
        "motif": request.form.get("motif", "").strip(),
    }
    try:
        debut = date.fromisoformat(saisie["date_debut"])
        fin = date.fromisoformat(saisie["date_fin"])
    except ValueError:
        return _page_salarie(400, "Dates invalides.", saisie)

    fichier = None
    envoye = request.files.get("justificatif")
    if envoye is not None and envoye.filename:
        fichier = (envoye.filename, envoye.read())

    try:
        creer_demande(
            get_db(), utilisateur_courant()["id"], saisie["type"], debut, fin,
            saisie["motif"], fichier, current_app.config["UPLOAD_FOLDER"],
            current_app.config.get("AUJOURD_HUI") or date.today(),
        )
    except RegleViolee as erreur:
        return _page_salarie(400, str(erreur), saisie)
    return redirect(url_for("routes.salarie"))


@bp.route("/demandes/<int:id>/annuler", methods=["POST"])
@role_requis("salarie")
def annuler_demande(id):
    try:
        annuler(get_db(), id, utilisateur_courant()["id"])
    except RegleViolee as erreur:
        flash(str(erreur))
    return redirect(url_for("routes.salarie"))
