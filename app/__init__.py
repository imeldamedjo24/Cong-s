import os

from flask import Flask
from werkzeug.middleware.proxy_fix import ProxyFix

from app import db, routes
from app.auth import utilisateur_courant

# Limite large : les fichiers de 5 à 16 Mo arrivent jusqu'au message « dépasse 5 Mo ».
TAILLE_MAX_REQUETE = 16 * 1024 * 1024  # 16 Mo


def create_app(config=None):
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("SECRET_KEY", "dev"),
        SESSION_COOKIE_SAMESITE="Lax",
        DATABASE=os.path.join(app.instance_path, "conges.db"),
        UPLOAD_FOLDER=os.path.join(app.instance_path, "uploads"),
        MAX_CONTENT_LENGTH=TAILLE_MAX_REQUETE,
    )
    if config:
        app.config.update(config)

    # Derrière le proxy de PythonAnywhere, Flask ne voit que du http : on lit les
    # en-têtes du proxy pour que le lien d'activation soit bien en https.
    app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1)

    os.makedirs(app.instance_path, exist_ok=True)
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

    app.teardown_appcontext(db.close_db)
    app.register_blueprint(routes.bp)
    app.context_processor(lambda: {"utilisateur": utilisateur_courant()})

    with app.app_context():
        db.init_db()

    return app
