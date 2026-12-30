import html as html_module
from io import BytesIO
from datetime import date

import pytest

from app.db import get_db
from app.routes import points_solde
from tests.conftest import connecter, dans_entreprise

AUJOURD_HUI = date(2026, 1, 5)  # un lundi


@pytest.fixture
def alice(app, client):
    app.config["AUJOURD_HUI"] = AUJOURD_HUI
    connecter(client, "Alice")
    return client


def demande(type_="conges_payes", debut="2026-01-12", fin="2026-01-16", **extra):
    return {"type": type_, "date_debut": debut, "date_fin": fin, "motif": "", **extra}


def test_page_affiche_les_soldes(alice):
    html = alice.get("/salarie").get_data(as_text=True)
    assert "Congés payés 25 j" in html
    assert "RTT 10 j" in html


def test_demande_valide_apparait_en_attente(alice):
    reponse = alice.post("/salarie/demandes", data=demande())
    assert reponse.status_code == 302
    assert reponse.headers["Location"].endswith("/salarie")
    html = alice.get("/salarie").get_data(as_text=True)
    assert "En attente" in html
    assert "12/01–16/01" in html
    assert "dont 5 j en attente" in html


def test_maladie_sans_fichier_refusee_et_formulaire_rempli(alice):
    reponse = alice.post(
        "/salarie/demandes", data=demande("maladie", "2026-01-06", "2026-01-07")
    )
    assert reponse.status_code == 400
    html = reponse.get_data(as_text=True)
    assert "Une pièce justificative est obligatoire pour ce type de congé." in html
    assert 'value="2026-01-06"' in html
    assert 'value="2026-01-07"' in html


def test_maladie_avec_fichier_affiche_le_lien(alice):
    data = demande("maladie", "2026-01-06", "2026-01-07")
    data["justificatif"] = (BytesIO(b"%PDF-1.4 test"), "arret.pdf")
    reponse = alice.post("/salarie/demandes", data=data, content_type="multipart/form-data")
    assert reponse.status_code == 302
    html = alice.get("/salarie").get_data(as_text=True)
    assert "/justificatifs/1" in html
    assert "arret.pdf" in html


@pytest.mark.parametrize("champs", [
    {"date_fin": ""},
    {"date_debut": "2026-13-45"},
    {"date_debut": ""},
])
def test_dates_invalides_pas_500(alice, champs):
    donnees = demande()
    donnees.update(champs)
    reponse = alice.post("/salarie/demandes", data=donnees)
    assert reponse.status_code == 400
    assert "Dates invalides." in reponse.get_data(as_text=True)


def test_annulation(alice):
    alice.post("/salarie/demandes", data=demande())
    reponse = alice.post("/demandes/1/annuler")
    assert reponse.status_code == 302
    assert "Annulée" in alice.get("/salarie").get_data(as_text=True)


def test_annulation_impossible_affiche_un_message(alice):
    alice.post("/salarie/demandes", data=demande())
    alice.post("/demandes/1/annuler")
    reponse = alice.post("/demandes/1/annuler", follow_redirects=True)
    assert reponse.status_code == 200
    assert "Seule une de vos demandes en attente" in reponse.get_data(as_text=True)


def test_annulation_par_un_autre_salarie_refusee(app, alice):
    alice.post("/salarie/demandes", data=demande())
    bruno = app.test_client()
    connecter(bruno, "Bruno")
    reponse = bruno.post("/demandes/1/annuler", follow_redirects=True)
    assert reponse.status_code == 200
    assert "Seule une de vos demandes en attente" in reponse.get_data(as_text=True)
    assert "En attente" in alice.get("/salarie").get_data(as_text=True)


def test_manager_recoit_403(client):
    connecter(client, "Marc")
    assert client.get("/salarie").status_code == 403


def test_fichier_de_7_mo_affiche_le_message_francais(alice):
    data = demande("maladie", "2026-01-06", "2026-01-07")
    data["justificatif"] = (BytesIO(b"%PDF-1.4 " + b"0" * (7 * 1024 * 1024)), "arret.pdf")
    reponse = alice.post("/salarie/demandes", data=data, content_type="multipart/form-data")
    assert reponse.status_code == 400
    assert "Le fichier dépasse 5 Mo." in reponse.get_data(as_text=True)


def test_requete_trop_grosse_affiche_le_message_francais(app, alice):
    app.config["MAX_CONTENT_LENGTH"] = 1024
    data = demande("maladie", "2026-01-06", "2026-01-07")
    data["justificatif"] = (BytesIO(b"%PDF-1.4 " + b"0" * 5000), "arret.pdf")
    reponse = alice.post(
        "/salarie/demandes", data=data, content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert reponse.status_code == 200
    assert "Le fichier dépasse 5 Mo." in reponse.get_data(as_text=True)


def test_403_en_francais(client):
    connecter(client, "Marc")
    reponse = client.get("/salarie")
    assert reponse.status_code == 403
    html = html_module.unescape(reponse.get_data(as_text=True))
    assert "Accès interdit : cette page n'est pas accessible avec votre rôle." in html


def test_404_en_francais(client):
    reponse = client.get("/page-inconnue")
    assert reponse.status_code == 404
    assert "Page introuvable." in reponse.get_data(as_text=True)


def test_messages_de_succes(alice):
    reponse = alice.post("/salarie/demandes", data=demande(), follow_redirects=True)
    assert "Demande envoyée." in reponse.get_data(as_text=True)
    reponse = alice.post("/demandes/1/annuler", follow_redirects=True)
    assert "Demande annulée." in reponse.get_data(as_text=True)


def test_commentaire_du_manager_visible_meme_si_acceptee(app, alice):
    alice.post("/salarie/demandes", data=demande())
    marc = app.test_client()
    connecter(marc, "Marc")
    marc.post("/demandes/1/decider", data={"decision": "accepter", "commentaire": "Bonnes vacances"})
    assert "Bonnes vacances" in alice.get("/salarie").get_data(as_text=True)


def texte(reponse):
    return html_module.unescape(reponse.get_data(as_text=True))


def test_formulaire_propose_les_demi_journees(alice):
    html = texte(alice.get("/salarie"))
    assert 'name="debut_apres_midi"' in html
    assert 'name="fin_matin"' in html
    assert "Je commence l'après-midi" in html
    assert "Je termine à midi" in html
    assert '<i class="demi' not in html


def test_demande_avec_demi_journee_affichee(app, alice):
    alice.post("/salarie/demandes", data=demande(debut_apres_midi="1"))
    html = texte(alice.get("/salarie"))
    assert '<div class="duree">4,5 j</div>' in html
    assert "dont 4,5 j en attente" in html
    assert "12/01–16/01 (début l'après-midi)" in html
    marc = app.test_client()
    connecter(marc, "Marc")
    html = texte(marc.get("/manager"))
    assert "4,5 j" in html
    assert "12/01–16/01 (début l'après-midi)" in html


@pytest.mark.parametrize("fin, cases, mention", [
    ("2026-01-16", {"debut_apres_midi": "1", "fin_matin": "1"},
     "12/01–16/01 (début l'après-midi, fin à midi)"),
    ("2026-01-16", {"fin_matin": "1"}, "12/01–16/01 (fin à midi)"),
    ("2026-01-12", {"debut_apres_midi": "1"}, "12/01–12/01 (après-midi)"),
    ("2026-01-12", {"fin_matin": "1"}, "12/01–12/01 (matin)"),
])
def test_mention_des_demi_journees(alice, fin, cases, mention):
    alice.post("/salarie/demandes", data=demande(fin=fin, **cases))
    assert mention in texte(alice.get("/salarie"))


def test_deux_cases_un_seul_jour_refusees_et_cases_conservees(alice):
    reponse = alice.post("/salarie/demandes", data=demande(
        fin="2026-01-12", debut_apres_midi="1", fin_matin="1"))
    assert reponse.status_code == 400
    html = texte(reponse)
    assert "Pour une seule journée, cochez au plus une demi-journée." in html
    assert 'name="debut_apres_midi" value="1" checked' in html
    assert 'name="fin_matin" value="1" checked' in html


def test_solde_avec_demi_journee(app, alice):
    with dans_entreprise(app):
        db = get_db()
        db.execute("UPDATE utilisateurs SET solde_conges_payes = 2.5, solde_rtt = 0")
        db.commit()
    html = texte(alice.get("/salarie"))
    assert "Congés payés 2,5 j" in html
    assert "RTT 0 j" in html
    assert html.count('<i class="demi"></i>') == 1


@pytest.mark.parametrize("solde, en_attente, attendu", [
    (25, 0, ["plein"] * 25),
    (25, 0.5, ["plein"] * 24 + ["partiel"]),
    (25, 4.5, ["plein"] * 20 + ["partiel"] + ["attente"] * 4),
    (24.5, 2, ["plein"] * 22 + ["partiel", "attente", "demi-attente"]),
    (24.5, 0.5, ["plein"] * 24 + ["demi-attente"]),
    (24.5, 4.5, ["plein"] * 20 + ["attente"] * 4 + ["demi-attente"]),
    (24.5, 0, ["plein"] * 24 + ["demi"]),
    (0, 0, []),
])
def test_points_solde(solde, en_attente, attendu):
    assert points_solde(solde, en_attente) == attendu


def test_points_affiches_avec_une_demi_journee_en_attente(alice):
    alice.post("/salarie/demandes", data=demande(fin="2026-01-12", fin_matin="1"))
    html = texte(alice.get("/salarie"))
    assert html.count('<i class="partiel"></i>') == 1
    assert html.count('<i class="plein"></i>') == 24 + 10  # congés payés puis RTT
    assert '<i class="attente"></i>' not in html
