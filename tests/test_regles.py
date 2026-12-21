from datetime import date

import pytest

from app.regles import RegleViolee, TYPES, chevauche, jours_ouvres, verifier_dates

AUJOURD_HUI = date(2027, 1, 12)  # un mardi
HIER = date(2027, 1, 11)  # un lundi


def test_types_definis():
    assert set(TYPES) == {"conges_payes", "rtt", "maladie", "evenement_familial"}
    assert TYPES["conges_payes"]["libelle"] == "Congés payés"
    assert TYPES["evenement_familial"]["libelle"] == "Événement familial"
    assert TYPES["conges_payes"]["solde"] == "solde_conges_payes"
    assert TYPES["rtt"]["solde"] == "solde_rtt"
    assert TYPES["maladie"]["solde"] is None
    for cle in ("maladie", "evenement_familial"):
        assert TYPES[cle]["justificatif"] is True
        assert TYPES[cle]["passe_autorise"] is True
    for cle in ("conges_payes", "rtt"):
        assert TYPES[cle]["justificatif"] is False
        assert TYPES[cle]["passe_autorise"] is False


def test_jours_ouvres_vendredi_a_lundi():
    assert jours_ouvres(date(2027, 1, 8), date(2027, 1, 11)) == 2


def test_jours_ouvres_semaine_complete():
    assert jours_ouvres(date(2027, 1, 11), date(2027, 1, 15)) == 5


def test_jours_ouvres_week_end():
    assert jours_ouvres(date(2027, 1, 9), date(2027, 1, 10)) == 0


def test_fin_avant_debut():
    with pytest.raises(RegleViolee, match="postérieure ou égale"):
        verifier_dates("rtt", date(2027, 1, 20), date(2027, 1, 19), AUJOURD_HUI)


def test_aucun_jour_ouvre():
    with pytest.raises(RegleViolee, match="aucun jour ouvré"):
        verifier_dates("rtt", date(2027, 1, 16), date(2027, 1, 17), AUJOURD_HUI)


def test_conges_payes_dans_le_passe():
    with pytest.raises(RegleViolee, match="passé"):
        verifier_dates("conges_payes", HIER, HIER, AUJOURD_HUI)


def test_maladie_dans_le_passe_autorisee():
    assert verifier_dates("maladie", HIER, HIER, AUJOURD_HUI) == 1


def test_conges_payes_aujourd_hui_ok():
    assert verifier_dates("conges_payes", AUJOURD_HUI, date(2027, 1, 13), AUJOURD_HUI) == 2


def test_type_inconnu():
    with pytest.raises(RegleViolee, match="Type de congé inconnu"):
        verifier_dates("vacances", AUJOURD_HUI, AUJOURD_HUI, AUJOURD_HUI)


def test_chevauche_un_jour_commun():
    autres = [(date(2027, 2, 1), date(2027, 2, 5))]
    assert chevauche(date(2027, 2, 5), date(2027, 2, 8), autres) is True


def test_chevauche_periodes_qui_se_touchent():
    autres = [(date(2027, 2, 1), date(2027, 2, 5))]
    assert chevauche(date(2027, 2, 6), date(2027, 2, 8), autres) is False
    assert chevauche(date(2027, 1, 25), date(2027, 1, 31), autres) is False


def test_chevauche_aucune_autre_periode():
    assert chevauche(date(2027, 2, 1), date(2027, 2, 5), []) is False


def test_jours_ouvres_pas_de_depassement_en_fin_de_calendrier():
    dernier = date(9999, 12, 31)  # un vendredi
    assert jours_ouvres(dernier, dernier) == 1
    assert jours_ouvres(date(9999, 12, 30), dernier) == 2
