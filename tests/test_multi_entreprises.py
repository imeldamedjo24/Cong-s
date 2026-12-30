"""Fondations multi-entreprises : plateforme, annuaire, session et liens."""
import os
import sqlite3

import pytest
from werkzeug.security import generate_password_hash

from app import create_app
from app.admin import creer_compte
from app.db import UTILISATEURS_INITIAUX, dossier_uploads, get_db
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
