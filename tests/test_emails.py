"""Envoi des liens par e-mail et « Mot de passe oublié »."""
import html
import re
import smtplib
from datetime import datetime, timedelta

import pytest

from app import create_app
from app.activation import compte_pour_jeton
from app.db import get_db
from app.emails import EnvoiImpossible, envoyer_email
from tests.conftest import connecter, emails, lien_recu

REPONSE_OUBLI = ("Si un compte actif correspond à cette adresse, "
                 "un e-mail vient de lui être envoyé.")
ECHEC = ("L'e-mail n'a pas pu être envoyé à {}. "
         "Vérifiez la configuration de l'envoi des e-mails, puis réessayez.")
SECRET = "mon-secret-2026"
CHLOE = {"nom": "Chloé", "email": "chloe@conges.local", "role": "salarie",
         "solde_conges_payes": "25", "solde_rtt": "10"}


@pytest.fixture
def admin(app):
    client = app.test_client()
    connecter(client, "Sophie")
    return client


def lire(app, email):
    with app.app_context():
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
    return "/activer/" + lien.rsplit("/", 1)[1]


def choisir(client, lien):
    return client.post(chemin(lien), data={
        "nouveau_mot_de_passe": SECRET, "confirmation": SECRET})


def test_invitation_envoyee_puis_activation_et_connexion(app, admin):
    admin.post("/admin/comptes", data=CHLOE)
    (message,) = emails(app)
    assert message["destinataire"] == "chloe@conges.local"
    assert message["sujet"] == "Votre compte Congés"
    lien = lien_recu(app, "chloe@conges.local")
    assert message["corps"].startswith("Bonjour Chloé,")
    assert "un compte a été créé pour vous" in message["corps"]
    assert f"Choisissez votre mot de passe : {lien} (valable 7 jours)." in message["corps"]
    assert "Si vous n'attendiez pas ce message, ignorez-le." in message["corps"]

    employe = app.test_client()
    assert choisir(employe, lien).headers["Location"] == "/connexion"
    reponse = employe.post("/connexion", data={
        "email": "chloe@conges.local", "mot_de_passe": SECRET})
    assert reponse.headers["Location"] == "/salarie"


def test_l_admin_ne_voit_jamais_le_lien(app, admin):
    pages = [admin.post("/admin/comptes", data=CHLOE, follow_redirects=True)]
    pages.append(envoyer_depuis_l_admin(app, admin, "chloe@conges.local"))
    pages.append(envoyer_depuis_l_admin(app, admin, "alice@conges.local"))
    pages.append(admin.get("/admin"))
    assert len(emails(app)) == 3
    for message in emails(app):
        jeton = re.search(r"/activer/([\w-]+)", message["corps"])[1]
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
    assert "Si vous n'attendiez pas ce message, ignorez-le." in message["corps"]
    lien = lien_recu(app, "alice@conges.local")
    jeton = lien.rsplit("/", 1)[1]
    with app.app_context():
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
    with app.app_context():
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
            "https://pseudo.pythonanywhere.com/activer/")
    assert "pirate.example" not in emails(app)[0]["corps"]


def test_changer_l_email_annule_le_lien_envoye_a_l_ancienne_adresse(app, admin):
    envoyer_depuis_l_admin(app, admin, "ines@conges.local")
    lien = lien_recu(app, "ines@conges.local")
    admin.post(f"/admin/comptes/{lire(app, 'ines@conges.local')['id']}", data={
        "nom": "Inès", "email": "ines@example.org", "role": "salarie",
        "solde_conges_payes": "25", "solde_rtt": "10", "actif": "on"})
    assert app.test_client().get(chemin(lien)).status_code == 400


def test_configuration_lue_dans_l_environnement(tmp_path, monkeypatch):
    base = {"TESTING": True, "DATABASE": str(tmp_path / "t.db"),
            "UPLOAD_FOLDER": str(tmp_path / "u")}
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


def test_echec_a_la_creation(app, admin, monkeypatch):
    configurer_smtp(app, monkeypatch, en_panne)
    page = texte(admin.post("/admin/comptes", data=CHLOE, follow_redirects=True))
    assert ECHEC.format("chloe@conges.local") in page
    assert "Une invitation a été envoyée" not in page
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
    reponse = admin.post("/admin/comptes", data={**CHLOE, "email": email})
    assert reponse.status_code == 400
    assert "Adresse e-mail invalide." in texte(reponse)
    assert emails(app) == []


def test_oubli_adresse_invalide_meme_reponse_sans_envoi(app, client):
    # Même une adresse invalide déjà enregistrée ne reçoit rien.
    with app.app_context():
        db = get_db()
        db.execute("UPDATE utilisateurs SET email = 'a@x.org,b@x.org'"
                   " WHERE email = 'alice@conges.local'")
        db.commit()
    reponse = oublie(client, "a@x.org,b@x.org")
    assert reponse.status_code == 200 and REPONSE_OUBLI in texte(reponse)
    assert emails(app) == []


@pytest.mark.parametrize("utilisateur, url, attendus", [
    ("", "", []),
    ("", "http://exemple.org", ["https://"]),
    ("appli@example.org", "", ["URL_PUBLIQUE"]),
    ("appli@example.org", "https://pseudo.pythonanywhere.com/", []),
    ("appli@example.org", "http://localhost:5000", ["https://"]),
])
def test_avertissements_de_configuration(tmp_path, caplog, utilisateur, url, attendus):
    config = create_app({
        "TESTING": True, "DATABASE": str(tmp_path / "t.db"),
        "UPLOAD_FOLDER": str(tmp_path / "u"),
        "MAIL_UTILISATEUR": utilisateur, "URL_PUBLIQUE": url}).config
    assert config["URL_PUBLIQUE"] == url.rstrip("/")
    messages = [r.getMessage() for r in caplog.records if r.levelname == "WARNING"]
    assert len(messages) == len(attendus)
    for message, attendu in zip(messages, attendus):
        assert attendu in message
