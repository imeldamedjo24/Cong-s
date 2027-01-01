"""Paramètres de l'entreprise : nom, soldes par défaut, zone, logo et fermetures."""
import html
import io
import re
from datetime import date

import pytest

from app.db import dossier_entreprise
from app.demandes import jours_non_travailles
from app.plateforme import creer_entreprise, get_entreprise, supprimer_entreprise
from app.regles import RegleViolee, jours_feries, jours_ouvres, verifier_dates
from tests.conftest import connecter, dans_entreprise, fichier_csv, importer

PNG = b"\x89PNG\r\n\x1a\n" + b"image"
JPG = b"\xff\xd8\xff" + b"image"
MEGA = 1024 * 1024
URL = "/admin/parametres"
ROUTES_POST = [URL, URL + "/logo", URL + "/logo/supprimer", URL + "/fermetures",
               URL + "/fermetures/1/supprimer"]


def texte(reponse):
    return html.unescape(reponse.get_data(as_text=True))


def enregistrer(client, **champs):
    donnees = {"nom": "Démo", "solde_conges_payes": "25", "solde_rtt": "10",
               "zone": "metropole", **champs}
    return client.post(URL, data=donnees)


def envoyer_logo(client, nom, contenu):
    return client.post(URL + "/logo", data={"logo": (io.BytesIO(contenu), nom)},
                       content_type="multipart/form-data")


def fermer(client, jour, libelle="Pont"):
    return client.post(URL + "/fermetures", data={"date": jour, "libelle": libelle})


def ligne_parametres(app, entreprise_id=1):
    with dans_entreprise(app, entreprise_id) as db:
        return dict(db.execute("SELECT * FROM parametres").fetchone())


def logos(tmp_path, entreprise_id=1):
    return sorted(p.name for p in (tmp_path / "entreprises" / str(entreprise_id)).glob("logo*"))


@pytest.fixture
def admin(client):
    connecter(client, "Sophie")
    return client


# ---------- Règles ----------

def test_alsace_moselle_ajoute_vendredi_saint_et_26_decembre():
    metropole = jours_feries(2027)
    assert jours_feries(2027, "alsace_moselle") - metropole == {
        date(2027, 3, 26), date(2027, 12, 26)}
    assert metropole == jours_feries(2027, "metropole")
    assert date(2027, 3, 26) not in metropole


def test_jours_non_travailles_non_decomptes():
    fermes = frozenset([date(2027, 1, 12)])
    types = {"rtt": {"libelle": "RTT", "passe_autorise": False, "actif": True}}
    assert jours_ouvres(date(2027, 1, 11), date(2027, 1, 15), fermes) == 4
    assert verifier_dates("rtt", date(2027, 1, 11), date(2027, 1, 12), date(2026, 12, 30),
                          fin_matin=True, non_travailles=fermes, types=types) == 1  # pas de demi ôtée
    with pytest.raises(RegleViolee, match="aucun jour ouvré"):
        verifier_dates("rtt", date(2027, 1, 12), date(2027, 1, 12), date(2026, 12, 30),
                       non_travailles=fermes, types=types)


def test_jours_non_travailles_de_la_zone_et_des_fermetures(app):
    with dans_entreprise(app) as db:
        db.execute("UPDATE parametres SET zone = 'alsace_moselle'")
        db.execute("INSERT INTO fermetures (date, libelle) VALUES ('2027-01-04', 'Pont')")
        jours = jours_non_travailles(db, date(2026, 12, 21), date(2027, 1, 8))
    assert {date(2026, 12, 26), date(2027, 1, 1), date(2027, 1, 4)} <= jours


# ---------- Page et réglages ----------

def test_valeurs_par_defaut(app):
    assert ligne_parametres(app) == {"id": 1, "nom": "Démo", "solde_conges_payes": 25,
                                     "solde_rtt": 10, "zone": "metropole"}
    with app.app_context():
        nouvelle = creer_entreprise("Atelier Bois")
    assert ligne_parametres(app, nouvelle)["nom"] == "Atelier Bois"


def test_page(admin):
    assert f'href="{URL}"' in texte(admin.get("/admin"))
    page = texte(admin.get(URL))
    for attendu in ('value="Démo"', 'value="25"', 'value="10"', "France métropolitaine",
                    "Alsace-Moselle", "Aucun jour de fermeture"):
        assert attendu in page


@pytest.mark.parametrize("nom_compte", ["Alice", "Marc"])
def test_reserve_a_l_admin(app, client, nom_compte):
    connecter(client, nom_compte)
    avant = ligne_parametres(app)
    assert client.get(URL).status_code == 403
    for url in ROUTES_POST:
        assert client.post(url).status_code == 403, url
    assert ligne_parametres(app) == avant


def test_non_connecte_renvoye_a_la_connexion(client):
    for reponse in [client.get(URL), client.get("/logo"),
                    *(client.post(url) for url in ROUTES_POST)]:
        assert reponse.headers["Location"] == "/connexion"


def test_enregistrer(app, admin):
    reponse = enregistrer(admin, nom="  Ma \n  Boîte ", solde_conges_payes="27,5",
                          solde_rtt="0", zone="alsace_moselle")
    assert reponse.headers["Location"] == URL
    assert "Paramètres enregistrés." in texte(admin.get(URL))
    assert ligne_parametres(app) == {"id": 1, "nom": "Ma Boîte", "solde_conges_payes": 27.5,
                                     "solde_rtt": 0, "zone": "alsace_moselle"}
    with app.app_context():
        assert get_entreprise(1)["nom"] == "Démo"  # la plateforme ne change pas
    # Un compte importé sans soldes reçoit les nouveaux soldes par défaut.
    importer(admin, fichier_csv("Chloé;chloe@conges.local;;;"))
    with dans_entreprise(app) as db:
        assert tuple(db.execute("SELECT solde_conges_payes, solde_rtt FROM utilisateurs"
                                " WHERE email = 'chloe@conges.local'").fetchone()) == (27.5, 0)


@pytest.mark.parametrize("champs, message", [
    ({"nom": "   "}, "Le nom de l'entreprise est obligatoire."),
    ({"nom": "x" * 101}, "Le nom de l'entreprise ne doit pas dépasser 100 caractères."),
    ({"solde_conges_payes": "abc"}, "Les soldes doivent être des nombres positifs"),
    ({"solde_rtt": "-1"}, "Les soldes doivent être des nombres positifs"),
    ({"solde_rtt": "nan"}, "Les soldes doivent être des nombres positifs"),
    ({"solde_conges_payes": "1,2"}, "Les soldes doivent être des nombres positifs"),
    ({"solde_conges_payes": "366"}, "Les soldes ne peuvent pas dépasser 365 jours."),
    ({"zone": "mars"}, "Zone de jours fériés inconnue."),
])
def test_enregistrement_refuse(app, admin, champs, message):
    avant = ligne_parametres(app)
    reponse = enregistrer(admin, **champs)
    assert reponse.status_code == 400
    assert message in texte(reponse)
    assert ligne_parametres(app) == avant


# ---------- En-tête ----------

def test_en_tete(app, admin):
    enregistrer(admin, nom="<b>Boîte</b>")
    page = admin.get("/admin").get_data(as_text=True)
    entete = page[page.index("<header"):page.index("</header>")]
    assert "&lt;b&gt;Boîte&lt;/b&gt;" in entete
    assert "Congés" not in entete and "<img" not in entete
    envoyer_logo(admin, "a.png", PNG)
    assert 'src="/logo"' in admin.get("/admin").get_data(as_text=True)
    admin.get("/deconnexion")
    page = admin.get("/connexion").get_data(as_text=True)
    entete = page[page.index("<header"):page.index("</header>")]
    assert "Congés" in entete and "Boîte" not in entete and "<img" not in entete


# ---------- Logo ----------

@pytest.mark.parametrize("nom, contenu, fichier, mime", [
    ("moi.PNG", PNG, "logo.png", "image/png"),
    ("moi.jpg", JPG, "logo.jpg", "image/jpeg"),
    ("moi.jpeg", JPG, "logo.jpg", "image/jpeg"),
    ("gros.png", PNG + b"0" * (MEGA - len(PNG)), "logo.png", "image/png"),
])
def test_logo_valide(admin, tmp_path, nom, contenu, fichier, mime):
    assert envoyer_logo(admin, nom, contenu).headers["Location"] == URL
    assert logos(tmp_path) == [fichier]
    reponse = admin.get("/logo")
    assert (reponse.status_code, reponse.data, reponse.mimetype) == (200, contenu, mime)
    assert reponse.headers["Cache-Control"] == "no-cache"
    reponse.close()


def test_logo_remplace_puis_supprime(admin, tmp_path):
    envoyer_logo(admin, "a.png", PNG)
    envoyer_logo(admin, "b.jpg", JPG)
    assert logos(tmp_path) == ["logo.jpg"]
    envoyer_logo(admin, "c.png", PNG)
    assert logos(tmp_path) == ["logo.png"]
    assert admin.post(URL + "/logo/supprimer").headers["Location"] == URL
    assert logos(tmp_path) == []
    assert admin.get("/logo").status_code == 404
    assert admin.post(URL + "/logo/supprimer").status_code == 302  # déjà supprimé


@pytest.mark.parametrize("nom, contenu, message", [
    ("faux.png", b"<svg/>", "Le logo doit être une image PNG ou JPG."),
    ("faux.jpg", PNG, "Le logo doit être une image PNG ou JPG."),
    ("doc.pdf", b"%PDF-1.4", "Le logo doit être une image PNG ou JPG."),
    ("image.svg", b"<svg/>", "Le logo doit être une image PNG ou JPG."),
    ("", b"", "Choisissez une image PNG ou JPG."),
    ("vide.png", b"", "Choisissez une image PNG ou JPG."),
    ("gros.png", PNG + b"0" * MEGA, "Le logo dépasse 1 Mo."),
])
def test_logo_refuse(admin, tmp_path, nom, contenu, message):
    envoyer_logo(admin, "a.jpg", JPG)  # l'ancien logo reste en place
    reponse = envoyer_logo(admin, nom, contenu)
    assert reponse.status_code == 400
    assert message in texte(reponse)
    assert logos(tmp_path) == ["logo.jpg"]


def test_logo_plus_gros_que_la_limite_de_requete(admin, tmp_path):
    reponse = envoyer_logo(admin, "enorme.png", PNG + b"0" * (17 * MEGA))
    assert reponse.headers["Location"] == URL
    assert "Le logo dépasse 1 Mo." in texte(admin.get(URL))
    assert logos(tmp_path) == []


def test_logo_d_une_autre_entreprise_inaccessible(app, admin, tmp_path):
    envoyer_logo(admin, "a.png", PNG)
    with app.app_context():
        autre = creer_entreprise("Autre")
        with open(f"{dossier_entreprise(autre)}/logo.jpg", "wb") as f:
            f.write(JPG)
    reponse = admin.get("/logo")
    assert reponse.data == PNG
    reponse.close()
    admin.post(URL + "/logo/supprimer")
    assert admin.get("/logo").status_code == 404  # pas de repli sur une autre entreprise
    assert logos(tmp_path, autre) == ["logo.jpg"]


def test_echec_d_ecriture_du_logo_sans_fichier_residuel(admin, tmp_path, monkeypatch):
    envoyer_logo(admin, "a.jpg", JPG)
    dossier = tmp_path / "entreprises" / "1"
    avant = sorted(p.name for p in dossier.iterdir())

    def panne(source, destination):
        raise OSError("disque plein")

    monkeypatch.setattr("app.parametres.os.replace", panne)
    with pytest.raises(OSError):
        envoyer_logo(admin, "b.png", PNG)
    assert sorted(p.name for p in dossier.iterdir()) == avant


# ---------- Fermetures ----------

def test_ajouter_et_supprimer_une_fermeture(app, admin):
    assert fermer(admin, "2027-05-07", "  Pont   de mai ").headers["Location"] == URL
    page = texte(admin.get(URL))
    assert "Paramètres enregistrés." in page
    assert "07/05/2027" in page and "Pont de mai" in page
    assert admin.post(URL + "/fermetures/1/supprimer").headers["Location"] == URL
    assert "Aucun jour de fermeture" in texte(admin.get(URL))
    assert admin.post(URL + "/fermetures/1/supprimer").status_code == 404


@pytest.mark.parametrize("jour, libelle, message", [
    ("", "Pont", "Date invalide."),
    ("2027-02-30", "Pont", "Date invalide."),
    ("2027-05-14", "  ", "Le libellé est obligatoire."),
    ("2027-05-14", "x" * 101, "Le libellé ne doit pas dépasser 100 caractères."),
    ("2027-05-07", "Encore", "Ce jour de fermeture existe déjà."),
    ("20270507", "Autre écriture", "Ce jour de fermeture existe déjà."),
])
def test_fermeture_refusee(app, admin, jour, libelle, message):
    fermer(admin, "2027-05-07")
    reponse = fermer(admin, jour, libelle)
    assert reponse.status_code == 400
    assert message in texte(reponse)
    with dans_entreprise(app) as db:
        assert db.execute("SELECT COUNT(*) FROM fermetures").fetchone()[0] == 1


def test_fermeture_et_zone_non_decomptees_et_grisees(app, client):
    app.config["AUJOURD_HUI"] = date(2026, 12, 30)
    connecter(client, "Sophie")
    enregistrer(client, zone="alsace_moselle")
    fermer(client, "2027-03-24", "Inventaire <annuel>")
    connecter(client, "Alice")
    # Du lundi 22 au vendredi 26 mars 2027 : fermeture le 24, Vendredi saint le 26.
    client.post("/salarie/demandes", data={
        "type": "rtt", "date_debut": "2027-03-22", "date_fin": "2027-03-26"})
    with dans_entreprise(app) as db:
        assert db.execute("SELECT nb_jours FROM demandes").fetchone()[0] == 3
    connecter(client, "Marc")
    page = client.get("/manager/calendrier?mois=2027-03").get_data(as_text=True)
    assert 'class="ferie" title="Inventaire &lt;annuel&gt;"' in page


def feries_par_ligne(client, mois):
    """Le nombre de cases « Jour férié » de chaque salarié sur le calendrier du mois."""
    page = client.get(f"/manager/calendrier?mois={mois}").get_data(as_text=True)
    lignes = re.findall(r'<th scope="row">(.*?)</th>(.*?)</tr>', page, re.S)
    return {nom: cases.count('title="Jour férié"') for nom, cases in lignes}


# Mars 2027 : lundi de Pâques (29), plus le Vendredi saint (26) en Alsace-Moselle.
# Décembre 2028 : Noël (25), plus le 26, un mardi.
@pytest.mark.parametrize("mois", ["2027-03", "2028-12"])
def test_calendrier_grise_les_jours_d_alsace_moselle(client, mois):
    connecter(client, "Marc")
    metropole = feries_par_ligne(client, mois)
    assert metropole and set(metropole.values()) == {1}
    connecter(client, "Sophie")
    enregistrer(client, zone="alsace_moselle")
    connecter(client, "Marc")
    assert feries_par_ligne(client, mois) == {nom: 2 for nom in metropole}


def test_page_previent_que_les_demandes_ne_sont_pas_recalculees(admin):
    assert "Les demandes déjà enregistrées ne sont pas recalculées." in texte(admin.get(URL))


def test_les_reglages_d_une_entreprise_ne_changent_pas_le_decompte_d_une_autre(app, admin):
    with app.app_context():
        autre = creer_entreprise("Autre")
    enregistrer(admin, zone="alsace_moselle")
    fermer(admin, "2027-03-24")
    debut, fin = date(2027, 3, 22), date(2027, 3, 26)
    comptes = []
    for numero in (1, autre):
        with dans_entreprise(app, numero) as db:
            comptes.append(jours_ouvres(debut, fin, jours_non_travailles(db, debut, fin)))
    assert comptes == [3, 5]


# ---------- Retours de revue ----------

def test_supprimer_l_entreprise_courante_l_oublie(app):
    from flask import g
    with app.app_context():
        numero = creer_entreprise("Éphémère")
        assert g.entreprise_id == numero
        supprimer_entreprise(numero)
        assert "entreprise_id" not in g
