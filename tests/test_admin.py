import sqlite3
from datetime import date
from html.parser import HTMLParser

import pytest

from app import create_app
from app.admin import creer_compte, modifier_compte
from app.db import get_db
from app.regles import RegleViolee
from tests.conftest import connecter, dans_entreprise

REFUS_SOI = "Vous ne pouvez pas désactiver votre compte ni changer votre propre rôle."
REFUS_SOLDES = ("Les soldes doivent être des nombres positifs, "
                "par demi-journées (ex. 12,5).")


REFUS_PLAFOND = "Les soldes ne peuvent pas dépasser 365 jours."


def lire(app, email):
    with dans_entreprise(app):
        ligne = get_db().execute(
            "SELECT * FROM utilisateurs WHERE email = ?", (email,)
        ).fetchone()
        return dict(ligne) if ligne else None


def identifiant(app, nom):
    return lire(app, f"{nom.lower()}@conges.local")["id"]


def nouveau(**champs):
    donnees = {
        "nom": "Chloé", "email": "chloe@conges.local", "role": "salarie",
        "solde_conges_payes": "25", "solde_rtt": "10",
    }
    donnees.update(champs)
    return donnees


def fiche(app, qui, /, **champs):
    """Formulaire d'édition prérempli ; `actif=False` décoche la case."""
    compte = lire(app, f"{qui.lower()}@conges.local")
    donnees = {
        "nom": compte["nom"], "email": compte["email"], "role": compte["role"],
        "solde_conges_payes": str(compte["solde_conges_payes"]),
        "solde_rtt": str(compte["solde_rtt"]), "actif": "on",
    }
    donnees.update(champs)
    if donnees["actif"] is False:
        del donnees["actif"]
    return donnees


def modifier(client, app, qui, /, **champs):
    return client.post(f"/admin/comptes/{identifiant(app, qui)}",
                       data=fiche(app, qui, **champs))


def se_connecter(app, email, mot_de_passe):
    return app.test_client().post(
        "/connexion", data={"email": email, "mot_de_passe": mot_de_passe})


@pytest.fixture
def admin(app):
    client = app.test_client()
    connecter(client, "Sophie")
    return client


def test_compte_de_demo_sophie(app):
    sophie = lire(app, "sophie@conges.local")
    assert (sophie["nom"], sophie["role"], sophie["actif"]) == ("Sophie", "admin", 1)
    assert (sophie["solde_conges_payes"], sophie["solde_rtt"]) == (0, 0)


def test_admin_arrive_sur_la_gestion_des_comptes(client):
    assert connecter(client, "Sophie").headers["Location"] == "/admin"
    assert client.get("/admin").status_code == 200


def test_liste_des_comptes(admin):
    texte = admin.get("/admin").get_data(as_text=True)
    assert "<h1>Gestion des comptes</h1>" in texte
    for attendu in ("alice@conges.local", "marc@conges.local", "Salarié", "Manager",
                    "Administrateur", "CP 25 j", "RTT 10 j", "—", "Actif", "Modifier",
                    "Créer un compte"):
        assert attendu in texte
    assert "Désactivé" not in texte


@pytest.mark.parametrize("nom", ["Alice", "Marc"])
@pytest.mark.parametrize("methode, url", [
    ("get", "/admin"), ("post", "/admin/comptes"),
    ("get", "/admin/comptes/1"), ("post", "/admin/comptes/1"),
])
def test_autres_roles_403(client, app, nom, methode, url):
    connecter(client, nom)
    assert getattr(client, methode)(url, data=nouveau()).status_code == 403
    assert lire(app, "chloe@conges.local") is None


def test_admin_sans_session_redirige_connexion(client):
    assert client.get("/admin").headers["Location"] == "/connexion"


@pytest.mark.parametrize("url", ["/salarie", "/manager"])
def test_admin_sans_pages_de_conges(admin, url):
    assert admin.get(url).status_code == 403


def test_creation_de_compte(admin, app):
    reponse = admin.post("/admin/comptes", data=nouveau(
        nom="  Chloé  ", email=" Chloe@Conges.local ", solde_conges_payes="12,5"))
    assert reponse.headers["Location"] == "/admin"
    assert "Compte créé." in admin.get("/admin").get_data(as_text=True)
    compte = lire(app, "chloe@conges.local")
    assert (compte["nom"], compte["solde_conges_payes"], compte["actif"]) == ("Chloé", 12.5, 1)
    assert compte["mot_de_passe_hash"] is None


def test_formulaires_sans_champ_mot_de_passe(admin, app):
    assert 'type="password"' not in admin.get("/admin").get_data(as_text=True)
    page = admin.get(f"/admin/comptes/{identifiant(app, 'Alice')}").get_data(as_text=True)
    assert 'type="password"' not in page
    assert "Envoyer un lien de réinitialisation" in page


def test_formulaire_creation_soldes_par_defaut(admin):
    texte = admin.get("/admin").get_data(as_text=True)
    assert 'name="solde_conges_payes" value="25"' in texte
    assert 'name="solde_rtt" value="10"' in texte


@pytest.mark.parametrize("champs, message", [
    ({"nom": "   "}, "Le nom est obligatoire."),
    ({"email": "  "}, "L&#39;e-mail est obligatoire."),
    ({"email": "ALICE@conges.local "}, "Cet e-mail est déjà utilisé."),
    ({"role": "patron"}, "Rôle inconnu."),
    ({"solde_conges_payes": "-1"}, REFUS_SOLDES),
    ({"solde_conges_payes": "2,3"}, REFUS_SOLDES),
    ({"solde_rtt": "beaucoup"}, REFUS_SOLDES),
    ({"solde_rtt": ""}, REFUS_SOLDES),
    ({"solde_rtt": "nan"}, REFUS_SOLDES),
    ({"solde_rtt": "inf"}, REFUS_SOLDES),
    ({"solde_rtt": "1000000"}, REFUS_PLAFOND),
    ({"solde_conges_payes": "365,5"}, REFUS_PLAFOND),
])
def test_creation_refusee(admin, app, champs, message):
    reponse = admin.post("/admin/comptes", data=nouveau(**champs))
    assert reponse.status_code == 400
    assert message in reponse.get_data(as_text=True)
    assert lire(app, "chloe@conges.local") is None


def test_creation_refusee_garde_la_saisie(admin):
    texte = admin.post("/admin/comptes", data=nouveau(
        nom="", role="manager", solde_rtt="7,5",
    )).get_data(as_text=True)
    assert 'value="chloe@conges.local"' in texte
    assert 'value="7,5"' in texte
    assert '<option value="manager" selected>' in texte


def test_page_de_modification(admin, app):
    texte = admin.get(f"/admin/comptes/{identifiant(app, 'Alice')}").get_data(as_text=True)
    assert "<h1>Modifier le compte de Alice</h1>" in texte
    assert 'value="alice@conges.local"' in texte
    assert 'name="actif" checked' in texte
    assert "Retour à la liste" in texte


@pytest.mark.parametrize("methode", ["get", "post"])
def test_compte_inconnu_404(admin, methode):
    assert getattr(admin, methode)("/admin/comptes/999", data=nouveau()).status_code == 404


def test_soldes_modifies_visibles_cote_salarie(admin, app):
    reponse = modifier(admin, app, "Alice", solde_conges_payes="12,5", solde_rtt="3.5")
    assert reponse.headers["Location"] == "/admin"
    assert "Compte modifié." in admin.get("/admin").get_data(as_text=True)
    salarie = app.test_client()
    connecter(salarie, "Alice")
    texte = salarie.get("/salarie").get_data(as_text=True)
    assert "12,5 j" in texte and "3,5 j" in texte


def test_modification_garde_le_mot_de_passe(admin, app):
    avant = lire(app, "alice@conges.local")["mot_de_passe_hash"]
    modifier(admin, app, "Alice", nom="Alicia", nouveau_mot_de_passe="ignoré-2026")
    apres = lire(app, "alice@conges.local")
    assert (apres["nom"], apres["mot_de_passe_hash"]) == ("Alicia", avant)


@pytest.mark.parametrize("champs, message", [
    ({"nom": ""}, "Le nom est obligatoire."),
    ({"email": "Bruno@conges.local"}, "Cet e-mail est déjà utilisé."),
    ({"role": "patron"}, "Rôle inconnu."),
    ({"solde_rtt": "0,25"}, REFUS_SOLDES),
])
def test_modification_refusee_sans_changement(admin, app, champs, message):
    avant = lire(app, "alice@conges.local")
    reponse = modifier(admin, app, "Alice", **champs)
    assert reponse.status_code == 400
    assert message in reponse.get_data(as_text=True)
    assert lire(app, "alice@conges.local") == avant


def test_desactivation_refuse_la_connexion(admin, app):
    modifier(admin, app, "Alice", actif=False)
    assert lire(app, "alice@conges.local")["actif"] == 0
    assert "Désactivé" in admin.get("/admin").get_data(as_text=True)
    reponse = se_connecter(app, "alice@conges.local", "alice2026")
    assert reponse.status_code == 401
    assert "E-mail ou mot de passe incorrect." in reponse.get_data(as_text=True)


def test_session_ouverte_d_un_compte_desactive(admin, app):
    salarie = app.test_client()
    connecter(salarie, "Alice")
    modifier(admin, app, "Alice", actif=False)
    assert salarie.get("/salarie").headers["Location"] == "/connexion"
    with salarie.session_transaction() as session:
        assert "utilisateur_id" not in session
    assert salarie.get("/connexion").status_code == 200


def test_reactivation(admin, app):
    modifier(admin, app, "Alice", actif=False)
    modifier(admin, app, "Alice")
    assert se_connecter(app, "alice@conges.local", "alice2026").status_code == 302


@pytest.mark.parametrize("champs", [{"actif": False}, {"role": "salarie"}])
def test_admin_ne_peut_pas_se_retirer_ses_droits(admin, app, champs):
    avant = lire(app, "sophie@conges.local")
    reponse = modifier(admin, app, "Sophie", nom="Autre", **champs)
    assert reponse.status_code == 400
    assert REFUS_SOI in reponse.get_data(as_text=True)
    assert lire(app, "sophie@conges.local") == avant


def test_admin_peut_changer_son_nom(admin, app):
    assert modifier(admin, app, "Sophie", nom="Sophie M.").status_code == 302
    assert lire(app, "sophie@conges.local")["nom"] == "Sophie M."


def test_fonctions_de_donnees(app):
    with dans_entreprise(app):
        db = get_db()
        cle = creer_compte(db, "Dan", "dan@conges.local", "manager", 0, 0)
        modifier_compte(db, cle, 0, "Dan", "DAN@conges.local", "admin", 1.5, 0, True)
        assert db.execute(
            "SELECT role FROM utilisateurs WHERE id = ?", (cle,)).fetchone()[0] == "admin"
        with pytest.raises(RegleViolee, match="votre compte"):
            modifier_compte(db, cle, cle, "Dan", "dan@conges.local", "admin", 0, 0, False)


def test_base_sans_colonne_actif_refusee(tmp_path):
    config = {"TESTING": True, "DOSSIER_DONNEES": str(tmp_path)}
    create_app(config)
    chemin = tmp_path / "entreprises" / "1" / "conges.db"
    connexion = sqlite3.connect(chemin)
    connexion.execute("ALTER TABLE utilisateurs DROP COLUMN actif")
    connexion.close()
    with pytest.raises(RuntimeError, match="ancienne version"):
        create_app(config)


def test_erreur_de_creation_visible_en_haut_de_page(admin):
    texte = admin.post("/admin/comptes", data=nouveau(nom="")).get_data(as_text=True)
    haut = texte.split("</h1>")[1].split("<ul")[0]
    assert "Le nom est obligatoire." in haut
    assert texte.count("Le nom est obligatoire.") == 2


def champs_du_formulaire(client, app, qui):
    """Ce que le navigateur renverrait depuis la page d'édition telle qu'elle s'affiche."""
    page = client.get(f"/admin/comptes/{identifiant(app, qui)}").get_data(as_text=True)
    lecteur = LecteurFormulaire()
    lecteur.feed(page)
    return lecteur.champs


class LecteurFormulaire(HTMLParser):
    def __init__(self):
        super().__init__()
        self.champs, self.select = {}, None

    def handle_starttag(self, balise, attributs):
        a = dict(attributs)
        if balise == "input" and (a.get("type") != "checkbox" or "checked" in a):
            self.champs[a["name"]] = a.get("value", "on" if a["type"] == "checkbox" else "")
        elif balise == "select":
            self.select = a["name"]
        elif balise == "option" and "selected" in a:
            self.champs[self.select] = a["value"]


def debiter_alice(app, jours):
    """Comme une acceptation survenue pendant que le formulaire est ouvert."""
    with dans_entreprise(app):
        db = get_db()
        db.execute("UPDATE utilisateurs SET solde_conges_payes = solde_conges_payes - ?"
                   " WHERE email = 'alice@conges.local'", (jours,))
        db.commit()


def test_solde_non_touche_n_ecrase_pas_un_debit(admin, app):
    formulaire = champs_du_formulaire(admin, app, "Alice")
    app.config["AUJOURD_HUI"] = date(2026, 1, 5)
    salarie, manager = app.test_client(), app.test_client()
    connecter(salarie, "Alice")
    salarie.post("/salarie/demandes", data={
        "type": "conges_payes", "date_debut": "2026-01-12",
        "date_fin": "2026-01-16", "motif": ""})
    connecter(manager, "Marc")
    manager.post("/demandes/1/decider", data={"decision": "accepter"})
    formulaire["nom"] = "Alicia"
    admin.post(f"/admin/comptes/{identifiant(app, 'Alice')}", data=formulaire)
    alice = lire(app, "alice@conges.local")
    assert (alice["nom"], alice["solde_conges_payes"], alice["solde_rtt"]) == ("Alicia", 20, 10)


def test_solde_modifie_est_ecrit(admin, app):
    formulaire = champs_du_formulaire(admin, app, "Alice")
    debiter_alice(app, 5)
    formulaire["solde_rtt"] = "3,5"
    admin.post(f"/admin/comptes/{identifiant(app, 'Alice')}", data=formulaire)
    alice = lire(app, "alice@conges.local")
    assert (alice["solde_conges_payes"], alice["solde_rtt"]) == (20, 3.5)


def test_solde_initial_conserve_apres_une_erreur(admin, app):
    formulaire = champs_du_formulaire(admin, app, "Alice")
    debiter_alice(app, 5)
    formulaire["nom"] = ""
    page = admin.post(f"/admin/comptes/{identifiant(app, 'Alice')}", data=formulaire)
    lecteur = LecteurFormulaire()
    lecteur.feed(page.get_data(as_text=True))
    lecteur.champs["nom"] = "Alicia"
    admin.post(f"/admin/comptes/{identifiant(app, 'Alice')}", data=lecteur.champs)
    assert lire(app, "alice@conges.local")["solde_conges_payes"] == 20


@pytest.mark.parametrize("url", ["/admin/comptes", "/admin/comptes/1"])
def test_nom_nettoye_et_limite(app, client, url):
    connecter(client, "Sophie")
    champs = {"email": "nouveau@conges.local", "role": "salarie",
              "solde_conges_payes": "25", "solde_rtt": "10", "actif": "on"}
    reponse = client.post(url, data={**champs, "nom": "x" * 101})
    assert reponse.status_code == 400
    assert "Le nom ne doit pas dépasser 100 caractères." in reponse.get_data(as_text=True)
    assert client.post(url, data={**champs, "nom": " Jean \r\n\t Dupont "}).status_code == 302
    with dans_entreprise(app) as db:
        ligne = db.execute("SELECT nom FROM utilisateurs WHERE email = ?",
                           (champs["email"],)).fetchone()
    assert ligne["nom"] == "Jean Dupont"
