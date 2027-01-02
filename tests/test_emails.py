"""Envoi des liens par e-mail et « Mot de passe oublié »."""
import csv
import html
import io
import re
import smtplib
import socket
import ssl
from datetime import datetime, timedelta
from urllib.parse import urlsplit

import pytest

from app import create_app
from app.activation import compte_pour_jeton
from app.db import get_db
from app.plateforme import get_plateforme
from app.emails import EnvoiImpossible, envoyer_email
from tests.conftest import (connecter, dans_entreprise, emails, fichier_csv, importer,
                            lien_recu)

REPONSE_OUBLI = ("Si un compte actif correspond à cette adresse, "
                 "un e-mail vient de lui être envoyé.")
ECHEC = ("L'e-mail n'a pas pu être envoyé à {} : l'envoi des e-mails ne fonctionne pas pour "
         "le moment. Réessayez plus tard ; si le problème continue, prévenez le responsable "
         "du site.")
SECRET = "mon-secret-2026"
CHLOE = fichier_csv("Chloé;chloe@conges.local;salarié;25;10")


@pytest.fixture
def admin(app):
    client = app.test_client()
    connecter(client, "Sophie")
    return client


def lire(app, email):
    with dans_entreprise(app):
        return dict(get_db().execute(
            "SELECT * FROM utilisateurs WHERE email = ?", (email,)).fetchone())


def texte(reponse):
    return html.unescape(reponse.get_data(as_text=True))


def envoyer_depuis_l_admin(app, admin, email, **options):
    return admin.post(f"/admin/comptes/{lire(app, email)['id']}/lien",
                      follow_redirects=True, **options)


def oublie(client, email, **options):
    return client.post("/mot-de-passe-oublie", data={"email": email}, **options)


def chemin(lien):
    return urlsplit(lien).path


def choisir(client, lien):
    return client.post(chemin(lien), data={
        "nouveau_mot_de_passe": SECRET, "confirmation": SECRET})


def test_invitation_envoyee_puis_activation_et_connexion(app, admin):
    importer(admin, CHLOE)
    (message,) = emails(app)
    assert message["destinataire"] == "chloe@conges.local"
    assert message["sujet"] == "Votre compte Congés"
    lien = lien_recu(app, "chloe@conges.local")
    assert message["corps"].startswith("Bonjour,\n")
    assert "Chloé" not in message["sujet"] + message["corps"]
    assert "un compte a été créé pour vous" in message["corps"]
    assert f"Choisissez votre mot de passe : {lien} (valable 7 jours)." in message["corps"]
    assert "Si vous n'attendiez pas ce message, ignorez-le." in message["corps"]

    employe = app.test_client()
    assert choisir(employe, lien).headers["Location"] == "/connexion"
    reponse = employe.post("/connexion", data={
        "email": "chloe@conges.local", "mot_de_passe": SECRET})
    assert reponse.headers["Location"] == "/salarie"


def test_l_admin_ne_voit_jamais_le_lien(app, admin):
    pages = [importer(admin, CHLOE)]
    pages.append(envoyer_depuis_l_admin(app, admin, "chloe@conges.local"))
    pages.append(envoyer_depuis_l_admin(app, admin, "alice@conges.local"))
    pages.append(admin.get("/admin"))
    assert len(emails(app)) == 3
    for message in emails(app):
        jeton = re.search(r"/activer/\d+/([\w-]+)", message["corps"])[1]
        for page in pages:
            assert jeton not in texte(page)
            assert "/activer/" not in texte(page)


def test_renvoyer_l_invitation_annule_l_ancienne(app, admin):
    page = texte(admin.get(f"/admin/comptes/{lire(app, 'ines@conges.local')['id']}"))
    assert "Renvoyer l'invitation" in page
    envoyer_depuis_l_admin(app, admin, "ines@conges.local")
    ancien = lien_recu(app, "ines@conges.local")
    page = envoyer_depuis_l_admin(app, admin, "ines@conges.local")
    assert "Invitation envoyée à ines@conges.local." in texte(page)
    recent = lien_recu(app, "ines@conges.local")
    assert app.test_client().get(chemin(ancien)).status_code == 400
    assert app.test_client().get(chemin(recent)).status_code == 200


@pytest.mark.parametrize("demandeur", ["admin", "employe"])
def test_reinitialisation_valable_une_heure(app, admin, demandeur):
    avant = datetime.now().replace(microsecond=0)
    if demandeur == "admin":
        envoyer_depuis_l_admin(app, admin, "alice@conges.local")
    else:
        oublie(app.test_client(), "alice@conges.local")
    apres = datetime.now()
    (message,) = emails(app)
    assert message["sujet"] == "Réinitialiser votre mot de passe Congés"
    assert "(valable 1 heure)." in message["corps"]
    assert message["corps"].startswith("Bonjour,\n")
    assert "Alice" not in message["sujet"] + message["corps"]
    assert "Si vous n'attendiez pas ce message, ignorez-le." in message["corps"]
    lien = lien_recu(app, "alice@conges.local")
    jeton = lien.rsplit("/", 1)[1]
    with dans_entreprise(app):
        db = get_db()
        assert compte_pour_jeton(db, jeton, avant + timedelta(minutes=59))
        assert compte_pour_jeton(db, jeton, apres + timedelta(hours=1)) is None
    assert choisir(app.test_client(), lien).status_code == 302


def test_page_connexion_propose_mot_de_passe_oublie(client):
    page = texte(client.get("/connexion"))
    assert 'href="/mot-de-passe-oublie"' in page and "Mot de passe oublié ?" in page
    formulaire = texte(client.get("/mot-de-passe-oublie"))
    assert 'type="email" name="email"' in formulaire
    assert "Recevoir un lien" in formulaire
    assert REPONSE_OUBLI not in formulaire


@pytest.mark.parametrize("email, destinataire", [
    ("alice@conges.local", "alice@conges.local"),
    ("  Alice@Conges.LOCAL ", "alice@conges.local"),
    ("ines@conges.local", "ines@conges.local"),  # pas encore activé
    ("inconnu@conges.local", None),
    ("bruno@conges.local", None),  # désactivé
    ("", None),
])
def test_oubli_meme_reponse_envoi_aux_seuls_comptes_actifs(app, client, email, destinataire):
    with dans_entreprise(app):
        db = get_db()
        db.execute("UPDATE utilisateurs SET actif = 0 WHERE email = 'bruno@conges.local'")
        db.commit()
    reponse = oublie(client, email)
    assert reponse.status_code == 200
    assert REPONSE_OUBLI in texte(reponse)
    assert [m["destinataire"] for m in emails(app)] == ([destinataire] if destinataire else [])


def test_url_publique_insensible_a_l_en_tete_host(app, admin):
    app.config["URL_PUBLIQUE"] = "https://pseudo.pythonanywhere.com/"
    oublie(app.test_client(), "alice@conges.local", headers={"Host": "pirate.example"})
    envoyer_depuis_l_admin(app, admin, "ines@conges.local")
    for email in ("alice@conges.local", "ines@conges.local"):
        assert lien_recu(app, email).startswith(
            "https://pseudo.pythonanywhere.com/activer/1/")
    assert "pirate.example" not in emails(app)[0]["corps"]


def test_changer_l_email_annule_le_lien_envoye_a_l_ancienne_adresse(app, admin):
    envoyer_depuis_l_admin(app, admin, "ines@conges.local")
    lien = lien_recu(app, "ines@conges.local")
    admin.post(f"/admin/comptes/{lire(app, 'ines@conges.local')['id']}", data={
        "nom": "Inès", "email": "ines@example.org", "role": "salarie",
        "solde_conges_payes": "25", "solde_rtt": "10", "actif": "on"})
    assert app.test_client().get(chemin(lien)).status_code == 400


def test_configuration_lue_dans_l_environnement(tmp_path, monkeypatch):
    base = {"TESTING": True, "DOSSIER_DONNEES": str(tmp_path)}
    for nom in ("MAIL_SERVEUR", "MAIL_PORT", "MAIL_UTILISATEUR", "MAIL_MOT_DE_PASSE",
                "MAIL_EXPEDITEUR", "URL_PUBLIQUE"):
        monkeypatch.delenv(nom, raising=False)
    config = create_app(base).config
    assert (config["MAIL_SERVEUR"], config["MAIL_PORT"]) == ("smtp.gmail.com", 587)
    assert config["MAIL_UTILISATEUR"] == config["URL_PUBLIQUE"] == ""
    monkeypatch.setenv("MAIL_UTILISATEUR", "appli@example.org")
    monkeypatch.setenv("MAIL_PORT", "2525")
    config = create_app(base).config
    assert config["MAIL_EXPEDITEUR"] == "Congés <appli@example.org>"
    assert config["MAIL_PORT"] == 2525


def test_mode_console(app, capsys):
    app.config["TESTING"] = False
    lien = "http://localhost/activer/" + "a" * 100
    with app.app_context():
        envoyer_email("chloe@conges.local", "Votre compte Congés", f"Lien : {lien}")
    sortie = capsys.readouterr().out
    for attendu in ("aucun envoi", "chloe@conges.local", "Votre compte Congés", lien):
        assert attendu in sortie


class FauxSMTP:
    journal = []

    def __init__(self, serveur, port, timeout):
        self.journal[:] = [("connexion", serveur, port, timeout)]

    def starttls(self, context):
        self.journal.append(("starttls", context.check_hostname))

    def login(self, utilisateur, mot_de_passe):
        self.journal.append(("login", utilisateur, mot_de_passe))

    def send_message(self, message):
        self.journal.append(("envoi", message))

    def quit(self):
        self.journal.append(("fin",))

    def close(self):
        pass


def configurer_smtp(app, monkeypatch, classe):
    app.config.update(TESTING=False, MAIL_UTILISATEUR="appli@example.org",
                      MAIL_MOT_DE_PASSE="secret-application",
                      MAIL_EXPEDITEUR="Congés <appli@example.org>")
    monkeypatch.setattr(smtplib, "SMTP", classe)


def test_envoi_smtp(app, monkeypatch):
    configurer_smtp(app, monkeypatch, FauxSMTP)
    with app.app_context():
        envoyer_email("chloe@conges.local", "Objet é", "Bonjour Chloé")
    connexion, tls, login, (_, message), fin = FauxSMTP.journal
    assert fin == ("fin",)
    assert connexion == ("connexion", "smtp.gmail.com", 587, 15)
    assert tls == ("starttls", True)  # le certificat du serveur est vérifié
    assert login == ("login", "appli@example.org", "secret-application")
    assert (message["To"], message["Subject"]) == ("chloe@conges.local", "Objet é")
    assert message["From"] == "Congés <appli@example.org>"
    assert message.get_content() == "Bonjour Chloé\n"


@pytest.mark.parametrize("erreur", [
    OSError("réseau coupé"), smtplib.SMTPAuthenticationError(535, b"refus")])
def test_erreur_smtp(app, monkeypatch, erreur):
    def en_panne(*args, **kwargs):
        raise erreur

    configurer_smtp(app, monkeypatch, en_panne)
    with app.app_context(), pytest.raises(EnvoiImpossible):
        envoyer_email("chloe@conges.local", "Objet", "Corps")


def en_panne(*args, **kwargs):
    raise OSError("réseau coupé")


class CoupureALIdentification(FauxSMTP):
    def login(self, utilisateur, mot_de_passe):
        raise smtplib.SMTPServerDisconnected("Connection unexpectedly closed")


class RefusDuCode(FauxSMTP):
    def login(self, utilisateur, mot_de_passe):
        raise smtplib.SMTPAuthenticationError(535, b"5.7.8 Username and Password not accepted")


class CertificatRefuse(FauxSMTP):
    def starttls(self, context):
        raise ssl.SSLCertVerificationError("certificate verify failed")


def injoignable(*args, **kwargs):
    raise socket.gaierror(11001, "getaddrinfo failed")


def trop_long(*args, **kwargs):
    raise TimeoutError("timed out")


@pytest.mark.parametrize("classe, mot_de_passe, attendu", [
    (CoupureALIdentification, "secret-application",
     "Gmail a coupé la connexion à l'identification : le mot de passe d'application n'est "
     "sans doute plus valable. Créez-en un nouveau et redéfinissez MAIL_MOT_DE_PASSE (un "
     "antivirus qui filtre les e-mails peut aussi en être la cause)."),
    (CoupureALIdentification, "",
     "MAIL_MOT_DE_PASSE est vide : définissez le mot de passe d'application dans le même "
     "terminal que le serveur (ou dans le fichier WSGI en ligne)."),
    (RefusDuCode, "secret-application",
     "Gmail refuse l'adresse ou le mot de passe d'application : vérifiez MAIL_UTILISATEUR, "
     "créez un nouveau mot de passe d'application et redéfinissez MAIL_MOT_DE_PASSE."),
    (CertificatRefuse, "secret-application",
     "Le certificat du serveur d'envoi n'a pas pu être vérifié : un antivirus ou un proxy "
     "intercepte peut-être la connexion."),
    (injoignable, "secret-application",
     "Impossible de joindre le serveur d'envoi (smtp.gmail.com:587) : vérifiez la connexion "
     "internet, MAIL_SERVEUR et MAIL_PORT, ou un pare-feu."),
    (trop_long, "secret-application",
     "Impossible de joindre le serveur d'envoi (smtp.gmail.com:587) : vérifiez la connexion "
     "internet, MAIL_SERVEUR et MAIL_PORT, ou un pare-feu."),
])
def test_diagnostic_clair_pour_le_responsable_du_site(app, monkeypatch, caplog, classe,
                                                      mot_de_passe, attendu):
    configurer_smtp(app, monkeypatch, classe)
    app.config["MAIL_MOT_DE_PASSE"] = mot_de_passe
    with app.app_context(), pytest.raises(EnvoiImpossible) as erreur:
        envoyer_email("chloe@conges.local", "Objet", "Corps")
    assert str(erreur.value).startswith(attendu)
    # Le détail technique reste à la fin, pour chercher plus loin si besoin.
    assert "(" in str(erreur.value).removeprefix(attendu)


def test_le_diagnostic_apparait_dans_le_journal_pas_sur_la_page(app, admin, monkeypatch,
                                                              caplog):
    configurer_smtp(app, monkeypatch, CoupureALIdentification)
    page = texte(importer(admin, CHLOE))
    assert "mot de passe d'application n'est sans doute plus valable" in caplog.text
    assert "MAIL_MOT_DE_PASSE" not in page and "mot de passe d'application" not in page
    assert "L'envoi des e-mails ne fonctionne pas pour le moment." in page


def test_echec_a_la_creation(app, admin, monkeypatch):
    configurer_smtp(app, monkeypatch, en_panne)
    page = texte(importer(admin, CHLOE))
    assert "L'envoi des e-mails ne fonctionne pas pour le moment." in page
    assert "1 compte créé, aucune invitation envoyée" in page
    compte = lire(app, "chloe@conges.local")
    assert (compte["jeton_activation"], compte["jeton_expire_le"]) == (None, None)


@pytest.mark.parametrize("email", ["ines@conges.local", "alice@conges.local"])
def test_echec_au_renvoi(app, admin, monkeypatch, email):
    configurer_smtp(app, monkeypatch, en_panne)
    page = texte(envoyer_depuis_l_admin(app, admin, email))
    assert ECHEC.format(email) in page
    assert lire(app, email)["jeton_activation"] is None


def test_echec_oubli_ne_revele_rien(app, client, monkeypatch, caplog):
    configurer_smtp(app, monkeypatch, en_panne)
    reponse = oublie(client, "alice@conges.local")
    assert reponse.status_code == 200
    assert REPONSE_OUBLI in texte(reponse) and "n'a pas pu" not in texte(reponse)
    assert "réseau coupé" in caplog.text and "/activer/" not in caplog.text
    assert lire(app, "alice@conges.local")["jeton_activation"] is None


class FermetureEnPanne(FauxSMTP):
    def quit(self):
        raise smtplib.SMTPResponseException(451, b"erreur a la fermeture")


def test_erreur_a_la_fermeture_apres_envoi_garde_le_lien(app, admin, monkeypatch):
    configurer_smtp(app, monkeypatch, FermetureEnPanne)
    page = texte(envoyer_depuis_l_admin(app, admin, "ines@conges.local"))
    assert "Invitation envoyée à ines@conges.local." in page
    assert lire(app, "ines@conges.local")["jeton_activation"] is not None


@pytest.mark.parametrize("destinataire", [
    "a@example.org\r\nBcc: b@example.org", "a@example.org\nb@example.org"])
def test_destinataire_avec_saut_de_ligne(app, monkeypatch, destinataire):
    configurer_smtp(app, monkeypatch, FauxSMTP)
    FauxSMTP.journal.clear()
    with app.app_context(), pytest.raises(EnvoiImpossible):
        envoyer_email(destinataire, "Objet", "Corps")
    assert FauxSMTP.journal == []


@pytest.mark.parametrize("email", [
    "a@example.org,b@example.org", "a@example.org; b@example.org", "<a@example.org>",
    "a b@example.org", "sans-arobase", "a@@example.org", "a@example.org\nb"])
def test_adresse_invalide_refusee_a_la_creation(app, admin, email):
    contenu = io.StringIO()
    csv.writer(contenu, delimiter=";").writerows([["Nom", "E-mail"], ["Chloé", email]])
    reponse = importer(admin, contenu.getvalue().encode())
    assert "Ligne 2 : Adresse e-mail invalide." in texte(reponse)
    assert emails(app) == []


def test_oubli_adresse_invalide_meme_reponse_sans_envoi(app, client):
    # Même une adresse invalide déjà enregistrée ne reçoit rien.
    with dans_entreprise(app):
        db = get_db()
        db.execute("UPDATE utilisateurs SET email = 'a@x.org,b@x.org'"
                   " WHERE email = 'alice@conges.local'")
        db.commit()
    reponse = oublie(client, "a@x.org,b@x.org")
    assert reponse.status_code == 200 and REPONSE_OUBLI in texte(reponse)
    assert emails(app) == []


@pytest.mark.parametrize("utilisateur, mot_de_passe, url, attendus", [
    ("", "", "", []),
    ("", "", "http://exemple.org", ["https://"]),
    ("appli@example.org", "code", "", ["URL_PUBLIQUE"]),
    ("appli@example.org", "code", "https://pseudo.pythonanywhere.com/", []),
    ("appli@example.org", "code", "http://localhost:5000", ["https://"]),
    ("appli@example.org", "  ", "https://pseudo.pythonanywhere.com/", ["MAIL_MOT_DE_PASSE"]),
])
def test_avertissements_de_configuration(tmp_path, caplog, utilisateur, mot_de_passe, url,
                                         attendus):
    config = create_app({
        "TESTING": True, "DOSSIER_DONNEES": str(tmp_path), "MAIL_UTILISATEUR": utilisateur,
        "MAIL_MOT_DE_PASSE": mot_de_passe, "URL_PUBLIQUE": url}).config
    assert config["URL_PUBLIQUE"] == url.rstrip("/")
    messages = [r.getMessage() for r in caplog.records if r.levelname == "WARNING"]
    assert len(messages) == len(attendus)
    for message, attendu in zip(messages, attendus):
        assert attendu in message


# Limites d'envoi : désactivées en test, sauf pour les tests qui les demandent.
MIDI = datetime(2027, 1, 12, 12, 0)


def limiter(app, heure=30, destinataire=3):
    app.config.update(MAIL_LIMITES_EN_TEST=True, MAINTENANT=MIDI,
                      MAIL_LIMITE_HEURE=heure, MAIL_LIMITE_DESTINATAIRE=destinataire)


def envoyer(app, destinataire="chloe@conges.local"):
    with app.app_context():
        envoyer_email(destinataire, "Objet", "Corps")


def refuse(app, destinataire="chloe@conges.local"):
    with pytest.raises(EnvoiImpossible, match="limite d'envoi atteinte"):
        envoyer(app, destinataire)


def envois_notes(app):
    with app.app_context():
        return [r["destinataire"] for r in get_plateforme().execute(
            "SELECT destinataire FROM envois ORDER BY rowid")]


def test_limites_par_defaut(app):
    assert app.config["MAIL_LIMITE_HEURE"] == 30
    assert app.config["MAIL_LIMITE_DESTINATAIRE"] == 3


def test_limite_par_destinataire_sur_une_heure_glissante(app):
    limiter(app, destinataire=2)
    envoyer(app)
    app.config["MAINTENANT"] = MIDI + timedelta(minutes=30)
    envoyer(app, " Chloe@Conges.local ")  # même boîte, écrite autrement
    refuse(app)
    envoyer(app, "autre@conges.local")
    assert len(emails(app)) == 3
    app.config["MAINTENANT"] = MIDI + timedelta(minutes=59)
    refuse(app)
    app.config["MAINTENANT"] = MIDI + timedelta(hours=1)  # le premier envoi ne compte plus
    envoyer(app)
    refuse(app)


def test_limite_globale(app):
    limiter(app, heure=2)
    envoyer(app, "a@conges.local")
    envoyer(app, "b@conges.local")
    refuse(app, "c@conges.local")
    assert len(emails(app)) == 2


def test_limite_en_mode_console(app, capsys):
    limiter(app, destinataire=1)
    app.config["TESTING"] = False
    envoyer(app)
    capsys.readouterr()
    refuse(app)
    assert capsys.readouterr().out == ""


def test_limite_atteinte_sans_contacter_le_serveur(app, monkeypatch):
    configurer_smtp(app, monkeypatch, FauxSMTP)
    limiter(app, destinataire=1)
    envoyer(app)
    FauxSMTP.journal.clear()
    refuse(app)
    assert FauxSMTP.journal == []


def test_un_envoi_en_echec_ne_compte_pas(app, monkeypatch):
    configurer_smtp(app, monkeypatch, en_panne)
    limiter(app, destinataire=1)
    with pytest.raises(EnvoiImpossible, match="réseau coupé"):
        envoyer(app)
    assert envois_notes(app) == []


def test_les_envois_de_plus_d_un_jour_sont_purges(app):
    limiter(app)
    envoyer(app, "ancien@conges.local")
    app.config["MAINTENANT"] = MIDI + timedelta(hours=25)
    envoyer(app, "recent@conges.local")
    assert envois_notes(app) == ["recent@conges.local"]


def test_limite_atteinte_le_lien_precedent_reste_valable(app, client):
    limiter(app, destinataire=1)
    oublie(client, "alice@conges.local")
    lien = lien_recu(app, "alice@conges.local")
    reponse = oublie(client, "alice@conges.local")
    assert REPONSE_OUBLI in texte(reponse)
    assert len(emails(app)) == 1
    assert client.get(chemin(lien)).status_code == 200


def test_plateforme_sans_table_des_envois_completee_au_demarrage(app, tmp_path):
    with app.app_context(), get_plateforme() as plateforme:
        plateforme.execute("DROP TABLE envois")
    autre = create_app({"TESTING": True, "DOSSIER_DONNEES": str(tmp_path)})
    assert envois_notes(autre) == []


def test_nosniff_sur_toutes_les_reponses(client):
    for url in ("/connexion", "/static/style.css", "/page-inconnue", "/"):
        assert client.get(url).headers["X-Content-Type-Options"] == "nosniff"


TROP_D_ENVOIS = "Trop d'e-mails envoyés en peu de temps : réessayez plus tard."


def test_limite_atteinte_message_clair_a_la_creation_et_au_renvoi(app, admin):
    limiter(app)
    app.config["MAIL_LIMITE_ADMIN_HEURE"] = 0
    pages = [texte(importer(admin, CHLOE)),
             texte(envoyer_depuis_l_admin(app, admin, "alice@conges.local"))]
    for page in pages:
        assert TROP_D_ENVOIS in page
        assert "ne fonctionne pas pour le moment" not in page


def test_limite_atteinte_oubli_reste_neutre(app, client):
    limiter(app, heure=0)
    page = texte(oublie(client, "alice@conges.local"))
    assert REPONSE_OUBLI in page and TROP_D_ENVOIS not in page


# Limite propre aux envois déclenchés par un administrateur connecté.
def envoyer_admin(app, destinataire):
    with dans_entreprise(app):
        envoyer_email(destinataire, "Objet", "Corps", "admin")


def test_limite_admin_par_defaut(app):
    assert app.config["MAIL_LIMITE_ADMIN_HEURE"] == 200


def test_limite_admin_distincte_de_la_limite_publique(app):
    limiter(app, heure=2)
    app.config["MAIL_LIMITE_ADMIN_HEURE"] = 3
    envoyer(app, "a@conges.local")
    envoyer(app, "b@conges.local")
    refuse(app, "c@conges.local")  # limite publique atteinte
    for adresse in ("d@conges.local", "e@conges.local", "f@conges.local"):
        envoyer_admin(app, adresse)  # la limite admin n'est pas touchée
    with pytest.raises(EnvoiImpossible, match="limite d'envoi atteinte"):
        envoyer_admin(app, "g@conges.local")
    assert len(emails(app)) == 5


def test_envois_admin_ne_bloquent_pas_les_pages_publiques(app):
    limiter(app, heure=1)
    app.config["MAIL_LIMITE_ADMIN_HEURE"] = 5
    for adresse in ("a@conges.local", "b@conges.local", "c@conges.local"):
        envoyer_admin(app, adresse)
    envoyer(app, "d@conges.local")
    refuse(app, "e@conges.local")


def test_limite_par_destinataire_commune_aux_deux_categories(app):
    limiter(app, destinataire=2)
    envoyer(app)
    envoyer_admin(app, "chloe@conges.local")
    with pytest.raises(EnvoiImpossible, match="limite d'envoi atteinte"):
        envoyer_admin(app, "chloe@conges.local")
    refuse(app)


def test_boutons_de_la_fiche_utilisent_la_limite_admin(app, admin):
    limiter(app, heure=0)
    app.config["MAIL_LIMITE_ADMIN_HEURE"] = 1
    page = texte(envoyer_depuis_l_admin(app, admin, "alice@conges.local"))
    assert "Lien de réinitialisation envoyé à alice@conges.local." in page
    page = texte(envoyer_depuis_l_admin(app, admin, "ines@conges.local"))
    assert TROP_D_ENVOIS in page


def test_plateforme_sans_colonne_categorie_completee_au_demarrage(app, tmp_path):
    with app.app_context(), get_plateforme() as plateforme:
        plateforme.execute("DROP TABLE envois")
        plateforme.execute("CREATE TABLE envois (destinataire TEXT NOT NULL,"
                           " moment TEXT NOT NULL)")
        plateforme.execute("INSERT INTO envois VALUES ('ancien@conges.local', ?)",
                           (MIDI.isoformat(),))
    autre = create_app({"TESTING": True, "DOSSIER_DONNEES": str(tmp_path)})
    with autre.app_context():
        lignes = [tuple(r) for r in get_plateforme().execute(
            "SELECT destinataire, categorie FROM envois")]
    assert lignes == [("ancien@conges.local", "public")]
    limiter(autre, heure=1)
    refuse(autre, "autre@conges.local")  # l'ancien envoi compte comme public


# Plafond quotidien de tout le site (quota gratuit de Gmail, environ 500 par jour).
def test_plafond_quotidien_par_defaut(app):
    assert app.config["MAIL_LIMITE_JOUR"] == 450


def test_plafond_quotidien_bloque_envois_publics_et_admin(app):
    limiter(app, heure=100, destinataire=100)
    app.config.update(MAIL_LIMITE_ADMIN_HEURE=100, MAIL_LIMITE_JOUR=3)
    envoyer(app, "a@conges.local")
    app.config["MAINTENANT"] = MIDI + timedelta(hours=5)  # hors de la fenêtre d'une heure
    envoyer_admin(app, "b@conges.local")
    app.config["MAINTENANT"] = MIDI + timedelta(hours=10)
    envoyer(app, "c@conges.local")
    app.config["MAINTENANT"] = MIDI + timedelta(hours=23)
    refuse(app, "d@conges.local")
    with pytest.raises(EnvoiImpossible, match="limite d'envoi atteinte"):
        envoyer_admin(app, "e@conges.local")
    app.config["MAINTENANT"] = MIDI + timedelta(hours=24)  # le premier ne compte plus
    envoyer(app, "d@conges.local")
    assert len(emails(app)) == 4


def test_plafond_quotidien_compte_les_anciens_envois(app):
    limiter(app)
    app.config["MAIL_LIMITE_JOUR"] = 1
    with app.app_context(), get_plateforme() as plateforme:
        plateforme.execute("INSERT INTO envois (destinataire, moment) VALUES (?, ?)",
                           ("ancien@conges.local", (MIDI - timedelta(hours=20)).isoformat()))
    refuse(app, "nouveau@conges.local")


def test_purge_garde_24_heures_d_historique(app):
    limiter(app)
    envoyer(app, "a@conges.local")
    app.config["MAINTENANT"] = MIDI + timedelta(hours=23, minutes=59)
    envoyer(app, "b@conges.local")
    assert envois_notes(app) == ["a@conges.local", "b@conges.local"]


def test_limites_horaires_inchangees_sous_le_plafond_quotidien(app):
    limiter(app, heure=1)
    app.config.update(MAIL_LIMITE_ADMIN_HEURE=1, MAIL_LIMITE_JOUR=450)
    envoyer(app, "a@conges.local")
    refuse(app, "b@conges.local")            # 30/h public (ici 1)
    envoyer_admin(app, "c@conges.local")
    with pytest.raises(EnvoiImpossible):     # 200/h par entreprise (ici 1)
        envoyer_admin(app, "d@conges.local")
