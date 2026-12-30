import sqlite3

import pytest
from werkzeug.security import check_password_hash

from app import create_app
from app.db import COLONNES_REQUISES, get_db
from tests.conftest import connecter, dans_entreprise

MESSAGE = "E-mail ou mot de passe incorrect."


def test_accueil_sans_session_redirige_connexion(client):
    reponse = client.get("/")
    assert reponse.status_code == 302
    assert reponse.headers["Location"].endswith("/connexion")


def test_accueil_deconnecte_et_ramene_a_la_connexion(client):
    """Ouvrir l'adresse de l'appli ramène toujours à la page de connexion."""
    connecter(client, "Sophie")
    reponse = client.get("/")
    assert reponse.status_code == 302
    assert reponse.headers["Location"].endswith("/connexion")
    # La session est fermée : les pages protégées redemandent la connexion.
    assert client.get("/admin").headers["Location"].endswith("/connexion")


def test_connexion_deja_connecte_affiche_le_formulaire(client):
    connecter(client, "Alice")
    reponse = client.get("/connexion")
    assert reponse.status_code == 200
    assert 'name="mot_de_passe"' in reponse.get_data(as_text=True)


def test_logo_ramene_a_l_ecran_du_role_sans_deconnecter(client):
    connecter(client, "Marc")
    texte = client.get("/manager").get_data(as_text=True)
    assert 'class="marque" href="/manager"' in texte


def test_page_connexion_affiche_formulaire(client):
    texte = client.get("/connexion").get_data(as_text=True)
    assert "Connexion" in texte
    assert 'name="email"' in texte
    assert 'name="mot_de_passe"' in texte
    assert "Se déconnecter" not in texte


def test_connexion_salarie_redirige_salarie(client):
    reponse = connecter(client, "Alice")
    assert reponse.status_code == 302
    assert reponse.headers["Location"].endswith("/salarie")


def test_connexion_manager_redirige_manager(client):
    reponse = connecter(client, "Marc")
    assert reponse.status_code == 302
    assert reponse.headers["Location"].endswith("/manager")


def test_mauvais_mot_de_passe_401_message(client):
    reponse = client.post(
        "/connexion", data={"email": "alice@conges.local", "mot_de_passe": "faux"}
    )
    assert reponse.status_code == 401
    texte = reponse.get_data(as_text=True)
    assert MESSAGE in texte
    assert "alice@conges.local" in texte
    assert client.get("/salarie").status_code == 302


def test_email_inconnu_meme_message(client):
    reponse = client.post(
        "/connexion", data={"email": "inconnu@conges.local", "mot_de_passe": "alice2026"}
    )
    assert reponse.status_code == 401
    texte = reponse.get_data(as_text=True)
    assert MESSAGE in texte
    assert "inconnu@conges.local" in texte


@pytest.mark.parametrize("donnees", [
    {},
    {"email": "", "mot_de_passe": ""},
    {"email": "alice@conges.local"},
    {"email": "alice@conges.local", "mot_de_passe": ""},
    {"mot_de_passe": "alice2026"},
])
def test_champs_vides_401(client, donnees):
    reponse = client.post("/connexion", data=donnees)
    assert reponse.status_code == 401
    assert MESSAGE in reponse.get_data(as_text=True)


def test_email_majuscules_espaces_ok(client):
    reponse = client.post(
        "/connexion",
        data={"email": "  Alice@Conges.Local ", "mot_de_passe": "alice2026"},
    )
    assert reponse.status_code == 302
    assert reponse.headers["Location"].endswith("/salarie")


def test_mot_de_passe_hache(app):
    with dans_entreprise(app):
        ligne = get_db().execute(
            "SELECT mot_de_passe_hash FROM utilisateurs WHERE email = 'alice@conges.local'"
        ).fetchone()
    assert ligne["mot_de_passe_hash"] != "alice2026"
    assert check_password_hash(ligne["mot_de_passe_hash"], "alice2026")


def test_lien_deconnexion_seulement_connecte(client):
    connecter(client, "Alice")
    assert "Se déconnecter" in client.get("/salarie").get_data(as_text=True)


def test_deconnexion_redirige_connexion_et_protege(client):
    connecter(client, "Alice")
    reponse = client.get("/deconnexion")
    assert reponse.status_code == 302
    assert reponse.headers["Location"].endswith("/connexion")
    assert client.get("/salarie").status_code == 302


def test_choisir_n_existe_plus(client):
    assert client.post("/choisir/1").status_code == 404


def test_page_protegee_sans_session_redirige_connexion(client):
    reponse = client.get("/salarie")
    assert reponse.status_code == 302
    assert reponse.headers["Location"] == "/connexion"


def test_page_erreur_garde_lien_accueil(client):
    texte = client.get("/inexistante").get_data(as_text=True)
    assert 'href="/"' in texte


def test_ancienne_base_message_clair(tmp_path):
    # Ancienne installation : une seule base conges.db à la racine des données.
    chemin = tmp_path / "conges.db"
    connexion = sqlite3.connect(chemin)
    connexion.execute(
        "CREATE TABLE utilisateurs (id INTEGER PRIMARY KEY, nom TEXT, role TEXT,"
        " solde_conges_payes INTEGER, solde_rtt INTEGER)"
    )
    connexion.commit()
    connexion.close()
    with pytest.raises(RuntimeError, match="ancienne version"):
        create_app({"TESTING": True, "DOSSIER_DONNEES": str(tmp_path)})


def test_base_sans_demi_journees_refusee(tmp_path):
    config = {"TESTING": True, "DOSSIER_DONNEES": str(tmp_path)}
    create_app(config)
    # La base de la démo est remplacée par une base d'une version plus ancienne.
    chemin = tmp_path / "entreprises" / "1" / "conges.db"
    chemin.unlink()
    connexion = sqlite3.connect(chemin)
    connexion.executescript(
        "CREATE TABLE utilisateurs (id INTEGER PRIMARY KEY, email TEXT);"
        "CREATE TABLE demandes (id INTEGER PRIMARY KEY, nb_jours INTEGER);"
    )
    connexion.close()
    with pytest.raises(RuntimeError, match="ancienne version"):
        create_app(config)


def test_colonnes_requises_couvrent_tout_le_schema(app):
    with dans_entreprise(app):
        db = get_db()
        for table, requises in COLONNES_REQUISES.items():
            colonnes = {c["name"] for c in db.execute(f"PRAGMA table_info({table})")}
            assert set(requises) == colonnes


def test_les_pages_chargent_le_bouton_oeil_des_mots_de_passe(client):
    """Le script qui ajoute l'œil « afficher le mot de passe » est chargé partout."""
    for url in ("/connexion", "/inscription", "/mot-de-passe-oublie"):
        assert "mot-de-passe.js" in client.get(url).get_data(as_text=True)
    assert client.get("/static/mot-de-passe.js").status_code == 200
