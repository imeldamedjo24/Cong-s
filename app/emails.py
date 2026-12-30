"""Envoi des e-mails : liens d'activation et de réinitialisation."""
import smtplib
import ssl
from email.message import EmailMessage

from flask import current_app, url_for

from app.activation import (VALIDITE_INVITATION, VALIDITE_REINITIALISATION, annuler_lien,
                            generer_lien_activation)
from app.db import entreprise_courante

DELAI_SMTP = 15  # secondes

INVITATION = ("Votre compte Congés", """\
Bonjour {nom},

un compte a été créé pour vous dans l'application Congés.

Choisissez votre mot de passe : {lien} (valable 7 jours).

Si vous n'attendiez pas ce message, ignorez-le.
""")

REINITIALISATION = ("Réinitialiser votre mot de passe Congés", """\
Bonjour {nom},

vous pouvez choisir un nouveau mot de passe pour l'application Congés.

Choisissez votre mot de passe : {lien} (valable 1 heure).

Si vous n'attendiez pas ce message, ignorez-le.
""")


class EnvoiImpossible(Exception):
    """L'e-mail n'a pas pu être envoyé."""


def envoyer_email(destinataire: str, sujet: str, corps: str) -> None:
    """Envoie un e-mail en texte simple ; lève EnvoiImpossible.

    En test, l'e-mail est seulement gardé en mémoire. Sans MAIL_UTILISATEUR (mode
    console), il est affiché dans le terminal du serveur."""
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
    try:
        message = EmailMessage()
        message["From"] = config["MAIL_EXPEDITEUR"]
        message["To"] = destinataire
        message["Subject"] = sujet
        message.set_content(corps)
        smtp = smtplib.SMTP(config["MAIL_SERVEUR"], config["MAIL_PORT"], timeout=DELAI_SMTP)
        try:
            # Le contexte par défaut vérifie le certificat du serveur.
            smtp.starttls(context=ssl.create_default_context())
            smtp.login(config["MAIL_UTILISATEUR"], config["MAIL_MOT_DE_PASSE"])
            smtp.send_message(message)
        finally:
            _fermer(smtp)
    # SMTPException hérite d'OSError ; ValueError : adresse ou mot de passe mal formé.
    except (OSError, ValueError) as erreur:
        raise EnvoiImpossible(str(erreur)) from erreur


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


def envoyer_lien(db, compte, invitation: bool) -> None:
    """Crée un lien à usage unique et l'envoie au titulaire du compte, à lui seul.

    En cas d'échec, le lien est annulé et EnvoiImpossible est levée."""
    modele = INVITATION if invitation else REINITIALISATION
    duree = VALIDITE_INVITATION if invitation else VALIDITE_REINITIALISATION
    jeton = generer_lien_activation(db, compte["id"], duree=duree)
    sujet, corps = modele
    # Le numéro d'entreprise dans le lien dit dans quelle base chercher le jeton.
    lien = lien_absolu("routes.activation", entreprise_id=entreprise_courante(), jeton=jeton)
    try:
        envoyer_email(compte["email"], sujet, corps.format(nom=compte["nom"], lien=lien))
    except EnvoiImpossible:
        annuler_lien(db, jeton)
        raise
