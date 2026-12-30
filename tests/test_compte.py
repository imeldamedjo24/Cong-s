import pytest
from werkzeug.security import check_password_hash

from app.db import get_db
from tests.conftest import connecter, dans_entreprise

NOUVEAU = "nouveau-secret"


def changer(client, actuel="alice2026", nouveau=NOUVEAU, confirmation=NOUVEAU):
    return client.post("/compte", data={
        "mot_de_passe_actuel": actuel,
        "nouveau_mot_de_passe": nouveau,
        "confirmation": confirmation,
    })


def hachage_alice(app):
    with dans_entreprise(app):
        return get_db().execute(
            "SELECT mot_de_passe_hash FROM utilisateurs WHERE email = 'alice@conges.local'"
        ).fetchone()["mot_de_passe_hash"]


def se_connecter(client, mot_de_passe):
    client.get("/deconnexion")
    return client.post(
        "/connexion", data={"email": "alice@conges.local", "mot_de_passe": mot_de_passe}
    )


def test_page_affiche_identite_et_formulaire(client):
    connecter(client, "Alice")
    texte = client.get("/compte").get_data(as_text=True)
    assert "<h1>Mon compte</h1>" in texte
    assert "alice@conges.local" in texte
    assert "Changer mon mot de passe" in texte
    for champ in ("mot_de_passe_actuel", "nouveau_mot_de_passe", "confirmation"):
        assert f'name="{champ}"' in texte
    assert "Enregistrer le mot de passe" in texte


def test_en_tete_nom_lie_au_compte(client):
    connecter(client, "Alice")
    texte = client.get("/salarie").get_data(as_text=True)
    assert '<a href="/compte">Alice' in texte
    assert "Se déconnecter" in texte


def test_succes_puis_connexion_avec_le_nouveau(app, client):
    connecter(client, "Alice")
    reponse = changer(client)
    assert reponse.status_code == 302
    assert reponse.headers["Location"] == "/compte"
    assert "Mot de passe modifié." in client.get("/compte").get_data(as_text=True)
    assert hachage_alice(app) != NOUVEAU
    assert check_password_hash(hachage_alice(app), NOUVEAU)
    assert se_connecter(client, "alice2026").status_code == 401
    assert se_connecter(client, NOUVEAU).status_code == 302


def test_huit_caracteres_suffisent(client):
    connecter(client, "Alice")
    assert changer(client, nouveau="12345678", confirmation="12345678").status_code == 302


@pytest.mark.parametrize("saisie, message", [
    ({"actuel": "faux-secret"}, "Mot de passe actuel incorrect."),
    ({"nouveau": "1234567", "confirmation": "1234567"},
     "Le nouveau mot de passe doit contenir au moins 8 caractères."),
    ({"confirmation": "autre-secret"},
     "La confirmation ne correspond pas au nouveau mot de passe."),
    # Ordre des contrôles : actuel, puis longueur, puis confirmation.
    ({"actuel": "faux-secret", "nouveau": "court"}, "Mot de passe actuel incorrect."),
    ({"nouveau": "court"},
     "Le nouveau mot de passe doit contenir au moins 8 caractères."),
])
def test_erreurs_400_sans_changement(app, client, saisie, message):
    connecter(client, "Alice")
    avant = hachage_alice(app)
    reponse = changer(client, **saisie)
    assert reponse.status_code == 400
    texte = reponse.get_data(as_text=True)
    assert message in texte
    assert 'name="confirmation"' in texte
    for valeur in ("alice2026", NOUVEAU, *saisie.values()):
        assert valeur not in texte
    assert hachage_alice(app) == avant


def test_champs_absents_400(client):
    connecter(client, "Alice")
    reponse = client.post("/compte", data={})
    assert reponse.status_code == 400
    assert "Mot de passe actuel incorrect." in reponse.get_data(as_text=True)


@pytest.mark.parametrize("methode", ["get", "post"])
def test_sans_session_redirige_connexion(client, methode):
    reponse = getattr(client, methode)("/compte")
    assert reponse.status_code == 302
    assert reponse.headers["Location"] == "/connexion"


def test_manager_a_acces(client):
    connecter(client, "Marc")
    assert client.get("/compte").status_code == 200
    assert changer(client, actuel="marc2026").status_code == 302
