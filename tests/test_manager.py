from datetime import date

import pytest

from app.db import get_db
from tests.conftest import connecter, dans_entreprise

AUJOURD_HUI = date(2026, 1, 5)  # un lundi


def demande_alice(app, client):
    """Alice dépose 5 j de congés payés (demande n° 1), puis Marc se connecte."""
    app.config["AUJOURD_HUI"] = AUJOURD_HUI
    connecter(client, "Alice")
    client.post("/salarie/demandes", data={
        "type": "conges_payes", "date_debut": "2026-01-12",
        "date_fin": "2026-01-16", "motif": "",
    })
    client.get("/deconnexion")
    connecter(client, "Marc")


def solde_alice(app):
    with dans_entreprise(app):
        return get_db().execute(
            "SELECT solde_conges_payes FROM utilisateurs WHERE nom = 'Alice'"
        ).fetchone()[0]


def test_demande_en_attente_visible_chez_le_manager(app, client):
    demande_alice(app, client)
    html = client.get("/manager").get_data(as_text=True)
    assert "Alice" in html
    assert "12/01–16/01" in html
    assert "5 j" in html
    assert "Congés payés" in html
    assert 'action="/demandes/1/decider"' in html


def test_aucune_demande_en_attente(app, client):
    connecter(client, "Marc")
    assert "Aucune demande en attente." in client.get("/manager").get_data(as_text=True)


def test_acceptation_passe_en_historique_et_debite_le_solde(app, client):
    demande_alice(app, client)
    reponse = client.post("/demandes/1/decider", data={"decision": "accepter", "commentaire": ""})
    assert reponse.status_code == 302
    assert reponse.headers["Location"].endswith("/manager")
    html = client.get("/manager").get_data(as_text=True)
    assert "Demande acceptée." in html
    assert "Aucune demande en attente." in html
    assert "✅ Acceptée" in html
    assert solde_alice(app) == 20


def test_refus_avec_commentaire_visible_chez_le_salarie(app, client):
    demande_alice(app, client)
    client.post("/demandes/1/decider", data={
        "decision": "refuser", "commentaire": "Justificatif illisible"})
    html = client.get("/manager").get_data(as_text=True)
    assert "Demande refusée." in html
    assert "❌ Refusée" in html
    assert "Justificatif illisible" in html
    assert solde_alice(app) == 25
    client.get("/deconnexion")
    connecter(client, "Alice")
    assert "Justificatif illisible" in client.get("/salarie").get_data(as_text=True)


def test_decision_sur_demande_deja_traitee(app, client):
    demande_alice(app, client)
    client.post("/demandes/1/decider", data={"decision": "accepter"})
    reponse = client.post(
        "/demandes/1/decider", data={"decision": "accepter"}, follow_redirects=True)
    assert reponse.status_code == 200
    assert "Cette demande a déjà été traitée." in reponse.get_data(as_text=True)
    assert solde_alice(app) == 20


def test_decision_invalide(app, client):
    demande_alice(app, client)
    reponse = client.post("/demandes/1/decider", data={"decision": "peut-etre"},
                          follow_redirects=True)
    assert reponse.status_code == 200
    assert "Décision invalide." in reponse.get_data(as_text=True)
    assert 'action="/demandes/1/decider"' in reponse.get_data(as_text=True)


def test_demande_inconnue_404(app, client):
    connecter(client, "Marc")
    assert client.post("/demandes/99/decider", data={"decision": "accepter"}).status_code == 404


def test_lien_justificatif_chez_le_manager(app, client):
    from io import BytesIO
    app.config["AUJOURD_HUI"] = AUJOURD_HUI
    connecter(client, "Bruno")
    client.post("/salarie/demandes", data={
        "type": "maladie", "date_debut": "2026-01-06", "date_fin": "2026-01-07",
        "motif": "", "justificatif": (BytesIO(b"%PDF-1.4 test"), "arret.pdf"),
    }, content_type="multipart/form-data")
    client.get("/deconnexion")
    connecter(client, "Marc")
    html = client.get("/manager").get_data(as_text=True)
    assert 'href="/justificatifs/1"' in html
    assert "arret.pdf" in html


def test_salarie_interdit_manager(app, client):
    demande_alice(app, client)
    client.get("/deconnexion")
    connecter(client, "Alice")
    assert client.get("/manager").status_code == 403
    assert client.post("/demandes/1/decider", data={"decision": "accepter"}).status_code == 403
