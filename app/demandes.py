"""Accès aux données des demandes et application des règles métier."""
import os
import unicodedata
from datetime import date, datetime

from app.justificatifs import enregistrer
from app.parametres import get_parametres, lister_fermetures
from app.regles import (MESSAGE_TYPE_INDISPONIBLE, RegleViolee, chevauche, est_ouvre,
                        formater_jours, jours_feries, verifier_dates)
from app.types_conge import DECOMPTES, charger


def horodatage():
    """Instant présent au format ISO, à la microseconde (triable comme du texte)."""
    return datetime.now().isoformat(timespec="microseconds")


def get_demande(db, demande_id):
    return db.execute("SELECT * FROM demandes WHERE id = ?", (demande_id,)).fetchone()


def _jours_en_attente(db, utilisateur_id, colonne, types):
    """Jours en attente de tous les types qui décomptent ce solde."""
    codes = [code for code, infos in types.items() if infos["solde"] == colonne]
    marques = ", ".join("?" * len(codes))
    ligne = db.execute(
        "SELECT COALESCE(SUM(nb_jours), 0) FROM demandes "
        f"WHERE utilisateur_id = ? AND statut = 'en_attente' AND type IN ({marques})",
        (utilisateur_id, *codes),
    ).fetchone()
    return ligne[0]


def _solde(db, utilisateur_id, colonne):
    # `colonne` vient de DECOMPTES, jamais de l'utilisateur.
    ligne = db.execute(
        f"SELECT {colonne} FROM utilisateurs WHERE id = ?", (utilisateur_id,)
    ).fetchone()
    return ligne[0]


def soldes(db, utilisateur_id):
    """Pour les congés payés puis les RTT : libellé, solde, jours en attente et couleur
    (celle du premier type qui décompte ce solde)."""
    types = charger(db)
    resultat = {}
    for decompte, (libelle, colonne) in DECOMPTES.items():
        if colonne is None:
            continue
        teintes = [infos["teinte"] for infos in types.values() if infos["solde"] == colonne]
        resultat[decompte] = {
            "libelle": libelle,
            "solde": _solde(db, utilisateur_id, colonne),
            "en_attente": _jours_en_attente(db, utilisateur_id, colonne, types),
            "teinte": teintes[0] if teintes else None,
        }
    return resultat


def jours_non_travailles(db, debut: date, fin: date) -> frozenset[date]:
    """Jours fériés de la zone de l'entreprise (années de la période) et ses fermetures."""
    zone = get_parametres(db)["zone"]
    feries = {jour for annee in range(debut.year, fin.year + 1)
              for jour in jours_feries(annee, zone)}
    return frozenset(feries.union(date.fromisoformat(f["date"]) for f in lister_fermetures(db)))


def creer_demande(db, utilisateur_id, type_, debut, fin, motif, fichier,
                  dossier_uploads, aujourd_hui, debut_apres_midi: bool = False,
                  fin_matin: bool = False):
    types = charger(db)
    non_travailles = jours_non_travailles(db, debut, fin)
    nb_jours = verifier_dates(type_, debut, fin, aujourd_hui, debut_apres_midi, fin_matin,
                              non_travailles, types=types)
    # Une case cochée sur un jour non ouvré ne retire rien : on ne l'enregistre pas.
    debut_apres_midi = debut_apres_midi and est_ouvre(debut, non_travailles)
    fin_matin = fin_matin and est_ouvre(fin, non_travailles)

    existantes = db.execute(
        "SELECT date_debut, date_fin FROM demandes "
        "WHERE utilisateur_id = ? AND statut IN ('en_attente', 'acceptee')",
        (utilisateur_id,),
    ).fetchall()
    periodes = [
        (date.fromisoformat(d["date_debut"]), date.fromisoformat(d["date_fin"]))
        for d in existantes
    ]
    if chevauche(debut, fin, periodes):
        raise RegleViolee("Cette période chevauche une autre demande.")

    colonne = types[type_]["solde"]
    if colonne:
        disponible = _solde(db, utilisateur_id, colonne) - _jours_en_attente(
            db, utilisateur_id, colonne, types
        )
        if nb_jours > disponible:
            raise RegleViolee(
                f"Solde insuffisant : il vous reste {formater_jours(max(disponible, 0))} disponible(s)."
            )

    chemin = nom_fichier = None
    if types[type_]["justificatif"]:
        nom, contenu = fichier if fichier else ("", b"")
        chemin, nom_fichier = enregistrer(dossier_uploads, nom, contenu)

    try:
        curseur = db.execute(
            "INSERT INTO demandes (utilisateur_id, type, date_debut, date_fin, nb_jours, "
            "motif, statut, justificatif_chemin, justificatif_nom, cree_le, "
            "debut_apres_midi, fin_matin) "
            "SELECT ?, ?, ?, ?, ?, ?, 'en_attente', ?, ?, ?, ?, ? "
            # Revérifié à l'écriture : le type a pu être désactivé ou supprimé entre-temps.
            "WHERE EXISTS (SELECT 1 FROM types_conge WHERE code = ? AND actif = 1)",
            (utilisateur_id, type_, debut.isoformat(), fin.isoformat(), nb_jours, motif,
             chemin, nom_fichier, horodatage(), debut_apres_midi, fin_matin, type_),
        )
        if curseur.rowcount != 1:
            raise RegleViolee(MESSAGE_TYPE_INDISPONIBLE)
        db.commit()
    except Exception:
        db.rollback()
        if chemin:  # ne pas laisser de fichier orphelin sur le disque
            os.remove(os.path.join(dossier_uploads, chemin))
        raise
    return curseur.lastrowid


def demandes_de(db, utilisateur_id):
    return db.execute(
        "SELECT * FROM demandes WHERE utilisateur_id = ? ORDER BY cree_le DESC, id DESC",
        (utilisateur_id,),
    ).fetchall()


def _demandes_avec_nom(db, condition, ordre):
    return db.execute(
        "SELECT demandes.*, utilisateurs.nom FROM demandes "
        "JOIN utilisateurs ON utilisateurs.id = demandes.utilisateur_id "
        f"WHERE {condition} ORDER BY {ordre}"
    ).fetchall()


def demandes_en_attente(db):
    return _demandes_avec_nom(db, "demandes.statut = 'en_attente' AND utilisateurs.actif = 1",
                             "demandes.cree_le, demandes.id")


def demandes_traitees(db):
    return _demandes_avec_nom(
        db, "demandes.statut != 'en_attente'", "demandes.cree_le DESC, demandes.id DESC"
    )


def absences_entre(db, debut: date, fin: date):
    """Demandes en attente ou acceptées qui touchent la période, avec le nom."""
    return db.execute(
        "SELECT demandes.*, utilisateurs.nom FROM demandes "
        "JOIN utilisateurs ON utilisateurs.id = demandes.utilisateur_id "
        "WHERE statut IN ('en_attente', 'acceptee') AND date_debut <= ? AND date_fin >= ? "
        "ORDER BY date_debut, demandes.id",
        (fin.isoformat(), debut.isoformat()),
    ).fetchall()


def _cle_nom(ligne):
    """Clé de tri qui ignore les accents et la casse (« Élodie » avant « Zoé »)."""
    decompose = unicodedata.normalize("NFD", ligne["nom"])
    sans_accents = "".join(c for c in decompose if not unicodedata.combining(c))
    return sans_accents.casefold(), ligne["id"]


def salaries_actifs(db):
    lignes = db.execute(
        "SELECT id, nom FROM utilisateurs WHERE role = 'salarie' AND actif = 1"
    ).fetchall()
    return sorted(lignes, key=_cle_nom)


def autres_absents(db, demande) -> list[str]:
    """Noms des autres comptes actifs absents (ou en attente) pendant la demande."""
    lignes = db.execute(
        "SELECT DISTINCT utilisateurs.id, utilisateurs.nom FROM demandes "
        "JOIN utilisateurs ON utilisateurs.id = demandes.utilisateur_id "
        "WHERE utilisateurs.actif = 1 AND utilisateurs.role = 'salarie' AND utilisateurs.id != ? "
        "AND statut IN ('en_attente', 'acceptee') AND date_debut <= ? AND date_fin >= ?",
        (demande["utilisateur_id"], demande["date_fin"], demande["date_debut"]),
    ).fetchall()
    return [ligne["nom"] for ligne in sorted(lignes, key=_cle_nom)]


def annuler(db, demande_id, utilisateur_id):
    curseur = db.execute(
        "UPDATE demandes SET statut = 'annulee' "
        "WHERE id = ? AND utilisateur_id = ? AND statut = 'en_attente'",
        (demande_id, utilisateur_id),
    )
    db.commit()
    if curseur.rowcount != 1:
        raise RegleViolee("Seule une de vos demandes en attente peut être annulée.")


def decider(db, demande_id, accepter, commentaire, decideur_id=None):
    demande = get_demande(db, demande_id)
    if demande is None:
        raise RegleViolee("Demande introuvable.")
    statut = "acceptee" if accepter else "refusee"
    try:
        curseur = db.execute(
            "UPDATE demandes SET statut = ?, commentaire = ?, decide_le = ? "
            "WHERE id = ? AND statut = 'en_attente'",
            (statut, commentaire, horodatage(), demande_id),
        )
        if curseur.rowcount != 1:
            raise RegleViolee("Cette demande a déjà été traitée.")
        # Vérifié après l'UPDATE, dans la même transaction : un refus annule tout.
        if demande["utilisateur_id"] == decideur_id:
            raise RegleViolee("Vous ne pouvez pas traiter votre propre demande.")
        actif = db.execute(
            "SELECT actif FROM utilisateurs WHERE id = ?", (demande["utilisateur_id"],)
        ).fetchone()[0]
        if not actif:
            raise RegleViolee("Ce compte est désactivé.")
        # Le décompte actuel du type (une demande ne peut pas viser un type supprimé).
        colonne = charger(db)[demande["type"]]["solde"]
        if accepter and colonne:
            debit = db.execute(
                f"UPDATE utilisateurs SET {colonne} = {colonne} - ? "
                f"WHERE id = ? AND {colonne} >= ?",
                (demande["nb_jours"], demande["utilisateur_id"], demande["nb_jours"]),
            )
            if debit.rowcount != 1:
                raise RegleViolee("Solde insuffisant pour accepter cette demande.")
        db.commit()
    except Exception:
        db.rollback()
        raise


def ids_nouvelles_demandes(db, depuis):
    """Ids des demandes en attente créées après `depuis` (toutes si None)."""
    lignes = db.execute(
        "SELECT demandes.id FROM demandes "
        "JOIN utilisateurs ON utilisateurs.id = demandes.utilisateur_id "
        "WHERE statut = 'en_attente' AND actif = 1 AND (? IS NULL OR cree_le > ?)",
        (depuis, depuis),
    ).fetchall()
    return {ligne["id"] for ligne in lignes}


def decisions_depuis(db, utilisateur_id, depuis):
    """Demandes de l'utilisateur acceptées ou refusées après `depuis` (rien si None)."""
    if depuis is None:
        return []
    return db.execute(
        "SELECT * FROM demandes WHERE utilisateur_id = ? "
        "AND statut IN ('acceptee', 'refusee') AND decide_le > ? ORDER BY decide_le",
        (utilisateur_id, depuis),
    ).fetchall()


def marquer_visite(db, utilisateur_id, maintenant):
    """Enregistre `maintenant` (pris avant le calcul des nouveautés) comme dernière visite."""
    db.execute(
        "UPDATE utilisateurs SET derniere_visite = ? WHERE id = ?",
        (maintenant, utilisateur_id),
    )
    db.commit()
