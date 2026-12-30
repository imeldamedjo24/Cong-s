# Envoi des liens par e-mail et « Mot de passe oublié » : document de conception

*Date : 30/12/2026. Imelda trouve incohérent que le lien d'activation passe par l'administratrice : celle-ci pourrait l'utiliser à la place de l'employé. Décision : le lien part directement par e-mail à la personne. Expéditeur : une adresse Gmail dédiée, car un compte PythonAnywhere gratuit ne peut envoyer d'e-mails que par Gmail.*

## 1. Intention
L'administratrice ne voit plus jamais de lien. L'appli envoie elle-même, depuis une adresse dédiée, chaque lien d'activation ou de réinitialisation **à la seule personne concernée**. Un employé qui a oublié son mot de passe peut aussi demander lui-même un lien.

## 2. Approches
| Approche | Retenu ? | Pourquoi |
|---|---|---|
| **SMTP Gmail avec mot de passe d'application, via `smtplib` (bibliothèque standard)** | ✅ | Seul envoi possible sur PythonAnywhere gratuit ; aucune dépendance |
| Brevo, SendGrid (SMTP ou API) | non | Bloqués sur PythonAnywhere gratuit |
| Flask-Mail | non | Une dépendance pour quelques lignes de `smtplib` |

## 3. Fonctionnement

### 3.1 Configuration (variables d'environnement, jamais dans le code)
`MAIL_UTILISATEUR` (adresse Gmail), `MAIL_MOT_DE_PASSE` (mot de passe d'application), et en option `MAIL_EXPEDITEUR` (« Congés <adresse> » par défaut), `MAIL_SERVEUR` (`smtp.gmail.com`), `MAIL_PORT` (587, STARTTLS) et `URL_PUBLIQUE` (ex. `https://pseudo.pythonanywhere.com`).
- **Sans `MAIL_UTILISATEUR`** : mode « console ». L'e-mail complet est affiché dans le terminal du serveur, rien n'est envoyé. C'est le mode par défaut en local.
- **Liens dans les e-mails** : ils sont construits à partir de `URL_PUBLIQUE` quand elle est définie. Sinon, on utilise l'adresse de la requête (usage local). Cela empêche qu'un en-tête `Host` falsifié détourne un lien de réinitialisation.

### 3.2 Administratrice
- **Création d'un compte** : l'invitation part automatiquement par e-mail. Message affiché : « Compte créé. Une invitation a été envoyée à {email}. ». Aucun lien n'est affiché.
- **Page de modification** :
  - pour un compte à activer, bouton « Renvoyer l'invitation » ;
  - pour un compte actif, bouton « Envoyer un lien de réinitialisation » ;
  - pour un compte désactivé, aucun bouton (comme aujourd'hui).
  
  Messages : « Invitation envoyée à {email}. » ou « Lien de réinitialisation envoyé à {email}. ». Un nouvel envoi annule le lien précédent.
- **Si l'envoi échoue** (erreur SMTP) : le compte reste créé ou modifié, et le message est « L'e-mail n'a pas pu être envoyé à {email}. Vérifiez la configuration de l'envoi des e-mails, puis réessayez. ». Le lien qui vient d'être créé est annulé.

### 3.3 Mot de passe oublié
- Lien « Mot de passe oublié ? » sous le formulaire de connexion, vers la page `/mot-de-passe-oublie` (un champ e-mail, bouton « Recevoir un lien »).
- **Réponse toujours identique**, que l'adresse existe ou non : « Si un compte actif correspond à cette adresse, un e-mail vient de lui être envoyé. ». Personne ne peut ainsi deviner quelles adresses ont un compte.
- Un lien est envoyé seulement si le compte existe et est actif (activé ou à activer).

### 3.4 Liens et durées
- Même mécanisme qu'aujourd'hui : jeton aléatoire, seule son empreinte est stockée, usage unique, nouveau lien = ancien annulé.
- **Durées** : invitation 7 jours ; réinitialisation (demandée par l'employé ou envoyée par l'admin à un compte actif) **1 heure**.
- La page d'activation est inchangée (« Choisir mon mot de passe »).

### 3.5 Contenu des e-mails (texte simple, en français)
- **Invitation** : objet « Votre compte Congés », avec « Bonjour {nom}, un compte a été créé pour vous… Choisissez votre mot de passe : {lien} (valable 7 jours). Si vous n'attendiez pas ce message, ignorez-le. »
- **Réinitialisation** : objet « Réinitialiser votre mot de passe Congés », avec le lien valable 1 heure et la même phrase finale.

## 4. Décisions de Claude (modifiables)
- Mode console par défaut, durées de 7 jours et d'une heure, réponse identique pour « mot de passe oublié », `URL_PUBLIQUE` contre la falsification d'en-tête.
- Pas de limite du nombre de demandes « mot de passe oublié » (appli de démo) ; c'est noté dans les limites.
- Les comptes de démo gardent des adresses fictives : pour essayer l'envoi réel, l'admin remplace l'e-mail par une vraie adresse puis renvoie l'invitation.
