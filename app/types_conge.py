"""Types de congé de l'entreprise courante : lecture et gestion par l'administrateur.

Les quatre types de départ sont créés avec la base (schema.sql). Le code d'un type est
fixé à sa création ; tout le reste se modifie."""
import re
import sqlite3
import unicodedata

from app.regles import RegleViolee

LONGUEUR_LIBELLE = 50

# Couleurs proposées : nom enregistré en base -> (nom affiché, code CSS).
# Seuls ces codes sont écrits dans les attributs `style` des pages.
PALETTE = {
    "soleil": ("Soleil", "#f2a900"),
    "lagon": ("Lagon", "#1fa79a"),
    "corail": ("Corail", "#e8577a"),
    "indigo": ("Indigo", "#6b6cf0"),
    "ciel": ("Ciel", "#3b8ed8"),
    "prairie": ("Prairie", "#4f9d3a"),
    "lavande": ("Lavande", "#a874d6"),
    "ardoise": ("Ardoise", "#5c6f86"),
}
COULEUR_INCONNUE = "#4a5f78"  # ne sert que si la base contient une couleur retirée

# Ce qu'un type décompte -> (nom affiché, colonne du solde dans `utilisateurs`).
DECOMPTES = {
    "conges_payes": ("Congés payés", "solde_conges_payes"),
    "rtt": ("RTT", "solde_rtt"),
    "aucun": ("Aucun", None),
}

# Affiché pour une demande dont le type n'existe plus (ne devrait pas arriver : un type
# utilisé ne peut pas être supprimé). Aucun décompte.
TYPE_SUPPRIME = {"libelle": "Type supprimé", "couleur": None, "teinte": COULEUR_INCONNUE,
                 "justificatif": False, "decompte": "aucun", "solde": None,
                 "passe_autorise": False, "actif": False}


class Types(dict):
    """Les types de l'entreprise : un code absent donne TYPE_SUPPRIME au lieu d'une erreur.

    `code in types` reste faux pour un code absent."""

    def __missing__(self, code):
        return TYPE_SUPPRIME


MESSAGE_TYPE_UTILISE = "Ce type est utilisé par des demandes : désactivez-le plutôt."


def teinte(couleur: str) -> str:
    """Le code CSS d'une couleur de la palette."""
    return PALETTE.get(couleur, (None, COULEUR_INCONNUE))[1]


def charger(db) -> dict:
    """Tous les types, actifs ou non, dans l'ordre d'affichage : {code: infos}."""
    types = Types()
    for ligne in db.execute("SELECT * FROM types_conge ORDER BY ordre, code"):
        types[ligne["code"]] = {
            "libelle": ligne["libelle"],
            "couleur": ligne["couleur"],
            "teinte": teinte(ligne["couleur"]),
            "justificatif": bool(ligne["justificatif"]),
            "decompte": ligne["decompte"],
            "solde": DECOMPTES[ligne["decompte"]][1],
            "passe_autorise": bool(ligne["passe_autorise"]),
            "actif": bool(ligne["actif"]),
        }
    return types


def actifs(types: dict) -> dict:
    """Les types que l'on peut encore demander."""
    return Types({code: infos for code, infos in types.items() if infos["actif"]})


def codes_utilises(db) -> set[str]:
    return {ligne[0] for ligne in db.execute("SELECT DISTINCT type FROM demandes")}


def generer_code(libelle: str, existants) -> str:
    """« Congé d'été » -> « conge_d_ete », avec _2, _3… s'il est déjà pris."""
    decompose = unicodedata.normalize("NFD", libelle)
    sans_accents = "".join(c for c in decompose if not unicodedata.combining(c))
    base = re.sub(r"[^a-z0-9]+", "_", sans_accents.lower()).strip("_") or "type"
    code, numero = base, 2
    while code in existants:
        code, numero = f"{base}_{numero}", numero + 1
    return code


def _verifier(db, libelle: str, couleur: str, decompte: str, code=None) -> str:
    """Le libellé nettoyé ; lève RegleViolee. `code` : le type modifié, à ne pas comparer."""
    libelle = " ".join(libelle.split())
    if not libelle:
        raise RegleViolee("Le libellé est obligatoire.")
    if len(libelle) > LONGUEUR_LIBELLE:
        raise RegleViolee(f"Le libellé ne doit pas dépasser {LONGUEUR_LIBELLE} caractères.")
    for autre_code, autre in charger(db).items():
        if autre_code != code and autre["libelle"].casefold() == libelle.casefold():
            raise RegleViolee("Ce libellé est déjà utilisé par un autre type.")
    if couleur not in PALETTE:
        raise RegleViolee("Choisissez une couleur de la palette.")
    if decompte not in DECOMPTES:
        raise RegleViolee("Décompte inconnu.")
    return libelle


def ajouter(db, libelle: str, couleur: str, justificatif: bool, decompte: str,
            passe_autorise: bool) -> str:
    """Crée un type actif, placé en dernier ; renvoie son code. Lève RegleViolee."""
    libelle = _verifier(db, libelle, couleur, decompte)
    code = generer_code(libelle, charger(db))
    try:
        with db:
            db.execute(
                "INSERT INTO types_conge (code, libelle, couleur, justificatif, decompte,"
                " passe_autorise, ordre) VALUES (?, ?, ?, ?, ?, ?,"
                " (SELECT COALESCE(MAX(ordre), 0) + 1 FROM types_conge))",
                (code, libelle, couleur, justificatif, decompte, passe_autorise))
    except sqlite3.IntegrityError:  # le même code vient d'être pris par un autre ajout
        raise RegleViolee("Ce type vient d'être ajouté par ailleurs : réessayez.") from None
    return code


def modifier(db, code: str, libelle: str, couleur: str, justificatif: bool, decompte: str,
             passe_autorise: bool) -> bool:
    """Faux si ce code n'existe pas ; lève RegleViolee. Le code ne change jamais."""
    if code not in charger(db):
        return False
    libelle = _verifier(db, libelle, couleur, decompte, code)
    with db:
        db.execute(
            "UPDATE types_conge SET libelle = ?, couleur = ?, justificatif = ?, decompte = ?,"
            " passe_autorise = ? WHERE code = ?",
            (libelle, couleur, justificatif, decompte, passe_autorise, code))
    return True


def changer_actif(db, code: str, actif: bool) -> bool:
    """Faux si ce code n'existe pas ; lève RegleViolee pour le dernier type actif."""
    types = charger(db)
    if code not in types:
        return False
    if not actif and list(actifs(types)) == [code]:
        raise RegleViolee("Gardez au moins un type de congé actif.")
    with db:
        db.execute("UPDATE types_conge SET actif = ? WHERE code = ?", (actif, code))
    return True


def supprimer(db, code: str) -> bool:
    """Faux si ce code n'existe pas ; lève RegleViolee si des demandes l'utilisent."""
    types = charger(db)
    if code not in types:
        return False
    if code in codes_utilises(db):
        raise RegleViolee(MESSAGE_TYPE_UTILISE)
    if list(actifs(types)) == [code]:
        raise RegleViolee("Gardez au moins un type de congé actif.")
    with db:  # vérifié à nouveau dans la requête : une demande a pu arriver entre-temps
        supprime = db.execute(
            "DELETE FROM types_conge WHERE code = ?"
            " AND NOT EXISTS (SELECT 1 FROM demandes WHERE type = ?)", (code, code)).rowcount
    if not supprime:
        raise RegleViolee(MESSAGE_TYPE_UTILISE)
    return True
