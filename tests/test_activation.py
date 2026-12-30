import hashlib
import html
import re
from datetime import datetime, timedelta

import pytest

from app.activation import activer, compte_pour_jeton, generer_lien_activation
from app.db import get_db
from app.regles import RegleViolee
from tests.conftest import connecter

INVALIDE = ("Ce lien n&#39;est plus valide. "
            "Demandez-en un nouveau à votre administrateur.")
CONSIGNE = "Transmettez ce lien à la personne pour qu'elle choisisse son mot de passe."
SECRET = "mon-secret-2026"


def lire(app, email):
    with app.app_context():
        return dict(get_db().execute(
            "SELECT * FROM utilisateurs WHERE email = ?", (email,)).fetchone())


def generer(app, email, maintenant=None):
    with app.app_context():
        return generer_lien_activation(get_db(), lire(app, email)["id"], maintenant)


def choisir(client, jeton, nouveau=SECRET, confirmation=SECRET):
    return client.post(f"/activer/{jeton}", data={
        "nouveau_mot_de_passe": nouveau, "confirmation": confirmation})


def se_connecter(app, email, mot_de_passe):
    return app.test_client().post(
        "/connexion", data={"email": email, "mot_de_passe": mot_de_passe})


def jeton_affiche(page):
    lien = re.search(r'id="lien-activation" value="([^"]+)" readonly', page)[1]
    assert lien.startswith("http://localhost/activer/")
    return html.unescape(lien).rsplit("/", 1)[1]


@pytest.fixture
def admin(app):
    client = app.test_client()
    connecter(client, "Sophie")
    return client


@pytest.mark.parametrize("nom, email", [
    ("Inès", "ines@conges.local"), ("Karim", "karim@conges.local"),
    ("Léa", "lea@conges.local"), ("Thomas", "thomas@conges.local")])
def test_comptes_a_activer(app, nom, email):
    compte = lire(app, email)
    assert (compte["nom"], compte["role"], compte["actif"]) == (nom, "salarie", 1)
    assert (compte["solde_conges_payes"], compte["solde_rtt"]) == (25, 10)
    assert compte["mot_de_passe_hash"] is None and compte["jeton_activation"] is None


def test_etat_a_activer_dans_la_liste(admin):
    texte = admin.get("/admin").get_data(as_text=True)
    assert texte.count('<span class="statut statut-a_activer">À activer</span>') == 4
    assert texte.count('<span class="statut statut-actif">Actif</span>') == 4


@pytest.mark.parametrize("mot_de_passe", ["", "mot de passe factice", "None"])
def test_compte_sans_mot_de_passe_refuse(app, mot_de_passe):
    reponse = se_connecter(app, "ines@conges.local", mot_de_passe)
    assert reponse.status_code == 401
    assert "E-mail ou mot de passe incorrect." in reponse.get_data(as_text=True)


def test_creation_lien_activation_connexion(admin, app):
    reponse = admin.post("/admin/comptes", data={
        "nom": "Chloé", "email": "chloe@conges.local", "role": "salarie",
        "solde_conges_payes": "25", "solde_rtt": "10"})
    assert reponse.status_code == 200
    page = reponse.get_data(as_text=True)
    assert "Compte créé. " + CONSIGNE in html.unescape(page)
    assert "Copier le lien" in page
    jeton = jeton_affiche(page)

    compte = lire(app, "chloe@conges.local")
    assert compte["mot_de_passe_hash"] is None
    assert compte["jeton_activation"] == hashlib.sha256(jeton.encode()).hexdigest()
    assert jeton not in admin.get("/admin").get_data(as_text=True)  # montré une seule fois

    employe = app.test_client()
    formulaire = employe.get(f"/activer/{jeton}")
    assert formulaire.status_code == 200
    texte = formulaire.get_data(as_text=True)
    for attendu in ("<h1>Choisir mon mot de passe</h1>", "Chloé", "chloe@conges.local",
                    'name="nouveau_mot_de_passe"', 'name="confirmation"',
                    "Enregistrer mon mot de passe"):
        assert attendu in texte

    reponse = choisir(employe, jeton)
    assert reponse.headers["Location"] == "/connexion"
    assert ("Mot de passe enregistré. Vous pouvez vous connecter."
            in employe.get("/connexion").get_data(as_text=True))
    compte = lire(app, "chloe@conges.local")
    assert compte["mot_de_passe_hash"] != SECRET
    assert (compte["jeton_activation"], compte["jeton_expire_le"]) == (None, None)
    assert se_connecter(app, "chloe@conges.local", SECRET).headers["Location"] == "/salarie"


def test_lien_a_usage_unique(client, app):
    jeton = generer(app, "ines@conges.local")
    assert choisir(client, jeton).status_code == 302
    for reponse in (client.get(f"/activer/{jeton}"),
                    choisir(client, jeton, "autre-secret", "autre-secret")):
        assert reponse.status_code == 400
        assert INVALIDE in reponse.get_data(as_text=True)
    assert se_connecter(app, "ines@conges.local", SECRET).status_code == 302


def test_nouveau_lien_annule_l_ancien(client, app):
    ancien = generer(app, "ines@conges.local")
    recent = generer(app, "ines@conges.local")
    assert client.get(f"/activer/{ancien}").status_code == 400
    assert client.get(f"/activer/{recent}").status_code == 200


def test_expiration_a_sept_jours(app):
    depart = datetime(2026, 1, 5, 9, 0, 0)
    jeton = generer(app, "ines@conges.local", depart)
    assert lire(app, "ines@conges.local")["jeton_expire_le"] == "2026-01-12T09:00:00"
    with app.app_context():
        db = get_db()
        assert compte_pour_jeton(db, jeton, depart + timedelta(days=7, seconds=-1))
        assert compte_pour_jeton(db, jeton, depart + timedelta(days=7)) is None
        with pytest.raises(RegleViolee, match="plus valide"):
            activer(db, jeton, SECRET, SECRET, depart + timedelta(days=8))
    assert lire(app, "ines@conges.local")["mot_de_passe_hash"] is None


def test_lien_expire_refuse_par_la_page(client, app):
    jeton = generer(app, "ines@conges.local", datetime.now() - timedelta(days=8))
    for reponse in (client.get(f"/activer/{jeton}"), choisir(client, jeton)):
        assert reponse.status_code == 400
        assert INVALIDE in reponse.get_data(as_text=True)


def test_compte_desactive_lien_invalide(client, app):
    jeton = generer(app, "ines@conges.local")
    with app.app_context():
        db = get_db()
        db.execute("UPDATE utilisateurs SET actif = 0 WHERE email = 'ines@conges.local'")
        db.commit()
    for reponse in (client.get(f"/activer/{jeton}"), choisir(client, jeton)):
        assert reponse.status_code == 400
        texte = reponse.get_data(as_text=True)
        assert INVALIDE in texte and "ines@conges.local" not in texte
    assert lire(app, "ines@conges.local")["mot_de_passe_hash"] is None


@pytest.mark.parametrize("methode", ["get", "post"])
def test_jeton_fantaisiste(client, methode):
    reponse = getattr(client, methode)("/activer/n-importe-quoi")
    assert reponse.status_code == 400
    texte = reponse.get_data(as_text=True)
    assert INVALIDE in texte and 'href="/connexion"' in texte
    assert 'name="confirmation"' not in texte and "@conges.local" not in texte


@pytest.mark.parametrize("nouveau, confirmation, message", [
    ("1234567", "1234567",
     "Le nouveau mot de passe doit contenir au moins 8 caractères."),
    ("secret-long-1", "secret-long-2",
     "La confirmation ne correspond pas au nouveau mot de passe."),
])
def test_saisie_refusee(client, app, nouveau, confirmation, message):
    jeton = generer(app, "ines@conges.local")
    reponse = choisir(client, jeton, nouveau, confirmation)
    assert reponse.status_code == 400
    texte = reponse.get_data(as_text=True)
    assert message in texte and 'name="confirmation"' in texte
    assert nouveau not in texte and confirmation not in texte
    assert lire(app, "ines@conges.local")["mot_de_passe_hash"] is None
    assert choisir(client, jeton).status_code == 302  # le lien reste utilisable


def test_reinitialisation_par_lien(admin, app):
    alice = lire(app, "alice@conges.local")
    reponse = admin.post(f"/admin/comptes/{alice['id']}/lien")
    assert reponse.status_code == 200
    page = reponse.get_data(as_text=True)
    assert "<h1>Modifier le compte de Alice</h1>" in page and CONSIGNE in html.unescape(page)
    jeton = jeton_affiche(page)
    # L'ancien mot de passe reste valable tant que le lien n'est pas utilisé.
    assert se_connecter(app, "alice@conges.local", "alice2026").status_code == 302
    assert choisir(app.test_client(), jeton).status_code == 302
    assert se_connecter(app, "alice@conges.local", "alice2026").status_code == 401
    assert se_connecter(app, "alice@conges.local", SECRET).status_code == 302


def test_activation_ferme_la_session_en_cours(admin, app):
    jeton = generer(app, "ines@conges.local")
    choisir(admin, jeton)
    assert admin.get("/admin").headers["Location"] == "/connexion"


def test_lien_compte_inconnu_404(admin):
    assert admin.post("/admin/comptes/999/lien").status_code == 404


@pytest.mark.parametrize("nom", ["Alice", "Marc"])
def test_lien_reserve_a_l_admin(client, app, nom):
    connecter(client, nom)
    ines = lire(app, "ines@conges.local")
    assert client.post(f"/admin/comptes/{ines['id']}/lien").status_code == 403
    assert lire(app, "ines@conges.local")["jeton_activation"] is None


def test_lien_sans_session(client, app):
    reponse = client.post("/admin/comptes/1/lien")
    assert reponse.headers["Location"] == "/connexion"
