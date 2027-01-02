"""Notifications par e-mail : nouvelle demande (managers) et décision (salarié)."""
import html
import sqlite3
from datetime import date, timedelta

import pytest

from app import create_app, notifications
from app.db import get_db
from app.emails import EnvoiImpossible, envoyer_email
from app.plateforme import creer_entreprise, inscrire_email
from tests.conftest import connecter, dans_entreprise, emails
from tests.test_emails import MIDI, configurer_smtp, en_panne, limiter

MARC = "marc@conges.local"
ALICE = "alice@conges.local"
SUJET_DEMANDE = "Nouvelle demande de congé à traiter"
TROIS_JOURS = "du 12/01/2027 au 14/01/2027 (3 jours)"


@pytest.fixture(autouse=True)
def aujourd_hui(app):
    app.config["AUJOURD_HUI"] = date(2027, 1, 4)


def client_de(app, nom):
    client = app.test_client()
    connecter(client, nom)
    return client


def demander(client, debut="2027-01-12", fin="2027-01-14", **champs):
    return client.post("/salarie/demandes", data={
        "type": "conges_payes", "date_debut": debut, "date_fin": fin, **champs},
        follow_redirects=True)


def decider(client, demande_id=1, decision="accepter", commentaire=""):
    return client.post(f"/demandes/{demande_id}/decider", data={
        "decision": decision, "commentaire": commentaire}, follow_redirects=True)


def texte(reponse):
    return html.unescape(reponse.get_data(as_text=True))


def executer(app, sql, parametres=(), entreprise_id=1):
    with dans_entreprise(app, entreprise_id) as db:
        resultat = [tuple(ligne) for ligne in db.execute(sql, parametres)]
        db.commit()
    return resultat


def ajouter_compte(app, email, role="manager", mot_de_passe_hash="x", actif=1,
                   notifications_=1, entreprise_id=1):
    executer(app, "INSERT INTO utilisateurs (nom, email, mot_de_passe_hash, role, actif,"
             " solde_conges_payes, solde_rtt, notifications) VALUES (?, ?, ?, ?, ?, 25, 10, ?)",
             (email, email, mot_de_passe_hash, role, actif, notifications_), entreprise_id)


def destinataires(app):
    return sorted(m["destinataire"] for m in emails(app))


# Nouvelle demande

def test_nouvelle_demande_previent_le_manager(app):
    demander(client_de(app, "Alice"))
    assert emails(app) == [{
        "destinataire": MARC, "sujet": SUJET_DEMANDE,
        "corps": f"Une demande d'absence {TROIS_JOURS} attend votre décision : "
                 "http://localhost/manager"}]


def test_seuls_les_managers_actifs_actives_et_abonnes_sont_prevenus(app):
    ajouter_compte(app, "nora@conges.local")
    ajouter_compte(app, "parti@conges.local", actif=0)
    ajouter_compte(app, "a-activer@conges.local", mot_de_passe_hash=None)
    ajouter_compte(app, "tranquille@conges.local", notifications_=0)
    ajouter_compte(app, "admin2@conges.local", role="admin")
    demander(client_de(app, "Alice"))
    assert destinataires(app) == [MARC, "nora@conges.local"]


def test_demande_refusee_par_les_regles_aucun_e_mail(app):
    reponse = demander(client_de(app, "Alice"), fin="2027-01-11")
    assert reponse.status_code == 400
    assert emails(app) == []


def test_lien_avec_url_publique(app):
    app.config["URL_PUBLIQUE"] = "https://pseudo.pythonanywhere.com"
    demander(client_de(app, "Alice"))
    decider(client_de(app, "Marc"))
    demande, decision = emails(app)
    assert demande["corps"].endswith(" : https://pseudo.pythonanywhere.com/manager")
    assert decision["corps"].endswith(" : https://pseudo.pythonanywhere.com/salarie")


# Décision

@pytest.mark.parametrize("decision, statut", [("accepter", "acceptée"), ("refuser", "refusée")])
def test_decision_previent_le_salarie(app, decision, statut):
    demander(client_de(app, "Alice"))
    emails(app).clear()
    decider(client_de(app, "Marc"), decision=decision)
    assert emails(app) == [{
        "destinataire": ALICE, "sujet": f"Votre demande de congé est {statut}",
        "corps": f"Votre demande d'absence {TROIS_JOURS} a été {statut}. "
                 "Détails : http://localhost/salarie"}]


@pytest.mark.parametrize("changement", [
    "notifications = 0", "mot_de_passe_hash = NULL"])
def test_decision_salarie_non_prevenu(app, changement):
    demander(client_de(app, "Alice"))
    emails(app).clear()
    marc = client_de(app, "Marc")
    executer(app, f"UPDATE utilisateurs SET {changement} WHERE email = ?", (ALICE,))
    assert "Demande acceptée." in texte(decider(marc))
    assert emails(app) == []


def test_demande_deja_traitee_pas_de_second_e_mail(app):
    demander(client_de(app, "Alice"))
    marc = client_de(app, "Marc")
    decider(marc)
    emails(app).clear()
    assert "déjà été traitée" in texte(decider(marc, decision="refuser"))
    assert emails(app) == []


# Contenu

@pytest.mark.parametrize("debut, fin, cases, attendu", [
    ("2027-01-12", "2027-01-14", {"debut_apres_midi": "1"},
     "du 12/01/2027 après-midi au 14/01/2027 (2,5 jours)"),
    ("2027-01-12", "2027-01-14", {"fin_matin": "1"},
     "du 12/01/2027 au 14/01/2027 matin (2,5 jours)"),
    ("2027-01-12", "2027-01-13", {"debut_apres_midi": "1", "fin_matin": "1"},
     "du 12/01/2027 après-midi au 13/01/2027 matin (1 jour)"),
    ("2027-01-12", "2027-01-13", {"fin_matin": "1"},
     "du 12/01/2027 au 13/01/2027 matin (1,5 jour)"),
    ("2027-01-12", "2027-01-12", {"fin_matin": "1"},
     "du 12/01/2027 au 12/01/2027 matin (0,5 jour)"),
])
def test_demi_journees(app, debut, fin, cases, attendu):
    demander(client_de(app, "Alice"), debut, fin, **cases)
    decider(client_de(app, "Marc"))
    demande, decision = emails(app)
    assert demande["corps"].startswith(f"Une demande d'absence {attendu} attend")
    assert decision["corps"].startswith(f"Votre demande d'absence {attendu} a été acceptée.")


@pytest.mark.parametrize("decision", ["accepter", "refuser"])
def test_aucun_texte_saisi_dans_les_notifications(app, decision):
    executer(app, "UPDATE utilisateurs SET nom = 'NOM-ZZQ' WHERE email IN (?, ?)",
             (ALICE, MARC))
    executer(app, "UPDATE parametres SET nom = 'ENTREPRISE-ZZQ'")
    executer(app, "UPDATE types_conge SET libelle = 'TYPE-ZZQ' WHERE code = 'conges_payes'")
    demander(client_de(app, "Alice"), motif="MOTIF-ZZQ")
    decider(client_de(app, "Marc"), decision=decision, commentaire="COMMENTAIRE-ZZQ")
    assert len(emails(app)) == 2
    for message in emails(app):
        assert "ZZQ" not in message["sujet"] + message["corps"]


# Échecs : l'action est enregistrée quand même

def test_panne_smtp_la_demande_et_la_decision_sont_enregistrees(app, monkeypatch, caplog):
    alice, marc = client_de(app, "Alice"), client_de(app, "Marc")
    configurer_smtp(app, monkeypatch, en_panne)
    page = texte(demander(alice))
    assert "Demande envoyée." in page and "n'a pas pu" not in page
    page = texte(decider(marc))
    assert "Demande acceptée." in page and "n'a pas pu" not in page
    assert executer(app, "SELECT statut FROM demandes") == [("acceptee",)]
    erreurs = [r.getMessage() for r in caplog.records if r.levelname == "ERROR"]
    assert len(erreurs) == 2
    assert all("Échec de l'envoi" in m or "Impossible de joindre" in m for m in erreurs)
    assert all("réseau coupé" in m for m in erreurs)


def test_un_envoi_en_echec_n_empeche_pas_les_suivants(app, monkeypatch):
    ajouter_compte(app, "nora@conges.local")
    essais = []

    def envoi(destinataire, *args):
        essais.append(destinataire)
        raise EnvoiImpossible("refusé")

    monkeypatch.setattr(notifications, "envoyer_email", envoi)
    demander(client_de(app, "Alice"))
    assert sorted(essais) == [MARC, "nora@conges.local"]


def test_erreur_imprevue_ne_bloque_pas_la_demande(app, monkeypatch, caplog):
    def envoi(*args):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(notifications, "envoyer_email", envoi)
    assert "Demande envoyée." in texte(demander(client_de(app, "Alice")))
    assert "database is locked" in caplog.text


def test_limite_atteinte_notification_ignoree_et_notee(app, caplog):
    alice = client_de(app, "Alice")
    limiter(app)
    app.config["MAIL_LIMITE_NOTIFICATION_DESTINATAIRE"] = 0
    assert "Demande envoyée." in texte(demander(alice))
    assert emails(app) == []
    (message,) = [r for r in caplog.records if "limite d'envoi atteinte" in r.getMessage()]
    assert message.levelname == "WARNING"


# Limites de la catégorie « notification »

def envoyer(app, categorie, destinataire=MARC, entreprise_id=1):
    with dans_entreprise(app, entreprise_id):
        envoyer_email(destinataire, "Objet", "Corps", categorie)


def refuse(app, categorie, destinataire=MARC, entreprise_id=1):
    with pytest.raises(EnvoiImpossible, match="limite d'envoi atteinte"):
        envoyer(app, categorie, destinataire, entreprise_id)


def test_limite_par_destinataire_configurable(app, tmp_path, monkeypatch):
    assert app.config["MAIL_LIMITE_NOTIFICATION_DESTINATAIRE"] == 20
    monkeypatch.setenv("MAIL_LIMITE_NOTIFICATION_DESTINATAIRE", "7")
    autre = create_app({"TESTING": True, "DOSSIER_DONNEES": str(tmp_path)})
    assert autre.config["MAIL_LIMITE_NOTIFICATION_DESTINATAIRE"] == 7


def test_vingt_notifications_par_heure_et_par_destinataire(app):
    limiter(app)
    for _ in range(20):
        envoyer(app, "notification")
    refuse(app, "notification")
    envoyer(app, "notification", "nora@conges.local")
    app.config["MAINTENANT"] = MIDI + timedelta(hours=1)
    envoyer(app, "notification")


def test_les_notifications_ne_bloquent_pas_les_liens_de_mot_de_passe(app):
    limiter(app)
    for _ in range(5):
        envoyer(app, "notification")
    for categorie in ("public", "admin", "public"):
        envoyer(app, categorie)
    refuse(app, "public")
    envoyer(app, "notification")  # et inversement


def test_quota_horaire_partage_avec_les_administrateurs_par_entreprise(app):
    with app.app_context():
        autre = creer_entreprise("Autre")
    limiter(app, heure=1)
    app.config["MAIL_LIMITE_ADMIN_HEURE"] = 3
    envoyer(app, "notification", "a@conges.local")
    envoyer(app, "admin", "b@conges.local")
    envoyer(app, "notification", "c@conges.local")
    refuse(app, "notification", "d@conges.local")
    refuse(app, "admin", "e@conges.local")
    envoyer(app, "notification", "f@conges.local", autre)
    envoyer(app, "public", "g@conges.local")  # la limite publique n'est pas touchée


def test_plafond_quotidien_pour_les_notifications(app):
    limiter(app)
    app.config["MAIL_LIMITE_JOUR"] = 1
    envoyer(app, "notification")
    refuse(app, "notification", "nora@conges.local")


# Isolation

def test_isolation_entre_entreprises(app):
    with app.app_context():
        autre = creer_entreprise("Autre")
        inscrire_email("chef@autre.local", autre)
    ajouter_compte(app, "chef@autre.local", entreprise_id=autre)
    demander(client_de(app, "Alice"))
    decider(client_de(app, "Marc"))
    assert destinataires(app) == [ALICE, MARC]


# Mon compte

CASE = '<input type="checkbox" name="notifications"'


def test_case_cochee_par_defaut_puis_decochee_et_recochee(app):
    marc = client_de(app, "Marc")
    page = texte(marc.get("/compte"))
    assert f"{CASE} checked>" in page
    assert "Recevoir les notifications par e-mail" in page

    page = texte(marc.post("/compte/notifications", data={}, follow_redirects=True))
    assert "Préférence enregistrée." in page and f"{CASE}>" in page
    demander(client_de(app, "Alice"))
    assert emails(app) == []

    page = texte(marc.post("/compte/notifications", data={"notifications": "on"},
                           follow_redirects=True))
    assert f"{CASE} checked>" in page
    demander(client_de(app, "Bruno"))
    assert destinataires(app) == [MARC]


def test_la_case_ne_change_que_son_propre_compte(app):
    client_de(app, "Marc").post("/compte/notifications", data={"id": "1"})
    assert executer(app, "SELECT email FROM utilisateurs WHERE notifications = 0") == [(MARC,)]


def test_preference_reservee_aux_connectes(client):
    reponse = client.post("/compte/notifications", data={})
    assert reponse.headers["Location"] == "/connexion"


# Base d'une version précédente

def test_ancienne_base_completee_au_demarrage(app, tmp_path):
    executer(app, "ALTER TABLE utilisateurs DROP COLUMN notifications")
    autre = create_app({"TESTING": True, "DOSSIER_DONNEES": str(tmp_path)})
    assert set(executer(autre, "SELECT notifications FROM utilisateurs")) == {(1,)}
    autre.config["AUJOURD_HUI"] = date(2027, 1, 4)
    demander(client_de(autre, "Alice"))
    assert destinataires(autre) == [MARC]
