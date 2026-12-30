"""Règles métier pures : types de congé, jours ouvrés, validation des dates.

Ce module n'importe ni Flask ni la base de données.
"""

from datetime import date, timedelta
from functools import lru_cache

TYPES = {
    "conges_payes": {
        "libelle": "Congés payés",
        "justificatif": False,
        "solde": "solde_conges_payes",
        "passe_autorise": False,
    },
    "rtt": {
        "libelle": "RTT",
        "justificatif": False,
        "solde": "solde_rtt",
        "passe_autorise": False,
    },
    "maladie": {
        "libelle": "Maladie",
        "justificatif": True,
        "solde": None,
        "passe_autorise": True,
    },
    "evenement_familial": {
        "libelle": "Événement familial",
        "justificatif": True,
        "solde": None,
        "passe_autorise": True,
    },
}


# Zones de jours fériés proposées à l'administrateur.
ZONES = {"metropole": "France métropolitaine", "alsace_moselle": "Alsace-Moselle"}


class RegleViolee(Exception):
    """Une règle métier n'est pas respectée ; le message est destiné à l'utilisateur."""


def paques(annee: int) -> date:
    """Dimanche de Pâques (algorithme de Meeus/Jones/Butcher, calendrier grégorien)."""
    a = annee % 19
    b, c = divmod(annee, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    mois, jour = divmod(h + l - 7 * m + 114, 31)
    return date(annee, mois, jour + 1)


@lru_cache
def jours_feries(annee: int, zone: str = "metropole") -> frozenset[date]:
    """Les jours fériés d'une année : 11 en métropole, 13 en Alsace-Moselle."""
    fixes = [(1, 1), (5, 1), (5, 8), (7, 14), (8, 15), (11, 1), (11, 11), (12, 25)]
    # Lundi de Pâques, Ascension et lundi de Pentecôte suivent la date de Pâques.
    ecarts = [1, 39, 50]
    if zone == "alsace_moselle":
        fixes.append((12, 26))
        ecarts.append(-2)  # Vendredi saint
    mobiles = [paques(annee) + timedelta(days=ecart) for ecart in ecarts]
    return frozenset([date(annee, mois, jour) for mois, jour in fixes] + mobiles)


def est_ouvre(jour: date, non_travailles: frozenset[date] = frozenset()) -> bool:
    """Vrai du lundi au vendredi, hors jours fériés et jours non travaillés donnés."""
    return (jour.weekday() < 5 and jour not in jours_feries(jour.year)
            and jour not in non_travailles)


def jours_ouvres(debut: date, fin: date,
                 non_travailles: frozenset[date] = frozenset()) -> int:
    """Nombre de jours ouvrés entre debut et fin, bornes incluses."""
    return sum(
        1 for i in range((fin - debut).days + 1)
        if est_ouvre(debut + timedelta(days=i), non_travailles)
    )


def formater_jours(nombre: float) -> str:
    """« 2 j » ou « 2,5 j » (virgule française)."""
    texte = str(int(nombre)) if nombre == int(nombre) else str(nombre).replace(".", ",")
    return f"{texte} j"


def verifier_dates(type_: str, debut: date, fin: date, aujourd_hui: date,
                   debut_apres_midi: bool = False, fin_matin: bool = False,
                   non_travailles: frozenset[date] = frozenset()) -> float:
    """Valide la période et renvoie sa durée en jours (par pas de 0,5)."""
    if type_ not in TYPES:
        raise RegleViolee("Type de congé inconnu.")
    if fin < debut:
        raise RegleViolee("La date de fin doit être postérieure ou égale à la date de début.")
    nombre = float(jours_ouvres(debut, fin, non_travailles))
    if nombre == 0:
        raise RegleViolee("La période choisie ne contient aucun jour ouvré.")
    if debut == fin and debut_apres_midi and fin_matin:
        raise RegleViolee("Pour une seule journée, cochez au plus une demi-journée.")
    if debut < aujourd_hui and not TYPES[type_]["passe_autorise"]:
        raise RegleViolee("Les congés payés et RTT ne peuvent pas commencer dans le passé.")
    if debut_apres_midi and est_ouvre(debut, non_travailles):
        nombre -= 0.5
    if fin_matin and est_ouvre(fin, non_travailles):
        nombre -= 0.5
    return nombre


def chevauche(debut: date, fin: date, autres: list[tuple[date, date]]) -> bool:
    """Vrai si la période partage au moins un jour avec l'une des autres."""
    return any(debut <= autre_fin and autre_debut <= fin for autre_debut, autre_fin in autres)
