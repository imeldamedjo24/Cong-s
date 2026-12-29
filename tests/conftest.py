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
    })


@pytest.fixture
def client(app):
    return app.test_client()


def connecter(client, nom):
    """Connecte `nom` (Alice, Bruno, Marc, Sophie) avec ses identifiants de démo."""
    email, mot_de_passe = IDENTIFIANTS[nom]
    return client.post("/connexion", data={"email": email, "mot_de_passe": mot_de_passe})
