"""Fondations multi-entreprises : plateforme, annuaire, session et liens."""
import os
import sqlite3

import pytest
from werkzeug.security import generate_password_hash

from app import create_app
from app.admin import creer_compte
from app.db import UTILISATEURS_INITIAUX, dossier_uploads, get_db, utiliser_entreprise
from app.plateforme import (creer_entreprise, entreprise_de_l_email, get_entreprise,
                            get_plateforme, inscrire_email)
from app.regles import RegleViolee
from tests.conftest import connecter, dans_entreprise, emails, lien_recu

DEJA_PRIS = "Cet e-mail est déjà utilisé."


@pytest.fixture
def admin(app):
    client = app.test_client()
    connecter(client, "Sophie")
    return client


def autre_entreprise(app, email="zoe@autre.example"):
    """Crée l'entreprise n° 2 avec un compte salarié à l'adresse donnée."""
    with app.app_context():
        entreprise_id = creer_entreprise("Autre")
        db = get_db()
        db.execute("INSERT INTO utilisateurs (nom, email, role, solde_conges_payes,"
                   " solde_rtt) VALUES ('Zoé', ?, 'salarie', 25, 10)", (email,))
        db.commit()
        inscrire_email(email, entreprise_id)
    return entreprise_id


def annuaire(app):
    with app.app_context():
        return {ligne["email"]: ligne["entreprise_id"]
                for ligne in get_plateforme().execute("SELECT * FROM annuaire")}


def desactiver_entreprise(app, entreprise_id):
    with app.app_context():
        with get_plateforme() as plateforme:
            plateforme.execute("UPDATE entreprises SET actif = 0 WHERE id = ?",
                               (entreprise_id,))


def test_demo_creee_avec_ses_huit_e_mails(app, tmp_path):
    with app.app_context():
        assert get_entreprise(1)["nom"] == "Démo"
    assert annuaire(app) == {ligne[1]: 1 for ligne in UTILISATEURS_INITIAUX}
    assert len(annuaire(app)) == 8
    assert (tmp_path / "plateforme.db").exists()
    assert (tmp_path / "entreprises" / "1" / "conges.db").exists()
    assert (tmp_path / "entreprises" / "1" / "uploads").is_dir()


def test_redemarrage_ne_recree_pas_la_demo(app, tmp_path):
    create_app({"TESTING": True, "DOSSIER_DONNEES": str(tmp_path)})
    with app.app_context():
        assert get_plateforme().execute("SELECT COUNT(*) FROM entreprises").fetchone()[0] == 1


def test_connexion_met_l_entreprise_en_session(client):
    connecter(client, "Alice")
    with client.session_transaction() as session:
        assert session["entreprise_id"] == 1
        assert session["utilisateur_id"] == 1


@pytest.mark.parametrize("contenu", [
    {"utilisateur_id": 1},                       # session d'avant le multi-entreprises
    {"utilisateur_id": 1, "entreprise_id": 99},  # entreprise inexistante
])
def test_session_sans_entreprise_valide_retour_connexion(client, contenu):
    with client.session_transaction() as session:
        session.update(contenu)
    assert client.get("/salarie").headers["Location"] == "/connexion"


def test_entreprise_desactivee_deconnecte_et_refuse_la_connexion(app, client):
    connecter(client, "Alice")
    desactiver_entreprise(app, 1)
    assert client.get("/salarie").headers["Location"] == "/connexion"
    with client.session_transaction() as session:
        assert "utilisateur_id" not in session
    assert connecter(client, "Alice").status_code == 401


def test_get_db_sans_entreprise_courante(app):
    with app.app_context(), pytest.raises(RuntimeError, match="Aucune entreprise courante"):
        get_db()


def test_ancienne_installation_refusee(tmp_path):
    sqlite3.connect(tmp_path / "conges.db").close()
    with pytest.raises(RuntimeError, match="ancienne version"):
        create_app({"TESTING": True, "DOSSIER_DONNEES": str(tmp_path)})


def test_connexion_dans_une_autre_entreprise(app, client):
    entreprise_id = autre_entreprise(app)
    with dans_entreprise(app, entreprise_id) as db:
        db.execute("UPDATE utilisateurs SET mot_de_passe_hash = ?",
                   (generate_password_hash("zoe-2026-secret"),))
        db.commit()
    reponse = client.post("/connexion", data={"email": "Zoe@Autre.example",
                                              "mot_de_passe": "zoe-2026-secret"})
    assert reponse.headers["Location"] == "/salarie"
    with client.session_transaction() as session:
        assert session["entreprise_id"] == entreprise_id
    assert "Zoé" in client.get("/salarie").get_data(as_text=True)


def test_e_mail_d_une_autre_entreprise_refuse_a_la_creation(app, admin):
    autre_entreprise(app)
    reponse = admin.post("/admin/comptes", data={
        "nom": "Zoé", "email": " ZOE@autre.example ", "role": "salarie",
        "solde_conges_payes": "25", "solde_rtt": "10"})
    assert reponse.status_code == 400
    assert DEJA_PRIS in reponse.get_data(as_text=True)
    with dans_entreprise(app) as db:
        assert db.execute("SELECT 1 FROM utilisateurs WHERE email = 'zoe@autre.example'"
                          ).fetchone() is None
    assert annuaire(app)["zoe@autre.example"] == 2
    assert emails(app) == []


def test_e_mail_d_une_autre_entreprise_refuse_a_la_modification(app, admin):
    autre_entreprise(app)
    reponse = admin.post("/admin/comptes/1", data={
        "nom": "Alice", "email": "zoe@autre.example", "role": "salarie",
        "solde_conges_payes": "25", "solde_rtt": "10", "actif": "on"})
    assert reponse.status_code == 400
    assert DEJA_PRIS in reponse.get_data(as_text=True)
    assert annuaire(app)["alice@conges.local"] == 1
    assert annuaire(app)["zoe@autre.example"] == 2


def test_creation_et_changement_d_e_mail_tiennent_l_annuaire(app, admin):
    admin.post("/admin/comptes", data={
        "nom": "Chloé", "email": "chloe@conges.local", "role": "salarie",
        "solde_conges_payes": "25", "solde_rtt": "10"})
    assert annuaire(app)["chloe@conges.local"] == 1
    admin.post("/admin/comptes/1", data={
        "nom": "Alice", "email": "alice@example.org", "role": "salarie",
        "solde_conges_payes": "25", "solde_rtt": "10", "actif": "on"})
    assert "alice@conges.local" not in annuaire(app)
    assert annuaire(app)["alice@example.org"] == 1
    assert connecter(app.test_client(), "Alice").status_code == 401
    reponse = app.test_client().post("/connexion", data={
        "email": "alice@example.org", "mot_de_passe": "alice2026"})
    assert reponse.headers["Location"] == "/salarie"


def test_echec_de_la_base_libere_l_adresse(app):
    class DbCassee:
        def __init__(self, vraie):
            self.vraie = vraie

        def execute(self, sql, *args):
            if sql.startswith("INSERT"):
                raise sqlite3.OperationalError("panne")
            return self.vraie.execute(sql, *args)

        def __getattr__(self, nom):
            return getattr(self.vraie, nom)

        def __enter__(self):
            return self.vraie.__enter__()

        def __exit__(self, *details):
            return self.vraie.__exit__(*details)

    with dans_entreprise(app) as db:
        with pytest.raises(sqlite3.OperationalError):
            creer_compte(DbCassee(db), "Chloé", "chloe@conges.local", "salarie", 25, 10)
        assert entreprise_de_l_email("chloe@conges.local") is None
        # Une adresse prise ailleurs est refusée avant d'écrire dans la base.
        inscrire_email("pris@ailleurs.example", 1)
        with pytest.raises(RegleViolee, match=DEJA_PRIS):
            inscrire_email(" PRIS@ailleurs.example", 2)


def test_lien_d_activation_contient_le_numero_d_entreprise(app, admin):
    admin.post("/admin/comptes/5/lien")  # Inès
    lien = lien_recu(app, "ines@conges.local")
    assert lien.startswith("http://localhost/activer/1/")


def test_lien_avec_une_entreprise_inconnue_ou_desactivee(app, admin):
    admin.post("/admin/comptes/5/lien")
    chemin = lien_recu(app, "ines@conges.local").removeprefix("http://localhost")
    jeton = chemin.rsplit("/", 1)[1]
    for url in (f"/activer/99/{jeton}", f"/activer/2/{jeton}"):
        reponse = app.test_client().get(url)
        assert reponse.status_code == 400
        assert reponse.headers["Cache-Control"] == "no-store"
    autre_entreprise(app)  # n° 2 existe, mais le jeton n'est pas dans sa base
    assert app.test_client().get(f"/activer/2/{jeton}").status_code == 400
    desactiver_entreprise(app, 1)
    assert app.test_client().get(chemin).status_code == 400


def test_justificatif_dans_le_dossier_de_l_entreprise(app, tmp_path):
    with dans_entreprise(app):
        assert dossier_uploads() == os.path.join(str(tmp_path), "entreprises", "1", "uploads")


# --- Retours de revue ---------------------------------------------------------

def test_dossier_d_entreprise_existant_saute_et_garde_intact(app, tmp_path):
    dossier = tmp_path / "entreprises" / "2"
    dossier.mkdir()
    (dossier / "a-garder.txt").write_text("important")
    with app.app_context():
        assert creer_entreprise("Autre") == 3  # le numéro 2 est abandonné
        assert get_entreprise(2) is None
        assert get_plateforme().execute("SELECT COUNT(*) FROM entreprises").fetchone()[0] == 2
    assert (dossier / "a-garder.txt").read_text() == "important"
    assert sorted(p.name for p in dossier.iterdir()) == ["a-garder.txt"]


def test_plateforme_perdue_avec_des_entreprises_refusee(app, tmp_path):
    (tmp_path / "plateforme.db").unlink()
    base = tmp_path / "entreprises" / "1" / "conges.db"
    contenu = base.read_bytes()
    with pytest.raises(RuntimeError) as erreur:
        create_app({"TESTING": True, "DOSSIER_DONNEES": str(tmp_path)})
    assert str(erreur.value) == (
        "Le fichier plateforme.db est introuvable alors que des données d'entreprises "
        "existent dans instance/entreprises/ : restaurez-le (ne supprimez pas le dossier).")
    assert base.read_bytes() == contenu
    assert sorted(p.name for p in (tmp_path / "entreprises").iterdir()) == ["1"]


def test_base_d_entreprise_absente_au_demarrage(app, tmp_path):
    autre_entreprise(app)
    (tmp_path / "entreprises" / "2" / "conges.db").unlink()
    with pytest.raises(RuntimeError, match="base de l'entreprise n° 2 est introuvable"):
        create_app({"TESTING": True, "DOSSIER_DONNEES": str(tmp_path)})
    assert not (tmp_path / "entreprises" / "2" / "conges.db").exists()


@pytest.mark.parametrize("methode", ["get", "post"])
@pytest.mark.parametrize("numero", ["99999999999999999999", "9223372036854775808", "0"])
def test_numero_d_entreprise_hors_limites(client, methode, numero):
    reponse = getattr(client, methode)(f"/activer/{numero}/x")
    assert reponse.status_code == 400
    assert reponse.headers["Cache-Control"] == "no-store"


def test_get_entreprise_hors_limites(app):
    with app.app_context():
        for numero in (0, -1, 2**63, 10**20):
            assert get_entreprise(numero) is None


ENORME = "99999999999999999999"


@pytest.mark.parametrize("qui, methode, url", [
    ("Alice", "post", f"/demandes/{ENORME}/annuler"),
    ("Marc", "post", f"/demandes/{ENORME}/decider"),
    ("Sophie", "get", f"/admin/comptes/{ENORME}"),
    ("Sophie", "post", f"/admin/comptes/{ENORME}"),
    ("Sophie", "post", f"/admin/comptes/{ENORME}/lien"),
    ("Alice", "get", f"/justificatifs/{ENORME}"),
    ("Marc", "get", "/justificatifs/9223372036854775808"),
])
def test_numero_enorme_dans_l_adresse_404(client, qui, methode, url):
    connecter(client, qui)
    assert getattr(client, methode)(url).status_code == 404


def test_retirer_email_ne_touche_que_son_entreprise(app):
    from app.plateforme import retirer_email
    autre_entreprise(app)
    with app.app_context():
        retirer_email("zoe@autre.example", 1)
        assert entreprise_de_l_email("zoe@autre.example") == 2
        retirer_email(" Zoe@Autre.example", 2)
        assert entreprise_de_l_email("zoe@autre.example") is None


def test_get_db_ne_cree_pas_une_base_absente(app, tmp_path):
    (tmp_path / "entreprises" / "42").mkdir()
    with app.app_context():
        utiliser_entreprise(42)
        with pytest.raises(sqlite3.OperationalError):
            get_db().execute("SELECT 1")
    assert list((tmp_path / "entreprises" / "42").iterdir()) == []


def test_avertissement_cle_secrete_par_defaut(tmp_path, caplog, monkeypatch):
    monkeypatch.delenv("SECRET_KEY", raising=False)
    create_app({"DOSSIER_DONNEES": str(tmp_path), "MAIL_UTILISATEUR": ""})
    assert any("clé secrète par défaut" in r.getMessage() for r in caplog.records
               if r.levelname == "WARNING")
    caplog.clear()
    create_app({"DOSSIER_DONNEES": str(tmp_path), "MAIL_UTILISATEUR": "",
                "SECRET_KEY": "une-vraie-cle"})
    assert not any("clé secrète" in r.getMessage() for r in caplog.records)


@pytest.mark.parametrize("valeur", ["0", "false", "non", " NON "])
def test_demo_desactivee_par_l_environnement(tmp_path, monkeypatch, valeur):
    monkeypatch.setenv("CREER_DEMO", valeur)
    config = {"TESTING": True, "DOSSIER_DONNEES": str(tmp_path)}
    app = create_app(config)
    with app.app_context():
        assert get_plateforme().execute("SELECT COUNT(*) FROM entreprises").fetchone()[0] == 0
    assert annuaire(app) == {}
    assert not (tmp_path / "entreprises").exists()
    client = app.test_client()
    assert client.get("/connexion").status_code == 200
    reponse = client.post("/inscription", data={
        "entreprise": "Première", "nom": "Ana", "email": "ana@premiere.example"})
    assert reponse.status_code == 200
    assert annuaire(create_app(config)) == {"ana@premiere.example": 1}


def test_demo_activee_par_defaut(tmp_path, monkeypatch):
    monkeypatch.delenv("CREER_DEMO", raising=False)
    app = create_app({"TESTING": True, "DOSSIER_DONNEES": str(tmp_path)})
    assert len(annuaire(app)) == 8
