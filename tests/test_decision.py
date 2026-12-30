"""Refus de décision : solde insuffisant, sa propre demande, compte désactivé."""
from datetime import date

import pytest

from app.db import get_db
from tests.conftest import connecter, dans_entreprise

SOLDE_INSUFFISANT = "Solde insuffisant pour accepter cette demande."
PROPRE_DEMANDE = "Vous ne pouvez pas traiter votre propre demande."
DESACTIVE = "Ce compte est désactivé."


@pytest.fixture
def manager(app):
    """Alice dépose 5 j de congés payés (demande n° 1) ; renvoie le client de Marc."""
    app.config["AUJOURD_HUI"] = date(2026, 1, 5)
    salarie = app.test_client()
    connecter(salarie, "Alice")
    salarie.post("/salarie/demandes", data={
        "type": "conges_payes", "date_debut": "2026-01-12",
        "date_fin": "2026-01-16", "motif": ""})
    client = app.test_client()
    connecter(client, "Marc")
    return client


def sql(app, requete):
    with dans_entreprise(app):
        db = get_db()
        ligne = db.execute(requete).fetchone()
        db.commit()
        return tuple(ligne) if ligne else None


def etat(app):
    return sql(app, "SELECT statut, commentaire, decide_le, solde_conges_payes"
                    " FROM demandes JOIN utilisateurs ON utilisateurs.id = utilisateur_id")


def decider(client, decision):
    reponse = client.post("/demandes/1/decider",
                          data={"decision": decision, "commentaire": "vu"})
    assert reponse.status_code == 302
    return client.get(reponse.headers["Location"], follow_redirects=True).get_data(as_text=True)


def test_acceptation_refusee_si_le_solde_ne_couvre_plus(app, manager):
    sql(app, "UPDATE utilisateurs SET solde_conges_payes = 4.5 WHERE nom = 'Alice'")
    assert SOLDE_INSUFFISANT in decider(manager, "accepter")
    assert etat(app) == ("en_attente", None, None, 4.5)


def test_acceptation_possible_si_le_solde_couvre_tout_juste(app, manager):
    sql(app, "UPDATE utilisateurs SET solde_conges_payes = 5 WHERE nom = 'Alice'")
    assert "Demande acceptée." in decider(manager, "accepter")
    assert etat(app)[3] == 0


def test_refus_possible_malgre_un_solde_insuffisant(app, manager):
    sql(app, "UPDATE utilisateurs SET solde_conges_payes = 0 WHERE nom = 'Alice'")
    assert "Demande refusée." in decider(manager, "refuser")


@pytest.mark.parametrize("decision", ["accepter", "refuser"])
def test_manager_ne_traite_pas_sa_propre_demande(app, manager, decision):
    sql(app, "UPDATE utilisateurs SET role = 'manager' WHERE nom = 'Alice'")
    alice = app.test_client()
    connecter(alice, "Alice")
    assert PROPRE_DEMANDE in decider(alice, decision)
    assert etat(app) == ("en_attente", None, None, 25)


@pytest.mark.parametrize("decision", ["accepter", "refuser"])
def test_demande_d_un_compte_desactive_non_traitable(app, manager, decision):
    sql(app, "UPDATE utilisateurs SET actif = 0 WHERE nom = 'Alice'")
    assert DESACTIVE in decider(manager, decision)
    assert etat(app) == ("en_attente", None, None, 25)


def test_demande_en_attente_d_un_compte_desactive_masquee(app, manager):
    sql(app, "UPDATE utilisateurs SET actif = 0 WHERE nom = 'Alice'")
    page = manager.get("/manager").get_data(as_text=True)
    assert "Aucune demande en attente." in page
    assert "depuis votre dernière visite" not in page


def test_historique_garde_les_comptes_desactives(app, manager):
    decider(manager, "accepter")
    sql(app, "UPDATE utilisateurs SET actif = 0 WHERE nom = 'Alice'")
    assert "Alice" in manager.get("/manager").get_data(as_text=True)
