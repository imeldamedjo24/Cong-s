"""Accès aux données des demandes et application des règles métier."""
import os
from datetime import date, datetime

from app.justificatifs import enregistrer
from app.regles import (TYPES, RegleViolee, chevauche, est_ouvre, formater_jours,
                        verifier_dates)


def horodatage():
    """Instant présent au format ISO, à la microseconde (triable comme du texte)."""
    return datetime.now().isoformat(timespec="microseconds")


def get_demande(db, demande_id):
    return db.execute("SELECT * FROM demandes WHERE id = ?", (demande_id,)).fetchone()


def _jours_en_attente(db, utilisateur_id, type_):
    ligne = db.execute(
        "SELECT COALESCE(SUM(nb_jours), 0) FROM demandes "
        "WHERE utilisateur_id = ? AND type = ? AND statut = 'en_attente'",
        (utilisateur_id, type_),
    ).fetchone()
    return ligne[0]


def _solde(db, utilisateur_id, type_):
    colonne = TYPES[type_]["solde"]  # nom de colonne issu de TYPES, jamais de l'utilisateur
    ligne = db.execute(
        f"SELECT {colonne} FROM utilisateurs WHERE id = ?", (utilisateur_id,)
    ).fetchone()
    return ligne[0]


def soldes(db, utilisateur_id):
    """Solde enregistré et jours en attente pour chaque type qui a un solde."""
    return {
        type_: {
            "solde": _solde(db, utilisateur_id, type_),
            "en_attente": _jours_en_attente(db, utilisateur_id, type_),
        }
        for type_, infos in TYPES.items()
        if infos["solde"]
    }


def creer_demande(db, utilisateur_id, type_, debut, fin, motif, fichier,
                  dossier_uploads, aujourd_hui, debut_apres_midi: bool = False,
                  fin_matin: bool = False):
    nb_jours = verifier_dates(type_, debut, fin, aujourd_hui, debut_apres_midi, fin_matin)
    # Une case cochée sur un jour non ouvré ne retire rien : on ne l'enregistre pas.
    debut_apres_midi = debut_apres_midi and est_ouvre(debut)
    fin_matin = fin_matin and est_ouvre(fin)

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

    if TYPES[type_]["solde"]:
        disponible = _solde(db, utilisateur_id, type_) - _jours_en_attente(
            db, utilisateur_id, type_
        )
        if nb_jours > disponible:
            raise RegleViolee(
                f"Solde insuffisant : il vous reste {formater_jours(disponible)} disponible(s)."
            )

    chemin = nom_fichier = None
    if TYPES[type_]["justificatif"]:
        nom, contenu = fichier if fichier else ("", b"")
        chemin, nom_fichier = enregistrer(dossier_uploads, nom, contenu)

    try:
        curseur = db.execute(
            "INSERT INTO demandes (utilisateur_id, type, date_debut, date_fin, nb_jours, "
            "motif, statut, justificatif_chemin, justificatif_nom, cree_le, "
            "debut_apres_midi, fin_matin) "
            "VALUES (?, ?, ?, ?, ?, ?, 'en_attente', ?, ?, ?, ?, ?)",
            (utilisateur_id, type_, debut.isoformat(), fin.isoformat(), nb_jours, motif,
             chemin, nom_fichier, horodatage(), debut_apres_midi, fin_matin),
        )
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
        colonne = TYPES[demande["type"]]["solde"]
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
