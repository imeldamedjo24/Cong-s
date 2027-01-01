"""Import de la liste des employés (CSV ou Excel) : lecture du fichier et synchronisation.

Le fichier vient du logiciel RH de l'entreprise. Chaque ligne crée le compte manquant ou
met à jour le compte existant ; les nouveaux comptes reçoivent leur invitation."""
import csv
import io
import os
import re
import unicodedata
from dataclasses import dataclass, field

from flask import current_app

from app.admin import (creer_compte, get_compte, lire_solde, modifier_compte,
                       verifier_identite, verifier_solde)
from app.emails import EnvoiImpossible, LimiteAtteinte, envoyer_lien
from app.parametres import get_parametres
from app.plateforme import MESSAGE_EMAIL_PRIS
from app.regles import RegleViolee

TAILLE_MAX = 1024 * 1024  # 1 Mo
LIGNES_MAX = 2000
COLONNES_MAX = 50  # colonnes lues dans un fichier Excel ; les suivantes sont ignorées

# En-tête (sans majuscules, accents ni espaces superflus) -> champ.
ALIAS = {
    "nom": "nom", "nom complet": "nom", "prenom nom": "nom",
    "prenom": "prenom",
    "email": "email", "e mail": "email", "mail": "email", "adresse e mail": "email",
    "adresse email": "email", "courriel": "email",
    "role": "role", "fonction dans l'appli": "role",
    "conges payes": "solde_cp", "solde cp": "solde_cp", "cp": "solde_cp",
    "rtt": "solde_rtt", "solde rtt": "solde_rtt",
}

# Valeur de la colonne rôle (normalisée comme les en-têtes) -> rôle de l'appli.
VALEURS_ROLE = {
    "salarie": "salarie", "salariee": "salarie", "employe": "salarie", "employee": "salarie",
    "manager": "manager",
    "admin": "admin", "administrateur": "admin", "administratrice": "admin",
}

MESSAGE_FORMAT = "Le fichier doit être au format CSV (.csv) ou Excel (.xlsx)."
MESSAGE_TROP_GROS = "Le fichier dépasse 1 Mo."
MESSAGE_VIDE = "Le fichier ne contient aucun employé."
MESSAGE_TROP_DE_LIGNES = f"Le fichier dépasse {LIGNES_MAX:,} lignes.".replace(",", " ")
MESSAGE_ENCODAGE = ("Le fichier n'est pas encodé en UTF-8. Enregistrez le fichier en "
                    "CSV UTF-8 (dans Excel : « Enregistrer sous » → « CSV UTF-8 »), "
                    "puis réessayez.")
MESSAGE_EXCEL_ILLISIBLE = ("Le fichier Excel est illisible : ouvrez-le puis enregistrez-le "
                           "de nouveau au format .xlsx.")
MESSAGE_COLONNES = ("Colonne{} obligatoire{} absente{} : {}. La première ligne du fichier "
                    "doit contenir les en-têtes (voir le modèle).")
MESSAGE_ROLE = "Rôle inconnu : « {} » (salarié, manager ou admin)."
MESSAGE_DOUBLON = "Cet e-mail apparaît déjà à la ligne {} du fichier."
MESSAGE_AUTRE_ENTREPRISE = "Cet e-mail est déjà utilisé par une autre entreprise du site."

# Le modèle proposé au téléchargement (séparateur « ; », comme l'Excel français).
MODELE = ("Nom;E-mail;Rôle;Congés payés;RTT\r\n"
          "Camille Martin;camille.martin@entreprise.example;salarié;25;10\r\n"
          "Julien Petit;julien.petit@entreprise.example;salarié;12,5;5\r\n"
          "Nadia Roux;nadia.roux@entreprise.example;manager;;\r\n")


@dataclass
class CompteRendu:
    crees: list = field(default_factory=list)        # e-mails des comptes créés
    mis_a_jour: int = 0
    desactives: int = 0
    erreurs: list = field(default_factory=list)      # (numéro de ligne, message)
    non_invites: list = field(default_factory=list)  # e-mails sans invitation partie
    limite_atteinte: bool = False                    # une invitation bloquée par la limite


# ---------- Lecture du fichier ----------

def _simplifier(texte) -> str:
    """Minuscules, sans accents, espaces, « _ » et « - » réduits à un espace."""
    texte = unicodedata.normalize("NFKD", str(texte).replace("’", "'"))
    texte = "".join(c for c in texte if not unicodedata.combining(c)).lower()
    return re.sub(r"[\s_-]+", " ", texte).strip()


def _texte(valeur) -> str:
    """Le contenu d'une cellule en texte (Excel donne aussi des nombres)."""
    if valeur is None:
        return ""
    if isinstance(valeur, float) and valeur.is_integer():
        return str(int(valeur))  # 25.0 -> « 25 »
    return str(valeur).strip()


def _lignes_csv(contenu: bytes):
    try:
        texte = contenu.decode("utf-8-sig")  # avec ou sans BOM
    except UnicodeDecodeError:
        raise RegleViolee(MESSAGE_ENCODAGE) from None
    premiere = texte.split("\n", 1)[0]
    # Le séparateur le plus présent dans la ligne d'en-têtes.
    separateur = ";" if premiere.count(";") >= premiere.count(",") else ","
    # Numéro de ligne = numéro d'enregistrement, comme dans Excel (en-têtes = ligne 1).
    yield from enumerate(csv.reader(io.StringIO(texte, newline=""), delimiter=separateur),
                         start=1)


def _lignes_xlsx(contenu: bytes):
    import openpyxl  # importé ici : seul l'import Excel en a besoin

    try:
        classeur = openpyxl.load_workbook(io.BytesIO(contenu), read_only=True,
                                          data_only=True)
    except Exception:  # fichier abîmé ou pas vraiment un .xlsx : mêmes conséquences
        raise RegleViolee(MESSAGE_EXCEL_ILLISIBLE) from None
    try:
        feuille = classeur.worksheets[0]
        for numero, cellules in enumerate(
                feuille.iter_rows(max_col=COLONNES_MAX, values_only=True), start=1):
            yield numero, cellules
    finally:
        classeur.close()


def _colonnes(entetes: list[str]) -> dict[str, int]:
    """Champ -> numéro de colonne ; la première colonne reconnue l'emporte."""
    colonnes, nom_seul = {}, False
    for position, entete in enumerate(entetes):
        simple = _simplifier(entete)
        champ = ALIAS.get(simple)
        if champ and champ not in colonnes:
            colonnes[champ] = position
            if champ == "nom":
                nom_seul = simple == "nom"
    # « Prénom » ne sert qu'à côté d'une colonne « Nom » (pas « Nom complet »).
    if not nom_seul:
        colonnes.pop("prenom", None)
    absentes = [libelle for champ, libelle in (("nom", "nom"), ("email", "e-mail"))
                if champ not in colonnes]
    if absentes:
        s = "s" if len(absentes) > 1 else ""
        raise RegleViolee(MESSAGE_COLONNES.format(s, s, s, " et ".join(absentes)))
    return colonnes


def lire_fichier(nom_fichier: str, contenu: bytes) -> list[dict]:
    """Les employés du fichier, une ligne par dictionnaire ; lève RegleViolee.

    Chaque ligne contient « ligne » (son numéro dans le fichier, en-têtes = 1), « nom »,
    « email », et « role », « solde_cp », « solde_rtt » si ces colonnes existent. Les
    lignes vides sont ignorées."""
    extension = os.path.splitext(nom_fichier or "")[1].lower()
    if extension not in (".csv", ".xlsx"):
        raise RegleViolee(MESSAGE_FORMAT)
    if len(contenu) > TAILLE_MAX:
        raise RegleViolee(MESSAGE_TROP_GROS)
    if not contenu:
        raise RegleViolee(MESSAGE_VIDE)
    lignes = _lignes_csv(contenu) if extension == ".csv" else _lignes_xlsx(contenu)

    colonnes, employes = None, []
    for numero, cellules in lignes:
        cellules = [_texte(c) for c in cellules]  # texte sans espaces autour
        if not any(cellules):
            continue  # ligne vide
        if colonnes is None:  # la première ligne remplie donne les en-têtes
            colonnes = _colonnes(cellules)
            continue
        if len(employes) == LIGNES_MAX:
            raise RegleViolee(MESSAGE_TROP_DE_LIGNES)
        valeurs = {champ: cellules[i] if i < len(cellules) else ""
                   for champ, i in colonnes.items()}
        prenom = valeurs.pop("prenom", "")
        if prenom:
            valeurs["nom"] = f"{prenom} {valeurs['nom']}".strip()
        employes.append({"ligne": numero, **valeurs})
    if not employes:
        raise RegleViolee(MESSAGE_VIDE)
    return employes


# ---------- Synchronisation ----------

def _lire_role(texte: str) -> str | None:
    """Le rôle de l'appli, ou None si la case est vide ; lève RegleViolee."""
    if not texte:
        return None
    role = VALEURS_ROLE.get(_simplifier(texte))
    if role is None:
        raise RegleViolee(MESSAGE_ROLE.format(texte))
    return role


def _lire_solde(texte: str) -> float | None:
    """Le solde, ou None si la case est vide ; lève RegleViolee."""
    if not texte:
        return None
    solde = lire_solde(texte)
    verifier_solde(solde)
    return solde


def _creer(db, nom, email, role, solde_cp, solde_rtt) -> int:
    try:
        return creer_compte(db, nom, email, role, solde_cp, solde_rtt)
    except RegleViolee as refus:
        # L'adresse n'est pas dans cette entreprise : elle est donc prise par une autre.
        if str(refus) == MESSAGE_EMAIL_PRIS:
            raise RegleViolee(MESSAGE_AUTRE_ENTREPRISE) from None
        raise


def _mettre_a_jour(db, compte, admin_id, nom, role, solde_cp, solde_rtt) -> bool:
    """Met à jour le compte avec les cases remplies ; vrai si quelque chose a changé."""
    nouveau = {
        "nom": nom,
        "role": role or compte["role"],
        "solde_conges_payes": compte["solde_conges_payes"] if solde_cp is None else solde_cp,
        "solde_rtt": compte["solde_rtt"] if solde_rtt is None else solde_rtt,
        "actif": 1,  # un compte désactivé qui réapparaît est réactivé
    }
    if all(compte[champ] == valeur for champ, valeur in nouveau.items()):
        return False
    # Mêmes règles que la fiche du compte : on ne change pas son propre rôle, par exemple.
    modifier_compte(db, compte["id"], admin_id, nom, compte["email"], nouveau["role"],
                    nouveau["solde_conges_payes"], nouveau["solde_rtt"], True,
                    solde_cp_initial=compte["solde_conges_payes"],
                    solde_rtt_initial=compte["solde_rtt"])
    return True


def _desactiver_absents(db, presents: set[str], admin_id: int) -> int:
    """Désactive les comptes actifs absents du fichier, jamais celui qui importe."""
    absents = [c["id"] for c in db.execute("SELECT id, email FROM utilisateurs WHERE actif = 1")
               if c["email"] not in presents and c["id"] != admin_id]
    with db:
        for compte_id in absents:
            # Comme sur la fiche : la désactivation annule le lien en attente.
            db.execute("UPDATE utilisateurs SET actif = 0, jeton_activation = NULL,"
                       " jeton_expire_le = NULL WHERE id = ?", (compte_id,))
    return len(absents)


def inviter(db, comptes, rendu: CompteRendu) -> int:
    """Envoie une invitation à chaque compte (limite des administrateurs) ; renvoie le
    nombre d'invitations parties. Les autres sont notées dans `rendu.non_invites`.

    Après une panne d'envoi (Gmail injoignable, mauvais mot de passe), on n'essaie pas
    les suivants : chaque essai peut attendre plusieurs secondes."""
    envoyees, panne = 0, False
    for compte in comptes:
        if not panne:
            try:
                envoyer_lien(db, compte, invitation=True, categorie="admin")
            except LimiteAtteinte:
                rendu.limite_atteinte = True
            except EnvoiImpossible as erreur:
                current_app.logger.error("Invitation : envoi impossible (%s)", erreur)
                panne = True
            else:
                envoyees += 1
                continue
        rendu.non_invites.append(compte["email"])
    return envoyees


def synchroniser(db, lignes: list[dict], admin_id: int,
                 desactiver_absents: bool) -> CompteRendu:
    """Crée, met à jour et (sur demande) désactive les comptes de l'entreprise courante,
    puis envoie les invitations des comptes créés.

    Une ligne refusée est notée dans le compte rendu ; les autres sont traitées."""
    rendu = CompteRendu()
    defauts = get_parametres(db)
    vus = {}                                         # e-mail -> numéro de sa ligne
    presents = {l["email"].strip().lower() for l in lignes}  # même sur une ligne refusée
    crees = []
    for ligne in lignes:
        try:
            nom, email = verifier_identite(ligne["nom"], ligne["email"])
            if email in vus:
                raise RegleViolee(MESSAGE_DOUBLON.format(vus[email]))
            vus[email] = ligne["ligne"]
            role = _lire_role(ligne.get("role", ""))
            solde_cp = _lire_solde(ligne.get("solde_cp", ""))
            solde_rtt = _lire_solde(ligne.get("solde_rtt", ""))
            compte = db.execute("SELECT * FROM utilisateurs WHERE email = ?",
                                (email,)).fetchone()
            if compte is None:
                compte_id = _creer(
                    db, nom, email, role or "salarie",
                    defauts["solde_conges_payes"] if solde_cp is None else solde_cp,
                    defauts["solde_rtt"] if solde_rtt is None else solde_rtt)
                crees.append(get_compte(db, compte_id))
                rendu.crees.append(email)
            elif _mettre_a_jour(db, compte, admin_id, nom, role, solde_cp, solde_rtt):
                rendu.mis_a_jour += 1
        except RegleViolee as refus:
            rendu.erreurs.append((ligne["ligne"], str(refus)))
    # Sans aucune adresse valide, le fichier n'est sûrement pas le bon : on ne désactive rien.
    if desactiver_absents and vus:
        rendu.desactives = _desactiver_absents(db, presents, admin_id)
    inviter(db, crees, rendu)
    return rendu


def _pluriel(nombre: int, singulier: str, pluriel: str) -> str:
    return f"{nombre} {singulier if nombre == 1 else pluriel}"


def resume(rendu: CompteRendu) -> list[str]:
    """Les lignes du compte rendu, par exemple « 3 comptes mis à jour »."""
    lignes = []
    if rendu.crees:
        crees = _pluriel(len(rendu.crees), "compte créé", "comptes créés")
        envoyees = len(rendu.crees) - len(rendu.non_invites)
        if not rendu.non_invites:
            invitations = "invitation envoyée" if envoyees == 1 else "invitations envoyées"
        elif envoyees == 0:
            invitations = "aucune invitation envoyée"
        else:
            invitations = _pluriel(envoyees, "invitation envoyée", "invitations envoyées")
        lignes.append(f"{crees}, {invitations}")
    if rendu.mis_a_jour:
        lignes.append(_pluriel(rendu.mis_a_jour, "compte mis à jour", "comptes mis à jour"))
    if rendu.desactives:
        lignes.append(_pluriel(rendu.desactives, "compte désactivé", "comptes désactivés"))
    if rendu.erreurs:
        lignes.append(_pluriel(len(rendu.erreurs), "ligne ignorée", "lignes ignorées"))
    if not lignes:
        lignes.append("Aucun changement : les comptes sont déjà à jour.")
    return lignes

