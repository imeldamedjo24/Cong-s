import os

from flask import Flask
from werkzeug.middleware.proxy_fix import ProxyFix

from app import db, parametres, plateforme, routes
from app.auth import utilisateur_courant

# Limite large : les fichiers de 5 à 16 Mo arrivent jusqu'au message « dépasse 5 Mo ».
TAILLE_MAX_REQUETE = 16 * 1024 * 1024  # 16 Mo


def _verifier_url_publique(app):
    """Normalise URL_PUBLIQUE et signale une configuration douteuse (sans bloquer)."""
    url = app.config["URL_PUBLIQUE"].rstrip("/")
    app.config["URL_PUBLIQUE"] = url
    if url and not url.startswith("https://"):
        app.logger.warning(
            "URL_PUBLIQUE ne commence pas par https:// : à réserver à un usage local.")
    elif not url and app.config["MAIL_UTILISATEUR"]:
        app.logger.warning(
            "URL_PUBLIQUE n'est pas définie : les liens envoyés par e-mail suivront "
            "l'adresse de la requête. Définissez-la pour une appli en ligne.")


def _contexte_entete():
    """Pour chaque page : l'utilisateur connecté, le nom et le logo de son entreprise."""
    utilisateur = utilisateur_courant()
    entreprise = None
    if utilisateur is not None:
        dossier = db.dossier_entreprise(db.entreprise_courante())
        entreprise = {"nom": parametres.get_parametres(db.get_db())["nom"],
                      "logo": parametres.trouver_logo(dossier) is not None}
    return {"utilisateur": utilisateur, "entreprise": entreprise}


def create_app(config=None):
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("SECRET_KEY", "dev"),
        SESSION_COOKIE_SAMESITE="Lax",
        # plateforme.db et un dossier entreprises/<id>/ par entreprise (base, justificatifs).
        DOSSIER_DONNEES=app.instance_path,
        MAX_CONTENT_LENGTH=TAILLE_MAX_REQUETE,
        # Envoi des e-mails (voir README). Sans MAIL_UTILISATEUR : mode console.
        MAIL_SERVEUR=os.environ.get("MAIL_SERVEUR", "smtp.gmail.com"),
        MAIL_PORT=int(os.environ.get("MAIL_PORT", "587")),
        MAIL_UTILISATEUR=os.environ.get("MAIL_UTILISATEUR", ""),
        MAIL_MOT_DE_PASSE=os.environ.get("MAIL_MOT_DE_PASSE", ""),
        MAIL_EXPEDITEUR=os.environ.get("MAIL_EXPEDITEUR", ""),
        # Ex. https://pseudo.pythonanywhere.com : base des liens envoyés par e-mail.
        URL_PUBLIQUE=os.environ.get("URL_PUBLIQUE", ""),
        # E-mails par heure glissante : pour tout le site, et vers une même adresse.
        MAIL_LIMITE_HEURE=int(os.environ.get("MAIL_LIMITE_HEURE", "30")),
        MAIL_LIMITE_DESTINATAIRE=int(os.environ.get("MAIL_LIMITE_DESTINATAIRE", "3")),
        # Invitations envoyées par un administrateur connecté (import, fiche), par entreprise.
        MAIL_LIMITE_ADMIN_HEURE=int(os.environ.get("MAIL_LIMITE_ADMIN_HEURE", "200")),
        # Notifications (nouvelle demande, décision) : par heure et par entreprise, puis
        # par heure vers une même adresse.
        MAIL_LIMITE_NOTIFICATION_HEURE=int(
            os.environ.get("MAIL_LIMITE_NOTIFICATION_HEURE", "60")),
        MAIL_LIMITE_NOTIFICATION_DESTINATAIRE=int(
            os.environ.get("MAIL_LIMITE_NOTIFICATION_DESTINATAIRE", "20")),
        # Tous les e-mails du site sur 24 heures (quota gratuit de Gmail : environ 500).
        MAIL_LIMITE_JOUR=int(os.environ.get("MAIL_LIMITE_JOUR", "450")),
        # Entreprise « Démo » créée sur un site vide ; CREER_DEMO=0 en production.
        CREER_DEMO=(os.environ.get("CREER_DEMO", "1").strip().lower()
                    not in ("0", "false", "non")),
    )
    if config:
        app.config.update(config)
    if not app.config["MAIL_EXPEDITEUR"]:
        app.config["MAIL_EXPEDITEUR"] = f"Congés <{app.config['MAIL_UTILISATEUR']}>"
    app.extensions["emails_envoyes"] = []  # rempli seulement en test
    _verifier_url_publique(app)
    if app.config["MAIL_UTILISATEUR"] and not app.config["MAIL_MOT_DE_PASSE"].strip():
        app.logger.warning(
            "MAIL_MOT_DE_PASSE est vide alors que MAIL_UTILISATEUR est défini : aucun e-mail "
            "ne partira. Définissez le mot de passe d'application avant de lancer le serveur.")
    if app.config["SECRET_KEY"] == "dev" and not app.config["TESTING"]:
        app.logger.warning(
            "SECRET_KEY : clé secrète par défaut : à changer avant toute mise en ligne.")

    # Derrière le proxy de PythonAnywhere, Flask ne voit que du http : on lit les
    # en-têtes du proxy pour que le lien d'activation soit bien en https.
    app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1)

    os.makedirs(app.config["DOSSIER_DONNEES"], exist_ok=True)

    # <id:...> dans les routes : un numéro que SQLite sait lire, sinon page introuvable.
    app.url_map.converters["id"] = db.ConvertisseurId
    app.teardown_appcontext(db.close_db)
    app.teardown_appcontext(plateforme.close_plateforme)
    app.register_blueprint(routes.bp)
    app.context_processor(_contexte_entete)

    with app.app_context():
        plateforme.init_plateforme()

    return app
