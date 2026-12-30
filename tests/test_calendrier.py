import re
from datetime import date

import pytest

from app.db import get_db
from tests.conftest import connecter, dans_entreprise

AUJOURD_HUI = date(2026, 1, 5)  # un lundi


def deposer(app, client, nom, debut, fin, type_="conges_payes", **cases):
    """`nom` dépose une demande puis se déconnecte."""
    app.config["AUJOURD_HUI"] = AUJOURD_HUI
    connecter(client, nom)
    reponse = client.post("/salarie/demandes", data={
        "type": type_, "date_debut": debut, "date_fin": fin, "motif": "", **cases,
    })
    assert reponse.status_code == 302
    client.get("/deconnexion")


def executer(app, sql, parametres=()):
    with dans_entreprise(app):
        db = get_db()
        db.execute(sql, parametres)
        db.commit()


def calendrier(client, mois):
    reponse = client.get(f"/manager/calendrier?mois={mois}")
    assert reponse.status_code == 200
    return reponse.get_data(as_text=True)


def cellules(html, nom):
    """Cellules de la ligne de `nom` : {jour: (classes, title)}."""
    ligne = re.search(rf'<th scope="row">{nom}</th>(.*?)</tr>', html, re.S).group(1)
    attributs = re.findall(r"<td([^>]*)>", ligne)
    resultat = {}
    for jour, texte in enumerate(attributs, start=1):
        classes = re.search(r'class="([^"]*)"', texte)
        titre = re.search(r'title="([^"]*)"', texte)
        resultat[jour] = (set(classes.group(1).split()) if classes else set(),
                          titre.group(1) if titre else None)
    return resultat


def couleur(html, nom, jour):
    """La couleur (variable CSS --couleur) de la case `jour` de `nom`, ou None."""
    ligne = re.search(rf'<th scope="row">{nom}</th>(.*?)</tr>', html, re.S).group(1)
    attributs = re.findall(r"<td([^>]*)>", ligne)[jour - 1]
    trouve = re.search(r'style="--couleur: (#[0-9a-f]{6})"', attributs)
    return trouve.group(1) if trouve else None


def test_page_reservee_au_manager(app, client):
    assert client.get("/manager/calendrier").status_code == 302
    connecter(client, "Alice")
    assert client.get("/manager/calendrier").status_code == 403
    client.get("/deconnexion")
    connecter(client, "Marc")
    html = client.get("/manager/calendrier").get_data(as_text=True)
    assert "Calendrier de l&#39;équipe" in html or "Calendrier de l'équipe" in html


def test_mois_par_defaut(app, client):
    app.config["AUJOURD_HUI"] = AUJOURD_HUI
    connecter(client, "Marc")
    html = client.get("/manager/calendrier").get_data(as_text=True)
    assert "Janvier 2026" in html


@pytest.mark.parametrize("mois", [
    "2027-13", "2027-00", "0000-05", "9999-01", "2027", "2027-1", "abcd-ef", "",
    "2027-02-01", "-2027-02",
])
def test_mois_invalide_donne_le_mois_courant(app, client, mois):
    app.config["AUJOURD_HUI"] = AUJOURD_HUI
    connecter(client, "Marc")
    assert "Janvier 2026" in calendrier(client, mois)


def test_navigation(app, client):
    connecter(client, "Marc")
    html = calendrier(client, "2027-01")
    assert "Janvier 2027" in html
    assert 'href="/manager/calendrier?mois=2026-12"' in html
    assert 'href="/manager/calendrier?mois=2027-02"' in html
    assert "Mois précédent" in html and "Mois suivant" in html


def test_pas_de_lien_hors_des_annees_acceptees(app, client):
    connecter(client, "Marc")
    assert "Mois précédent" not in calendrier(client, "0001-01")
    assert "Mois suivant" not in calendrier(client, "9998-12")


def test_lignes_des_salaries_actifs_triees_par_nom(app, client):
    connecter(client, "Marc")
    noms = re.findall(r'<th scope="row">(.*?)</th>', calendrier(client, "2026-01"))
    assert noms == ["Alice", "Bruno", "Inès", "Karim", "Léa", "Thomas"]
    executer(app, "UPDATE utilisateurs SET actif = 0 WHERE nom = 'Alice'")
    noms = re.findall(r'<th scope="row">(.*?)</th>', calendrier(client, "2026-01"))
    assert noms == ["Bruno", "Inès", "Karim", "Léa", "Thomas"]


def test_un_jour_par_colonne_week_ends_et_ferie(app, client):
    connecter(client, "Marc")
    jours = cellules(calendrier(client, "2026-07"), "Alice")
    assert len(jours) == 31
    assert jours[14] == ({"ferie"}, "Jour férié")  # mardi 14 juillet
    assert jours[11][0] == {"weekend"}  # samedi
    assert jours[13] == (set(), None)
    assert len(cellules(calendrier(client, "2026-02"), "Alice")) == 28


def test_absences_en_attente_et_acceptee(app, client):
    deposer(app, client, "Alice", "2026-01-09", "2026-01-12")  # vendredi → lundi
    deposer(app, client, "Bruno", "2026-01-12", "2026-01-12", type_="rtt")
    executer(app, "UPDATE demandes SET statut = 'acceptee' WHERE id = 1")
    connecter(client, "Marc")
    html = calendrier(client, "2026-01")
    alice, bruno = cellules(html, "Alice"), cellules(html, "Bruno")
    for jour in (9, 12):
        assert alice[jour] == ({"absence"}, "Congés payés, acceptée")
        assert couleur(html, "Alice", jour) == "#f2a900"
    assert alice[10][0] == alice[11][0] == {"weekend"}
    assert bruno[12] == ({"absence", "attente"}, "RTT, en attente")
    assert couleur(html, "Bruno", 12) == "#1fa79a"
    assert couleur(html, "Bruno", 13) is None
    assert bruno[13] == (set(), None)


def test_demandes_refusees_et_annulees_absentes(app, client):
    deposer(app, client, "Alice", "2026-01-12", "2026-01-12")
    deposer(app, client, "Bruno", "2026-01-12", "2026-01-12")
    executer(app, "UPDATE demandes SET statut = 'refusee' WHERE id = 1")
    executer(app, "UPDATE demandes SET statut = 'annulee' WHERE id = 2")
    connecter(client, "Marc")
    html = calendrier(client, "2026-01")
    assert cellules(html, "Alice")[12] == cellules(html, "Bruno")[12] == (set(), None)


def test_demi_journees(app, client):
    deposer(app, client, "Alice", "2026-01-12", "2026-01-14",
            debut_apres_midi="on", fin_matin="on")
    deposer(app, client, "Bruno", "2026-01-15", "2026-01-15", fin_matin="on")
    connecter(client, "Marc")
    html = calendrier(client, "2026-01")
    alice = cellules(html, "Alice")
    assert "demi-apres-midi" in alice[12][0] and "demi-matin" not in alice[12][0]
    assert not {"demi-matin", "demi-apres-midi"} & alice[13][0]
    assert "demi-matin" in alice[14][0] and "demi-apres-midi" not in alice[14][0]
    assert "demi-matin" in cellules(html, "Bruno")[15][0]


def test_absence_a_cheval_sur_deux_mois(app, client):
    deposer(app, client, "Alice", "2026-01-29", "2026-02-03", debut_apres_midi="on")
    connecter(client, "Marc")
    html = calendrier(client, "2026-02")
    fevrier = cellules(html, "Alice")
    assert "absence" in fevrier[2][0] and couleur(html, "Alice", 2) == "#f2a900"
    assert "demi-apres-midi" not in fevrier[2][0]
    assert fevrier[4] == (set(), None)


def test_legende(app, client):
    connecter(client, "Marc")
    html = calendrier(client, "2026-01")
    for libelle in ("Congés payés", "RTT", "Maladie", "Événement familial",
                    "En attente (hachuré)"):
        assert libelle in html


def test_lien_depuis_l_ecran_manager(app, client):
    connecter(client, "Marc")
    html = client.get("/manager").get_data(as_text=True)
    assert 'href="/manager/calendrier"' in html
    assert "Voir le calendrier de l" in html


def test_alerte_de_chevauchement(app, client):
    deposer(app, client, "Alice", "2026-01-12", "2026-01-16")
    deposer(app, client, "Bruno", "2026-01-16", "2026-01-20")  # un jour commun
    connecter(client, "Marc")
    html = client.get("/manager").get_data(as_text=True)
    assert "Aussi absent(s) sur cette période : Bruno" in html
    assert "Aussi absent(s) sur cette période : Alice" in html


def test_alerte_une_seule_fois_par_personne(app, client):
    deposer(app, client, "Alice", "2026-01-12", "2026-01-16")
    deposer(app, client, "Bruno", "2026-01-12", "2026-01-12")
    deposer(app, client, "Bruno", "2026-01-14", "2026-01-14")
    executer(app, "UPDATE demandes SET statut = 'acceptee' WHERE utilisateur_id = 2")
    connecter(client, "Marc")
    html = client.get("/manager").get_data(as_text=True)
    assert "Aussi absent(s) sur cette période : Bruno</p>" in html


@pytest.mark.parametrize("preparation", [
    None,  # périodes disjointes
    "UPDATE demandes SET statut = 'refusee' WHERE id = 2",
    "UPDATE demandes SET statut = 'annulee' WHERE id = 2",
    "UPDATE utilisateurs SET actif = 0 WHERE nom = 'Bruno'",
])
def test_pas_d_alerte(app, client, preparation):
    deposer(app, client, "Alice", "2026-01-12", "2026-01-16")
    if preparation is None:
        deposer(app, client, "Bruno", "2026-01-19", "2026-01-20")
    else:
        deposer(app, client, "Bruno", "2026-01-12", "2026-01-16")
        executer(app, preparation)
    connecter(client, "Marc")
    assert "Aussi absent(s)" not in client.get("/manager").get_data(as_text=True)


def test_propre_demande_du_manager_sans_boutons(app, client):
    deposer(app, client, "Alice", "2026-01-12", "2026-01-16")
    deposer(app, client, "Bruno", "2026-01-19", "2026-01-20")
    executer(app, "UPDATE utilisateurs SET role = 'manager' WHERE nom = 'Alice'")
    connecter(client, "Alice")
    html = client.get("/manager").get_data(as_text=True)
    assert "Votre propre demande" in html
    assert 'action="/demandes/1/decider"' not in html
    assert 'action="/demandes/2/decider"' in html


def ajouter_salarie(app, nom):
    executer(app, "INSERT INTO utilisateurs (nom, email, mot_de_passe_hash, role, "
                  "solde_conges_payes, solde_rtt) VALUES (?, ?, 'x', 'salarie', 25, 10)",
             (nom, f"{nom}@conges.local"))


def test_tri_des_noms_sans_tenir_compte_des_accents(app, client):
    ajouter_salarie(app, "Zoé")
    ajouter_salarie(app, "Élodie")
    deposer(app, client, "Alice", "2026-01-12", "2026-01-16")
    for nom in ("Zoé", "Élodie"):
        executer(app, "INSERT INTO demandes (utilisateur_id, type, date_debut, date_fin, "
                      "nb_jours, statut, cree_le) SELECT id, 'rtt', '2026-01-12', "
                      "'2026-01-12', 1, 'acceptee', '2026-01-02' FROM utilisateurs "
                      "WHERE nom = ?", (nom,))
    connecter(client, "Marc")
    noms = re.findall(r'<th scope="row">(.*?)</th>', calendrier(client, "2026-01"))
    assert noms == ["Alice", "Bruno", "Élodie", "Inès", "Karim", "Léa", "Thomas", "Zoé"]
    html = client.get("/manager").get_data(as_text=True)
    assert "Aussi absent(s) sur cette période : Élodie, Zoé</p>" in html


def test_texte_cache_identique_au_titre(app, client):
    deposer(app, client, "Alice", "2026-07-13", "2026-07-15")
    connecter(client, "Marc")
    html = calendrier(client, "2026-07")
    for texte in ("Congés payés, en attente", "Jour férié"):
        assert f'title="{texte}"><span class="visuellement-cache">{texte}</span></td>' in html
    # Une case sans titre reste vide.
    assert html.count('class="visuellement-cache"') == html.count("<td class=") - sum(
        1 for classes in re.findall(r'<td class="([^"]*)"', html) if classes == "weekend")


def test_titres_des_demi_journees(app, client):
    deposer(app, client, "Alice", "2026-01-12", "2026-01-14",
            debut_apres_midi="on", fin_matin="on")
    connecter(client, "Marc")
    alice = cellules(calendrier(client, "2026-01"), "Alice")
    assert alice[12][1] == "Congés payés, en attente, après-midi"
    assert alice[13][1] == "Congés payés, en attente"
    assert alice[14][1] == "Congés payés, en attente, matin"


def test_navigation_de_decembre_vers_janvier(app, client):
    connecter(client, "Marc")
    html = calendrier(client, "2026-12")
    assert 'href="/manager/calendrier?mois=2027-01"' in html
    assert "Janvier 2027" in calendrier(client, "2027-01")
