import pytest

from app import create_app
from app.db import get_db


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
    """Choisit l'utilisateur `nom` (Alice, Bruno, Marc) dans la session du client."""
    with client.application.app_context():
        ligne = get_db().execute(
            "SELECT id FROM utilisateurs WHERE nom = ?", (nom,)
        ).fetchone()
    return client.post(f"/choisir/{ligne['id']}")
