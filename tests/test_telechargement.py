from io import BytesIO

from tests.conftest import connecter
from tests.test_manager import AUJOURD_HUI

CONTENU = b"%PDF-1.4 contenu de test"


def demande_avec_justificatif(app, client):
    """Alice dépose un arrêt maladie avec PDF (demande n° 1), puis se déconnecte."""
    app.config["AUJOURD_HUI"] = AUJOURD_HUI
    connecter(client, "Alice")
    client.post("/salarie/demandes", data={
        "type": "maladie", "date_debut": "2026-01-06", "date_fin": "2026-01-07",
        "motif": "", "justificatif": (BytesIO(CONTENU), "arret.pdf"),
    }, content_type="multipart/form-data")
    client.get("/deconnexion")


def test_auteur_telecharge_son_justificatif(app, client):
    demande_avec_justificatif(app, client)
    connecter(client, "Alice")
    reponse = client.get("/justificatifs/1")
    assert reponse.status_code == 200
    assert reponse.data == CONTENU


def test_manager_telecharge_le_justificatif(app, client):
    demande_avec_justificatif(app, client)
    connecter(client, "Marc")
    reponse = client.get("/justificatifs/1")
    assert reponse.status_code == 200
    assert reponse.data == CONTENU


def test_autre_salarie_refuse(app, client):
    demande_avec_justificatif(app, client)
    connecter(client, "Bruno")
    assert client.get("/justificatifs/1").status_code == 403


def test_sans_session_redirige_vers_connexion(app, client):
    demande_avec_justificatif(app, client)
    reponse = client.get("/justificatifs/1")
    assert reponse.status_code == 302
    assert reponse.headers["Location"] == "/connexion"


def test_demande_sans_justificatif_404(app, client):
    app.config["AUJOURD_HUI"] = AUJOURD_HUI
    connecter(client, "Alice")
    client.post("/salarie/demandes", data={
        "type": "conges_payes", "date_debut": "2026-01-12",
        "date_fin": "2026-01-16", "motif": "",
    })
    assert client.get("/justificatifs/1").status_code == 404


def test_demande_inconnue_404(app, client):
    connecter(client, "Alice")
    assert client.get("/justificatifs/99").status_code == 404
