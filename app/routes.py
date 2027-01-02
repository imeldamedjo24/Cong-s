import re
from calendar import monthrange
from datetime import date, timedelta

from flask import (Blueprint, Response, abort, current_app, flash, redirect,
                   render_template, request, send_from_directory, session, url_for)

from app.activation import MESSAGE_LIEN_INVALIDE, activer, compte_pour_jeton
from app.admin import (ROLES, comptes_a_inviter, email_valide, get_compte, lire_solde,
                       lister_comptes, modifier_compte, verifier_identite)
from app.auth import (changer_mot_de_passe, connexion_requise, role_requis,
                      utilisateur_courant, verifier_identifiants)
from app.db import (dossier_entreprise, dossier_uploads, entreprise_courante, get_db,
                    utiliser_entreprise)
from app import import_employes
from app.notifications import notifier_decision, notifier_nouvelle_demande
from app.demandes import (absences_entre, annuler, autres_absents, creer_demande, decider,
                          demandes_de, demandes_en_attente, decisions_depuis,
                          demandes_traitees, get_demande, horodatage, ids_nouvelles_demandes,
                          marquer_visite, salaries_actifs, soldes)
from app.emails import EnvoiImpossible, LimiteAtteinte, envoyer_lien, verifier_limite
from app.parametres import (MESSAGE_LOGO_TROP_GROS, ajouter_fermeture, enregistrer_logo,
                            enregistrer_parametres, get_parametres, lister_fermetures,
                            supprimer_fermeture, supprimer_logo, trouver_logo,
                            verifier_nom_entreprise)
from app.plateforme import (creer_entreprise, entreprise_active, entreprise_de_l_email,
                            inscrire_email, liberer_inscription_abandonnee,
                            supprimer_entreprise)
from app.regles import ZONES, RegleViolee, formater_jours, jours_feries
from app import types_conge

bp = Blueprint("routes", __name__)

# La même réponse que l'adresse existe ou non, pour ne pas révéler qui a un compte.
MESSAGE_OUBLI = ("Si un compte actif correspond à cette adresse, "
                 "un e-mail vient de lui être envoyé.")
# L'administrateur d'une entreprise ne peut rien régler lui-même : le diagnostic précis
# va dans le journal du serveur, pour le responsable du site.
MESSAGE_ECHEC_ENVOI = ("L'e-mail n'a pas pu être envoyé à {} : l'envoi des e-mails ne "
                       "fonctionne pas pour le moment. Réessayez plus tard ; si le problème "
                       "continue, prévenez le responsable du site.")

MESSAGE_LIMITE = "Trop d'e-mails envoyés en peu de temps : réessayez plus tard."
MESSAGE_LIMITE_DESTINATAIRE = ("Certaines adresses ont déjà reçu plusieurs e-mails dans "
                               "l'heure : réessayez plus tard pour elles.")

MESSAGE_DEJA_INSCRIT = ("Cet e-mail est déjà utilisé. Connectez-vous ou utilisez "
                        "« Mot de passe oublié ? ».")
MESSAGE_ESPACE_CREE = ("Votre espace « {} » est créé. Un e-mail vient d'être envoyé à {} "
                       "pour choisir votre mot de passe.")
MESSAGE_INVITATION_PERDUE = ("L'e-mail n'a pas pu être envoyé à {}. Utilisez « Mot de passe "
                             "oublié ? » pour recevoir un nouveau lien.")


@bp.after_app_request
def en_tetes_de_securite(reponse):
    # Le jeton est dans l'adresse : elle ne doit ni partir vers un autre site, ni rester en cache.
    reponse.headers["Referrer-Policy"] = "same-origin"
    # Le navigateur ne devine pas un autre type que celui annoncé (fichiers envoyés).
    reponse.headers["X-Content-Type-Options"] = "nosniff"
    if request.endpoint == "routes.activation":
        reponse.headers["Cache-Control"] = "no-store"
    return reponse


@bp.route("/")
def accueil():
    """L'adresse de l'appli ramène toujours à la connexion : on ferme la session en cours."""
    session.clear()
    return redirect(url_for("routes.connexion"))


@bp.route("/connexion", methods=["GET", "POST"])
def connexion():
    if request.method == "GET":
        return render_template("connexion.html", email="")
    email = request.form.get("email", "")
    utilisateur = verifier_identifiants(email, request.form.get("mot_de_passe", ""))
    if utilisateur is None:
        return render_template(
            "connexion.html", email=email, erreur="E-mail ou mot de passe incorrect."
        ), 401
    session.clear()
    # verifier_identifiants a choisi l'entreprise de l'adresse.
    session["entreprise_id"] = entreprise_courante()
    session["utilisateur_id"] = utilisateur["id"]
    return redirect(url_for("routes." + utilisateur["role"]))


@bp.route("/deconnexion")
def deconnexion():
    session.clear()
    return redirect(url_for("routes.connexion"))


@bp.route("/activer/<int:entreprise_id>/<jeton>", methods=["GET", "POST"])
def activation(entreprise_id, jeton):
    """Page publique du lien d'activation : le jeton n'est cherché que dans la base de
    l'entreprise du lien."""
    if not entreprise_active(entreprise_id):
        # Même page que pour un jeton faux : on ne révèle pas quels numéros existent.
        return render_template(
            "activer.html", compte=None, entreprise_id=entreprise_id, jeton=jeton,
            erreur=None, message_invalide=MESSAGE_LIEN_INVALIDE,
        ), 400
    utiliser_entreprise(entreprise_id)
    db = get_db()
    erreur = None
    if request.method == "POST":
        try:
            activer(db, jeton, request.form.get("nouveau_mot_de_passe", ""),
                    request.form.get("confirmation", ""))
        except RegleViolee as refus:
            erreur = str(refus)
        else:
            session.clear()  # la session d'une autre personne ne doit pas rester ouverte
            flash("Mot de passe enregistré. Vous pouvez vous connecter.", "succes")
            return redirect(url_for("routes.connexion"))
    compte = compte_pour_jeton(db, jeton)
    return render_template(
        "activer.html", compte=compte, entreprise_id=entreprise_id, jeton=jeton,
        erreur=erreur, message_invalide=MESSAGE_LIEN_INVALIDE,
    ), 400 if erreur or compte is None else 200


@bp.route("/mot-de-passe-oublie", methods=["GET", "POST"])
def mot_de_passe_oublie():
    if request.method == "GET":
        return render_template("mot_de_passe_oublie.html", message=None)
    email = request.form.get("email", "").strip().lower()
    compte = None
    # L'annuaire donne l'entreprise ; le compte est cherché dans sa base seulement.
    entreprise_id = entreprise_de_l_email(email) if email_valide(email) else None
    if entreprise_id is not None and entreprise_active(entreprise_id):
        utiliser_entreprise(entreprise_id)
        compte = get_db().execute(
            "SELECT * FROM utilisateurs WHERE email = ? AND actif = 1", (email,)
        ).fetchone()
    # La durée de la réponse diffère encore (envoi réel seulement si le compte existe) :
    # limite acceptée pour cette appli de démonstration.
    if compte is not None:
        try:
            envoyer_lien(get_db(), compte, invitation=False)
        except EnvoiImpossible as erreur:
            current_app.logger.error("Mot de passe oublié : envoi impossible (%s)", erreur)
    return render_template("mot_de_passe_oublie.html", message=MESSAGE_OUBLI)


def _creer_espace(entreprise, nom, email) -> None:
    """Crée l'entreprise et son administrateur, sans mot de passe ; lève RegleViolee.

    L'entreprise créée reste l'entreprise courante. Si la suite échoue, par exemple parce
    que l'adresse vient d'être prise ailleurs, l'entreprise est supprimée."""
    entreprise_id = creer_entreprise(entreprise)
    try:
        with get_db() as db:
            db.execute(
                "INSERT INTO utilisateurs (nom, email, role, solde_conges_payes, solde_rtt)"
                " VALUES (?, ?, 'admin', 0, 0)", (nom, email))
        inscrire_email(email, entreprise_id)
    except BaseException:
        supprimer_entreprise(entreprise_id)
        raise


@bp.route("/inscription", methods=["GET", "POST"])
def inscription():
    """Page publique : une personne crée l'espace de son entreprise et en devient l'admin."""
    saisie = {champ: request.form.get(champ, "") for champ in ("entreprise", "nom", "email")}
    if request.method == "GET":
        return render_template("inscription.html", saisie=saisie)
    try:
        entreprise = verifier_nom_entreprise(saisie["entreprise"])
        nom, email = verifier_identite(saisie["nom"], saisie["email"])
        # Une inscription jamais activée et expirée ne bloque pas son adresse.
        liberer_inscription_abandonnee(email)
        # Vérifié avant de créer quoi que ce soit.
        if entreprise_de_l_email(email) is not None:
            raise RegleViolee(MESSAGE_DEJA_INSCRIT)
        # Limite d'envoi vérifiée avant toute création : pas d'espace sans invitation.
        try:
            verifier_limite(email)
        except LimiteAtteinte:
            raise RegleViolee(MESSAGE_LIMITE) from None
        try:
            _creer_espace(entreprise, nom, email)
        except RegleViolee:  # l'adresse a été prise entre-temps
            raise RegleViolee(MESSAGE_DEJA_INSCRIT) from None
    except RegleViolee as refus:
        return render_template("inscription.html", saisie=saisie, erreur=str(refus)), 400

    db = get_db()
    compte = db.execute("SELECT * FROM utilisateurs WHERE email = ?", (email,)).fetchone()
    try:
        envoyer_lien(db, compte, invitation=True)
    except EnvoiImpossible as erreur:
        # L'espace est gardé : « Mot de passe oublié ? » enverra un nouveau lien.
        current_app.logger.error("Inscription : envoi impossible (%s)", erreur)
        if isinstance(erreur, LimiteAtteinte):
            echec = MESSAGE_LIMITE
        else:
            echec = MESSAGE_INVITATION_PERDUE.format(email)
        return render_template("inscription.html", echec=echec)
    return render_template("inscription.html",
                           confirmation=MESSAGE_ESPACE_CREE.format(entreprise, email))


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


@bp.route("/compte/notifications", methods=["POST"])
@connexion_requise
def choisir_les_notifications():
    with get_db() as db:
        db.execute("UPDATE utilisateurs SET notifications = ? WHERE id = ?",
                   ("notifications" in request.form, utilisateur_courant()["id"]))
    flash("Préférence enregistrée.", "succes")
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
    if request.endpoint == "routes.importer_la_liste":
        return _page_import(413, import_employes.MESSAGE_TROP_GROS)
    if request.endpoint == "routes.changer_le_logo":
        flash(MESSAGE_LOGO_TROP_GROS, "erreur")
        return redirect(url_for("routes.parametres"))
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


@bp.app_template_filter("date_fr")
def date_fr(texte):
    """« 07/05/2027 » à partir d'une date ISO."""
    return date.fromisoformat(texte).strftime("%d/%m/%Y")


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
    types = types_conge.charger(db)
    return render_template(
        "salarie.html",
        types=types,
        types_actifs=types_conge.actifs(types),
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
        demande_id = creer_demande(
            get_db(), utilisateur_courant()["id"], saisie["type"], debut, fin,
            saisie["motif"], fichier, dossier_uploads(),
            current_app.config.get("AUJOURD_HUI") or date.today(),
            debut_apres_midi=saisie["debut_apres_midi"], fin_matin=saisie["fin_matin"],
        )
    except RegleViolee as erreur:
        return _page_salarie(400, str(erreur), saisie)
    notifier_nouvelle_demande(get_db(), demande_id)
    flash("Demande envoyée.", "succes")
    return redirect(url_for("routes.salarie"))


@bp.route("/demandes/<id:id>/annuler", methods=["POST"])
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
    en_attente = demandes_en_attente(db)
    return render_template(
        "manager.html",
        nouvelles=nouvelles,
        types=types_conge.charger(db),
        statuts=STATUTS,
        en_attente=en_attente,
        absents={d["id"]: autres_absents(db, d) for d in en_attente},
        traitees=demandes_traitees(db),
    )


MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
        "septembre", "octobre", "novembre", "décembre"]
ANNEE_MIN, ANNEE_MAX = 1, 9998


def _premier_du_mois(texte):
    """Le 1er du mois « AAAA-MM », ou du mois courant si le texte n'est pas valide."""
    trouve = re.fullmatch(r"([0-9]{4})-([0-9]{2})", texte)
    if trouve:
        annee, mois = int(trouve[1]), int(trouve[2])
        if ANNEE_MIN <= annee <= ANNEE_MAX and 1 <= mois <= 12:
            return date(annee, mois, 1)
    return (current_app.config.get("AUJOURD_HUI") or date.today()).replace(day=1)


def _lien_mois(jour):
    """Valeur de `?mois=` pour le mois de `jour`, None hors des années acceptées."""
    if ANNEE_MIN <= jour.year <= ANNEE_MAX:
        return f"{jour.year:04d}-{jour.month:02d}"
    return None


def _case(jour, absence, zone, fermetures, types):
    """Classes CSS, couleur et texte au survol d'une case du calendrier.

    `fermetures` associe la date ISO de chaque jour de fermeture à son libellé."""
    if jour in jours_feries(jour.year, zone):
        titre = "Jour férié"
    else:
        titre = fermetures.get(jour.isoformat())
    classes = []
    if jour.weekday() >= 5:
        classes.append("weekend")
    if titre:
        classes.append("ferie")
    # Les jours non ouvrés d'un congé restent grisés.
    if classes or absence is None:
        return {"classes": " ".join(classes), "titre": titre, "teinte": None}

    type_ = types[absence["type"]]
    classes = ["absence"]
    attente = absence["statut"] == "en_attente"
    if attente:
        classes.append("attente")
    titre = f"{type_['libelle']}, {'en attente' if attente else 'acceptée'}"
    if absence["debut_apres_midi"] and jour.isoformat() == absence["date_debut"]:
        classes.append("demi-apres-midi")
        titre += ", après-midi"
    if absence["fin_matin"] and jour.isoformat() == absence["date_fin"]:
        classes.append("demi-matin")
        titre += ", matin"
    return {"classes": " ".join(classes), "titre": titre, "teinte": type_["teinte"]}


@bp.route("/manager/calendrier")
@role_requis("manager")
def calendrier():
    db = get_db()
    premier = _premier_du_mois(request.args.get("mois", ""))
    nb_jours = monthrange(premier.year, premier.month)[1]
    jours = [premier.replace(day=n) for n in range(1, nb_jours + 1)]
    absences = absences_entre(db, jours[0], jours[-1])
    zone = get_parametres(db)["zone"]
    fermetures = {f["date"]: f["libelle"] for f in lister_fermetures(db)}
    types = types_conge.charger(db)

    lignes = []
    for salarie_ in salaries_actifs(db):
        siennes = [a for a in absences if a["utilisateur_id"] == salarie_["id"]]
        cases = []
        for jour in jours:
            absence = next(
                (a for a in siennes
                 if a["date_debut"] <= jour.isoformat() <= a["date_fin"]), None)
            cases.append(_case(jour, absence, zone, fermetures, types))
        lignes.append({"nom": salarie_["nom"], "cases": cases})

    precedent = None
    if premier > date.min:
        precedent = _lien_mois(premier - timedelta(days=1))
    suivant = _lien_mois(jours[-1] + timedelta(days=1))
    return render_template(
        "calendrier.html",
        titre_mois=f"{MOIS[premier.month - 1].capitalize()} {premier.year}",
        jours=jours, lignes=lignes,
        # Légende : les types actifs et ceux des absences du mois.
        legende={code: infos for code, infos in types.items()
                 if infos["actif"] or any(a["type"] == code for a in absences)},
        precedent=precedent, suivant=suivant,
    )


@bp.route("/demandes/<id:id>/decider", methods=["POST"])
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
        notifier_decision(get_db(), id)
        flash("Demande acceptée." if decision == "accepter" else "Demande refusée.", "succes")
    return redirect(url_for("routes.manager"))


def _nombre(solde: float) -> str:
    """Un solde tel qu'on le saisit : « 25 » ou « 12,5 »."""
    return formater_jours(solde).removesuffix(" j")


def _page_admin():
    db = get_db()
    return render_template(
        "admin.html", comptes=lister_comptes(db), roles=ROLES,
        nombre_a_inviter=len(comptes_a_inviter(db)),
    )


def _envoyer_lien_au_compte(compte, message_succes):
    """Envoie invitation ou réinitialisation selon le compte, et affiche le résultat."""
    invitation = compte["mot_de_passe_hash"] is None
    try:
        envoyer_lien(get_db(), compte, invitation, categorie="admin")
    except EnvoiImpossible as erreur:
        current_app.logger.error("Envoi impossible (%s)", erreur)
        if isinstance(erreur, LimiteAtteinte):
            flash(MESSAGE_LIMITE, "erreur")
        else:
            flash(MESSAGE_ECHEC_ENVOI.format(compte["email"]), "erreur")
    else:
        flash(message_succes.format(compte["email"]), "succes")


def _saisie_compte():
    """Champs communs aux deux formulaires de compte."""
    champs = ("nom", "email", "role", "solde_conges_payes", "solde_rtt")
    return {champ: request.form.get(champ, "") for champ in champs}


def _lire_solde_initial(texte):
    """Le solde affiché à l'ouverture du formulaire, ou None s'il n'est pas fourni."""
    return lire_solde(texte) if texte else None


def _saisie_depuis(compte):
    """Le formulaire de modification prérempli avec les valeurs en base."""
    saisie = dict(compte)
    for champ in ("solde_conges_payes", "solde_rtt"):
        saisie[champ] = _nombre(compte[champ])
        saisie[champ + "_initial"] = saisie[champ]
    return saisie


def _page_compte_admin(compte, saisie, erreur=None, statut=200):
    return render_template(
        "admin_compte.html", compte=compte, roles=ROLES, saisie=saisie, erreur=erreur,
    ), statut


@bp.route("/admin")
@role_requis("admin")
def admin():
    return _page_admin()


def _page_import(statut=200, erreur=None, rendu=None):
    return render_template(
        "import.html", erreur=erreur, rendu=rendu,
        resume=import_employes.resume(rendu) if rendu else [],
        message_limite=MESSAGE_LIMITE, message_destinataire=MESSAGE_LIMITE_DESTINATAIRE,
    ), statut


@bp.route("/admin/import")
@role_requis("admin")
def importer():
    return _page_import()


@bp.route("/admin/import", methods=["POST"])
@role_requis("admin")
def importer_la_liste():
    envoye = request.files.get("fichier")
    nom, contenu = (envoye.filename, envoye.read()) if envoye else ("", b"")
    try:
        lignes = import_employes.lire_fichier(nom, contenu)
    except RegleViolee as erreur:  # fichier refusé en entier : rien n'est modifié
        return _page_import(400, str(erreur))
    try:
        rendu = import_employes.synchroniser(
            get_db(), lignes, utilisateur_courant()["id"],
            desactiver_absents="desactiver_absents" in request.form)
    except import_employes.ImportInterrompu as erreur:  # tout a été annulé
        return _page_import(500, str(erreur))
    return _page_import(rendu=rendu)


@bp.route("/admin/import/modele.csv")
@role_requis("admin")
def modele_import():
    # BOM en tête : Excel reconnaît alors l'UTF-8 (accents).
    return Response(
        "\ufeff" + import_employes.MODELE, mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=modele-import.csv"})


@bp.route("/admin/invitations-en-attente", methods=["POST"])
@role_requis("admin")
def invitations_en_attente():
    db = get_db()
    comptes = comptes_a_inviter(db)
    if not comptes:
        flash("Aucune invitation en attente.", "info")
        return redirect(url_for("routes.admin"))
    rendu = import_employes.CompteRendu()
    envoyees = import_employes.inviter(db, comptes, rendu)
    if envoyees:
        flash(f"{envoyees} invitation envoyée." if envoyees == 1
              else f"{envoyees} invitations envoyées.", "succes")
    if rendu.limite_atteinte:
        flash(MESSAGE_LIMITE, "erreur")
    elif rendu.limite_destinataire:
        flash(MESSAGE_LIMITE_DESTINATAIRE, "erreur")
    elif rendu.non_invites:
        flash(MESSAGE_ECHEC_ENVOI.format(", ".join(rendu.non_invites)), "erreur")
    return redirect(url_for("routes.admin"))


@bp.route("/admin/comptes/<id:id>", methods=["GET", "POST"])
@role_requis("admin")
def modifier_un_compte(id):
    compte = get_compte(get_db(), id)
    if compte is None:
        abort(404)
    erreur, statut = None, 200
    if request.method == "GET":
        saisie = _saisie_depuis(compte)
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
                solde_cp_initial=_lire_solde_initial(saisie["solde_conges_payes_initial"]),
                solde_rtt_initial=_lire_solde_initial(saisie["solde_rtt_initial"]),
            )
        except RegleViolee as refus:
            erreur, statut = str(refus), 400
        else:
            flash("Compte modifié.", "succes")
            return redirect(url_for("routes.admin"))
    return _page_compte_admin(compte, saisie, erreur, statut)


@bp.route("/admin/comptes/<id:id>/lien", methods=["POST"])
@role_requis("admin")
def envoyer_lien_compte(id):
    compte = get_compte(get_db(), id)
    if compte is None:
        abort(404)
    if not compte["actif"]:  # le bouton est masqué ; on refuse aussi un envoi direct
        return _page_compte_admin(compte, _saisie_depuis(compte), statut=400)
    if compte["mot_de_passe_hash"] is None:
        message = "Invitation envoyée à {}."
    else:
        message = "Lien de réinitialisation envoyé à {}."
    _envoyer_lien_au_compte(compte, message)
    return redirect(url_for("routes.modifier_un_compte", id=id))


def _page_parametres(statut=200, erreur=None, saisie=None, fermeture=None):
    db = get_db()
    if saisie is None:
        saisie = dict(get_parametres(db))
        for champ in ("solde_conges_payes", "solde_rtt"):
            saisie[champ] = _nombre(saisie[champ])
    return render_template(
        "parametres.html", zones=ZONES, saisie=saisie, erreur=erreur,
        fermetures=lister_fermetures(db), fermeture=fermeture or {},
    ), statut


def _parametres_enregistres():
    flash("Paramètres enregistrés.", "succes")
    return redirect(url_for("routes.parametres"))


@bp.route("/admin/parametres")
@role_requis("admin")
def parametres():
    return _page_parametres()


@bp.route("/admin/parametres", methods=["POST"])
@role_requis("admin")
def enregistrer_les_parametres():
    champs = ("nom", "solde_conges_payes", "solde_rtt", "zone")
    saisie = {champ: request.form.get(champ, "") for champ in champs}
    try:
        enregistrer_parametres(
            get_db(), saisie["nom"], lire_solde(saisie["solde_conges_payes"]),
            lire_solde(saisie["solde_rtt"]), saisie["zone"])
    except RegleViolee as erreur:
        return _page_parametres(400, str(erreur), saisie=saisie)
    return _parametres_enregistres()


@bp.route("/admin/parametres/logo", methods=["POST"])
@role_requis("admin")
def changer_le_logo():
    envoye = request.files.get("logo")
    nom, contenu = (envoye.filename, envoye.read()) if envoye else ("", b"")
    try:
        enregistrer_logo(dossier_entreprise(entreprise_courante()), nom, contenu)
    except RegleViolee as erreur:
        return _page_parametres(400, str(erreur))
    return _parametres_enregistres()


@bp.route("/admin/parametres/logo/supprimer", methods=["POST"])
@role_requis("admin")
def retirer_le_logo():
    supprimer_logo(dossier_entreprise(entreprise_courante()))
    return _parametres_enregistres()


@bp.route("/admin/parametres/fermetures", methods=["POST"])
@role_requis("admin")
def nouvelle_fermeture():
    saisie = {champ: request.form.get(champ, "") for champ in ("date", "libelle")}
    try:
        ajouter_fermeture(get_db(), saisie["date"], saisie["libelle"])
    except RegleViolee as erreur:
        return _page_parametres(400, str(erreur), fermeture=saisie)
    return _parametres_enregistres()


@bp.route("/admin/parametres/fermetures/<id:id>/supprimer", methods=["POST"])
@role_requis("admin")
def retirer_une_fermeture(id):
    if not supprimer_fermeture(get_db(), id):
        abort(404)
    return _parametres_enregistres()


def _saisie_type():
    """Les champs du formulaire d'un type de congé (ajout ou modification)."""
    return {
        "libelle": request.form.get("libelle", ""),
        "couleur": request.form.get("couleur", ""),
        "decompte": request.form.get("decompte", ""),
        "justificatif": "justificatif" in request.form,
        "passe_autorise": "passe_autorise" in request.form,
    }


def _page_types(statut=200, erreur=None, saisie=None):
    db = get_db()
    return render_template(
        "types_conge.html", types=types_conge.charger(db),
        utilises=types_conge.codes_utilises(db), palette=types_conge.PALETTE,
        decomptes=types_conge.DECOMPTES, erreur=erreur,
        saisie=saisie or {"couleur": "ciel", "decompte": "aucun"},
    ), statut


def _types_enregistres(message):
    flash(message, "succes")
    return redirect(url_for("routes.types_de_conge"))


@bp.route("/admin/types")
@role_requis("admin")
def types_de_conge():
    return _page_types()


@bp.route("/admin/types", methods=["POST"])
@role_requis("admin")
def nouveau_type():
    saisie = _saisie_type()
    try:
        types_conge.ajouter(get_db(), **saisie)
    except RegleViolee as erreur:
        return _page_types(400, str(erreur), saisie)
    return _types_enregistres("Type de congé ajouté.")


@bp.route("/admin/types/<code>", methods=["POST"])
@role_requis("admin")
def modifier_un_type(code):
    try:
        if not types_conge.modifier(get_db(), code, **_saisie_type()):
            abort(404)
    except RegleViolee as erreur:
        return _page_types(400, str(erreur))
    return _types_enregistres("Type de congé modifié.")


@bp.route("/admin/types/<code>/<action>", methods=["POST"])
@role_requis("admin")
def changer_un_type(code, action):
    """Désactiver, réactiver ou supprimer un type."""
    db = get_db()
    try:
        if action == "supprimer":
            trouve, message = types_conge.supprimer(db, code), "Type de congé supprimé."
        elif action in ("activer", "desactiver"):
            trouve = types_conge.changer_actif(db, code, action == "activer")
            message = "Type de congé modifié."
        else:
            abort(404)
    except RegleViolee as erreur:
        return _page_types(400, str(erreur))
    if not trouve:
        abort(404)
    return _types_enregistres(message)


@bp.route("/logo")
@connexion_requise
def logo():
    """Le logo de l'entreprise de la session, jamais celui d'une autre."""
    dossier = dossier_entreprise(entreprise_courante())
    fichier = trouver_logo(dossier)
    if fichier is None:
        abort(404)
    reponse = send_from_directory(dossier, fichier)
    reponse.headers["Cache-Control"] = "no-cache"  # un nouveau logo s'affiche tout de suite
    return reponse


@bp.route("/justificatifs/<id:id>")
@connexion_requise
def justificatif(id):
    demande = get_demande(get_db(), id)
    if demande is None or not demande["justificatif_chemin"]:
        abort(404)
    utilisateur = utilisateur_courant()
    if utilisateur["role"] != "manager" and utilisateur["id"] != demande["utilisateur_id"]:
        abort(403)
    return send_from_directory(
        dossier_uploads(), demande["justificatif_chemin"],
        download_name=demande["justificatif_nom"],
    )
