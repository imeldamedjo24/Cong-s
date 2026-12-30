import os
import sqlite3
from datetime import date

import pytest

from app import demandes
from app.db import dossier_uploads, get_db
from app.regles import RegleViolee
from tests.conftest import dans_entreprise

AUJOURD_HUI = date(2027, 1, 4)  # un lundi
PDF = ("arret.pdf", b"%PDF-1.4 contenu")


@pytest.fixture
def db(app):
    with dans_entreprise(app):
        yield get_db()


def id_de(db, nom):
    return db.execute("SELECT id FROM utilisateurs WHERE nom = ?", (nom,)).fetchone()["id"]


def creer(app, db, nom="Alice", type_="conges_payes", debut=date(2027, 1, 11),
          fin=date(2027, 1, 15), fichier=None):
    return demandes.creer_demande(
        db, id_de(db, nom), type_, debut, fin, "motif", fichier,
        dossier_uploads(), AUJOURD_HUI,
    )


def solde_cp(db, nom="Alice"):
    return db.execute(
        "SELECT solde_conges_payes FROM utilisateurs WHERE nom = ?", (nom,)
    ).fetchone()[0]


def test_creation_valide_en_attente(app, db):
    demande_id = creer(app, db)
    demande = demandes.get_demande(db, demande_id)
    assert demande["statut"] == "en_attente"
    assert demande["nb_jours"] == 5
    assert demande["date_debut"] == "2027-01-11"


def test_chevauchement_refuse(app, db):
    creer(app, db)
    with pytest.raises(RegleViolee, match="chevauche une autre demande"):
        creer(app, db, debut=date(2027, 1, 15), fin=date(2027, 1, 20))


def test_chevauchement_avec_refusee_autorise(app, db):
    demande_id = creer(app, db)
    demandes.decider(db, demande_id, False, "non")
    assert creer(app, db) != demande_id


def test_solde_insuffisant(app, db):
    with pytest.raises(RegleViolee, match="Solde insuffisant"):
        creer(app, db, debut=date(2027, 1, 4), fin=date(2027, 2, 8))


def test_jours_en_attente_reserves(app, db):
    creer(app, db, debut=date(2027, 1, 11), fin=date(2027, 1, 29))  # 15 j
    creer(app, db, debut=date(2027, 2, 1), fin=date(2027, 2, 5))    # 5 j -> 20 j
    with pytest.raises(RegleViolee, match=r"il vous reste 5 j disponible"):
        creer(app, db, debut=date(2027, 3, 1), fin=date(2027, 3, 12))  # 10 j


def test_maladie_sans_justificatif_refusee(app, db):
    with pytest.raises(RegleViolee):
        creer(app, db, type_="maladie")


def test_maladie_avec_pdf_ok_et_fichier_sur_disque(app, db):
    demande_id = creer(app, db, type_="maladie", fichier=PDF)
    demande = demandes.get_demande(db, demande_id)
    assert demande["justificatif_nom"] == "arret.pdf"
    assert os.path.exists(
        os.path.join(dossier_uploads(), demande["justificatif_chemin"])
    )


def test_fichier_ignore_pour_conges_payes(app, db):
    demande_id = creer(app, db, fichier=PDF)
    demande = demandes.get_demande(db, demande_id)
    assert demande["justificatif_chemin"] is None
    assert os.listdir(dossier_uploads()) == []


def test_acceptation_debite_le_solde(app, db):
    demande_id = creer(app, db)
    demandes.decider(db, demande_id, True, "ok")
    assert solde_cp(db) == 20
    demande = demandes.get_demande(db, demande_id)
    assert demande["statut"] == "acceptee"
    assert demande["commentaire"] == "ok"


def test_acceptation_maladie_ne_debite_rien(app, db):
    demande_id = creer(app, db, type_="maladie", fichier=PDF)
    demandes.decider(db, demande_id, True, "")
    assert solde_cp(db) == 25


def test_refus_ne_debite_pas(app, db):
    demande_id = creer(app, db)
    demandes.decider(db, demande_id, False, "non")
    assert solde_cp(db) == 25
    assert demandes.get_demande(db, demande_id)["statut"] == "refusee"


def test_double_acceptation_debite_une_fois(app, db):
    demande_id = creer(app, db)
    demandes.decider(db, demande_id, True, "")
    with pytest.raises(RegleViolee, match="déjà été traitée"):
        demandes.decider(db, demande_id, True, "")
    assert solde_cp(db) == 20


def test_annuler_en_attente(app, db):
    demande_id = creer(app, db)
    demandes.annuler(db, demande_id, id_de(db, "Alice"))
    assert demandes.get_demande(db, demande_id)["statut"] == "annulee"


def test_annuler_acceptee_refuse(app, db):
    demande_id = creer(app, db)
    demandes.decider(db, demande_id, True, "")
    with pytest.raises(RegleViolee):
        demandes.annuler(db, demande_id, id_de(db, "Alice"))


def test_annuler_demande_d_un_autre_refuse(app, db):
    demande_id = creer(app, db)
    with pytest.raises(RegleViolee):
        demandes.annuler(db, demande_id, id_de(db, "Bruno"))
    assert demandes.get_demande(db, demande_id)["statut"] == "en_attente"


def test_acceptation_tardive_autorisee(app, db):
    # maladie : le début peut être dans le passé (avant AUJOURD_HUI)
    demande_id = creer(app, db, type_="maladie", fichier=PDF,
                       debut=date(2026, 12, 28), fin=date(2026, 12, 30))
    assert demandes.get_demande(db, demande_id)["date_debut"] < AUJOURD_HUI.isoformat()
    demandes.decider(db, demande_id, True, "")
    assert demandes.get_demande(db, demande_id)["statut"] == "acceptee"


def test_echec_insertion_supprime_le_fichier(app, db, monkeypatch):
    class DbCassee:
        def __init__(self, vraie):
            self.vraie = vraie

        def execute(self, sql, *args):
            if sql.startswith("INSERT"):
                raise sqlite3.OperationalError("panne")
            return self.vraie.execute(sql, *args)

        def __getattr__(self, nom):
            return getattr(self.vraie, nom)

    with pytest.raises(sqlite3.OperationalError):
        creer(app, DbCassee(db), type_="maladie", fichier=PDF)
    assert os.listdir(dossier_uploads()) == []


def test_soldes_et_listes(app, db):
    creer(app, db)
    soldes = demandes.soldes(db, id_de(db, "Alice"))
    assert soldes["conges_payes"] == {"libelle": "Congés payés", "solde": 25,
                                      "en_attente": 5, "teinte": "#f2a900"}
    assert soldes["rtt"] == {"libelle": "RTT", "solde": 10, "en_attente": 0,
                             "teinte": "#1fa79a"}
    assert len(demandes.demandes_de(db, id_de(db, "Alice"))) == 1
    assert demandes.demandes_en_attente(db)[0]["nom"] == "Alice"
    assert demandes.demandes_traitees(db) == []


def test_demi_journee_debitee_une_seule_fois(app, db):
    jour = date(2027, 1, 11)
    demande_id = demandes.creer_demande(
        db, id_de(db, "Alice"), "conges_payes", jour, jour, "", None,
        dossier_uploads(), AUJOURD_HUI, debut_apres_midi=True,
    )
    demande = demandes.get_demande(db, demande_id)
    assert (demande["nb_jours"], demande["debut_apres_midi"], demande["fin_matin"]) == (0.5, 1, 0)
    demandes.decider(db, demande_id, True, "")
    with pytest.raises(RegleViolee, match="déjà été traitée"):
        demandes.decider(db, demande_id, True, "")
    assert solde_cp(db) == 24.5


def test_case_sur_jour_non_ouvre_non_enregistree(app, db):
    demande_id = demandes.creer_demande(
        db, id_de(db, "Alice"), "conges_payes", date(2027, 1, 16), date(2027, 1, 23),
        "", None, dossier_uploads(), AUJOURD_HUI,
        debut_apres_midi=True, fin_matin=True,
    )
    demande = demandes.get_demande(db, demande_id)
    assert (demande["nb_jours"], demande["debut_apres_midi"], demande["fin_matin"]) == (5, 0, 0)


def test_message_de_solde_avec_demi_journee(app, db):
    db.execute("UPDATE utilisateurs SET solde_conges_payes = 2.5")
    db.commit()
    with pytest.raises(RegleViolee, match=r"il vous reste 2,5 j disponible\(s\)\."):
        creer(app, db)
