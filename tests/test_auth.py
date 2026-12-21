from tests.conftest import connecter


def test_accueil_liste_les_utilisateurs(client):
    reponse = client.get("/")
    assert reponse.status_code == 200
    texte = reponse.get_data(as_text=True)
    for nom in ("Alice", "Bruno", "Marc"):
        assert nom in texte


def test_choisir_salarie_redirige_vers_salarie(client):
    reponse = connecter(client, "Alice")
    assert reponse.status_code == 302
    assert reponse.headers["Location"].endswith("/salarie")


def test_choisir_manager_redirige_vers_manager(client):
    reponse = connecter(client, "Marc")
    assert reponse.status_code == 302
    assert reponse.headers["Location"].endswith("/manager")


def test_page_protegee_sans_session_redirige_accueil(client):
    reponse = client.get("/salarie")
    assert reponse.status_code == 302
    assert reponse.headers["Location"] == "/"


def test_deconnexion_vide_la_session(client):
    connecter(client, "Alice")
    reponse = client.get("/deconnexion")
    assert reponse.status_code == 302
    assert reponse.headers["Location"] == "/"
    assert client.get("/salarie").status_code == 302
