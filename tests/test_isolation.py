"""Isolation entre entreprises : « tests d'attaque » (spec, section 5).

Deux entreprises ont des comptes et des demandes aux mêmes numéros. A est la démo, B est
créée à côté. Tout ce qui appartient à A contient « SecretA » (ou une adresse de la démo),
tout ce qui appartient à B contient « SecretB » : aucune page vue depuis l'une ne doit
contenir la marque de l'autre, et aucune action ne doit toucher la base de l'autre."""
import io
import os
from dataclasses import dataclass
from datetime import date

import pytest
from werkzeug.security import generate_password_hash

from app.db import UTILISATEURS_INITIAUX, dossier_uploads, get_db
from app.demandes import creer_demande, decider
from app.plateforme import creer_entreprise, get_plateforme, inscrire_email
from tests.conftest import connecter, dans_entreprise, emails, lien_recu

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


@dataclass
class Entreprise:
    id: int
    marque: str      # présente dans toutes ses données saisies
    comptes: dict    # rôle -> (e-mail, mot de passe)
    a_activer: str   # e-mail du compte n° 5, sans mot de passe
    seul: int        # numéro (compte et demande) qui n'existe que chez elle

    def octets(self, numero):
        return f"%PDF-1.4 {self.marque} {numero}".encode()

    @property
    def secrets(self):
        """Tout ce qui ne doit jamais apparaître chez l'autre, en minuscules."""
        if self.id == 1:
            return ["secreta"] + [ligne[1] for ligne in UTILISATEURS_INITIAUX]
        return ["secretb"]


def _remplir(app, ent):
    """Demandes n° 1 (salarié 1), 2 (salarié 2, qui chevauche la 1), 3 (déjà acceptée,
    avec commentaire) et une demande au numéro propre à cette entreprise."""
    m = ent.marque
    with dans_entreprise(app, ent.id) as db:
        # Un compte que l'autre entreprise n'a pas.
        db.execute("INSERT INTO utilisateurs (id, nom, email, role, solde_conges_payes,"
                   " solde_rtt) VALUES (?, ?, ?, 'salarie', 25, 10)",
                   (ent.seul, f"Seul {m}", f"seul@{m.lower()}.example"))
        db.commit()
        inscrire_email(f"seul@{m.lower()}.example", ent.id)

        def demander(utilisateur, type_, debut, fin, numero):
            fichier = None
            if type_ == "maladie":
                fichier = (f"preuve{numero}-{m}.pdf", ent.octets(numero))
            return creer_demande(db, utilisateur, type_, date(2027, 3, debut),
                                 date(2027, 3, fin), f"Motif{m}{numero}", fichier,
                                 dossier_uploads(), AUJOURD_HUI)

        assert demander(1, "maladie", 1, 3, 1) == 1
        assert demander(2, "maladie", 2, 4, 2) == 2
        assert demander(1, "conges_payes", 15, 16, 3) == 3
        decider(db, 3, True, f"Commentaire{m}", 3)
        propre = demander(1, "maladie", 22, 23, ent.seul)
        db.execute("UPDATE demandes SET id = ? WHERE id = ?", (ent.seul, propre))
        # Dernière visite ancienne : bandeaux de décision et demandes « nouvelles ».
        db.execute("UPDATE utilisateurs SET derniere_visite = '2000-01-01'")
        db.commit()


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
            for table in ("utilisateurs", "demandes")
        }
        fichiers = {}
        for nom in sorted(os.listdir(dossier_uploads())):
            with open(os.path.join(dossier_uploads(), nom), "rb") as fichier:
                fichiers[nom] = fichier.read()
        annuaire = [tuple(ligne) for ligne in get_plateforme().execute(
            "SELECT * FROM annuaire WHERE entreprise_id = ? ORDER BY email", (ent.id,))]
    return lignes, fichiers, annuaire


def ligne(app, ent, table, numero):
    with dans_entreprise(app, ent.id) as db:
        return dict(db.execute(f"SELECT * FROM {table} WHERE id = ?", (numero,)).fetchone())


def verifier_sans_fuite(reponse, autre):
    texte = (str(reponse.headers) + reponse.get_data(as_text=True)).lower()
    for secret in autre.secrets:
        assert secret not in texte, f"fuite de {secret!r} sur {reponse.request.path}"


def formulaire_compte(ent, **changements):
    email = ent.comptes["salarie"][0]
    return {"nom": f"Renomme {ent.marque}", "email": email, "role": "salarie",
            "solde_conges_payes": "20", "solde_rtt": "5", "actif": "on", **changements}


def toutes_les_requetes(ent, autre, role):
    """Chaque liste et chaque route à numéro, avec le n° 1 puis avec un numéro qui
    n'existe que dans l'autre entreprise."""
    mot_de_passe = ent.comptes[role][1]
    requetes = [("get", url, None) for url in
                ("/salarie", "/manager", CALENDRIER, "/admin", "/compte")]
    for numero in (1, autre.seul):
        requetes += [
            ("get", f"/justificatifs/{numero}", None),
            ("get", f"/admin/comptes/{numero}", None),
            ("post", f"/admin/comptes/{numero}", formulaire_compte(ent)),
            ("post", f"/admin/comptes/{numero}/lien", None),
            ("post", f"/demandes/{numero}/decider",
             {"decision": "accepter", "commentaire": f"Vu {ent.marque}"}),
            ("post", f"/demandes/{numero}/annuler", None),
        ]
    requetes += [
        ("post", "/salarie/demandes",
         {"type": "rtt", "date_debut": "2027-04-05", "date_fin": "2027-04-05",
          "motif": f"Nouveau {ent.marque}"}),
        ("post", "/admin/comptes",
         formulaire_compte(ent, email=f"neuf@{ent.marque.lower()}.example")),
        ("post", "/compte", {"mot_de_passe_actuel": mot_de_passe,
                             "nouveau_mot_de_passe": f"neuf-{ent.marque}",
                             "confirmation": f"neuf-{ent.marque}"}),
    ]
    return requetes


@pytest.mark.parametrize("role", ROLES)
def test_aucune_route_ne_montre_ni_ne_touche_l_autre_entreprise(app, camps, role):
    ent, autre = camps
    client = client_de(app, ent, role)
    avant = photo(app, autre)
    for methode, url, donnees in toutes_les_requetes(ent, autre, role):
        reponse = getattr(client, methode)(url, data=donnees)
        assert reponse.status_code in (200, 302, 400, 403, 404), url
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


@pytest.mark.parametrize("role", ["salarie", "manager"])
def test_justificatif_1_est_celui_de_son_entreprise(app, camps, role):
    ent, _ = camps
    reponse = client_de(app, ent, role).get("/justificatifs/1")
    assert reponse.status_code == 200
    assert reponse.data == ent.octets(1)
    assert f"preuve1-{ent.marque}.pdf" in reponse.headers["Content-Disposition"]


def test_fichiers_ranges_dans_le_dossier_de_leur_entreprise(app, tmp_path, camps):
    """Les chemins sont écrits en dur : les noms de fichiers étant aléatoires, un dossier
    commun à toutes les entreprises passerait inaperçu dans les pages."""
    ent, autre = camps

    def contenus(entreprise):
        dossier = tmp_path / "entreprises" / str(entreprise.id) / "uploads"
        return sorted(fichier.read_bytes() for fichier in dossier.iterdir())

    avant_autre = contenus(autre)
    assert avant_autre == sorted(autre.octets(n) for n in (1, 2, autre.seul))
    envoye = ent.octets("envoye")
    reponse = client_de(app, ent, "salarie").post("/salarie/demandes", data={
        "type": "maladie", "date_debut": "2027-05-10", "date_fin": "2027-05-10",
        "justificatif": (io.BytesIO(envoye), "arret.pdf")})
    assert reponse.status_code == 302
    assert contenus(ent) == sorted(
        [envoye] + [ent.octets(n) for n in (1, 2, ent.seul)])
    assert contenus(autre) == avant_autre


def test_justificatif_1_refuse_a_l_admin(app, camps):
    ent, _ = camps
    assert client_de(app, ent, "admin").get("/justificatifs/1").status_code == 403


@pytest.mark.parametrize("role, methode, url", [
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
    assert f"/activer/{ent.id}/" in lien_recu(app, email)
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
