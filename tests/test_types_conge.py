"""Types de congé configurables par l'administrateur (spec, section 4.5)."""
import html
import io
import re
import sqlite3
from datetime import date

import pytest

from app import create_app, types_conge
from app.plateforme import creer_entreprise
from app.regles import RegleViolee
from tests.conftest import connecter, dans_entreprise

AUJOURD_HUI = date(2026, 1, 5)  # un lundi
URL = "/admin/types"


def pdf():
    return io.BytesIO(b"%PDF-1.4 preuve"), "preuve.pdf"

ROUTES_POST = [URL, URL + "/rtt", URL + "/rtt/desactiver", URL + "/rtt/activer",
               URL + "/rtt/supprimer"]


def texte(reponse):
    return html.unescape(reponse.get_data(as_text=True))


@pytest.fixture
def admin(app, client):
    app.config["AUJOURD_HUI"] = AUJOURD_HUI
    connecter(client, "Sophie")
    return client


def en_tant_que(client, nom):
    client.get("/deconnexion")
    connecter(client, nom)
    return client


def champs(libelle, couleur="ciel", decompte="aucun", justificatif=False,
           passe_autorise=False):
    donnees = {"libelle": libelle, "couleur": couleur, "decompte": decompte}
    if justificatif:
        donnees["justificatif"] = "1"
    if passe_autorise:
        donnees["passe_autorise"] = "1"
    return donnees


def deposer(client, type_, debut="2026-01-12", fin="2026-01-13", fichier=None):
    donnees = {"type": type_, "date_debut": debut, "date_fin": fin, "motif": ""}
    if fichier:
        donnees["justificatif"] = fichier
    return client.post("/salarie/demandes", data=donnees, content_type="multipart/form-data")


def types(app, entreprise_id=1):
    with dans_entreprise(app, entreprise_id) as db:
        return types_conge.charger(db)


def soldes(app, nom="Alice"):
    with dans_entreprise(app) as db:
        return tuple(db.execute("SELECT solde_conges_payes, solde_rtt FROM utilisateurs"
                                " WHERE nom = ?", (nom,)).fetchone())


def options_du_formulaire(page):
    select = re.search(r'<select name="type" id="type">(.*?)</select>', page, re.S).group(1)
    return re.findall(r'<option value="([^"]+)"', select)


# ---------- Types de départ et code ----------

def test_quatre_types_de_depart(app):
    attendu = {
        "conges_payes": ("Congés payés", "soleil", False, "conges_payes", False),
        "rtt": ("RTT", "lagon", False, "rtt", False),
        "maladie": ("Maladie", "corail", True, "aucun", True),
        "evenement_familial": ("Événement familial", "indigo", True, "aucun", True),
    }
    lus = types(app)
    assert list(lus) == list(attendu)  # dans l'ordre d'affichage
    for code, (libelle, couleur, justificatif, decompte, passe) in attendu.items():
        t = lus[code]
        assert (t["libelle"], t["couleur"], t["justificatif"], t["decompte"],
                t["passe_autorise"], t["actif"]) == (libelle, couleur, justificatif,
                                                     decompte, passe, True)
    assert lus["conges_payes"]["solde"] == "solde_conges_payes"
    assert lus["rtt"]["solde"] == "solde_rtt"
    assert lus["maladie"]["solde"] is None
    assert lus["conges_payes"]["teinte"] == "#f2a900"


def test_nouvelle_entreprise_a_les_quatre_types(app):
    with app.app_context():
        nouvelle = creer_entreprise("Neuve")
    assert list(types(app, nouvelle)) == ["conges_payes", "rtt", "maladie",
                                          "evenement_familial"]


def test_palette_de_huit_couleurs():
    assert len(types_conge.PALETTE) == 8
    for _, code in types_conge.PALETTE.values():
        assert re.fullmatch(r"#[0-9a-f]{6}", code)


@pytest.mark.parametrize("libelle, existants, attendu", [
    ("Congé d'été", [], "conge_d_ete"),
    ("  Télétravail  ", [], "teletravail"),
    ("RTT", ["rtt"], "rtt_2"),
    ("RTT", ["rtt", "rtt_2"], "rtt_3"),
    ("???", [], "type"),
])
def test_code_genere_depuis_le_libelle(libelle, existants, attendu):
    assert types_conge.generer_code(libelle, existants) == attendu


def test_base_sans_table_des_types_refusee(tmp_path):
    config = {"TESTING": True, "DOSSIER_DONNEES": str(tmp_path)}
    create_app(config)
    connexion = sqlite3.connect(tmp_path / "entreprises" / "1" / "conges.db")
    connexion.execute("DROP TABLE types_conge")
    connexion.close()
    with pytest.raises(RuntimeError, match="ancienne version"):
        create_app(config)


# ---------- Accès ----------

@pytest.mark.parametrize("nom", ["Alice", "Marc"])
def test_reserve_a_l_admin(app, client, nom):
    avant = types(app)
    connecter(client, nom)
    assert client.get(URL).status_code == 403
    for url in ROUTES_POST:
        assert client.post(url, data=champs("Pirate")).status_code == 403, url
    assert types(app) == avant


def test_connexion_requise(app, client):
    avant = types(app)
    assert client.get(URL).status_code == 302
    assert client.post(URL, data=champs("Pirate")).status_code == 302
    assert types(app) == avant


def test_lien_depuis_la_gestion_des_comptes(admin):
    page = admin.get("/admin").get_data(as_text=True)
    assert f'href="{URL}"' in page and "Types de congé" in page


def test_page_liste_les_types(admin):
    page = texte(admin.get(URL))
    for libelle in ("Congés payés", "RTT", "Maladie", "Événement familial"):
        assert f"<h2><span class=\"pastille\" aria-hidden=\"true\"></span>{libelle}</h2>" in page
    assert "Décompte : Congés payés" in page and "Décompte : Aucun" in page
    assert 'style="--couleur: #e8577a"' in page
    # Les quatre types de départ ne sont pas encore demandés : tous supprimables.
    assert page.count(">Supprimer</button>") == 4


# ---------- Ajout ----------

def test_ajout(app, admin):
    reponse = admin.post(URL, data=champs("  Télétravail  à domicile ", "prairie", "rtt",
                                          justificatif=True))
    assert reponse.status_code == 302
    assert "Type de congé ajouté." in texte(admin.get(URL))
    ajoute = types(app)["teletravail_a_domicile"]
    assert (ajoute["libelle"], ajoute["couleur"], ajoute["decompte"], ajoute["justificatif"],
            ajoute["passe_autorise"], ajoute["actif"]) == (
        "Télétravail à domicile", "prairie", "rtt", True, False, True)
    assert list(types(app))[-1] == "teletravail_a_domicile"  # placé en dernier


@pytest.mark.parametrize("donnees, message", [
    (champs("   "), "Le libellé est obligatoire."),
    (champs("x" * 51), "Le libellé ne doit pas dépasser 50 caractères."),
    (champs("congés PAYÉS"), "Ce libellé est déjà utilisé par un autre type."),
    (champs("Vert", couleur="#00ff00"), "Choisissez une couleur de la palette."),
    (champs("Vert", couleur="red; background: url(x)"), "Choisissez une couleur de la palette."),
    (champs("Vert", decompte="tout"), "Décompte inconnu."),
])
def test_ajout_refuse(app, admin, donnees, message):
    avant = types(app)
    reponse = admin.post(URL, data=donnees)
    assert reponse.status_code == 400
    assert message in texte(reponse)
    assert types(app) == avant
    assert "url(x)" not in reponse.get_data(as_text=True)  # jamais recopiée dans la page


def test_ajout_refuse_garde_la_saisie(admin):
    page = texte(admin.post(URL, data=champs("Vert", couleur="rouge", decompte="rtt")))
    assert 'value="Vert"' in page
    assert '<option value="rtt" selected>' in page


def test_meme_code_avec_un_suffixe(app, admin):
    admin.post(URL, data=champs("Formation"))
    admin.post(URL + "/formation", data=champs("Stage"))  # le code reste « formation »
    admin.post(URL, data=champs("Formation"))
    assert {"formation", "formation_2"} <= set(types(app))
    assert types(app)["formation"]["libelle"] == "Stage"


# ---------- Type sans décompte, avec justificatif ----------

def test_type_sans_decompte_avec_justificatif(app, admin):
    admin.post(URL, data=champs("Formation", decompte="aucun", justificatif=True))
    alice = en_tant_que(admin, "Alice")
    page = alice.get("/salarie").get_data(as_text=True)
    assert 'value="formation" data-justificatif="1"' in page
    sans = deposer(alice, "formation")
    assert sans.status_code == 400
    assert "justificatif" in texte(sans).lower()
    assert deposer(alice, "formation", fichier=pdf()).status_code == 302
    assert soldes(app) == (25, 10)
    page = texte(alice.get("/salarie"))
    assert "Congés payés 25 j" in page and "RTT 10 j" in page
    assert "aucun jour en attente" in page
    marc = en_tant_que(alice, "Marc")
    marc.post("/demandes/1/decider", data={"decision": "accepter"})
    assert soldes(app) == (25, 10)


def test_nouveau_type_decompte_les_rtt(app, admin):
    admin.post(URL, data=champs("Pont", decompte="rtt"))
    alice = en_tant_que(admin, "Alice")
    assert deposer(alice, "pont").status_code == 302  # 2 jours
    assert "dont 2 j en attente" in texte(alice.get("/salarie")).split("RTT 10 j")[1]
    # 10 RTT moins 2 en attente : 9 jours de plus dépasseraient le solde.
    trop = deposer(alice, "rtt", "2026-01-19", "2026-01-29")
    assert trop.status_code == 400
    assert "Solde insuffisant : il vous reste 8 j disponible(s)." in texte(trop)
    marc = en_tant_que(alice, "Marc")
    marc.post("/demandes/1/decider", data={"decision": "accepter"})
    assert soldes(app) == (25, 8)


def test_changer_le_decompte_change_le_debit(app, admin):
    admin.post(URL + "/maladie", data=champs("Maladie", "corail", "conges_payes",
                                             justificatif=True, passe_autorise=True))
    alice = en_tant_que(admin, "Alice")
    assert deposer(alice, "maladie", fichier=pdf()).status_code == 302
    marc = en_tant_que(alice, "Marc")
    marc.post("/demandes/1/decider", data={"decision": "accepter"})
    assert soldes(app) == (23, 10)


# ---------- Modification ----------

def test_renommer_change_le_libelle_partout(app, admin):
    alice = en_tant_que(admin, "Alice")
    deposer(alice, "rtt")
    sophie = en_tant_que(alice, "Sophie")
    reponse = sophie.post(URL + "/rtt", data=champs("Repos", "lavande", "rtt"))
    assert reponse.status_code == 302
    assert "Type de congé modifié." in texte(sophie.get(URL))
    assert "rtt" in types(app)  # le code ne change pas
    alice = en_tant_que(sophie, "Alice")
    page = texte(alice.get("/salarie"))
    assert '<option value="rtt" data-justificatif="0"' in page and ">Repos</option>" in page
    assert '<p class="titre">Repos</p>' in page
    assert 'style="--couleur: #a874d6"' in page
    marc = en_tant_que(alice, "Marc")
    assert "Repos, 12/01–13/01" in texte(marc.get("/manager"))
    calendrier = texte(marc.get("/manager/calendrier?mois=2026-01"))
    assert 'style="--couleur: #a874d6" title="Repos, en attente"' in calendrier
    assert '<i class="absence" style="--couleur: #a874d6"></i>Repos</li>' in calendrier
    marc.post("/demandes/1/decider", data={"decision": "accepter"})
    alice = en_tant_que(marc, "Alice")
    assert "Votre demande du 12/01–13/01 (Repos) a été acceptée." in texte(alice.get("/salarie"))


def test_dates_passees_autorisees_apres_modification(app, admin):
    alice = en_tant_que(admin, "Alice")
    refus = deposer(alice, "rtt", "2026-01-02", "2026-01-02")
    assert "« RTT » ne peut pas commencer dans le passé." in texte(refus)
    sophie = en_tant_que(alice, "Sophie")
    sophie.post(URL + "/rtt", data=champs("RTT", "lagon", "rtt", passe_autorise=True))
    alice = en_tant_que(sophie, "Alice")
    assert deposer(alice, "rtt", "2026-01-02", "2026-01-02").status_code == 302


@pytest.mark.parametrize("donnees, message", [
    (champs("Maladie", "lagon", "rtt"), "Ce libellé est déjà utilisé par un autre type."),
    (champs("RTT", "fluo", "rtt"), "Choisissez une couleur de la palette."),
    (champs("RTT", "lagon", "heures"), "Décompte inconnu."),
    (champs("", "lagon", "rtt"), "Le libellé est obligatoire."),
])
def test_modification_refusee(app, admin, donnees, message):
    avant = types(app)
    reponse = admin.post(URL + "/rtt", data=donnees)
    assert reponse.status_code == 400
    assert message in texte(reponse)
    assert types(app) == avant


def test_garder_son_propre_libelle_en_changeant_la_casse(app, admin):
    assert admin.post(URL + "/rtt", data=champs("rtt", "lagon", "rtt")).status_code == 302
    assert types(app)["rtt"]["libelle"] == "rtt"


@pytest.mark.parametrize("url", [URL + "/inconnu", URL + "/inconnu/desactiver",
                                 URL + "/inconnu/activer", URL + "/inconnu/supprimer",
                                 URL + "/rtt/renommer"])
def test_code_inconnu_404(app, admin, url):
    avant = types(app)
    assert admin.post(url, data=champs("Autre")).status_code == 404
    assert types(app) == avant


# ---------- Désactivation ----------

def test_desactiver(app, admin):
    alice = en_tant_que(admin, "Alice")
    deposer(alice, "rtt")
    sophie = en_tant_que(alice, "Sophie")
    assert sophie.post(URL + "/rtt/desactiver").status_code == 302
    assert types(app)["rtt"]["actif"] is False
    assert "Désactivé" in texte(sophie.get(URL))

    alice = en_tant_que(sophie, "Alice")
    page = texte(alice.get("/salarie"))
    assert options_du_formulaire(page) == ["conges_payes", "maladie", "evenement_familial"]
    # L'ancienne demande garde son libellé et sa couleur, le solde RTT reste affiché.
    assert '<li class="demande" style="--couleur: #1fa79a">' in page
    assert '<p class="titre">RTT</p>' in page
    assert "RTT 10 j" in page and "dont 2 j en attente" in page
    refus = deposer(alice, "rtt", "2026-01-19", "2026-01-19")  # POST forgé
    assert refus.status_code == 400
    assert "Ce type de congé n'est plus disponible." in texte(refus)
    assert options_du_formulaire(texte(refus)) == ["conges_payes", "maladie",
                                                   "evenement_familial"]

    marc = en_tant_que(alice, "Marc")
    assert "RTT, 12/01–13/01" in texte(marc.get("/manager"))
    calendrier = texte(marc.get("/manager/calendrier?mois=2026-01"))
    assert 'title="RTT, en attente"' in calendrier
    assert ">RTT</li>" in calendrier  # dans la légende : une absence du mois
    assert ">RTT</li>" not in texte(marc.get("/manager/calendrier?mois=2026-03"))
    marc.post("/demandes/1/decider", data={"decision": "accepter"})
    assert soldes(app) == (25, 8)  # le décompte vaut toujours pour l'ancienne demande


def test_reactiver(app, admin):
    admin.post(URL + "/rtt/desactiver")
    assert admin.post(URL + "/rtt/activer").status_code == 302
    assert types(app)["rtt"]["actif"] is True
    alice = en_tant_que(admin, "Alice")
    assert "rtt" in options_du_formulaire(alice.get("/salarie").get_data(as_text=True))


def test_type_inconnu_refuse_avec_le_meme_message(admin):
    alice = en_tant_que(admin, "Alice")
    refus = deposer(alice, "vacances")
    assert refus.status_code == 400
    assert "Ce type de congé n'est plus disponible." in texte(refus)


def test_garder_au_moins_un_type_actif(app, admin):
    for code in ("rtt", "maladie", "evenement_familial"):
        admin.post(f"{URL}/{code}/desactiver")
    reponse = admin.post(URL + "/conges_payes/desactiver")
    assert reponse.status_code == 400
    assert "Gardez au moins un type de congé actif." in texte(reponse)
    assert types(app)["conges_payes"]["actif"] is True
    assert admin.post(URL + "/conges_payes/supprimer").status_code == 400
    assert "conges_payes" in types(app)


# ---------- Suppression ----------

def test_supprimer_un_type_inutilise(app, admin):
    admin.post(URL, data=champs("Formation"))
    assert admin.post(URL + "/formation/supprimer").status_code == 302
    assert "Type de congé supprimé." in texte(admin.get(URL))
    assert "formation" not in types(app)


def test_suppression_d_un_type_utilise_refusee(app, admin):
    alice = en_tant_que(admin, "Alice")
    deposer(alice, "rtt")
    alice.post("/demandes/1/annuler")  # même annulée, la demande reste affichée
    sophie = en_tant_que(alice, "Sophie")
    page = texte(sophie.get(URL))
    assert page.count(">Supprimer</button>") == 3  # plus de bouton pour les RTT
    reponse = sophie.post(URL + "/rtt/supprimer")
    assert reponse.status_code == 400
    assert "Ce type est utilisé par des demandes : désactivez-le plutôt." in texte(reponse)
    assert "rtt" in types(app)


# ---------- Fonctions ----------

def test_fonctions_de_gestion(app):
    with dans_entreprise(app) as db:
        code = types_conge.ajouter(db, "Récupération", "ardoise", False, "aucun", True)
        assert code == "recuperation"
        assert types_conge.modifier(db, code, "Récup", "ciel", True, "rtt", False)
        assert types_conge.charger(db)[code]["decompte"] == "rtt"
        assert types_conge.modifier(db, "absent", "X", "ciel", True, "rtt", False) is False
        assert types_conge.changer_actif(db, code, False)
        assert code not in types_conge.actifs(types_conge.charger(db))
        assert types_conge.supprimer(db, code)
        assert types_conge.supprimer(db, code) is False
        with pytest.raises(RegleViolee, match="palette"):
            types_conge.ajouter(db, "Autre", "#123456", False, "aucun", False)


def test_ajout_concurrent_sans_erreur_500(app, admin, monkeypatch):
    """Si le code est pris entre le calcul et l'écriture : message, pas d'erreur 500."""
    monkeypatch.setattr(types_conge, "generer_code", lambda libelle, existants: "rtt")
    avant = types(app)
    reponse = admin.post(URL, data=champs("Formation"))
    assert reponse.status_code == 400
    assert "Ce type vient d'être ajouté par ailleurs : réessayez." in texte(reponse)
    assert types(app) == avant


def test_type_desactive_pendant_l_envoi(app, tmp_path, monkeypatch):
    """Le type est revérifié à l'écriture ; le justificatif enregistré est retiré."""
    from app import demandes
    from app.db import dossier_uploads
    with dans_entreprise(app) as db:
        encore_actif = types_conge.charger(db)  # lu avant la désactivation
        monkeypatch.setattr(demandes, "charger", lambda _db: encore_actif)
        db.execute("UPDATE types_conge SET actif = 0 WHERE code = 'maladie'")
        db.commit()
        with pytest.raises(RegleViolee, match="Ce type de congé n'est plus disponible."):
            demandes.creer_demande(db, 1, "maladie", date(2026, 1, 12), date(2026, 1, 12),
                                   "", ("arret.pdf", b"%PDF-1.4 x"), dossier_uploads(),
                                   AUJOURD_HUI)
        assert db.execute("SELECT COUNT(*) FROM demandes").fetchone()[0] == 0
        assert list((tmp_path / "entreprises" / "1" / "uploads").iterdir()) == []


def test_demande_d_un_type_disparu_s_affiche(app, client):
    """Une ligne dont le type n'existe plus ne provoque jamais d'erreur 500."""
    app.config["AUJOURD_HUI"] = AUJOURD_HUI
    with dans_entreprise(app) as db:
        db.execute("INSERT INTO demandes (utilisateur_id, type, date_debut, date_fin,"
                   " nb_jours, statut, cree_le, decide_le) VALUES (1, 'fantome',"
                   " '2026-01-12', '2026-01-13', 2, 'acceptee', '2026-01-01', '2026-01-02')")
        db.execute("UPDATE utilisateurs SET derniere_visite = '2000-01-01'")  # bandeau
        db.commit()
    connecter(client, "Alice")
    page = texte(client.get("/salarie"))
    assert '<p class="titre">Type supprimé</p>' in page
    assert "(Type supprimé) a été acceptée." in page
    marc = en_tant_que(client, "Marc")
    assert "Type supprimé, 12/01–13/01" in texte(marc.get("/manager"))
    calendrier = texte(marc.get("/manager/calendrier?mois=2026-01"))
    assert 'style="--couleur: #4a5f78" title="Type supprimé, acceptée"' in calendrier
    assert ">Type supprimé</li>" not in calendrier  # pas dans la légende
    assert en_tant_que(marc, "Sophie").get(URL).status_code == 200
