"""Inscription libre d'une entreprise : /inscription."""
import html
from datetime import datetime, timedelta

import pytest

from app.db import UTILISATEURS_INITIAUX
from app.emails import EnvoiImpossible
from app.plateforme import get_entreprise, get_plateforme, supprimer_entreprise
from tests.conftest import connecter, dans_entreprise, emails, lien_recu

SAISIE = {"entreprise": "Boulangerie Martin", "nom": "Paul Martin",
          "email": "paul@martin.example"}
TROP_D_ENVOIS = "Trop d'e-mails envoyés en peu de temps : réessayez dans une heure."
DEJA_PRIS = ("Cet e-mail est déjà utilisé. Connectez-vous ou utilisez "
             "« Mot de passe oublié ? ».")


def inscrire(client, **champs):
    return client.post("/inscription", data={**SAISIE, **champs})


def texte(reponse):
    """La page en texte, avec les apostrophes et guillemets non échappés."""
    return html.unescape(reponse.get_data(as_text=True))


def etat(app, tmp_path):
    """Numéros d'entreprises, dossiers et adresses de l'annuaire."""
    with app.app_context():
        plateforme = get_plateforme()
        ids = [r[0] for r in plateforme.execute("SELECT id FROM entreprises ORDER BY id")]
        adresses = {r["email"]: r["entreprise_id"]
                    for r in plateforme.execute("SELECT * FROM annuaire")}
    return ids, sorted(p.name for p in (tmp_path / "entreprises").iterdir()), adresses


def test_page_et_lien_depuis_la_connexion(client):
    assert 'href="/inscription"' in texte(client.get("/connexion"))
    page = texte(client.get("/inscription"))
    for attendu in ("Créer l'espace de mon entreprise", 'name="entreprise"', 'name="nom"',
                    'name="email"', "Créer l'espace</button>", "Déjà un compte ?"):
        assert attendu in page


def test_parcours_complet(app, client):
    reponse = inscrire(client, entreprise="  Boulangerie Martin ", email=" Paul@Martin.example ")
    assert reponse.status_code == 200
    assert ("Votre espace « Boulangerie Martin » est créé. Un e-mail vient d'être envoyé à "
            "paul@martin.example pour choisir votre mot de passe.") in texte(reponse)
    assert "<form" not in texte(reponse)
    assert [m["sujet"] for m in emails(app)] == ["Votre compte Congés"]
    assert "7 jours" in emails(app)[0]["corps"]
    # Aucun texte libre dans l'e-mail : ni le nom, ni celui de l'entreprise.
    contenu = emails(app)[0]["sujet"] + emails(app)[0]["corps"]
    assert emails(app)[0]["corps"].startswith("Bonjour,\n")
    assert "Paul" not in contenu and "Boulangerie" not in contenu
    with dans_entreprise(app, 2) as db:
        comptes = [dict(c) for c in db.execute("SELECT * FROM utilisateurs")]
        assert db.execute("SELECT COUNT(*) FROM demandes").fetchone()[0] == 0
    assert len(comptes) == 1
    admin = comptes[0]
    assert (admin["nom"], admin["email"], admin["role"]) == (
        "Paul Martin", "paul@martin.example", "admin")
    assert admin["mot_de_passe_hash"] is None
    assert (admin["solde_conges_payes"], admin["solde_rtt"]) == (0, 0)

    lien = lien_recu(app, "paul@martin.example")
    assert "/activer/2/" in lien
    client.post(lien, data={"nouveau_mot_de_passe": "pain-frais-2026",
                            "confirmation": "pain-frais-2026"})
    reponse = client.post("/connexion", data={"email": "paul@martin.example",
                                              "mot_de_passe": "pain-frais-2026"})
    assert reponse.headers["Location"] == "/admin"
    # La nouvelle entreprise ne voit aucune donnée de la démo.
    page = texte(client.get("/admin"))
    assert "Paul Martin" in page
    for nom, adresse, *_ in UTILISATEURS_INITIAUX:
        assert nom not in page and adresse not in page
    assert client.get("/admin/comptes/2").status_code == 404
    # La démo n'a pas bougé.
    with dans_entreprise(app) as db:
        assert db.execute("SELECT COUNT(*) FROM utilisateurs").fetchone()[0] == 8


@pytest.mark.parametrize("email", ["alice@conges.local", " ALICE@conges.local "])
def test_e_mail_deja_pris_rien_n_est_cree(app, client, tmp_path, email):
    avant = etat(app, tmp_path)
    reponse = inscrire(client, email=email)
    assert reponse.status_code == 400
    assert DEJA_PRIS in texte(reponse)
    assert 'value="Boulangerie Martin"' in texte(reponse)
    assert etat(app, tmp_path) == avant
    assert emails(app) == []


@pytest.mark.parametrize("champs, message", [
    ({"entreprise": "  "}, "Le nom de l'entreprise est obligatoire."),
    ({"entreprise": "x" * 101}, "Le nom de l'entreprise ne doit pas dépasser 100 caractères."),
    ({"nom": " "}, "Le nom est obligatoire."),
    ({"email": ""}, "L'e-mail est obligatoire."),
    ({"email": "pas-une-adresse"}, "Adresse e-mail invalide."),
    ({"email": "a@b.example,c@d.example"}, "Adresse e-mail invalide."),
    ({"nom": "x" * 101}, "Le nom ne doit pas dépasser 100 caractères."),
    # Les champs sont vérifiés dans l'ordre du formulaire.
    ({"entreprise": "", "nom": "", "email": ""}, "Le nom de l'entreprise est obligatoire."),
    ({"nom": "", "email": ""}, "Le nom est obligatoire."),
])
def test_champs_invalides(app, client, tmp_path, champs, message):
    avant = etat(app, tmp_path)
    reponse = inscrire(client, **champs)
    assert reponse.status_code == 400
    page = texte(reponse)
    assert message in page
    for champ, valeur in {**SAISIE, **champs}.items():
        assert f'name="{champ}" value="{valeur}"' in page
    assert etat(app, tmp_path) == avant
    assert emails(app) == []


def test_nom_d_entreprise_de_100_caracteres_accepte(client):
    assert inscrire(client, entreprise="x" * 100).status_code == 200


def test_course_sur_l_e_mail_supprime_l_entreprise(app, client, tmp_path, monkeypatch):
    avant = etat(app, tmp_path)
    # L'adresse paraît libre au moment de la vérification, mais elle est prise ensuite.
    monkeypatch.setattr("app.routes.entreprise_de_l_email", lambda email: None)
    reponse = inscrire(client, email="alice@conges.local")
    assert reponse.status_code == 400
    assert DEJA_PRIS in texte(reponse)
    assert etat(app, tmp_path) == avant
    assert emails(app) == []


def test_panne_pendant_la_creation_supprime_l_entreprise(app, client, tmp_path, monkeypatch):
    def panne(email, entreprise_id):
        raise OSError("disque plein")

    avant = etat(app, tmp_path)
    monkeypatch.setattr("app.routes.inscrire_email", panne)
    with pytest.raises(OSError):
        inscrire(client)
    assert etat(app, tmp_path) == avant


def test_dossier_orphelin_ne_bloque_pas_les_inscriptions(app, client, tmp_path):
    for numero in ("2", "3"):
        orphelin = tmp_path / "entreprises" / numero
        orphelin.mkdir()
        (orphelin / "a-garder.txt").write_text("important")
    assert inscrire(client).status_code == 200
    ids, _, adresses = etat(app, tmp_path)
    assert ids == [1, 4]
    assert adresses["paul@martin.example"] == 4
    for numero in ("2", "3"):
        orphelin = tmp_path / "entreprises" / numero
        assert sorted(p.name for p in orphelin.iterdir()) == ["a-garder.txt"]


def test_supprimer_entreprise_inconnue_ne_touche_a_rien(app, tmp_path):
    orphelin = tmp_path / "entreprises" / "2"
    orphelin.mkdir()
    with app.app_context():
        supprimer_entreprise(2)
        assert get_entreprise(1) is not None
    assert orphelin.is_dir()


def test_echec_d_envoi_garde_l_espace(app, client, tmp_path, monkeypatch):
    def echec(*args):
        raise EnvoiImpossible("serveur injoignable")

    with monkeypatch.context() as contexte:
        contexte.setattr("app.emails.envoyer_email", echec)
        reponse = inscrire(client)
    assert reponse.status_code == 200
    page = texte(reponse)
    assert ("L'e-mail n'a pas pu être envoyé à paul@martin.example. Utilisez "
            "« Mot de passe oublié ? » pour recevoir un nouveau lien.") in page
    assert 'class="erreur"' in page
    assert "est créé" not in page
    assert 'href="/mot-de-passe-oublie"' in page
    assert etat(app, tmp_path)[2]["paul@martin.example"] == 2
    client.post("/mot-de-passe-oublie", data={"email": "paul@martin.example"})
    assert "/activer/2/" in lien_recu(app, "paul@martin.example")


def test_espaces_du_nom_d_entreprise_reduits(app, client):
    assert inscrire(client, entreprise=" Boulangerie \t\n  Martin ").status_code == 200
    with app.app_context():
        assert get_entreprise(2)["nom"] == "Boulangerie Martin"


def test_nom_d_entreprise_echappe_sur_la_confirmation(client):
    page = inscrire(client, entreprise="<script>alert(1)</script>").get_data(as_text=True)
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page
    assert "<script>" not in page


def test_inscription_en_etant_connecte_a_la_demo(app, client):
    connecter(client, "Sophie")
    assert inscrire(client).status_code == 200
    with client.session_transaction() as session:
        assert session["entreprise_id"] == 1
    with dans_entreprise(app, 2) as db:
        comptes = [(c["email"], c["role"]) for c in db.execute("SELECT * FROM utilisateurs")]
    assert comptes == [("paul@martin.example", "admin")]
    with dans_entreprise(app) as db:
        assert db.execute("SELECT COUNT(*) FROM utilisateurs").fetchone()[0] == 8


def test_espaces_et_sauts_de_ligne_du_nom_reduits(app, client):
    assert inscrire(client, nom=" Paul \r\n\t Martin ").status_code == 200
    with dans_entreprise(app, 2) as db:
        assert db.execute("SELECT nom FROM utilisateurs").fetchone()[0] == "Paul Martin"


# Inscriptions abandonnées : l'administrateur n'a jamais choisi son mot de passe.

def modifier_admin(app, affectation, *valeurs):
    with dans_entreprise(app, 2) as db, db:
        db.execute(f"UPDATE utilisateurs SET {affectation}", valeurs)


def vieillir(app, jours):
    """Fait comme si l'entreprise n° 2 avait été créée il y a `jours` jours."""
    cree_le = (datetime.now() - timedelta(days=jours)).isoformat(timespec="seconds")
    with app.app_context(), get_plateforme() as plateforme:
        plateforme.execute("UPDATE entreprises SET cree_le = ? WHERE id = 2", (cree_le,))


@pytest.mark.parametrize("expiration, age", [
    ("2000-01-01T00:00:00", 0),  # lien expiré
    (None, 8),                   # jamais de lien, et l'espace a plus de 7 jours
])
def test_inscription_abandonnee_l_adresse_redevient_libre(app, client, tmp_path,
                                                          expiration, age):
    inscrire(client)
    jeton = None if expiration is None else "empreinte"
    modifier_admin(app, "jeton_activation = ?, jeton_expire_le = ?", jeton, expiration)
    vieillir(app, age)
    reponse = inscrire(client, entreprise="Nouvelle", email=" PAUL@martin.example")
    assert reponse.status_code == 200
    assert "est créé" in texte(reponse)
    ids, dossiers, adresses = etat(app, tmp_path)
    assert (ids, dossiers) == ([1, 3], ["1", "3"])
    assert adresses["paul@martin.example"] == 3


@pytest.mark.parametrize("affectation", [
    None,                                                    # lien encore valable
    "mot_de_passe_hash = 'x', jeton_expire_le = NULL",       # compte activé
    "role = 'salarie', jeton_expire_le = NULL",              # pas un administrateur
])
def test_espace_non_abandonne_conserve(app, client, tmp_path, affectation):
    inscrire(client)
    if affectation:
        modifier_admin(app, affectation)
    vieillir(app, 8)
    avant = etat(app, tmp_path)
    reponse = inscrire(client, entreprise="Nouvelle")
    assert reponse.status_code == 400
    assert DEJA_PRIS in texte(reponse)
    assert etat(app, tmp_path) == avant


@pytest.mark.parametrize("age", [0, 6])
def test_espace_recent_sans_lien_conserve(app, client, tmp_path, age):
    # Pendant un double envoi du formulaire, le premier administrateur n'a pas encore de lien.
    inscrire(client)
    modifier_admin(app, "jeton_activation = NULL, jeton_expire_le = NULL")
    vieillir(app, age)
    avant = etat(app, tmp_path)
    assert inscrire(client).status_code == 400
    assert etat(app, tmp_path) == avant


def test_espace_avec_d_autres_comptes_conserve(app, client, tmp_path):
    inscrire(client)
    modifier_admin(app, "jeton_expire_le = NULL")
    with dans_entreprise(app, 2) as db, db:
        db.execute("INSERT INTO utilisateurs (nom, email, role, solde_conges_payes, solde_rtt)"
                   " VALUES ('Zoé', 'zoe@martin.example', 'salarie', 25, 10)")
    vieillir(app, 8)
    avant = etat(app, tmp_path)
    assert inscrire(client).status_code == 400
    assert etat(app, tmp_path) == avant


def test_espace_desactive_conserve(app, client, tmp_path):
    inscrire(client)
    modifier_admin(app, "jeton_expire_le = NULL")
    with app.app_context(), get_plateforme() as plateforme:
        plateforme.execute("UPDATE entreprises SET actif = 0 WHERE id = 2")
    vieillir(app, 8)
    avant = etat(app, tmp_path)
    assert inscrire(client).status_code == 400
    assert etat(app, tmp_path) == avant


def test_formulaire_invalide_ne_supprime_rien(app, client, tmp_path):
    inscrire(client)
    modifier_admin(app, "jeton_expire_le = NULL")
    vieillir(app, 8)
    avant = etat(app, tmp_path)
    assert inscrire(client, entreprise="").status_code == 400
    assert etat(app, tmp_path) == avant


def test_limite_d_envoi_atteinte_ne_cree_rien(app, client, tmp_path):
    """Limite atteinte : on refuse avant de créer l'espace (ni base, ni dossier, ni adresse)."""
    app.config.update(MAIL_LIMITES_EN_TEST=True, MAIL_LIMITE_HEURE=0)
    avant = etat(app, tmp_path)
    reponse = inscrire(client)
    assert reponse.status_code == 400
    page = texte(reponse)
    assert TROP_D_ENVOIS in page
    assert "n'a pas pu" not in page
    assert emails(app) == []
    assert etat(app, tmp_path) == avant
