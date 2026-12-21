from datetime import date

from app.db import get_db
from tests.conftest import connecter

AUJOURD_HUI = date(2026, 1, 5)


def deposer(app, client, nom, debut="2026-01-12", fin="2026-01-16"):
    """`nom` dépose une demande de congés payés, puis se déconnecte."""
    app.config["AUJOURD_HUI"] = AUJOURD_HUI
    connecter(client, nom)
    client.post("/salarie/demandes", data={
        "type": "conges_payes", "date_debut": debut, "date_fin": fin, "motif": "",
    })
    client.get("/deconnexion")


def test_manager_premiere_visite_toutes_nouvelles(app, client):
    deposer(app, client, "Alice")
    deposer(app, client, "Bruno", "2026-02-02", "2026-02-03")
    connecter(client, "Marc")
    html = client.get("/manager").get_data(as_text=True)
    assert "2 nouvelles demandes depuis votre dernière visite." in html
    assert html.count("Nouveau") == 2


def test_manager_deuxieme_visite_zero(app, client):
    deposer(app, client, "Alice")
    connecter(client, "Marc")
    client.get("/manager")
    html = client.get("/manager").get_data(as_text=True)
    assert "depuis votre dernière visite" not in html
    assert "Nouveau" not in html


def test_nouvelle_demande_apres_visite_comptee_et_etiquetee(app, client):
    deposer(app, client, "Alice")
    connecter(client, "Marc")
    client.get("/manager")
    client.get("/deconnexion")
    deposer(app, client, "Bruno", "2026-02-02", "2026-02-03")  # sans attente
    connecter(client, "Marc")
    html = client.get("/manager").get_data(as_text=True)
    assert "1 nouvelle demande depuis votre dernière visite." in html
    assert html.count("Nouveau") == 1


def test_pluriel(app, client):
    deposer(app, client, "Alice")
    connecter(client, "Marc")
    html = client.get("/manager").get_data(as_text=True)
    assert "1 nouvelle demande depuis" in html
    assert "nouvelles demandes" not in html


def test_salarie_premiere_visite_pas_de_bandeau(app, client):
    connecter(client, "Alice")
    reponse = client.get("/salarie")
    assert reponse.status_code == 200
    assert "a été acceptée" not in reponse.get_data(as_text=True)


def decider(client, decision):
    connecter(client, "Marc")
    client.post("/demandes/1/decider", data={"decision": decision, "commentaire": ""})
    client.get("/deconnexion")


def test_salarie_voit_acceptation_puis_plus(app, client):
    deposer(app, client, "Alice")
    connecter(client, "Alice")
    client.get("/salarie")  # première visite
    client.get("/deconnexion")
    decider(client, "accepter")
    connecter(client, "Alice")
    html = client.get("/salarie").get_data(as_text=True)
    assert "Votre demande du 12/01–16/01 (Congés payés) a été acceptée." in html
    html = client.get("/salarie").get_data(as_text=True)
    assert "a été acceptée" not in html


def test_salarie_voit_refus(app, client):
    deposer(app, client, "Alice")
    connecter(client, "Alice")
    client.get("/salarie")
    client.get("/deconnexion")
    decider(client, "refuser")
    connecter(client, "Alice")
    html = client.get("/salarie").get_data(as_text=True)
    assert "Votre demande du 12/01–16/01 (Congés payés) a été refusée." in html


def test_decide_le_renseigne(app, client):
    deposer(app, client, "Alice")
    with app.app_context():
        assert get_db().execute("SELECT decide_le FROM demandes").fetchone()[0] is None
    decider(client, "accepter")
    with app.app_context():
        assert get_db().execute("SELECT decide_le FROM demandes").fetchone()[0] is not None
