from datetime import date

from flask import (Blueprint, abort, current_app, flash, redirect, render_template,
                   request, send_from_directory, session, url_for)

from app.admin import (ROLES, creer_compte, get_compte, lire_solde, lister_comptes,
                       modifier_compte)
from app.auth import (changer_mot_de_passe, connexion_requise, role_requis,
                      utilisateur_courant, verifier_identifiants)
from app.db import get_db
from app.demandes import (annuler, creer_demande, decider, demandes_de, demandes_en_attente,
                          decisions_depuis, demandes_traitees, get_demande,
                          horodatage, ids_nouvelles_demandes, marquer_visite, soldes)
from app.regles import TYPES, RegleViolee, formater_jours

bp = Blueprint("routes", __name__)


@bp.route("/")
def accueil():
    utilisateur = utilisateur_courant()
    if utilisateur is None:
        return redirect(url_for("routes.connexion"))
    return redirect(url_for("routes." + utilisateur["role"]))


@bp.route("/connexion", methods=["GET", "POST"])
def connexion():
    utilisateur = utilisateur_courant()
    if utilisateur is not None:
        return redirect(url_for("routes." + utilisateur["role"]))
    if request.method == "GET":
        return render_template("connexion.html", email="")
    email = request.form.get("email", "")
    utilisateur = verifier_identifiants(email, request.form.get("mot_de_passe", ""))
    if utilisateur is None:
        return render_template(
            "connexion.html", email=email, erreur="E-mail ou mot de passe incorrect."
        ), 401
    session.clear()
    session["utilisateur_id"] = utilisateur["id"]
    return redirect(url_for("routes." + utilisateur["role"]))


@bp.route("/deconnexion")
def deconnexion():
    session.clear()
    return redirect(url_for("routes.connexion"))


@bp.route("/compte", methods=["GET", "POST"])
@connexion_requise
def compte():
    if request.method == "GET":
        return render_template("compte.html")
    try:
        changer_mot_de_passe(
            get_db(), utilisateur_courant()["id"],
            request.form.get("mot_de_passe_actuel", ""),
            request.form.get("nouveau_mot_de_passe", ""),
            request.form.get("confirmation", ""),
        )
    except RegleViolee as erreur:
        return render_template("compte.html", erreur=str(erreur)), 400
    flash("Mot de passe modifié.", "succes")
    return redirect(url_for("routes.compte"))


def _page_erreur(message, statut):
    return render_template("erreur.html", message=message), statut


@bp.app_errorhandler(403)
def acces_interdit(_erreur):
    return _page_erreur("Accès interdit : cette page n'est pas accessible avec votre rôle.", 403)


@bp.app_errorhandler(404)
def page_introuvable(_erreur):
    return _page_erreur("Page introuvable.", 404)


@bp.app_errorhandler(413)
def requete_trop_grosse(_erreur):
    flash("Le fichier dépasse 5 Mo.", "erreur")
    return redirect(url_for("routes.salarie"))


STATUTS = {
    "en_attente": "⏳ En attente",
    "acceptee": "✅ Acceptée",
    "refusee": "❌ Refusée",
    "annulee": "Annulée",
}


@bp.app_template_filter("periode")
def periode(demande):
    """« 12/01–16/01 » à partir des dates ISO de la demande."""
    debut, fin = demande["date_debut"], demande["date_fin"]
    return f"{debut[8:10]}/{debut[5:7]}–{fin[8:10]}/{fin[5:7]}"


bp.add_app_template_filter(formater_jours, "jours")


@bp.app_template_filter("demi_journees")
def demi_journees(demande):
    """Mention à placer après la période, vide pour des journées entières."""
    apres_midi, matin = demande["debut_apres_midi"], demande["fin_matin"]
    if not apres_midi and not matin:
        return ""
    if demande["date_debut"] == demande["date_fin"]:
        return " (après-midi)" if apres_midi else " (matin)"
    mentions = []
    if apres_midi:
        mentions.append("début l'après-midi")
    if matin:
        mentions.append("fin à midi")
    return f" ({', '.join(mentions)})"


@bp.app_template_global()
def points_solde(solde: float, en_attente: float) -> list[str]:
    """État de chaque rond du solde, un rond par jour ; l'attente est comptée depuis la fin."""
    demis = int(solde * 2)  # on raisonne en demi-journées
    disponibles = demis - int(en_attente * 2)
    points = []
    for debut in range(0, demis - 1, 2):  # les ronds entiers
        if debut + 2 <= disponibles:
            points.append("plein")
        elif debut >= disponibles:
            points.append("attente")
        else:
            points.append("partiel")
    if demis % 2:  # il reste un demi-jour : un demi-rond à la fin
        points.append("demi" if demis <= disponibles else "demi-attente")
    return points


def _page_salarie(statut=200, erreur=None, saisie=None, visite=False):
    """`visite=True` pour un vrai affichage (GET) : bandeaux de décisions puis visite notée."""
    db = get_db()
    utilisateur = utilisateur_courant()
    uid = utilisateur["id"]
    maintenant = horodatage()  # pris avant le calcul des nouveautés, pour ne rien rater entre les deux
    decisions = decisions_depuis(db, uid, utilisateur["derniere_visite"]) if visite else []
    if visite:
        marquer_visite(db, uid, maintenant)
    return render_template(
        "salarie.html",
        types=TYPES,
        statuts=STATUTS,
        soldes=soldes(db, uid),
        demandes=demandes_de(db, uid),
        decisions=decisions,
        erreur=erreur,
        saisie=saisie or {},
    ), statut


@bp.route("/salarie")
@role_requis("salarie")
def salarie():
    return _page_salarie(visite=True)


@bp.route("/salarie/demandes", methods=["POST"])
@role_requis("salarie")
def nouvelle_demande():
    saisie = {
        "type": request.form.get("type", ""),
        "date_debut": request.form.get("date_debut", ""),
        "date_fin": request.form.get("date_fin", ""),
        "motif": request.form.get("motif", "").strip(),
        "debut_apres_midi": "debut_apres_midi" in request.form,
        "fin_matin": "fin_matin" in request.form,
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
            debut_apres_midi=saisie["debut_apres_midi"], fin_matin=saisie["fin_matin"],
        )
    except RegleViolee as erreur:
        return _page_salarie(400, str(erreur), saisie)
    flash("Demande envoyée.", "succes")
    return redirect(url_for("routes.salarie"))


@bp.route("/demandes/<int:id>/annuler", methods=["POST"])
@role_requis("salarie")
def annuler_demande(id):
    try:
        annuler(get_db(), id, utilisateur_courant()["id"])
    except RegleViolee as erreur:
        flash(str(erreur), "erreur")
    else:
        flash("Demande annulée.", "succes")
    return redirect(url_for("routes.salarie"))


@bp.route("/manager")
@role_requis("manager")
def manager():
    db = get_db()
    utilisateur = utilisateur_courant()
    maintenant = horodatage()  # pris avant le calcul des nouveautés, pour ne rien rater entre les deux
    nouvelles = ids_nouvelles_demandes(db, utilisateur["derniere_visite"])
    marquer_visite(db, utilisateur["id"], maintenant)
    return render_template(
        "manager.html",
        nouvelles=nouvelles,
        types=TYPES,
        statuts=STATUTS,
        en_attente=demandes_en_attente(db),
        traitees=demandes_traitees(db),
    )


@bp.route("/demandes/<int:id>/decider", methods=["POST"])
@role_requis("manager")
def decider_demande(id):
    if get_demande(get_db(), id) is None:
        abort(404)
    decision = request.form.get("decision")
    if decision not in ("accepter", "refuser"):
        flash("Décision invalide.", "erreur")
        return redirect(url_for("routes.manager"))
    commentaire = request.form.get("commentaire", "").strip() or None
    try:
        decider(get_db(), id, decision == "accepter", commentaire,
                utilisateur_courant()["id"])
    except RegleViolee as erreur:
        flash(str(erreur), "erreur")
    else:
        flash("Demande acceptée." if decision == "accepter" else "Demande refusée.", "succes")
    return redirect(url_for("routes.manager"))


def _page_admin(statut=200, erreur=None, saisie=None):
    return render_template(
        "admin.html",
        comptes=lister_comptes(get_db()),
        roles=ROLES,
        erreur=erreur,
        saisie=saisie or {"role": "salarie", "solde_conges_payes": "25", "solde_rtt": "10"},
    ), statut


def _saisie_compte():
    """Champs communs aux deux formulaires de compte (jamais les mots de passe)."""
    champs = ("nom", "email", "role", "solde_conges_payes", "solde_rtt")
    return {champ: request.form.get(champ, "") for champ in champs}


def _lire_solde_initial(texte):
    """Le solde affiché à l'ouverture du formulaire, ou None s'il n'est pas fourni."""
    return lire_solde(texte) if texte else None


@bp.route("/admin")
@role_requis("admin")
def admin():
    return _page_admin()


@bp.route("/admin/comptes", methods=["POST"])
@role_requis("admin")
def nouveau_compte():
    saisie = _saisie_compte()
    try:
        creer_compte(
            get_db(), saisie["nom"], saisie["email"], saisie["role"],
            request.form.get("mot_de_passe", ""),
            lire_solde(saisie["solde_conges_payes"]), lire_solde(saisie["solde_rtt"]),
        )
    except RegleViolee as erreur:
        return _page_admin(400, str(erreur), saisie)
    flash("Compte créé.", "succes")
    return redirect(url_for("routes.admin"))


@bp.route("/admin/comptes/<int:id>", methods=["GET", "POST"])
@role_requis("admin")
def modifier_un_compte(id):
    compte = get_compte(get_db(), id)
    if compte is None:
        abort(404)
    erreur, statut = None, 200
    if request.method == "GET":
        saisie = dict(compte)
        for champ in ("solde_conges_payes", "solde_rtt"):
            saisie[champ] = formater_jours(compte[champ]).removesuffix(" j")
            saisie[champ + "_initial"] = saisie[champ]
    else:
        saisie = _saisie_compte()
        saisie["actif"] = "actif" in request.form
        # Gardés tels quels si le formulaire est réaffiché : ils datent de son ouverture.
        for champ in ("solde_conges_payes_initial", "solde_rtt_initial"):
            saisie[champ] = request.form.get(champ, "")
        try:
            modifier_compte(
                get_db(), id, utilisateur_courant()["id"], saisie["nom"], saisie["email"],
                saisie["role"], lire_solde(saisie["solde_conges_payes"]),
                lire_solde(saisie["solde_rtt"]), saisie["actif"],
                request.form.get("nouveau_mot_de_passe", ""),
                solde_cp_initial=_lire_solde_initial(saisie["solde_conges_payes_initial"]),
                solde_rtt_initial=_lire_solde_initial(saisie["solde_rtt_initial"]),
            )
        except RegleViolee as refus:
            erreur, statut = str(refus), 400
        else:
            flash("Compte modifié.", "succes")
            return redirect(url_for("routes.admin"))
    return render_template(
        "admin_compte.html", compte=compte, roles=ROLES, saisie=saisie, erreur=erreur
    ), statut


@bp.route("/justificatifs/<int:id>")
@connexion_requise
def justificatif(id):
    demande = get_demande(get_db(), id)
    if demande is None or not demande["justificatif_chemin"]:
        abort(404)
    utilisateur = utilisateur_courant()
    if utilisateur["role"] != "manager" and utilisateur["id"] != demande["utilisateur_id"]:
        abort(403)
    return send_from_directory(
        current_app.config["UPLOAD_FOLDER"], demande["justificatif_chemin"],
        download_name=demande["justificatif_nom"],
    )
