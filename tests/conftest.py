import io
import re
from contextlib import contextmanager

import pytest

from app import create_app
from app.db import get_db, utiliser_entreprise

# Identifiants de démo (voir README).
IDENTIFIANTS = {
    "Alice": ("alice@conges.local", "alice2026"),
    "Bruno": ("bruno@conges.local", "bruno2026"),
    "Marc": ("marc@conges.local", "marc2026"),
    "Sophie": ("sophie@conges.local", "sophie2026"),
}


@pytest.fixture
def app(tmp_path):
    return create_app({
        "TESTING": True,
        "DOSSIER_DONNEES": str(tmp_path),
        # Les tests ne dépendent pas des variables d'environnement du poste.
        "MAIL_UTILISATEUR": "",
        "MAIL_MOT_DE_PASSE": "",
        "URL_PUBLIQUE": "",
        "CREER_DEMO": True,
    })


@contextmanager
def dans_entreprise(app, entreprise_id=1):
    """Contexte d'application où get_db() ouvre la base de cette entreprise (démo : 1).

    N'envoyez pas de requête avec un client de test dans ce bloc : elle partagerait le
    même `g` (entreprise courante et connexion) et pourrait le modifier ou le fermer."""
    with app.app_context():
        utiliser_entreprise(entreprise_id)
        yield get_db()


@pytest.fixture
def client(app):
    return app.test_client()


def connecter(client, nom):
    """Connecte `nom` (Alice, Bruno, Marc, Sophie) avec ses identifiants de démo."""
    email, mot_de_passe = IDENTIFIANTS[nom]
    return client.post("/connexion", data={"email": email, "mot_de_passe": mot_de_passe})


def emails(app):
    """Les e-mails « envoyés » pendant le test (rien ne part en mode test)."""
    return app.extensions["emails_envoyes"]


def lien_recu(app, destinataire):
    """Le lien du dernier e-mail reçu par `destinataire`."""
    corps = [m for m in emails(app) if m["destinataire"] == destinataire][-1]["corps"]
    return re.search(r"https?://\S+/activer/\d+/[\w-]+", corps)[0]


ENTETES = "Nom;E-mail;Rôle;Congés payés;RTT"


def fichier_csv(*lignes, entetes=ENTETES) -> bytes:
    """Un fichier CSV d'employés : les en-têtes puis une ligne par texte."""
    return "\r\n".join([entetes, *lignes]).encode("utf-8") + b"\r\n"


def importer(client, contenu: bytes, nom="employes.csv", desactiver=False, **options):
    """Envoie le fichier sur la page d'import, comme le formulaire."""
    donnees = {"fichier": (io.BytesIO(contenu), nom)}
    if desactiver:
        donnees["desactiver_absents"] = "on"
    return client.post("/admin/import", data=donnees, content_type="multipart/form-data",
                       **options)
