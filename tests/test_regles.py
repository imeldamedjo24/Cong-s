from datetime import date

import pytest

from app import regles
from app.regles import (RegleViolee, chevauche, formater_jours, jours_feries, jours_ouvres,
                        paques)

AUJOURD_HUI = date(2027, 1, 12)  # un mardi
HIER = date(2027, 1, 11)  # un lundi


def _type(libelle, passe_autorise, actif=True):
    return {"libelle": libelle, "passe_autorise": passe_autorise, "actif": actif}


# Les règles reçoivent les types de l'entreprise : ici, une partie des types de départ.
TYPES = {
    "conges_payes": _type("Congés payés", False),
    "rtt": _type("RTT", False),
    "maladie": _type("Maladie", True),
    "ancien": _type("Ancien", True, actif=False),
}


def verifier_dates(*args, **kwargs):
    return regles.verifier_dates(*args, types=TYPES, **kwargs)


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
    with pytest.raises(RegleViolee, match="« Congés payés » ne peut pas commencer dans le passé."):
        verifier_dates("conges_payes", HIER, HIER, AUJOURD_HUI)


def test_maladie_dans_le_passe_autorisee():
    assert verifier_dates("maladie", HIER, HIER, AUJOURD_HUI) == 1


def test_conges_payes_aujourd_hui_ok():
    assert verifier_dates("conges_payes", AUJOURD_HUI, date(2027, 1, 13), AUJOURD_HUI) == 2


@pytest.mark.parametrize("type_", ["vacances", "ancien"])
def test_type_inconnu_ou_desactive(type_):
    with pytest.raises(RegleViolee, match="Ce type de congé n'est plus disponible."):
        verifier_dates(type_, AUJOURD_HUI, AUJOURD_HUI, AUJOURD_HUI)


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


@pytest.mark.parametrize("annee, attendu", [
    (2024, date(2024, 3, 31)),
    (2025, date(2025, 4, 20)),
    (2026, date(2026, 4, 5)),
    (2027, date(2027, 3, 28)),
])
def test_paques(annee, attendu):
    assert paques(annee) == attendu


def test_jours_feries_2026():
    assert jours_feries(2026) == {
        date(2026, 1, 1), date(2026, 4, 6), date(2026, 5, 1), date(2026, 5, 8),
        date(2026, 5, 14), date(2026, 5, 25), date(2026, 7, 14), date(2026, 8, 15),
        date(2026, 11, 1), date(2026, 11, 11), date(2026, 12, 25),
    }


def test_jour_ferie_en_semaine_non_compte():
    feries = jours_feries(2027)
    assert jours_ouvres(date(2027, 7, 14), date(2027, 7, 14), feries) == 0  # un mercredi
    assert jours_ouvres(date(2027, 5, 3), date(2027, 5, 7), feries) == 4  # Ascension le 6


def test_les_regles_ne_supposent_aucun_jour_ferie():
    # Les jours fériés dépendent de la zone de l'entreprise : c'est l'appelant qui les donne.
    assert jours_ouvres(date(2027, 7, 14), date(2027, 7, 14)) == 1


def test_periode_feriee_et_week_end_refusee():
    # vendredi 1er mai 2026 -> dimanche 3 mai 2026
    with pytest.raises(RegleViolee, match="aucun jour ouvré"):
        verifier_dates("rtt", date(2026, 5, 1), date(2026, 5, 3), date(2026, 1, 5),
                       non_travailles=jours_feries(2026))


@pytest.mark.parametrize("apres_midi, matin, attendu", [
    (False, False, 5), (True, False, 4.5), (False, True, 4.5), (True, True, 4),
])
def test_demi_journees(apres_midi, matin, attendu):
    assert verifier_dates("rtt", date(2027, 1, 18), date(2027, 1, 22), AUJOURD_HUI,
                          apres_midi, matin) == attendu


@pytest.mark.parametrize("apres_midi, matin", [(True, False), (False, True)])
def test_un_seul_jour_une_case(apres_midi, matin):
    assert verifier_dates("rtt", AUJOURD_HUI, AUJOURD_HUI, AUJOURD_HUI, apres_midi, matin) == 0.5


def test_un_seul_jour_deux_cases_refusees():
    with pytest.raises(RegleViolee,
                       match="Pour une seule journée, cochez au plus une demi-journée."):
        verifier_dates("rtt", AUJOURD_HUI, AUJOURD_HUI, AUJOURD_HUI, True, True)


def test_demi_journee_sur_jour_non_ouvre_ne_retire_rien():
    # samedi 16 -> samedi 23 janvier 2027 : les deux bornes sont chômées
    assert verifier_dates("rtt", date(2027, 1, 16), date(2027, 1, 23), AUJOURD_HUI,
                          True, True) == 5


@pytest.mark.parametrize("nombre, texte", [
    (2, "2 j"), (2.0, "2 j"), (2.5, "2,5 j"), (0, "0 j"), (0.5, "0,5 j"),
])
def test_formater_jours(nombre, texte):
    assert formater_jours(nombre) == texte
