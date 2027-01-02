"""Envoi des e-mails (et liens d'activation et de réinitialisation)."""
import smtplib
import socket
import ssl
from datetime import datetime, timedelta
from email.message import EmailMessage

from flask import current_app, url_for

from app.activation import (VALIDITE_INVITATION, VALIDITE_REINITIALISATION, annuler_lien,
                            generer_lien_activation)
from app.db import entreprise_courante
from app.plateforme import compter_envois, compter_envois_depuis, noter_envoi

DELAI_SMTP = 15  # secondes

# Aucun texte saisi par quelqu'un (nom, entreprise) dans les e-mails : un inconnu ne peut pas
# faire partir son propre message depuis l'adresse de l'application.
INVITATION = ("Votre compte Congés", """\
Bonjour,

un compte a été créé pour vous dans l'application Congés.

Choisissez votre mot de passe : {lien} (valable 7 jours).

Si vous n'attendiez pas ce message, ignorez-le.
""")

REINITIALISATION = ("Réinitialiser votre mot de passe Congés", """\
Bonjour,

vous pouvez choisir un nouveau mot de passe pour l'application Congés.

Choisissez votre mot de passe : {lien} (valable 1 heure).

Si vous n'attendiez pas ce message, ignorez-le.
""")


class EnvoiImpossible(Exception):
    """L'e-mail n'a pas pu être envoyé.

    `etape` : où l'envoi SMTP a échoué (« préparation », « connexion », « chiffrement »,
    « identification » ou « envoi »), None hors SMTP."""

    def __init__(self, message: str, etape: str | None = None):
        super().__init__(message)
        self.etape = etape


class LimiteAtteinte(EnvoiImpossible):
    """Envoi refusé : trop d'e-mails sont partis depuis une heure.

    `limite` : le réglage atteint ; `par_destinataire` : c'est cette adresse qui en a trop
    reçu, pas le site."""

    def __init__(self, message: str, limite: str, par_destinataire: bool = False):
        super().__init__(message)
        self.limite = limite
        self.par_destinataire = par_destinataire


def _maintenant() -> datetime:
    return current_app.config.get("MAINTENANT") or datetime.now()  # MAINTENANT : tests


def _limites_actives() -> bool:
    """En test, les limites ne s'appliquent que si le test les demande."""
    config = current_app.config
    return not config["TESTING"] or bool(config.get("MAIL_LIMITES_EN_TEST"))


# Catégories d'envoi : les pages publiques (inscription, mot de passe oublié), limitées pour
# tout le site, et les administrateurs connectés (import, boutons de la fiche), limités par
# entreprise : une entreprise ne peut pas épuiser le quota des autres. Les notifications ont
# leur propre quota par entreprise : des demandes en boucle ne bloquent pas les invitations.
LIMITES = {"public": "MAIL_LIMITE_HEURE", "admin": "MAIL_LIMITE_ADMIN_HEURE",
           "notification": "MAIL_LIMITE_NOTIFICATION_HEURE"}


def _entreprise_de_l_envoi(categorie: str) -> int | None:
    return None if categorie == "public" else entreprise_courante()


def verifier_limite(destinataire: str, categorie: str = "public") -> None:
    """Lève LimiteAtteinte si trop d'e-mails sont partis : depuis une heure dans cette
    catégorie (pour 'admin' et 'notification', dans l'entreprise courante) ou vers cette
    adresse, ou depuis 24 heures sur tout le site."""
    if not _limites_actives():
        return
    total, au_destinataire = compter_envois(
        destinataire, _maintenant() - timedelta(hours=1), categorie,
        _entreprise_de_l_envoi(categorie))
    if total >= current_app.config[LIMITES[categorie]]:
        raise LimiteAtteinte("limite d'envoi atteinte", LIMITES[categorie])
    # Un manager peut recevoir beaucoup de demandes : limite plus large, comptée à part.
    limite_adresse = ("MAIL_LIMITE_NOTIFICATION_DESTINATAIRE" if categorie == "notification"
                      else "MAIL_LIMITE_DESTINATAIRE")
    if au_destinataire >= current_app.config[limite_adresse]:
        raise LimiteAtteinte("limite d'envoi atteinte", limite_adresse, par_destinataire=True)
    # Plafond de tout le site sur 24 heures, tous envois confondus : le quota gratuit de
    # Gmail (environ 500 par jour) n'est jamais dépassé, quel que soit le nombre d'entreprises.
    jour = compter_envois_depuis(_maintenant() - timedelta(days=1))
    if jour >= current_app.config["MAIL_LIMITE_JOUR"]:
        raise LimiteAtteinte("limite d'envoi atteinte", "MAIL_LIMITE_JOUR")


def envoyer_email(destinataire: str, sujet: str, corps: str,
                  categorie: str = "public", delai: int = DELAI_SMTP) -> None:
    """Envoie un e-mail en texte simple ; lève EnvoiImpossible.

    En test, l'e-mail est seulement gardé en mémoire. Sans MAIL_UTILISATEUR (mode
    console), il est affiché dans le terminal du serveur. Le nombre d'envois par heure est
    limité ; seuls les envois réussis sont comptés."""
    verifier_limite(destinataire, categorie)
    _transmettre(destinataire, sujet, corps, delai)
    if _limites_actives():
        noter_envoi(destinataire, _maintenant(), categorie,
                    _entreprise_de_l_envoi(categorie))


def _transmettre(destinataire: str, sujet: str, corps: str, delai: int) -> None:
    config = current_app.config
    if config["TESTING"]:
        current_app.extensions["emails_envoyes"].append(
            {"destinataire": destinataire, "sujet": sujet, "corps": corps})
        return
    if not config["MAIL_UTILISATEUR"]:
        cadre = "=" * 70
        print(f"\n{cadre}\nMode console : aucun envoi, voici l'e-mail\n"
              f"À : {destinataire}\nObjet : {sujet}\n\n{corps}\n{cadre}", flush=True)
        return
    etape = "préparation"  # une adresse mal formée échoue ici, avant de joindre le serveur
    try:
        message = EmailMessage()
        message["From"] = config["MAIL_EXPEDITEUR"]
        message["To"] = destinataire
        message["Subject"] = sujet
        message.set_content(corps)
        etape = "connexion"
        smtp = smtplib.SMTP(config["MAIL_SERVEUR"], config["MAIL_PORT"], timeout=delai)
        try:
            # Le contexte par défaut vérifie le certificat du serveur.
            etape = "chiffrement"
            smtp.starttls(context=ssl.create_default_context())
            etape = "identification"
            smtp.login(config["MAIL_UTILISATEUR"], config["MAIL_MOT_DE_PASSE"])
            etape = "envoi"
            smtp.send_message(message)
        finally:
            _fermer(smtp)
    # SMTPException hérite d'OSError ; ValueError : adresse ou mot de passe mal formé.
    except (OSError, ValueError) as erreur:
        raise EnvoiImpossible(f"{_diagnostic(erreur, etape)} ({erreur})", etape) from erreur


def _diagnostic(erreur: Exception, etape: str) -> str:
    """Explique l'échec au responsable du site, dans le journal du serveur : l'erreur brute
    de smtplib (« Connection unexpectedly closed ») ne dit pas quoi corriger."""
    config = current_app.config
    if not config["MAIL_MOT_DE_PASSE"].strip():
        return ("MAIL_MOT_DE_PASSE est vide : définissez le mot de passe d'application dans "
                "le même terminal que le serveur (ou dans le fichier WSGI en ligne).")
    if isinstance(erreur, smtplib.SMTPAuthenticationError):
        return ("Gmail refuse l'adresse ou le mot de passe d'application : vérifiez "
                "MAIL_UTILISATEUR, créez un nouveau mot de passe d'application et "
                "redéfinissez MAIL_MOT_DE_PASSE.")
    if isinstance(erreur, smtplib.SMTPServerDisconnected) and etape == "identification":
        return ("Gmail a coupé la connexion à l'identification : le mot de passe "
                "d'application n'est sans doute plus valable. Créez-en un nouveau et "
                "redéfinissez MAIL_MOT_DE_PASSE (un antivirus qui filtre les e-mails peut "
                "aussi en être la cause).")
    if isinstance(erreur, ssl.SSLCertVerificationError):
        return ("Le certificat du serveur d'envoi n'a pas pu être vérifié : un antivirus ou "
                "un proxy intercepte peut-être la connexion.")
    if etape == "connexion" and isinstance(erreur, (socket.gaierror, TimeoutError,
                                                      ConnectionError)):
        return (f"Impossible de joindre le serveur d'envoi ({config['MAIL_SERVEUR']}:"
                f"{config['MAIL_PORT']}) : vérifiez la connexion internet, MAIL_SERVEUR et "
                "MAIL_PORT, ou un pare-feu.")
    return f"Échec de l'envoi pendant l'étape « {etape} »."


def _fermer(smtp) -> None:
    """Termine la session. Une erreur ici ne change rien au sort de l'e-mail : un lien
    déjà parti ne doit pas être annulé."""
    try:
        smtp.quit()
    except OSError:  # SMTPException comprise
        smtp.close()


def lien_absolu(endpoint: str, **valeurs) -> str:
    """Adresse complète d'une page, pour un e-mail.

    URL_PUBLIQUE, si elle est définie, évite qu'un en-tête Host falsifié détourne le lien."""
    base = current_app.config["URL_PUBLIQUE"]
    if base:
        return base.rstrip("/") + url_for(endpoint, **valeurs)
    return url_for(endpoint, _external=True, **valeurs)


def envoyer_lien(db, compte, invitation: bool, categorie: str = "public") -> None:
    """Crée un lien à usage unique et l'envoie au titulaire du compte, à lui seul.

    `categorie` : "admin" quand un administrateur connecté le demande (limite à part).
    En cas d'échec, le lien est annulé et EnvoiImpossible est levée."""
    modele = INVITATION if invitation else REINITIALISATION
    duree = VALIDITE_INVITATION if invitation else VALIDITE_REINITIALISATION
    # Avant de créer le lien : un envoi refusé ne doit pas annuler le lien déjà reçu.
    verifier_limite(compte["email"], categorie)
    jeton = generer_lien_activation(db, compte["id"], duree=duree)
    sujet, corps = modele
    # Le numéro d'entreprise dans le lien dit dans quelle base chercher le jeton.
    lien = lien_absolu("routes.activation", entreprise_id=entreprise_courante(), jeton=jeton)
    try:
        envoyer_email(compte["email"], sujet, corps.format(lien=lien), categorie)
    except EnvoiImpossible:
        annuler_lien(db, jeton)
        raise
