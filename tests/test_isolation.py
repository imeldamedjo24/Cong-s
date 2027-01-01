"""Isolation entre entreprises : « tests d'attaque » (spec, section 5).

Deux entreprises ont des comptes et des demandes aux mêmes numéros. A est la démo, B est
créée à côté. Tout ce qui appartient à A contient « SecretA » (ou une adresse de la démo),
tout ce qui appartient à B contient « SecretB » : aucune page vue depuis l'une ne doit
contenir la marque de l'autre, et aucune action ne doit toucher la base de l'autre.

Les données sans texte (soldes, dates, types, demandes « nouvelles ») diffèrent aussi : sans
cela, lire la base de l'autre pour ces seules valeurs passerait inaperçu."""
import io
import os
import re
from dataclasses import dataclass
from datetime import date

import pytest
from werkzeug.security import generate_password_hash

from app.db import UTILISATEURS_INITIAUX, dossier_entreprise, dossier_uploads, get_db
from app.demandes import creer_demande, decider
from app.plateforme import creer_entreprise, get_plateforme, inscrire_email
from tests.conftest import (connecter, dans_entreprise, emails, fichier_csv, importer,
                            lien_recu)

AUJOURD_HUI = date(2026, 12, 30)
CALENDRIER = "/manager/calendrier?mois=2027-03"

# Mêmes numéros et mêmes rôles que la démo : 1 et 2 salariés, 3 manager, 4 admin, 5 à activer.
COMPTES_B = [
    (1, "Bea SecretB", "bea@secretb.example", "bea-secretb-2026", "salarie"),
    (2, "Bob SecretB", "bob@secretb.example", "bob-secretb-2026", "salarie"),
    (3, "Manu SecretB", "manu@secretb.example", "manu-secretb-2026", "manager"),
    (4, "Ada SecretB", "ada@secretb.example", "ada-secretb-2026", "admin"),
    (5, "Nina SecretB", "nina@secretb.example", None, "salarie"),
]

ROLES = ["salarie", "manager", "admin"]

# Demandes en mars et avril 2027 : (salarié, type, premier jour, dernier jour, fin à midi).
# 1 et 2 se chevauchent, 3 est acceptée, 4 reste en attente, « seul » a un numéro propre.
DEMANDES = {
    "SecretA": {
        1: (1, "maladie", date(2027, 3, 1), date(2027, 3, 3), False),
        2: (2, "maladie", date(2027, 3, 2), date(2027, 3, 4), False),
        3: (1, "conges_payes", date(2027, 3, 15), date(2027, 3, 16), False),
        4: (1, "conges_payes", date(2027, 4, 6), date(2027, 4, 7), False),
        "seul": (1, "maladie", date(2027, 3, 22), date(2027, 3, 23), False),
    },
    "SecretB": {
        1: (1, "evenement_familial", date(2027, 3, 8), date(2027, 3, 10), True),
        2: (2, "evenement_familial", date(2027, 3, 9), date(2027, 3, 11), False),
        3: (1, "rtt", date(2027, 3, 18), date(2027, 3, 18), False),
        4: (1, "conges_payes", date(2027, 4, 8), date(2027, 4, 8), False),
        "seul": (1, "maladie", date(2027, 3, 25), date(2027, 3, 26), False),
    },
}
SOLDES_B = (17.5, 7.5)  # la démo (A) a 25 et 10
AVEC_JUSTIFICATIF = {"maladie", "evenement_familial"}

# Visite du manager de A postérieure à toutes les demandes : aucune n'est « nouvelle ».
# C'est bien à la démo (n° 1, la base lue par défaut en cas d'erreur) de ne rien avoir de
# nouveau : la date de visite vient toujours de la bonne base, seuls les numéros changent.
VISITE_MANAGER = {"SecretA": "2999-01-01", "SecretB": "2000-01-01"}


def _cases(jours, teinte, libelle, attente=True, classes="absence"):
    classes += " attente" if attente else ""
    titre = f"{libelle}, {'en attente' if attente else 'acceptée'}"
    return {jour: (classes, teinte, titre) for jour in jours}


# Ce que chaque entreprise doit lire sur ses pages : soldes, calendrier, demandes.
ATTENDU = {
    "SecretA": {
        "salarie": ["Congés payés 23 j", "dont 2 j en attente", "RTT 10 j",
                    "Votre demande du 15/03–16/03 (Congés payés) a été acceptée."],
        "admin": "CP 25 j<br>RTT 10 j",
        "fiche": ['value="23"', 'value="10"'],
        "manager": ["Maladie, 01/03–03/03", "Maladie, 02/03–04/03"],
        "calendrier": {
            "Alice SecretA": {**_cases((1, 2, 3, 22, 23), "#e8577a", "Maladie"),
                              **_cases((15, 16), "#f2a900", "Congés payés", False)},
            "Bruno SecretA": _cases((2, 3, 4), "#e8577a", "Maladie"),
        },
    },
    "SecretB": {
        "salarie": ["Congés payés 17,5 j", "dont 1 j en attente", "RTT 6,5 j",
                    "Votre demande du 18/03–18/03 (RTT) a été acceptée."],
        "admin": "CP 17,5 j<br>RTT 7,5 j",
        "fiche": ['value="17,5"', 'value="6,5"'],
        "manager": ["Événement familial, 08/03–10/03 (fin à midi)",
                    "Événement familial, 09/03–11/03"],
        "calendrier": {
            "Bea SecretB": {
                **_cases((8, 9), "#a874d6", "Événement familial"),
                10: ("absence attente demi-matin", "#a874d6",
                     "Événement familial, en attente, matin"),
                **_cases((18,), "#1fa79a", "RTT", False),
                **_cases((25, 26), "#e8577a", "Maladie")},
            "Bob SecretB": _cases((9, 10, 11), "#a874d6", "Événement familial"),
        },
    },
}


@dataclass
class Entreprise:
    id: int
    marque: str      # présente dans toutes ses données saisies
    comptes: dict    # rôle -> (e-mail, mot de passe)
    a_activer: str   # e-mail du compte n° 5, sans mot de passe
    seul: int        # numéro (compte et demande) qui n'existe que chez elle

    @property
    def logo(self):
        return b"\x89PNG\r\n\x1a\n" + self.marque.encode()

    def octets(self, numero):
        return f"%PDF-1.4 {self.marque} {numero}".encode()

    @property
    def secrets(self):
        """Tout ce qui ne doit jamais apparaître chez l'autre, en minuscules."""
        if self.id == 1:
            return ["secreta"] + [ligne[1] for ligne in UTILISATEURS_INITIAUX]
        return ["secretb"]


def _remplir(app, ent):
    """Les demandes de DEMANDES, avec un justificatif quand le type l'exige."""
    m = ent.marque
    with dans_entreprise(app, ent.id) as db:
        # Un compte que l'autre entreprise n'a pas.
        db.execute("INSERT INTO utilisateurs (id, nom, email, role, solde_conges_payes,"
                   " solde_rtt) VALUES (?, ?, ?, 'salarie', 25, 10)",
                   (ent.seul, f"Seul {m}", f"seul@{m.lower()}.example"))
        if m == "SecretB":
            db.execute("UPDATE utilisateurs SET solde_conges_payes = ?, solde_rtt = ?",
                       SOLDES_B)
        db.commit()
        inscrire_email(f"seul@{m.lower()}.example", ent.id)

        for cle, (utilisateur, type_, debut, fin, fin_matin) in DEMANDES[m].items():
            numero = ent.seul if cle == "seul" else cle
            fichier = None
            if type_ in AVEC_JUSTIFICATIF:
                fichier = (f"preuve{numero}-{m}.pdf", ent.octets(numero))
            cree = creer_demande(db, utilisateur, type_, debut, fin, f"Motif{m}{numero}",
                                 fichier, dossier_uploads(), AUJOURD_HUI,
                                 fin_matin=fin_matin)
            if cle == "seul":
                db.execute("UPDATE demandes SET id = ? WHERE id = ?", (numero, cree))
                db.commit()
            else:
                assert cree == numero
        decider(db, 3, True, f"Commentaire{m}", 3)
        # Dernière visite ancienne : les salariés voient les bandeaux de décision.
        db.execute("UPDATE utilisateurs SET derniere_visite = '2000-01-01'")
        db.execute("UPDATE utilisateurs SET derniere_visite = ? WHERE role = 'manager'",
                   (VISITE_MANAGER[m],))
        db.commit()


def code_propre(ent):
    """Le code d'un type de congé qui n'existe que dans cette entreprise."""
    return f"type_{ent.marque.lower()}"


def _regler(app, ent):
    """Un logo, deux fermetures (n° 1 et n° « seul ») hors des mois des demandes et un type
    de congé propre ; chez B, l'événement familial est lavande."""
    with dans_entreprise(app, ent.id) as db:
        db.execute("INSERT INTO types_conge (code, libelle, couleur, justificatif, decompte,"
                   " passe_autorise, ordre) VALUES (?, ?, 'ardoise', 0, 'aucun', 0, 9)",
                   (code_propre(ent), f"Type {ent.marque}"))
        if ent.marque == "SecretB":
            db.execute("UPDATE types_conge SET couleur = 'lavande'"
                       " WHERE code = 'evenement_familial'")
        for numero, jour in ((1, 9), (ent.seul, 10)):
            db.execute("INSERT INTO fermetures (id, date, libelle) VALUES (?, ?, ?)",
                       (numero, f"2027-08-{jour:02d}", f"Pont {ent.marque}"))
        db.commit()
        with open(os.path.join(dossier_entreprise(ent.id), "logo.png"), "wb") as fichier:
            fichier.write(ent.logo)


@pytest.fixture
def entreprises(app):
    app.config["AUJOURD_HUI"] = AUJOURD_HUI
    a = Entreprise(
        id=1, marque="SecretA", a_activer="ines@conges.local", seul=41,
        comptes={"salarie": ("alice@conges.local", "alice2026"),
                 "manager": ("marc@conges.local", "marc2026"),
                 "admin": ("sophie@conges.local", "sophie2026")})
    with dans_entreprise(app, 1) as db:
        db.execute("UPDATE utilisateurs SET nom = nom || ' SecretA'")
        db.execute("UPDATE parametres SET nom = 'Entreprise SecretA'")
        db.commit()
    with app.app_context():
        b_id = creer_entreprise("Entreprise SecretB")
        db = get_db()
        for numero, nom, email, mot_de_passe, role in COMPTES_B:
            db.execute(
                "INSERT INTO utilisateurs (id, nom, email, mot_de_passe_hash, role,"
                " solde_conges_payes, solde_rtt) VALUES (?, ?, ?, ?, ?, 25, 10)",
                (numero, nom, email,
                 generate_password_hash(mot_de_passe) if mot_de_passe else None, role))
            db.commit()
            inscrire_email(email, b_id)
    par_role = {role: (email, mdp) for n, _, email, mdp, role in COMPTES_B if n in (1, 3, 4)}
    b = Entreprise(id=b_id, marque="SecretB", a_activer="nina@secretb.example", seul=42,
                   comptes=par_role)
    for ent in (a, b):
        _remplir(app, ent)
        _regler(app, ent)
    return {"A": a, "B": b}


@pytest.fixture(params=[("A", "B"), ("B", "A")], ids=["A-contre-B", "B-contre-A"])
def camps(request, entreprises):
    """(la sienne, l'autre)."""
    return entreprises[request.param[0]], entreprises[request.param[1]]


def client_de(app, ent, role):
    client = app.test_client()
    email, mot_de_passe = ent.comptes[role]
    reponse = client.post("/connexion", data={"email": email, "mot_de_passe": mot_de_passe})
    assert reponse.headers["Location"] == "/" + role
    return client


def photo(app, ent):
    """Tout ce qu'une entreprise possède : lignes, fichiers et annuaire."""
    with dans_entreprise(app, ent.id) as db:
        lignes = {
            table: [tuple(ligne) for ligne in db.execute(f"SELECT * FROM {table} ORDER BY id")]
            for table in ("utilisateurs", "demandes", "parametres", "fermetures")
        }
        lignes["types_conge"] = [tuple(ligne) for ligne in db.execute(
            "SELECT * FROM types_conge ORDER BY code")]
        fichiers = {}
        for nom in sorted(os.listdir(dossier_uploads())):
            with open(os.path.join(dossier_uploads(), nom), "rb") as fichier:
                fichiers[nom] = fichier.read()
        dossier = dossier_entreprise(ent.id)
        for nom in ("logo.png", "logo.jpg"):
            if os.path.exists(os.path.join(dossier, nom)):
                with open(os.path.join(dossier, nom), "rb") as fichier:
                    fichiers[nom] = fichier.read()
        annuaire = [tuple(ligne) for ligne in get_plateforme().execute(
            "SELECT * FROM annuaire WHERE entreprise_id = ? ORDER BY email", (ent.id,))]
    return lignes, fichiers, annuaire


def ligne(app, ent, table, numero):
    with dans_entreprise(app, ent.id) as db:
        return dict(db.execute(f"SELECT * FROM {table} WHERE id = ?", (numero,)).fetchone())


def verifier_sans_fuite(reponse, autre):
    # Décodage tolérant : /logo renvoie une image, qui est vérifiée elle aussi.
    texte = (str(reponse.headers) + reponse.get_data().decode("utf-8", "replace")).lower()
    for secret in autre.secrets:
        assert secret not in texte, f"fuite de {secret!r} sur {reponse.request.path}"


def formulaire_compte(ent, **changements):
    email = ent.comptes["salarie"][0]
    return {"nom": f"Renomme {ent.marque}", "email": email, "role": "salarie",
            "solde_conges_payes": "20", "solde_rtt": "5", "actif": "on", **changements}


def toutes_les_requetes(ent, autre, role):
    """Chaque liste et chaque route à numéro, avec le n° 1 puis avec un numéro qui
    n'existe que dans l'autre entreprise. (méthode, adresse, données, statut attendu)"""
    mot_de_passe = ent.comptes[role][1]

    def statut(salarie, manager, admin):
        return {"salarie": salarie, "manager": manager, "admin": admin}[role]

    requetes = [
        ("get", "/salarie", None, statut(200, 403, 403)),
        ("get", "/manager", None, statut(403, 200, 403)),
        ("get", CALENDRIER, None, statut(403, 200, 403)),
        ("get", "/admin", None, statut(403, 403, 200)),
        ("get", "/compte", None, 200),
        ("get", "/logo", None, 200),
        ("get", "/admin/parametres", None, statut(403, 403, 200)),
        ("post", "/admin/parametres",
         {"nom": f"Nouveau nom {ent.marque}", "solde_conges_payes": "12",
          "solde_rtt": "3", "zone": "alsace_moselle"}, statut(403, 403, 302)),
        ("post", "/admin/parametres/logo/supprimer", None, statut(403, 403, 302)),
        ("get", "/admin/types", None, statut(403, 403, 200)),
    ]
    # Types de congé : un code des deux entreprises, puis un code que seule l'autre a.
    for code in ("conges_payes", code_propre(autre)):
        ici = code == "conges_payes"
        requetes += [
            ("post", f"/admin/types/{code}",
             {"libelle": f"Congés {ent.marque}", "couleur": "ciel",
              "decompte": "conges_payes"}, statut(403, 403, 302 if ici else 404)),
            ("post", f"/admin/types/{code}/desactiver", None,
             statut(403, 403, 302 if ici else 404)),
            ("post", f"/admin/types/{code}/activer", None,
             statut(403, 403, 302 if ici else 404)),
            # Utilisé chez soi : suppression refusée.
            ("post", f"/admin/types/{code}/supprimer", None,
             statut(403, 403, 400 if ici else 404)),
        ]
    for numero in (1, autre.seul):
        ici = numero == 1  # sinon le numéro n'existe pas chez soi
        requetes += [
            ("get", f"/justificatifs/{numero}", None,
             statut(200, 200, 403) if ici else 404),
            ("post", f"/admin/parametres/fermetures/{numero}/supprimer", None,
             statut(403, 403, 302 if ici else 404)),
            ("get", f"/admin/comptes/{numero}", None,
             statut(403, 403, 200 if ici else 404)),
            ("post", f"/admin/comptes/{numero}", formulaire_compte(ent),
             statut(403, 403, 302 if ici else 404)),
            ("post", f"/admin/comptes/{numero}/lien", None,
             statut(403, 403, 302 if ici else 404)),
            ("post", f"/demandes/{numero}/decider",
             {"decision": "accepter", "commentaire": f"Vu {ent.marque}"},
             statut(403, 302 if ici else 404, 403)),
            # Numéro inconnu : redirection avec un message de refus.
            ("post", f"/demandes/{numero}/annuler", None, statut(302, 403, 403)),
        ]
    requetes += [
        # Après les suppressions : le nouveau numéro ne doit pas tomber sur « autre.seul ».
        ("post", "/admin/parametres/fermetures",
         {"date": "2027-08-11", "libelle": f"Autre pont {ent.marque}"},
         statut(403, 403, 302)),
        ("post", "/salarie/demandes",
         {"type": "rtt", "date_debut": "2027-04-05", "date_fin": "2027-04-05",
          "motif": f"Nouveau {ent.marque}"}, statut(302, 403, 403)),
        ("get", "/admin/import", None, statut(403, 403, 200)),
        ("get", "/admin/import/modele.csv", None, statut(403, 403, 200)),
        # Une adresse neuve et une adresse de l'autre entreprise (ligne refusée).
        ("post", "/admin/import", {"fichier": (io.BytesIO(fichier_csv(
            f"Neuf {ent.marque};neuf@{ent.marque.lower()}.example;salarié;20;5",
            f"Pris {ent.marque};{autre.comptes['salarie'][0]};manager;1;1")),
            "employes.csv")}, statut(403, 403, 200)),
        ("post", "/admin/invitations-en-attente", None, statut(403, 403, 302)),
        ("post", "/admin/types", {"libelle": f"Nouveau type {ent.marque}",
                                  "couleur": "ciel", "decompte": "aucun"},
         statut(403, 403, 302)),
        ("post", f"/admin/types/{code_propre(ent)}/supprimer", None, statut(403, 403, 302)),
        ("post", "/compte", {"mot_de_passe_actuel": mot_de_passe,
                             "nouveau_mot_de_passe": f"neuf-{ent.marque}",
                             "confirmation": f"neuf-{ent.marque}"}, 302),
    ]
    return requetes


@pytest.mark.parametrize("role", ROLES)
def test_aucune_route_ne_montre_ni_ne_touche_l_autre_entreprise(app, camps, role):
    ent, autre = camps
    client = client_de(app, ent, role)
    avant = photo(app, autre)
    for methode, url, donnees, attendu in toutes_les_requetes(ent, autre, role):
        reponse = getattr(client, methode)(url, data=donnees)
        assert reponse.status_code == attendu, (methode, url)
        verifier_sans_fuite(reponse, autre)
        if reponse.status_code == 302:  # la page d'arrivée et son message
            verifier_sans_fuite(client.get(reponse.headers["Location"]), autre)
        with client.session_transaction() as session:
            assert session["entreprise_id"] == ent.id, url
        assert photo(app, autre) == avant, url
    for message in emails(app):
        assert message["destinataire"] not in [entree[0] for entree in avant[2]]
        assert f"/activer/{autre.id}/" not in message["corps"]
        for secret in autre.secrets:
            assert secret not in str(message).lower()


@pytest.mark.parametrize("role, url, attendus", [
    ("salarie", "/salarie", ["preuve1-{m}.pdf", "Commentaire{m}", "/justificatifs/1"]),
    ("manager", "/manager", ["Motif{m}1", "Motif{m}2"]),
    ("manager", CALENDRIER, ["{m}"]),
    ("admin", "/admin", ["Seul {m}"]),
    ("admin", "/admin/comptes/1", ["{m}"]),
    ("admin", "/admin/types", ["Type {m}"]),
])
def test_chaque_page_montre_bien_les_donnees_de_son_entreprise(app, camps, role, url,
                                                               attendus):
    """Témoin : sans lui, une page vide passerait les tests d'absence."""
    ent, autre = camps
    reponse = client_de(app, ent, role).get(url)
    assert reponse.status_code == 200
    for attendu in attendus:
        assert attendu.format(m=ent.marque) in reponse.get_data(as_text=True)
    verifier_sans_fuite(reponse, autre)


def cases_d_absence(page):
    """{nom: {jour: (classes, titre)}} pour les salariés qui ont au moins une absence."""
    calendrier = {}
    for nom, corps in re.findall(r'<th scope="row">(.*?)</th>(.*?)</tr>', page, re.S):
        absences = {}
        for jour, attributs in enumerate(re.findall(r"<td([^>]*)>", corps), start=1):
            trouve = re.fullmatch(
                r' class="(absence[^"]*)" style="--couleur: ([^"]*)" title="([^"]*)"', attributs)
            if trouve:
                absences[jour] = trouve.groups()
        if absences:
            calendrier[nom] = absences
    return calendrier


def test_calendrier_montre_les_absences_de_son_entreprise(app, camps):
    ent, _ = camps
    page = client_de(app, ent, "manager").get(CALENDRIER).get_data(as_text=True)
    assert cases_d_absence(page) == ATTENDU[ent.marque]["calendrier"]


@pytest.mark.parametrize("role, url, cle", [
    ("salarie", "/salarie", "salarie"),
    ("manager", "/manager", "manager"),
    ("admin", "/admin", "admin"),
    ("admin", "/admin/comptes/1", "fiche"),
])
def test_soldes_dates_et_types_de_son_entreprise(app, camps, role, url, cle):
    ent, autre = camps
    page = client_de(app, ent, role).get(url).get_data(as_text=True)

    def valeurs(entreprise):
        attendu = ATTENDU[entreprise.marque][cle]
        return [attendu] if isinstance(attendu, str) else attendu

    for valeur in valeurs(ent):
        assert valeur in page
    for valeur in valeurs(autre):
        if valeur not in valeurs(ent) and cle != "fiche":
            assert valeur not in page


def test_badge_nouveau_selon_la_visite_de_son_manager(app, camps):
    """Chez B toutes les demandes en attente sont nouvelles, chez A aucune."""
    ent, _ = camps
    page = client_de(app, ent, "manager").get("/manager").get_data(as_text=True)
    nouvelles = 4 if ent.marque == "SecretB" else 0  # n° 1, 2, 4 et « seul »
    assert page.count('<span class="badge">Nouveau</span>') == nouvelles
    assert ("depuis votre dernière visite" in page) == bool(nouvelles)


@pytest.mark.parametrize("role", ["salarie", "manager"])
def test_justificatif_1_est_celui_de_son_entreprise(app, camps, role):
    ent, _ = camps
    reponse = client_de(app, ent, role).get("/justificatifs/1")
    assert reponse.status_code == 200
    assert reponse.data == ent.octets(1)
    assert f"preuve1-{ent.marque}.pdf" in reponse.headers["Content-Disposition"]


def test_logo_de_son_entreprise_seulement(app, camps):
    """L'admin de B ne peut pas obtenir le logo de A (et inversement)."""
    ent, autre = camps
    client = client_de(app, ent, "admin")
    for url in ("/logo", f"/logo?entreprise_id={autre.id}"):
        reponse = client.get(url)
        assert reponse.data == ent.logo
        reponse.close()
    assert client.get(f"/logo/{autre.id}").status_code == 404


def test_fichiers_ranges_dans_le_dossier_de_leur_entreprise(app, tmp_path, camps):
    """Les chemins sont écrits en dur : les noms de fichiers étant aléatoires, un dossier
    commun à toutes les entreprises passerait inaperçu dans les pages."""
    ent, autre = camps

    def contenus(entreprise):
        dossier = tmp_path / "entreprises" / str(entreprise.id) / "uploads"
        return sorted(fichier.read_bytes() for fichier in dossier.iterdir())

    def justificatifs(entreprise):
        return [entreprise.octets(entreprise.seul if cle == "seul" else cle)
                for cle, demande in DEMANDES[entreprise.marque].items()
                if demande[1] in AVEC_JUSTIFICATIF]

    avant_autre = contenus(autre)
    assert avant_autre == sorted(justificatifs(autre))
    envoye = ent.octets("envoye")
    reponse = client_de(app, ent, "salarie").post("/salarie/demandes", data={
        "type": "maladie", "date_debut": "2027-05-10", "date_fin": "2027-05-10",
        "justificatif": (io.BytesIO(envoye), "arret.pdf")})
    assert reponse.status_code == 302
    assert contenus(ent) == sorted([envoye] + justificatifs(ent))
    assert contenus(autre) == avant_autre


def test_type_qui_n_existe_que_chez_l_autre_est_refuse(app, camps):
    ent, autre = camps
    avant, avant_autre = photo(app, ent), photo(app, autre)
    reponse = client_de(app, ent, "salarie").post("/salarie/demandes", data={
        "type": code_propre(autre), "date_debut": "2027-05-10", "date_fin": "2027-05-10"})
    assert reponse.status_code == 400
    assert "Ce type de congé n&#39;est plus disponible." in reponse.get_data(as_text=True)
    verifier_sans_fuite(reponse, autre)
    assert (photo(app, ent), photo(app, autre)) == (avant, avant_autre)


def test_justificatif_1_refuse_a_l_admin(app, camps):
    ent, _ = camps
    assert client_de(app, ent, "admin").get("/justificatifs/1").status_code == 403


@pytest.mark.parametrize("role, methode, url", [
    ("salarie", "get", "/justificatifs/{}"),
    ("manager", "get", "/justificatifs/{}"),
    ("manager", "post", "/demandes/{}/decider"),
    ("admin", "get", "/admin/comptes/{}"),
    ("admin", "post", "/admin/comptes/{}/lien"),
])
def test_numero_qui_n_existe_que_chez_l_autre_est_introuvable(app, camps, role, methode,
                                                              url):
    ent, autre = camps
    client = client_de(app, ent, role)
    assert getattr(client, methode)(url.format(autre.seul)).status_code == 404


@pytest.mark.parametrize("role, url, donnees, table, colonne, attendu", [
    ("salarie", "/demandes/1/annuler", {}, "demandes", "statut", "annulee"),
    ("manager", "/demandes/1/decider", {"decision": "accepter"},
     "demandes", "statut", "acceptee"),
    ("manager", "/demandes/1/decider", {"decision": "refuser"},
     "demandes", "statut", "refusee"),
    ("admin", "/admin/comptes/1", None, "utilisateurs", "solde_conges_payes", 20),
    ("admin", "/admin/comptes/1/lien", {}, "utilisateurs", "jeton_activation", ...),
])
def test_action_sur_le_numero_1_ne_touche_que_sa_ligne(app, camps, role, url, donnees,
                                                       table, colonne, attendu):
    ent, autre = camps
    avant, avant_autre = ligne(app, ent, table, 1), photo(app, autre)
    client_de(app, ent, role).post(
        url, data=formulaire_compte(ent) if donnees is None else donnees)
    apres = ligne(app, ent, table, 1)[colonne]
    if attendu is ...:
        assert apres is not None and apres != avant[colonne]
    else:
        assert apres == attendu
    assert photo(app, autre) == avant_autre


def test_prendre_l_e_mail_de_l_autre_est_refuse(app, camps):
    ent, autre = camps
    client = client_de(app, ent, "admin")
    avant, avant_autre = photo(app, ent), photo(app, autre)
    pris = autre.comptes["salarie"][0]
    reponse = client.post("/admin/comptes/1", data=formulaire_compte(ent, email=pris))
    assert reponse.status_code == 400
    assert "Cet e-mail est déjà utilisé." in reponse.get_data(as_text=True)
    assert photo(app, ent) == avant
    assert photo(app, autre) == avant_autre


# --- Activation, mot de passe oublié, session --------------------------------

def jeton_du_compte_5(app, ent):
    client_de(app, ent, "admin").post("/admin/comptes/5/lien")
    lien = lien_recu(app, ent.a_activer)
    assert f"/activer/{ent.id}/" in lien
    return lien.rsplit("/", 1)[1]


@pytest.mark.parametrize("numero", ["autre", "999"])
@pytest.mark.parametrize("methode", ["get", "post"])
def test_jeton_avec_le_numero_d_une_autre_entreprise(app, camps, numero, methode):
    ent, autre = camps
    jeton_du_compte_5(app, autre)  # l'autre a aussi un lien en attente pour son n° 5
    jeton = jeton_du_compte_5(app, ent)
    avant = photo(app, ent), photo(app, autre)
    cible = autre.id if numero == "autre" else 999
    reponse = getattr(app.test_client(), methode)(f"/activer/{cible}/{jeton}", data={
        "nouveau_mot_de_passe": "choisi-2026", "confirmation": "choisi-2026"})
    assert reponse.status_code == 400
    verifier_sans_fuite(reponse, autre)
    verifier_sans_fuite(reponse, ent)
    assert (photo(app, ent), photo(app, autre)) == avant


def test_jeton_avec_son_numero_active_le_compte(app, camps):
    ent, autre = camps
    jeton = jeton_du_compte_5(app, ent)
    avant_autre = photo(app, autre)
    client = app.test_client()
    url = f"/activer/{ent.id}/{jeton}"
    page = client.get(url)
    assert page.status_code == 200
    verifier_sans_fuite(page, autre)
    reponse = client.post(url, data={"nouveau_mot_de_passe": "choisi-2026",
                                     "confirmation": "choisi-2026"})
    assert reponse.status_code == 302
    assert ligne(app, ent, "utilisateurs", 5)["mot_de_passe_hash"] is not None
    assert photo(app, autre) == avant_autre


@pytest.mark.parametrize("connecte_chez_l_autre", [False, True])
def test_mot_de_passe_oublie_reste_dans_l_entreprise_de_l_adresse(app, camps,
                                                                  connecte_chez_l_autre):
    ent, autre = camps
    client = (client_de(app, autre, "salarie") if connecte_chez_l_autre
              else app.test_client())
    avant_autre = photo(app, autre)
    email = ent.comptes["salarie"][0]
    client.post("/mot-de-passe-oublie", data={"email": email})
    assert [m["destinataire"] for m in emails(app)] == [email]
    lien = lien_recu(app, email)
    assert f"/activer/{ent.id}/" in lien
    page = app.test_client().get(lien.removeprefix("http://localhost"))
    assert page.status_code == 200
    assert ligne(app, ent, "utilisateurs", 1)["nom"] in page.get_data(as_text=True)
    verifier_sans_fuite(page, autre)
    assert ligne(app, ent, "utilisateurs", 1)["jeton_activation"] is not None
    assert photo(app, autre) == avant_autre
    if connecte_chez_l_autre:
        with client.session_transaction() as session:
            assert session["entreprise_id"] == autre.id


def test_la_session_ne_change_jamais_d_entreprise(app, camps):
    ent, autre = camps
    jeton = jeton_du_compte_5(app, autre)
    client = client_de(app, ent, "salarie")
    mon_nom = ligne(app, ent, "utilisateurs", 1)["nom"]
    visites = [
        ("get", f"/activer/{autre.id}/{jeton}", None),
        ("get", f"/activer/{autre.id}/faux", None),
        ("post", "/mot-de-passe-oublie", {"email": autre.comptes["manager"][0]}),
        ("post", "/connexion", {"email": autre.comptes["salarie"][0],
                                "mot_de_passe": "faux"}),
        ("get", f"/justificatifs/{autre.seul}", None),
        ("get", f"/admin/comptes/{autre.seul}", None),
    ]
    for methode, url, donnees in visites:
        reponse = getattr(client, methode)(url, data=donnees)
        # L'en-tête affiche toujours la personne connectée, même sur une page qui vient
        # de lire la base de l'autre entreprise.
        if url.startswith("/activer/"):
            assert mon_nom in reponse.get_data(as_text=True), url
        if url != f"/activer/{autre.id}/{jeton}":  # ce lien valide montre son compte n° 5
            if url != "/connexion":  # réaffiche l'e-mail qu'on vient de saisir
                verifier_sans_fuite(reponse, autre)
        with client.session_transaction() as session:
            assert session["entreprise_id"] == ent.id, url
            assert session["utilisateur_id"] == 1, url
        page = client.get("/salarie")
        assert f"preuve1-{ent.marque}.pdf" in page.get_data(as_text=True), url
        verifier_sans_fuite(page, autre)


def test_import_reste_dans_son_entreprise(app, camps):
    """Comptes créés chez soi, lien vers sa base ; l'adresse de l'autre est refusée."""
    ent, autre = camps
    avant = photo(app, autre)
    neuf = f"neuf@{ent.marque.lower()}.example"
    pris = autre.comptes["salarie"][0]
    # Le bouton des invitations en attente ne vise que ses propres comptes à activer.
    client_de(app, ent, "admin").post("/admin/invitations-en-attente")
    destinataires = {m["destinataire"] for m in emails(app)}
    assert ent.a_activer in destinataires and autre.a_activer not in destinataires
    page = importer(client_de(app, ent, "admin"), fichier_csv(
        f"Neuf {ent.marque};{neuf};;;", f"Pris;{pris};admin;;"),
        desactiver=True).get_data(as_text=True)
    assert "1 compte créé, invitation envoyée" in page and "Ligne 3 : " in page
    assert photo(app, autre) == avant
    with dans_entreprise(app, ent.id) as db:
        assert db.execute("SELECT 1 FROM utilisateurs WHERE email = ?", (pris,)
                          ).fetchone() is None
        assert get_plateforme().execute(
            "SELECT entreprise_id FROM annuaire WHERE email = ?", (neuf,)
        ).fetchone()[0] == ent.id
    lien = lien_recu(app, neuf)
    assert f"/activer/{ent.id}/" in lien
    assert app.test_client().get(lien.removeprefix("http://localhost")).status_code == 200
    assert photo(app, autre) == avant
