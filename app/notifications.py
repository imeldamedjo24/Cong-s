"""Notifications par e-mail : nouvelle demande (aux managers) et décision (au salarié).

Elles sont « au mieux » : un envoi raté est noté dans le journal et ne bloque jamais l'action.
À appeler après l'enregistrement dans la base."""
from functools import wraps

from flask import current_app

from app.demandes import get_demande
from app.emails import EnvoiImpossible, LimiteAtteinte, envoyer_email, lien_absolu
from app.regles import formater_jours

# Comme pour les invitations, aucun texte saisi par quelqu'un : des dates, un nombre de
# jours, le statut et le lien.
NOUVELLE_DEMANDE = ("Nouvelle demande de congé à traiter",
                    "Une demande d'absence {periode} attend votre décision : {lien}")
DECISION = ("Votre demande de congé est {statut}",
            "Votre demande d'absence {periode} a été {statut}. Détails : {lien}")
STATUTS = {"acceptee": "acceptée", "refusee": "refusée"}

# Seuls les comptes actifs, activés (mot de passe choisi) et abonnés sont prévenus.
ABONNE = "actif = 1 AND mot_de_passe_hash IS NOT NULL AND notifications = 1"


def _sans_echec(notifier):
    """La demande ou la décision est déjà enregistrée : aucune erreur ne doit remonter."""
    @wraps(notifier)
    def protegee(db, demande_id):
        try:
            notifier(db, demande_id)
        except Exception:
            current_app.logger.exception("Notification impossible")

    return protegee


def _periode(demande) -> str:
    """« du 12/01/2027 après-midi au 14/01/2027 (2,5 jours) »."""
    debut, fin = ("/".join(reversed(demande[colonne].split("-")))
                  for colonne in ("date_debut", "date_fin"))
    if demande["debut_apres_midi"]:
        debut += " après-midi"
    if demande["fin_matin"]:
        fin += " matin"
    nombre = formater_jours(demande["nb_jours"]).removesuffix(" j")
    unite = "jours" if demande["nb_jours"] >= 2 else "jour"
    return f"du {debut} au {fin} ({nombre} {unite})"


def _envoyer(destinataire, sujet, corps):
    try:
        envoyer_email(destinataire, sujet, corps, "notification")
    except LimiteAtteinte as erreur:
        current_app.logger.warning("Notification ignorée (%s)", erreur)
    except EnvoiImpossible as erreur:
        current_app.logger.error("Notification non envoyée (%s)", erreur)


@_sans_echec
def notifier_nouvelle_demande(db, demande_id):
    """Prévient chaque manager de l'entreprise."""
    managers = db.execute(
        f"SELECT email FROM utilisateurs WHERE role = 'manager' AND {ABONNE}").fetchall()
    sujet, corps = NOUVELLE_DEMANDE
    corps = corps.format(periode=_periode(get_demande(db, demande_id)),
                         lien=lien_absolu("routes.manager"))
    for manager in managers:
        _envoyer(manager["email"], sujet, corps)


@_sans_echec
def notifier_decision(db, demande_id):
    """Prévient le salarié que sa demande est acceptée ou refusée."""
    demande = get_demande(db, demande_id)
    salarie = db.execute(
        f"SELECT email FROM utilisateurs WHERE id = ? AND {ABONNE}",
        (demande["utilisateur_id"],)).fetchone()
    if salarie is None:
        return
    statut = STATUTS[demande["statut"]]
    sujet, corps = DECISION
    _envoyer(salarie["email"], sujet.format(statut=statut), corps.format(
        periode=_periode(demande), statut=statut, lien=lien_absolu("routes.salarie")))
