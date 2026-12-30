import re

import pytest

from app import create_app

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
        "DATABASE": str(tmp_path / "test.db"),
        "UPLOAD_FOLDER": str(tmp_path / "uploads"),
        # Les tests ne dépendent pas des variables d'environnement du poste.
        "MAIL_UTILISATEUR": "",
        "MAIL_MOT_DE_PASSE": "",
        "URL_PUBLIQUE": "",
    })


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
    return re.search(r"https?://\S+/activer/[\w-]+", corps)[0]
