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

DELAI_NOTIFICATION = 8  # secondes : la personne attend la réponse de la page
# Échec à ces étapes : le serveur d'envoi est en panne, inutile d'essayer les suivants.
ETAPES_SERVEUR = ("connexion", "chiffrement", "identification")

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
    """« du 12/01/2027 après-midi au 14/01/2027 (2,5 jours) », ou « le 12/01/2027 matin
    (0,5 jour) » pour un seul jour."""
    debut, fin = ("/".join(reversed(demande[colonne].split("-")))
                  for colonne in ("date_debut", "date_fin"))
    apres_midi = " après-midi" if demande["debut_apres_midi"] else ""
    matin = " matin" if demande["fin_matin"] else ""
    if demande["date_debut"] == demande["date_fin"]:
        dates = f"le {debut}{apres_midi}{matin}"  # au plus une des deux mentions
    else:
        dates = f"du {debut}{apres_midi} au {fin}{matin}"
    nombre = formater_jours(demande["nb_jours"]).removesuffix(" j")
    unite = "jours" if demande["nb_jours"] >= 2 else "jour"
    return f"{dates} ({nombre} {unite})"


def _envoyer(destinataires, sujet, corps):
    """Un e-mail par destinataire. Un échec propre à l'un n'arrête pas les autres ; une
    panne du serveur arrête tout."""
    for rang, destinataire in enumerate(destinataires):
        try:
            envoyer_email(destinataire, sujet, corps, "notification",
                          delai=DELAI_NOTIFICATION)
        except LimiteAtteinte as erreur:
            current_app.logger.warning("Notification ignorée (%s : %s)",
                                       erreur, erreur.limite)
        except EnvoiImpossible as erreur:
            if erreur.etape in ETAPES_SERVEUR:
                current_app.logger.error(
                    "Notification non envoyée, %d destinataire(s) non prévenu(s) (%s)",
                    len(destinataires) - rang, erreur)
                return
            current_app.logger.error("Notification non envoyée (%s)", erreur)
        except Exception:
            current_app.logger.exception("Notification impossible")


@_sans_echec
def notifier_nouvelle_demande(db, demande_id):
    """Prévient chaque manager de l'entreprise."""
    managers = db.execute(
        f"SELECT email FROM utilisateurs WHERE role = 'manager' AND {ABONNE}").fetchall()
    sujet, corps = NOUVELLE_DEMANDE
    corps = corps.format(periode=_periode(get_demande(db, demande_id)),
                         lien=lien_absolu("routes.manager"))
    _envoyer([manager["email"] for manager in managers], sujet, corps)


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
    _envoyer([salarie["email"]], sujet.format(statut=statut), corps.format(
        periode=_periode(demande), statut=statut, lien=lien_absolu("routes.salarie")))
