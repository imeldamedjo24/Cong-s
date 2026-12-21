"""Règles métier pures : types de congé, jours ouvrés, validation des dates.

Ce module n'importe ni Flask ni la base de données.
"""

from datetime import date, timedelta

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


class RegleViolee(Exception):
    """Une règle métier n'est pas respectée ; le message est destiné à l'utilisateur."""


def jours_ouvres(debut: date, fin: date) -> int:
    """Nombre de jours du lundi au vendredi entre debut et fin, bornes incluses."""
    total = 0
    jour = debut
    while jour <= fin:
        if jour.weekday() < 5:
            total += 1
        jour += timedelta(days=1)
    return total


def verifier_dates(type_: str, debut: date, fin: date, aujourd_hui: date) -> int:
    """Valide la période et renvoie son nombre de jours ouvrés."""
    if type_ not in TYPES:
        raise RegleViolee("Type de congé inconnu.")
    if fin < debut:
        raise RegleViolee("La date de fin doit être postérieure ou égale à la date de début.")
    nombre = jours_ouvres(debut, fin)
    if nombre == 0:
        raise RegleViolee("La période choisie ne contient aucun jour ouvré.")
    if debut < aujourd_hui and not TYPES[type_]["passe_autorise"]:
        raise RegleViolee("Les congés payés et RTT ne peuvent pas commencer dans le passé.")
    return nombre


def chevauche(debut: date, fin: date, autres: list[tuple[date, date]]) -> bool:
    """Vrai si la période partage au moins un jour avec l'une des autres."""
    return any(debut <= autre_fin and autre_debut <= fin for autre_debut, autre_fin in autres)
