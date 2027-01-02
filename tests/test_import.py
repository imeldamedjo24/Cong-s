"""Import de la liste des employés (CSV ou Excel) et invitations en attente."""
import html
import io
from datetime import datetime, timedelta
from urllib.parse import urlsplit

import openpyxl
from werkzeug.security import generate_password_hash
import pytest

from app.emails import EnvoiImpossible
from app.import_employes import lire_fichier
from app.plateforme import creer_entreprise, get_plateforme, inscrire_email
from app.regles import RegleViolee
from tests.conftest import (connecter, dans_entreprise, emails, fichier_csv,
                            importer, lien_recu)

REFUS_SOI = "Vous ne pouvez pas désactiver votre compte ni changer votre propre rôle."
REFUS_SOLDES = "Les soldes doivent être des nombres positifs, par demi-journées (ex. 12,5)."
TROP_D_ENVOIS = "Trop d'e-mails envoyés en peu de temps : réessayez plus tard."
CHLOE = "Chloé;chloe@conges.local;salarié;25;10"
DAVID = "David;david@conges.local;manager;;"


@pytest.fixture
def admin(app):
    client = app.test_client()
    connecter(client, "Sophie")
    return client


def texte(reponse):
    return html.unescape(reponse.get_data(as_text=True))


def lire(app, email, entreprise_id=1):
    with dans_entreprise(app, entreprise_id) as db:
        ligne = db.execute("SELECT * FROM utilisateurs WHERE email = ?", (email,)).fetchone()
        return dict(ligne) if ligne else None


def photo(app, entreprise_id=1):
    """Les comptes de l'entreprise et ses adresses dans l'annuaire."""
    with dans_entreprise(app, entreprise_id) as db:
        comptes = [tuple(l) for l in db.execute("SELECT * FROM utilisateurs ORDER BY id")]
        annuaire = [tuple(l) for l in get_plateforme().execute(
            "SELECT * FROM annuaire WHERE entreprise_id = ? ORDER BY email",
            (entreprise_id,))]
    return comptes, annuaire


def classeur(*lignes) -> bytes:
    """Un fichier Excel dont la première feuille contient ces lignes."""
    livre = openpyxl.Workbook()
    feuille = livre.active
    for ligne in lignes:
        feuille.append(list(ligne))
    sortie = io.BytesIO()
    livre.save(sortie)
    return sortie.getvalue()


def choisir(client, lien, secret="choisi-2026-ok"):
    return client.post(urlsplit(lien).path, data={
        "nouveau_mot_de_passe": secret, "confirmation": secret})


# ---------- La page ----------

def test_page_d_import(admin):
    page = texte(admin.get("/admin/import"))
    assert "<h1>Importer la liste des employés</h1>" in page
    assert 'href="/admin/import/modele.csv"' in page and "Télécharger le modèle" in page
    assert 'accept=".csv,.xlsx"' in page
    assert '<input type="checkbox" name="desactiver_absents">' in page  # décochée
    assert "Désactiver les comptes qui ne sont plus dans le fichier" in page
    assert "Importer</button>" in page
    assert "Compte rendu" not in page


def test_la_page_des_comptes_mene_a_l_import_sans_formulaire_de_creation(admin):
    page = texte(admin.get("/admin"))
    assert 'href="/admin/import"' in page and "Importer la liste des employés" in page
    assert "Créer un compte" not in page and 'name="nom"' not in page


def test_plus_de_creation_de_compte_un_par_un(admin, app):
    reponse = admin.post("/admin/comptes", data={
        "nom": "Chloé", "email": "chloe@conges.local", "role": "salarie",
        "solde_conges_payes": "25", "solde_rtt": "10"})
    assert reponse.status_code in (404, 405)
    assert lire(app, "chloe@conges.local") is None


@pytest.mark.parametrize("nom", ["Alice", "Marc"])
@pytest.mark.parametrize("methode, url", [
    ("get", "/admin/import"), ("post", "/admin/import"),
    ("get", "/admin/import/modele.csv"), ("post", "/admin/invitations-en-attente"),
])
def test_autres_roles_403(app, client, nom, methode, url):
    connecter(client, nom)
    donnees = {"fichier": (io.BytesIO(fichier_csv(CHLOE)), "employes.csv")}
    assert getattr(client, methode)(url, data=donnees).status_code == 403
    assert lire(app, "chloe@conges.local") is None
    assert emails(app) == []


def test_sans_session_redirige_vers_la_connexion(client):
    assert client.get("/admin/import").headers["Location"] == "/connexion"


def test_modele_a_telecharger(admin):
    reponse = admin.get("/admin/import/modele.csv")
    assert reponse.status_code == 200
    assert reponse.mimetype == "text/csv"
    assert "attachment; filename=modele-import.csv" in reponse.headers["Content-Disposition"]
    contenu = reponse.get_data()
    assert contenu.startswith(b"\xef\xbb\xbf")  # BOM : Excel lit bien les accents
    lignes = contenu.decode("utf-8-sig").splitlines()
    assert lignes[0] == "Nom;E-mail;Rôle;Congés payés;RTT"
    assert len(lignes) >= 3 and all(l.count(";") == 4 for l in lignes)


def test_le_modele_s_importe_tel_quel(admin, app):
    modele = admin.get("/admin/import/modele.csv").get_data()
    page = texte(importer(admin, modele, nom="modele-import.csv"))
    assert "3 comptes créés, invitations envoyées" in page
    nadia = lire(app, "nadia.roux@entreprise.example")
    assert (nadia["role"], nadia["solde_conges_payes"]) == ("manager", 25)
    assert lire(app, "julien.petit@entreprise.example")["solde_conges_payes"] == 12.5


# ---------- Création des comptes et invitations ----------

def test_nouveaux_comptes_crees_et_invites(admin, app):
    reponse = importer(admin, fichier_csv(CHLOE, DAVID))
    assert reponse.status_code == 200
    page = texte(reponse)
    assert "Compte rendu" in page
    assert "2 comptes créés, invitations envoyées" in page
    chloe = lire(app, "chloe@conges.local")
    assert (chloe["nom"], chloe["role"], chloe["actif"]) == ("Chloé", "salarie", 1)
    assert (chloe["solde_conges_payes"], chloe["solde_rtt"]) == (25, 10)
    assert chloe["mot_de_passe_hash"] is None
    assert lire(app, "david@conges.local")["role"] == "manager"
    assert [m["destinataire"] for m in emails(app)] == ["chloe@conges.local",
                                                        "david@conges.local"]
    assert emails(app)[0]["sujet"] == "Votre compte Congés"
    assert "/activer/" not in page  # l'administrateur ne voit jamais le lien
    with dans_entreprise(app):
        assert get_plateforme().execute(
            "SELECT entreprise_id FROM annuaire WHERE email = 'chloe@conges.local'"
        ).fetchone()[0] == 1

    employe = app.test_client()
    lien = lien_recu(app, "chloe@conges.local")
    assert lien.startswith("http://localhost/activer/1/")
    assert choisir(employe, lien).headers["Location"] == "/connexion"
    reponse = employe.post("/connexion", data={"email": "chloe@conges.local",
                                               "mot_de_passe": "choisi-2026-ok"})
    assert reponse.headers["Location"] == "/salarie"


def test_un_seul_compte_cree(admin):
    assert "1 compte créé, invitation envoyée" in texte(importer(admin, fichier_csv(CHLOE)))


def test_soldes_par_defaut_des_parametres(admin, app):
    with dans_entreprise(app) as db:
        db.execute("UPDATE parametres SET solde_conges_payes = 20, solde_rtt = 4.5")
        db.commit()
    importer(admin, fichier_csv("Chloé;chloe@conges.local;;;"))
    chloe = lire(app, "chloe@conges.local")
    assert (chloe["role"], chloe["solde_conges_payes"], chloe["solde_rtt"]) == (
        "salarie", 20, 4.5)


@pytest.mark.parametrize("valeur, role", [
    ("salarié", "salarie"), ("Salariée", "salarie"), ("salarie", "salarie"),
    ("Employé", "salarie"), ("MANAGER", "manager"), ("admin", "admin"),
    ("Administrateur", "admin"), ("administratrice", "admin"), ("", "salarie"),
])
def test_valeurs_de_role_acceptees(admin, app, valeur, role):
    importer(admin, fichier_csv(f"Chloé;chloe@conges.local;{valeur};;"))
    assert lire(app, "chloe@conges.local")["role"] == role


@pytest.mark.parametrize("solde", ["12,5", "12.5", " 12,5 "])
def test_soldes_decimaux(admin, app, solde):
    importer(admin, fichier_csv(f"Chloé;chloe@conges.local;;{solde};0"))
    assert lire(app, "chloe@conges.local")["solde_conges_payes"] == 12.5


# ---------- Formats de fichier ----------

def test_csv_avec_virgules_et_bom(admin, app):
    contenu = "\ufeffNom,E-mail,Rôle\r\n\"Martin, Chloé\",chloe@conges.local,manager\r\n"
    page = texte(importer(admin, contenu.encode("utf-8")))
    assert "1 compte créé" in page
    chloe = lire(app, "chloe@conges.local")
    assert (chloe["nom"], chloe["role"]) == ("Martin, Chloé", "manager")


def test_csv_avec_bom_et_points_virgules(admin, app):
    importer(admin, b"\xef\xbb\xbf" + fichier_csv(CHLOE))
    assert lire(app, "chloe@conges.local")["nom"] == "Chloé"


def test_fichier_excel(admin, app):
    contenu = classeur(["Nom", "E-mail", "Rôle", "Congés payés", "RTT"],
                       ["Chloé", "chloe@conges.local", "manager", 12.5, 3],
                       [None, None, None, None, None],
                       ["David", "david@conges.local", None, None, None])
    page = texte(importer(admin, contenu, nom="Employés.XLSX"))
    assert "2 comptes créés, invitations envoyées" in page
    chloe = lire(app, "chloe@conges.local")
    assert (chloe["role"], chloe["solde_conges_payes"], chloe["solde_rtt"]) == (
        "manager", 12.5, 3)
    assert lire(app, "david@conges.local")["solde_conges_payes"] == 25


def test_fichier_excel_illisible(admin, app):
    avant = photo(app)
    reponse = importer(admin, b"ceci n'est pas un classeur", nom="liste.xlsx")
    assert reponse.status_code == 400
    assert "Le fichier Excel est illisible" in texte(reponse)
    assert photo(app) == avant


def test_colonnes_prenom_et_nom_reunies(admin, app):
    contenu = fichier_csv("Chloé;Martin;chloe@conges.local", entetes="Prénom;Nom;Mail")
    importer(admin, contenu)
    assert lire(app, "chloe@conges.local")["nom"] == "Chloé Martin"


@pytest.mark.parametrize("entetes", [
    "NOM COMPLET;ADRESSE E-MAIL;Fonction dans l'appli;Solde_CP;solde-rtt",
    "  Prénom Nom ; Courriel ; RÔLE ; congés  payés ; Rtt ",
    "nom;email;role;CP;RTT",
    "Nom;Adresse email;Role;Conges_Payes;RTT",
])
def test_en_tetes_sans_majuscules_accents_ni_espaces(admin, app, entetes):
    importer(admin, fichier_csv("Chloé Martin;chloe@conges.local;manager;12,5;3",
                                entetes=entetes))
    chloe = lire(app, "chloe@conges.local")
    assert (chloe["nom"], chloe["role"], chloe["solde_conges_payes"], chloe["solde_rtt"]) \
        == ("Chloé Martin", "manager", 12.5, 3)


def test_colonnes_dans_un_autre_ordre_et_colonnes_inconnues_ignorees(admin, app):
    contenu = fichier_csv("RH-42;chloe@conges.local;Compta;Chloé",
                          entetes="Matricule;E-mail;Service;Nom")
    importer(admin, contenu)
    assert lire(app, "chloe@conges.local")["nom"] == "Chloé"


@pytest.mark.parametrize("contenu, nom, message", [
    (fichier_csv(CHLOE, entetes="Nom;Téléphone"), "liste.csv",
     "Colonne obligatoire absente : e-mail."),
    (fichier_csv("chloe@conges.local", entetes="E-mail"), "liste.csv",
     "Colonne obligatoire absente : nom."),
    (fichier_csv("Chloé;Martin", entetes="Prénom;Famille"), "liste.csv",
     "Colonnes obligatoires absentes : nom et e-mail."),
    (fichier_csv(CHLOE), "liste.xls", "Le fichier doit être au format CSV (.csv) ou Excel"),
    (fichier_csv(CHLOE), "liste.txt", "Le fichier doit être au format CSV (.csv) ou Excel"),
    (b"", "liste.csv", "Le fichier ne contient aucun employé."),
    (fichier_csv(), "liste.csv", "Le fichier ne contient aucun employé."),
    (b"\r\n;;\r\n", "liste.csv", "Le fichier ne contient aucun employé."),
    ("Nom;E-mail\r\nChloé;chloe@conges.local\r\n".encode("cp1252"), "liste.csv",
     "Enregistrez le fichier en CSV UTF-8"),
])
def test_fichier_refuse_en_entier_rien_ne_change(admin, app, contenu, nom, message):
    avant = photo(app)
    reponse = importer(admin, contenu, nom=nom)
    assert reponse.status_code == 400
    page = texte(reponse)
    assert message in page
    assert "Compte rendu" not in page
    assert photo(app) == avant
    assert emails(app) == []


def test_sans_fichier(admin, app):
    reponse = admin.post("/admin/import", data={}, content_type="multipart/form-data")
    assert reponse.status_code == 400
    assert "Le fichier doit être au format CSV" in texte(reponse)


def test_fichier_trop_gros(admin, app):
    avant = photo(app)
    contenu = fichier_csv(CHLOE) + b" " * (1024 * 1024)
    reponse = importer(admin, contenu)
    assert reponse.status_code == 400
    assert "Le fichier dépasse 1 Mo." in texte(reponse)
    assert photo(app) == avant


def test_requete_trop_grosse_pour_le_serveur(admin, app):
    app.config["MAX_CONTENT_LENGTH"] = 1000
    reponse = importer(admin, fichier_csv(CHLOE) + b" " * 2000)
    assert reponse.status_code == 413
    assert "Le fichier dépasse 1 Mo." in texte(reponse)
    assert lire(app, "chloe@conges.local") is None


def test_2000_lignes_au_plus():
    lignes = [f"Employé {n};e{n}@conges.local" for n in range(2000)]
    assert len(lire_fichier("liste.csv", fichier_csv(*lignes, entetes="Nom;E-mail"))) == 2000
    lignes.append("Un de trop;trop@conges.local")
    with pytest.raises(RegleViolee, match="Le fichier dépasse 2 000 lignes."):
        lire_fichier("liste.csv", fichier_csv(*lignes, entetes="Nom;E-mail"))


def test_trop_de_lignes_refuse_rien_ne_change(admin, app):
    avant = photo(app)
    lignes = [f"Employé {n};e{n}@conges.local" for n in range(2001)]
    reponse = importer(admin, fichier_csv(*lignes, entetes="Nom;E-mail"))
    assert reponse.status_code == 400
    assert "Le fichier dépasse 2 000 lignes." in texte(reponse)
    assert photo(app) == avant


def test_lecture_numeros_de_ligne_et_lignes_vides():
    contenu = fichier_csv("", "Chloé;chloe@conges.local;;;", ";;;;", "David;david@x.org",
                          entetes="\r\nNom;E-mail;Rôle;CP;RTT")
    lignes = lire_fichier("liste.csv", contenu)
    # En-têtes en ligne 2 (après une ligne vide), lignes vides ignorées.
    assert [(l["ligne"], l["nom"]) for l in lignes] == [(4, "Chloé"), (6, "David")]
    assert lignes[1]["role"] == "" and lignes[1]["solde_rtt"] == ""


def test_lecture_ne_rend_que_les_colonnes_presentes():
    (ligne,) = lire_fichier("liste.csv", fichier_csv(" Chloé ;chloe@x.org", entetes="Nom;Mail"))
    assert ligne == {"ligne": 2, "nom": "Chloé", "email": "chloe@x.org"}


# ---------- Comptes existants ----------

def test_comptes_existants_mis_a_jour_colonnes_fournies_seulement(admin, app):
    avant = lire(app, "alice@conges.local")
    contenu = fichier_csv("Alice Martin;ALICE@conges.local;7,5", entetes="Nom;E-mail;RTT")
    page = texte(importer(admin, contenu))
    assert "1 compte mis à jour" in page
    alice = lire(app, "alice@conges.local")
    assert (alice["nom"], alice["solde_rtt"]) == ("Alice Martin", 7.5)
    for champ in ("role", "solde_conges_payes", "mot_de_passe_hash", "actif"):
        assert alice[champ] == avant[champ]
    assert emails(app) == []  # pas de nouvelle invitation


def test_cases_vides_gardent_les_valeurs(admin, app):
    avant = lire(app, "marc@conges.local")
    page = texte(importer(admin, fichier_csv("Marc;marc@conges.local;;;")))
    assert "Aucun changement" in page
    assert lire(app, "marc@conges.local") == avant


def test_reimport_identique_ne_change_rien(admin, app):
    importer(admin, fichier_csv(CHLOE, DAVID))
    avant = photo(app)
    page = texte(importer(admin, fichier_csv(CHLOE, DAVID)))
    assert "Aucun changement : les comptes sont déjà à jour." in page
    assert photo(app) == avant
    assert len(emails(app)) == 2


def test_changement_de_role_et_soldes(admin, app):
    importer(admin, fichier_csv("Alice;alice@conges.local;manager;30;12"))
    alice = lire(app, "alice@conges.local")
    assert (alice["role"], alice["solde_conges_payes"], alice["solde_rtt"]) == (
        "manager", 30, 12)


def test_compte_desactive_reactive(admin, app):
    with dans_entreprise(app) as db:
        db.execute("UPDATE utilisateurs SET actif = 0 WHERE email = 'alice@conges.local'")
        db.commit()
    page = texte(importer(admin, fichier_csv("Alice;alice@conges.local;;;")))
    assert "1 compte mis à jour" in page
    assert lire(app, "alice@conges.local")["actif"] == 1
    assert connecter(app.test_client(), "Alice").headers["Location"] == "/salarie"


# ---------- Lignes refusées ----------

@pytest.mark.parametrize("ligne, message", [
    (";chloe@conges.local;;;", "Le nom est obligatoire."),
    ("Chloé;;;;", "L'e-mail est obligatoire."),
    ("Chloé;chloe@@conges.local;;;", "Adresse e-mail invalide."),
    ("Chloé;a@x.org, b@x.org;;;", "Adresse e-mail invalide."),
    ("Chloé;chloe@conges.local;patron;;", "Rôle inconnu : « patron » (salarié, manager ou admin)."),
    ("Chloé;chloe@conges.local;;-1;", REFUS_SOLDES),
    ("Chloé;chloe@conges.local;;2,3;", REFUS_SOLDES),
    ("Chloé;chloe@conges.local;;;beaucoup", REFUS_SOLDES),
    ("Chloé;chloe@conges.local;;;nan", REFUS_SOLDES),
    ("Chloé;chloe@conges.local;;400;", "Les soldes ne peuvent pas dépasser 365 jours."),
    ("x" * 101 + ";chloe@conges.local;;;", "Le nom ne doit pas dépasser 100 caractères."),
])
def test_ligne_refusee_les_autres_traitees(admin, app, ligne, message):
    reponse = importer(admin, fichier_csv(DAVID, ligne))
    assert reponse.status_code == 200
    page = texte(reponse)
    assert "1 compte créé, invitation envoyée" in page
    assert "1 ligne ignorée" in page
    assert f"Ligne 3 : {message}" in page
    assert lire(app, "chloe@conges.local") is None
    assert lire(app, "david@conges.local") is not None


def test_ligne_refusee_sur_un_compte_existant_ne_le_change_pas(admin, app):
    avant = lire(app, "alice@conges.local")
    page = texte(importer(admin, fichier_csv("Alicia;alice@conges.local;patron;1;1")))
    assert "Ligne 2 : Rôle inconnu" in page
    assert lire(app, "alice@conges.local") == avant


def test_e_mail_en_double_dans_le_fichier(admin, app):
    page = texte(importer(admin, fichier_csv(CHLOE, "Chloé bis; Chloe@Conges.local ;manager;;")))
    assert "1 compte créé" in page
    assert "Ligne 3 : Cet e-mail apparaît déjà à la ligne 2 du fichier." in page
    chloe = lire(app, "chloe@conges.local")
    assert (chloe["nom"], chloe["role"]) == ("Chloé", "salarie")
    assert len(emails(app)) == 1


def test_e_mail_d_une_autre_entreprise_refuse_sans_rien_changer(admin, app):
    with app.app_context():
        autre_id = creer_entreprise("Autre")
        inscrire_email("zoe@autre.example", autre_id)
    avant_autre = photo(app, autre_id)
    avant = photo(app)
    page = texte(importer(admin, fichier_csv("Zoé; ZOE@autre.example ;;;")))
    assert "Ligne 2 : Cette adresse ne peut pas être ajoutée." in page
    assert photo(app) == avant
    assert photo(app, autre_id) == avant_autre
    assert emails(app) == []


def test_le_compte_rendu_complet(admin, app):
    contenu = fichier_csv(CHLOE, DAVID, "Alice;alice@conges.local;;30;", "Erreur;pas-un-mail;;;")
    page = texte(importer(admin, contenu, desactiver=True))
    for attendu in ("2 comptes créés, invitations envoyées", "1 compte mis à jour",
                    "comptes désactivés", "1 ligne ignorée",
                    "Ligne 5 : Adresse e-mail invalide."):
        assert attendu in page


# ---------- Départs ----------

def test_sans_la_case_personne_n_est_desactive(admin, app):
    importer(admin, fichier_csv(CHLOE))
    with dans_entreprise(app) as db:
        assert db.execute("SELECT COUNT(*) FROM utilisateurs WHERE actif = 0").fetchone()[0] == 0


def test_avec_la_case_les_absents_sont_desactives_sauf_l_administrateur(admin, app):
    with dans_entreprise(app) as db:
        db.execute("UPDATE utilisateurs SET jeton_activation = 'x', jeton_expire_le = '2999-01-01'"
                   " WHERE email = 'ines@conges.local'")
        db.commit()
    page = texte(importer(admin, fichier_csv(CHLOE, "Alice;alice@conges.local;;;"),
                          desactiver=True))
    # Démo : 8 comptes ; restent Alice, Sophie (qui importe) et Chloé.
    assert "6 comptes désactivés" in page
    with dans_entreprise(app) as db:
        actifs = {l[0] for l in db.execute("SELECT email FROM utilisateurs WHERE actif = 1")}
    assert actifs == {"alice@conges.local", "sophie@conges.local", "chloe@conges.local"}
    ines = lire(app, "ines@conges.local")
    assert (ines["actif"], ines["jeton_activation"]) == (0, None)
    assert connecter(app.test_client(), "Bruno").status_code == 401
    assert admin.get("/admin").status_code == 200  # Sophie reste connectée


def test_une_ligne_refusee_ne_fait_pas_desactiver_son_compte(admin, app):
    importer(admin, fichier_csv(CHLOE, "Alice;alice@conges.local;patron;;"), desactiver=True)
    assert lire(app, "alice@conges.local")["actif"] == 1


def test_aucune_adresse_valide_rien_n_est_desactive(admin, app):
    page = texte(importer(admin, fichier_csv("Chloé;pas-un-mail;;;"), desactiver=True))
    assert "1 ligne ignorée" in page and "<li>1 compte désactivé" not in page
    with dans_entreprise(app) as db:
        assert db.execute("SELECT COUNT(*) FROM utilisateurs WHERE actif = 0").fetchone()[0] == 0


@pytest.mark.parametrize("role", ["salarié", "manager"])
def test_l_administrateur_qui_importe_n_est_jamais_retrograde(admin, app, role):
    avant = lire(app, "sophie@conges.local")
    page = texte(importer(admin, fichier_csv(f"Sophie M.;sophie@conges.local;{role};;", CHLOE),
                          desactiver=True))
    assert f"Ligne 2 : {REFUS_SOI}" in page
    assert lire(app, "sophie@conges.local") == avant
    assert admin.get("/admin").status_code == 200


def test_l_administrateur_peut_mettre_a_jour_son_nom(admin, app):
    importer(admin, fichier_csv("Sophie Martin;sophie@conges.local;admin;;"))
    sophie = lire(app, "sophie@conges.local")
    assert (sophie["nom"], sophie["role"]) == ("Sophie Martin", "admin")


def test_un_autre_administrateur_peut_etre_desactive_ou_retrograde(admin, app):
    importer(admin, fichier_csv("Nora;nora@conges.local;admin;;"))
    importer(admin, fichier_csv("Nora;nora@conges.local;salarié;;"))
    assert lire(app, "nora@conges.local")["role"] == "salarie"
    importer(admin, fichier_csv(CHLOE), desactiver=True)
    assert lire(app, "nora@conges.local")["actif"] == 0


# ---------- Invitations qui ne partent pas ----------

MIDI = datetime(2027, 1, 12, 12, 0)


def limiter(app, admin=200, public=30):
    app.config.update(MAIL_LIMITES_EN_TEST=True, MAINTENANT=MIDI,
                      MAIL_LIMITE_HEURE=public, MAIL_LIMITE_ADMIN_HEURE=admin)


def test_limite_atteinte_comptes_crees_et_invitations_en_attente(admin, app):
    limiter(app, admin=2)
    contenu = fichier_csv(CHLOE, DAVID, "Emma;emma@conges.local;;;", "Fred;fred@conges.local;;;")
    page = texte(importer(admin, contenu))
    assert "4 comptes créés, 2 invitations envoyées" in page
    assert TROP_D_ENVOIS in page
    assert "Envoyer les invitations en attente" in page
    assert "emma@conges.local" in page and "fred@conges.local" in page
    for email in ("emma@conges.local", "fred@conges.local"):
        compte = lire(app, email)
        assert (compte["actif"], compte["jeton_activation"]) == (1, None)
    assert [m["destinataire"] for m in emails(app)] == ["chloe@conges.local",
                                                        "david@conges.local"]

    liste = texte(admin.get("/admin"))
    assert "Envoyer les invitations en attente" in liste
    # Une heure plus tard : le bouton envoie les invitations manquantes (et celles de la démo).
    app.config["MAINTENANT"] = MIDI + timedelta(hours=1)
    app.config["MAIL_LIMITE_ADMIN_HEURE"] = 200
    page = texte(admin.post("/admin/invitations-en-attente", follow_redirects=True))
    assert "6 invitations envoyées." in page
    envoyes = [m["destinataire"] for m in emails(app)][2:]
    assert sorted(envoyes) == sorted(["emma@conges.local", "fred@conges.local",
                                      "ines@conges.local", "karim@conges.local",
                                      "lea@conges.local", "thomas@conges.local"])
    assert "Envoyer les invitations en attente" not in page
    assert app.test_client().get(
        urlsplit(lien_recu(app, "emma@conges.local")).path).status_code == 200


def test_aucune_invitation_envoyee(admin, app):
    limiter(app, admin=0)
    page = texte(importer(admin, fichier_csv(CHLOE)))
    assert "1 compte créé, aucune invitation envoyée" in page
    assert lire(app, "chloe@conges.local") is not None


def test_la_limite_publique_ne_bloque_pas_l_import(admin, app):
    limiter(app, public=0)
    assert "invitation envoyée" in texte(importer(admin, fichier_csv(CHLOE)))
    assert len(emails(app)) == 1


def test_l_import_ne_bloque_pas_les_pages_publiques(admin, app):
    limiter(app, admin=1, public=1)
    importer(admin, fichier_csv(CHLOE))
    app.test_client().post("/mot-de-passe-oublie", data={"email": "alice@conges.local"})
    assert [m["destinataire"] for m in emails(app)] == ["chloe@conges.local",
                                                        "alice@conges.local"]


def test_panne_d_envoi_les_comptes_restent_et_on_s_arrete_au_premier_echec(
        admin, app, monkeypatch):
    essais = []

    def en_panne(destinataire, sujet, corps, delai):
        essais.append(destinataire)
        raise EnvoiImpossible("réseau coupé")

    monkeypatch.setattr("app.emails._transmettre", en_panne)
    page = texte(importer(admin, fichier_csv(CHLOE, DAVID)))
    assert "2 comptes créés, aucune invitation envoyée" in page
    assert "L'envoi des e-mails ne fonctionne pas pour le moment" in page
    assert essais == ["chloe@conges.local"]
    for email in ("chloe@conges.local", "david@conges.local"):
        assert lire(app, email)["jeton_activation"] is None


# ---------- Bouton « Envoyer les invitations en attente » ----------

def test_bouton_visible_seulement_s_il_y_a_des_invitations_en_attente(admin, app):
    page = texte(admin.get("/admin"))
    assert "Envoyer les invitations en attente" in page
    assert "4 comptes à activer sans lien valide" in page
    page = texte(admin.post("/admin/invitations-en-attente", follow_redirects=True))
    assert "4 invitations envoyées." in page
    assert "Envoyer les invitations en attente" not in page
    # Un lien expiré remet le compte en attente.
    with dans_entreprise(app) as db:
        db.execute("UPDATE utilisateurs SET jeton_expire_le = '2000-01-01'"
                   " WHERE email = 'ines@conges.local'")
        db.commit()
    page = texte(admin.get("/admin"))
    assert "1 compte à activer sans lien valide" in page
    assert "1 invitation envoyée." in texte(
        admin.post("/admin/invitations-en-attente", follow_redirects=True))


def test_invitations_en_attente_ignore_les_comptes_desactives_ou_actives(admin, app):
    with dans_entreprise(app) as db:
        db.execute("UPDATE utilisateurs SET actif = 0 WHERE email = 'ines@conges.local'")
        db.commit()
    admin.post("/admin/invitations-en-attente")
    assert sorted(m["destinataire"] for m in emails(app)) == [
        "karim@conges.local", "lea@conges.local", "thomas@conges.local"]


def test_invitations_en_attente_sans_compte_a_inviter(admin, app):
    admin.post("/admin/invitations-en-attente")
    page = texte(admin.post("/admin/invitations-en-attente", follow_redirects=True))
    assert "Aucune invitation en attente." in page
    assert len(emails(app)) == 4


def test_invitations_en_attente_limite_atteinte(admin, app):
    limiter(app, admin=1)
    page = texte(admin.post("/admin/invitations-en-attente", follow_redirects=True))
    assert "1 invitation envoyée." in page
    assert TROP_D_ENVOIS in page
    assert "3 comptes à activer sans lien valide" in page


def test_invitations_en_attente_panne(admin, app, monkeypatch):
    def en_panne(*args):
        raise EnvoiImpossible("réseau coupé")

    monkeypatch.setattr("app.emails._transmettre", en_panne)
    page = texte(admin.post("/admin/invitations-en-attente", follow_redirects=True))
    assert "L'e-mail n'a pas pu être envoyé à" in page
    assert "invitations envoyées" not in page


def test_nouvelle_entreprise_importe_sa_liste(app):
    """Une entreprise qui vient de s'inscrire n'a que son administrateur : elle importe."""
    client = app.test_client()
    client.post("/inscription", data={"entreprise": "Atelier", "nom": "Paul",
                                      "email": "paul@atelier.example"})
    choisir(client, lien_recu(app, "paul@atelier.example"), "paul-secret-2026")
    client.post("/connexion", data={"email": "paul@atelier.example",
                                    "mot_de_passe": "paul-secret-2026"})
    page = texte(client.get("/admin"))
    assert "Importez la liste des employés pour créer leurs comptes" in page
    page = texte(importer(client, fichier_csv("Léo;leo@atelier.example;;;")))
    assert "1 compte créé, invitation envoyée" in page
    assert lien_recu(app, "leo@atelier.example").startswith("http://localhost/activer/2/")
    assert lire(app, "leo@atelier.example", 2)["solde_conges_payes"] == 25
    assert lire(app, "leo@atelier.example") is None  # rien dans la démo



# ---------- Fichiers piégés ou abîmés (revue, round 1) ----------

def remplacer_dans_le_zip(contenu: bytes, remplacements: dict, retirer=()) -> bytes:
    """Le même classeur, avec certains fichiers internes remplacés ou retirés."""
    import zipfile
    entree, sortie = zipfile.ZipFile(io.BytesIO(contenu)), io.BytesIO()
    with zipfile.ZipFile(sortie, "w", zipfile.ZIP_DEFLATED) as zip_sortie:
        for info in entree.infolist():
            if info.filename in retirer:
                continue
            donnees = remplacements.get(info.filename, entree.read(info.filename))
            zip_sortie.writestr(info.filename, donnees)
        for nom, donnees in remplacements.items():  # fichiers ajoutés
            if nom not in entree.namelist():
                zip_sortie.writestr(nom, donnees)
    return sortie.getvalue()


FEUILLE = "xl/worksheets/sheet1.xml"
ENTETE_FEUILLE = ('<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns='
                  '"http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
                  '<row r="1"><c r="A1" t="inlineStr"><is><t>Nom</t></is></c>'
                  '<c r="B1" t="inlineStr"><is><t>E-mail</t></is></c></row>')


def feuille_creuse(lignes_vides: int) -> bytes:
    """Un classeur sans <dimension>, avec une foule de lignes vides après les en-têtes."""
    xml = (ENTETE_FEUILLE + "<row/>" * lignes_vides + "</sheetData></worksheet>").encode()
    return remplacer_dans_le_zip(classeur(["Nom", "E-mail"]), {FEUILLE: xml})


def refuse_le_fichier(admin, app, contenu, message, nom="liste.xlsx"):
    avant = photo(app)
    reponse = importer(admin, contenu, nom=nom)
    assert reponse.status_code == 400
    assert message in texte(reponse)
    assert photo(app) == avant and emails(app) == []


def test_feuille_creuse_refusee_vite(admin, app):
    import time
    contenu = feuille_creuse(150_000)  # moins de 10 Mo une fois décompressée
    debut = time.monotonic()
    refuse_le_fichier(admin, app, contenu, "Le fichier dépasse 2 000 lignes")
    assert time.monotonic() - debut < 2


def test_bombe_xlsx_refusee_avant_la_lecture(admin, app):
    import time
    contenu = feuille_creuse(3_000_000)  # 18 Mo décompressés, quelques dizaines de Ko
    assert len(contenu) < 1024 * 1024
    debut = time.monotonic()
    refuse_le_fichier(admin, app, contenu, "Le fichier Excel est trop volumineux")
    assert time.monotonic() - debut < 2


def test_taux_de_compression_extreme_refuse():
    contenu = remplacer_dans_le_zip(classeur(["Nom", "E-mail"]),
                                    {"xl/remplissage.xml": b" " * 5_000_000})
    with pytest.raises(RegleViolee, match="trop volumineux"):
        lire_fichier("liste.xlsx", contenu)


def test_lignes_vides_en_trop_dans_un_csv_refusees():
    contenu = fichier_csv("Chloé;chloe@conges.local", *[""] * 3000, entetes="Nom;E-mail")
    with pytest.raises(RegleViolee, match="Le fichier dépasse 2 000 lignes"):
        lire_fichier("liste.csv", contenu)


def test_quelques_lignes_vides_restent_acceptees():
    contenu = fichier_csv(*[""] * 100, "Chloé;chloe@conges.local", entetes="Nom;E-mail")
    assert len(lire_fichier("liste.csv", contenu)) == 1


@pytest.mark.parametrize("contenu", [
    # Guillemet jamais fermé, suivi d'un long texte.
    fichier_csv('"Bob;bob@conges.local', "x" * 200_000, entetes="Nom;E-mail"),
    # Un champ démesuré.
    fichier_csv("y" * 50_000 + ";bob@conges.local", entetes="Nom;E-mail"),
])
def test_csv_mal_forme_refuse_proprement(admin, app, contenu):
    refuse_le_fichier(admin, app, contenu, "Le fichier CSV est illisible", nom="liste.csv")


@pytest.mark.parametrize("remplacements, retirer", [
    ({FEUILLE: (ENTETE_FEUILLE + "<row><c r=").encode()}, ()),           # XML abîmé
    ({FEUILLE: b"pas du xml"}, ()),
    ({}, (FEUILLE,)),                                                    # feuille absente
    ({"xl/workbook.xml": b'<?xml version="1.0"?><workbook xmlns="http://schemas.'
      b'openxmlformats.org/spreadsheetml/2006/main"><sheets/></workbook>'}, ()),  # aucune feuille
    ({}, ("[Content_Types].xml",)),
])
def test_xlsx_abime_refuse_proprement(admin, app, remplacements, retirer):
    contenu = remplacer_dans_le_zip(classeur(["Nom", "E-mail"], ["Chloé", "c@x.org"]),
                                    remplacements, retirer)
    refuse_le_fichier(admin, app, contenu, "Le fichier Excel est illisible")


def test_colonne_e_mail_loin_a_droite():
    entetes = [f"Colonne {n}" for n in range(120)] + ["Nom", "E-mail"]
    contenu = classeur(entetes, [""] * 120 + ["Chloé", "chloe@conges.local"])
    (ligne,) = lire_fichier("liste.xlsx", contenu)
    assert (ligne["nom"], ligne["email"]) == ("Chloé", "chloe@conges.local")


def test_separateur_detecte_sur_la_premiere_ligne_remplie():
    contenu = b"\r\n\r\nNom,E-mail\r\nChlo\xc3\xa9,chloe@conges.local\r\n"
    (ligne,) = lire_fichier("liste.csv", contenu)
    assert (ligne["nom"], ligne["email"]) == ("Chloé", "chloe@conges.local")


def test_prenom_sans_nom_ligne_refusee(admin, app):
    contenu = fichier_csv("Bob;;bob@conges.local", "Chloé;Martin;chloe@conges.local",
                          entetes="Prénom;Nom;E-mail")
    page = texte(importer(admin, contenu))
    assert "Ligne 2 : Le nom est obligatoire." in page
    assert lire(app, "bob@conges.local") is None
    assert lire(app, "chloe@conges.local")["nom"] == "Chloé Martin"


# ---------- Synchronisation tout ou rien ----------

def test_panne_en_cours_d_import_rien_n_est_garde(admin, app, monkeypatch):
    import sqlite3
    from app import import_employes
    vraie, appels = import_employes.creer_compte, []

    def en_panne_au_troisieme(*args, **kwargs):
        appels.append(args[2])
        if len(appels) == 3:
            raise sqlite3.OperationalError("database is locked")
        return vraie(*args, **kwargs)

    monkeypatch.setattr(import_employes, "creer_compte", en_panne_au_troisieme)
    avant = photo(app)
    contenu = fichier_csv(CHLOE, "Alice;alice@conges.local;;30;", DAVID,
                          "Emma;emma@conges.local;;;")
    reponse = importer(admin, contenu, desactiver=True)
    assert reponse.status_code == 500
    assert "rien n'a été modifié" in texte(reponse)
    assert appels == ["chloe@conges.local", "david@conges.local", "emma@conges.local"]
    assert photo(app) == avant  # ni compte, ni mise à jour, ni désactivation, ni annuaire
    assert emails(app) == []


def test_les_invitations_partent_apres_l_enregistrement(admin, app, monkeypatch):
    vus = []

    def transmettre(destinataire, sujet, corps, delai):
        # Au moment de l'envoi, le compte est déjà enregistré (visible d'une autre connexion).
        vus.append(lire(app, destinataire) is not None)

    monkeypatch.setattr("app.emails._transmettre", transmettre)
    importer(admin, fichier_csv(CHLOE, DAVID))
    assert vus == [True, True]


# ---------- Adresse d'une autre entreprise : message neutre ----------

def test_adresse_d_une_autre_entreprise_message_neutre(admin, app):
    with app.app_context():
        autre_id = creer_entreprise("Autre")
        inscrire_email("zoe@autre.example", autre_id)
    page = texte(importer(admin, fichier_csv("Zoé;zoe@autre.example;;;")))
    assert "Ligne 2 : Cette adresse ne peut pas être ajoutée." in page
    assert "autre entreprise" not in page


# ---------- Limites d'envoi par entreprise et par destinataire ----------

def test_quota_des_administrateurs_par_entreprise(admin, app):
    limiter(app, admin=2)
    with app.app_context():
        autre_id = creer_entreprise("Autre")
    with dans_entreprise(app, autre_id) as db:
        db.execute("INSERT INTO utilisateurs (nom, email, mot_de_passe_hash, role,"
                   " solde_conges_payes, solde_rtt) VALUES ('Ada', 'ada@autre.example', ?,"
                   " 'admin', 0, 0)", (generate_password_hash("ada-secret-2026"),))
        db.commit()
        inscrire_email("ada@autre.example", autre_id)
    page = texte(importer(admin, fichier_csv(CHLOE, DAVID, "Emma;emma@conges.local;;;")))
    assert "3 comptes créés, 2 invitations envoyées" in page
    # L'autre entreprise a son propre quota : la démo ne l'a pas entamé.
    autre = app.test_client()
    autre.post("/connexion", data={"email": "ada@autre.example",
                                   "mot_de_passe": "ada-secret-2026"})
    page = texte(importer(autre, fichier_csv("Léo;leo@autre.example;;;",
                                             "Max;max@autre.example;;;")))
    assert "2 comptes créés, invitations envoyées" in page


def test_ancienne_table_des_envois_completee_avec_l_entreprise(app, tmp_path):
    from app import create_app
    with app.app_context(), get_plateforme() as plateforme:
        plateforme.execute("DROP TABLE envois")
        plateforme.execute("CREATE TABLE envois (destinataire TEXT NOT NULL,"
                           " moment TEXT NOT NULL, categorie TEXT NOT NULL DEFAULT 'public')")
    autre = create_app({"TESTING": True, "DOSSIER_DONNEES": str(tmp_path)})
    with autre.app_context():
        colonnes = [c["name"] for c in get_plateforme().execute("PRAGMA table_info(envois)")]
    assert "entreprise_id" in colonnes


def test_limite_par_destinataire_message_distinct(admin, app):
    limiter(app)
    app.config["MAIL_LIMITE_DESTINATAIRE"] = 0
    page = texte(importer(admin, fichier_csv(CHLOE)))
    assert "1 compte créé, aucune invitation envoyée" in page
    assert TROP_D_ENVOIS not in page
    assert "déjà reçu plusieurs e-mails dans l'heure" in page
    page = texte(admin.post("/admin/invitations-en-attente", follow_redirects=True))
    assert TROP_D_ENVOIS not in page
    assert "déjà reçu plusieurs e-mails dans l'heure" in page
