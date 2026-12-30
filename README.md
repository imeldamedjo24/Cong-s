# Application de demande de congés

Application web écrite en Python avec Flask : un salarié demande des congés, un manager les accepte ou les refuse, un administrateur gère les comptes. L'interface est entièrement en français. C'est un projet personnel, réalisé pour m'entraîner (back-end, SQLite, règles métier, sécurité de base, tests).

## Aperçu

![Page de connexion](docs/captures/connexion.jpg)
*Connexion par e-mail et mot de passe.*

![Espace salarié](docs/captures/salarie.jpg)
*Salarié : soldes (un rond par jour), décision reçue et nouvelle demande.*

![Espace manager](docs/captures/manager.jpg)
*Manager : demandes en attente, alertes de chevauchement et historique.*

![Calendrier de l'équipe](docs/captures/calendrier.jpg)
*Calendrier de l'équipe : les absences du mois, les demandes en attente sont hachurées.*

![Gestion des comptes](docs/captures/admin.jpg)
*Administrateur : liste des comptes et création d'un nouveau compte.*

## Fonctionnalités

**Pour tous**

- Connexion par e-mail et mot de passe (mots de passe stockés hachés). L'écran affiché dépend du rôle.
- Page **Mon compte** (clic sur son prénom) pour changer son mot de passe (8 caractères minimum).
- **Mot de passe oublié ?** : un lien de réinitialisation est envoyé par e-mail.

**Salarié**

- Voir ses soldes de congés payés et de RTT, avec les jours en attente.
- Déposer une demande : congés payés, RTT, maladie ou événement familial, avec **demi-journées** possibles.
- Joindre un **justificatif** (PDF, JPG ou PNG, 5 Mo maximum), obligatoire pour la maladie et l'événement familial.
- Suivre ses demandes et annuler celles qui sont en attente.
- Un bandeau indique les demandes acceptées ou refusées **depuis la dernière visite**.

**Manager**

- Traiter les demandes en attente : accepter ou refuser, avec un commentaire facultatif.
- Ouvrir les justificatifs et consulter l'historique.
- Être prévenu des **nouvelles demandes** depuis sa dernière visite (étiquette « Nouveau »).
- Voir une **alerte de chevauchement** quand d'autres personnes sont absentes sur la même période.
- Consulter le **calendrier de l'équipe**, mois par mois (week-ends et jours fériés grisés).

**Administrateur**

- Créer un compte (salarié, manager ou administrateur), **sans choisir son mot de passe** : la personne reçoit une invitation par e-mail.
- Modifier le nom, l'e-mail, le rôle et les soldes d'un compte.
- Renvoyer l'invitation ou envoyer un lien de réinitialisation, désactiver ou réactiver un compte.

**Liens envoyés par e-mail**

L'administrateur ne voit jamais les liens : l'application les envoie directement à la personne concernée.

- Le lien (`/activer/...`) ouvre la page « Choisir mon mot de passe » (8 caractères minimum).
- Il est à **usage unique** et la base n'en garde que l'empreinte SHA-256. Un nouvel envoi annule le lien précédent.
- **Invitation** : valable **7 jours**. **Réinitialisation** : valable **1 heure** ; l'ancien mot de passe reste valable tant que le lien n'est pas utilisé.
- Sur la page **Mot de passe oublié**, la réponse est la même que l'adresse existe ou non. Un e-mail ne part que si le compte est actif.
- Désactiver un compte, changer son e-mail ou changer son mot de passe dans « Mon compte » annule le lien en attente.
- Si l'envoi échoue, le compte est quand même créé : corrigez la configuration puis renvoyez l'invitation.
- Tant qu'il n'est pas activé, un compte apparaît « À activer » et ne peut pas se connecter.

## Comptes de démonstration

| Nom    | E-mail              | Mot de passe | Rôle           |
|--------|---------------------|--------------|----------------|
| Alice  | alice@conges.local  | alice2026    | salariée       |
| Bruno  | bruno@conges.local  | bruno2026    | salarié        |
| Marc   | marc@conges.local   | marc2026     | manager        |
| Sophie | sophie@conges.local | sophie2026   | administratrice |

Ce sont des mots de passe de démonstration, stockés hachés dans la base.

Quatre autres comptes salariés n'ont **pas de mot de passe** : ils sont à activer : Sophie leur envoie l'invitation (« Modifier » → « Renvoyer l'invitation »).

| Nom    | E-mail              | Mot de passe  | Rôle     |
|--------|---------------------|---------------|----------|
| Inès   | ines@conges.local   | à activer     | salariée |
| Karim  | karim@conges.local  | à activer     | salarié  |
| Léa    | lea@conges.local    | à activer     | salariée |
| Thomas | thomas@conges.local | à activer     | salarié  |

Les adresses `@conges.local` sont **fictives** : aucun e-mail ne peut y arriver. Pour essayer un envoi réel, connectez-vous avec Sophie, remplacez l'e-mail d'un compte de démonstration par une vraie adresse, enregistrez, puis renvoyez l'invitation (ou le lien de réinitialisation).

## Installation

Prérequis : Python 3.11 ou plus récent.

**Windows (PowerShell)**

```powershell
python -m venv .venv   # (ou `py -m venv .venv` si la commande `python` est introuvable)
.venv\Scripts\activate
pip install -r requirements.txt
```

Dans VS Code, sélectionner l'interpréteur `.venv` : Ctrl+Shift+P → « Python: Select Interpreter ».

Si PowerShell refuse d'activer l'environnement, lancer une fois `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.

**macOS / Linux**

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Lancement

```
flask --app app run --debug
```

Puis ouvrir http://127.0.0.1:5000 dans le navigateur et se connecter avec l'un des comptes de démonstration. L'option `--debug` sert uniquement à développer sur son ordinateur.

Les données (base SQLite et justificatifs) sont dans le dossier `instance/`, créé au premier lancement. **Pour remettre la démo à zéro**, arrêter l'application et supprimer le dossier `instance/` : il sera recréé avec les huit comptes et des soldes neufs.

**Mise à jour** : si vous aviez lancé une version précédente, supprimez le dossier `instance/` : la structure de la base a changé.

## Configurer l'envoi des e-mails (Gmail)

### Sans Gmail : le mode console

Tant que `MAIL_UTILISATEUR` n'est pas défini, **rien n'est envoyé** : chaque e-mail s'affiche en entier dans le terminal où tourne l'application (sur PythonAnywhere : dans le **Server log**). Pour tester, copiez le lien affiché et ouvrez-le sur le même ordinateur, de préférence dans une fenêtre privée.

### Avec Gmail

**1. Créer une adresse Gmail dédiée** à l'application (pas votre adresse personnelle).

**2. Activer la validation en deux étapes** sur ce compte : https://myaccount.google.com → **Sécurité**.

**3. Créer un mot de passe d'application** : https://myaccount.google.com → **Sécurité** → **Mots de passe des applications**. Le menu peut changer de place : tapez « mots de passe des applications » dans la recherche du compte Google, ou ouvrez directement https://myaccount.google.com/apppasswords. Google affiche un code de 16 lettres : copiez-le (vous pouvez retirer les espaces). Ce n'est pas le mot de passe du compte.

**4. En local (PowerShell)**, dans le terminal qui lance l'application :

```powershell
$env:MAIL_UTILISATEUR="adresse.de.l.appli@gmail.com"
$env:MAIL_MOT_DE_PASSE="le-mot-de-passe-d-application"
flask --app app run --debug
```

Ces variables ne valent que pour ce terminal : il faudra les redéfinir dans un nouveau.

**5. Sur PythonAnywhere** : ajoutez les lignes dans le fichier WSGI (voir l'étape 5 de la mise en ligne), puis cliquez sur **Reload**.

> **Ne mettez jamais ces identifiants dans le code ni sur GitHub.**

| Variable | Rôle | Par défaut |
|---|---|---|
| `MAIL_UTILISATEUR` | adresse Gmail qui envoie | vide (mode console) |
| `MAIL_MOT_DE_PASSE` | mot de passe d'application | vide |
| `URL_PUBLIQUE` | adresse de l'appli, utilisée dans les liens (à définir en ligne) | adresse de la requête |
| `MAIL_EXPEDITEUR` | expéditeur complet, ex. `Congés <adresse@gmail.com>` (Gmail envoie depuis l'adresse authentifiée) | `Congés <MAIL_UTILISATEUR>` |
| `MAIL_SERVEUR`, `MAIL_PORT` | serveur SMTP (avec STARTTLS) | `smtp.gmail.com`, `587` |

## Tests

```
python -m pytest
```

Les tests n'envoient aucun e-mail.

## Structure du projet

```
app/
  __init__.py          fabrique de l'application (create_app)
  db.py                connexion SQLite, création du schéma, utilisateurs initiaux
  schema.sql           tables utilisateurs et demandes
  regles.py            règles métier pures (types, jours fériés, jours ouvrés, dates)
  justificatifs.py     contrôle (extension, signature, taille) et enregistrement des fichiers
  demandes.py          accès aux données : demandes, soldes, annulation, décision
  admin.py             gestion des comptes : données et validations
  activation.py        liens d'activation : création, vérification, choix du mot de passe
  emails.py            envoi des e-mails (SMTP ou console) et liens envoyés
  auth.py              connexion, mot de passe, utilisateur courant, contrôle des rôles
  routes.py            les pages (connexion, mot de passe oublié, mon compte, salarié, manager, calendrier, admin, activation)
  templates/           pages HTML (Jinja) : connexion, compte, salarie, manager,
                       calendrier, admin, admin_compte, activer,
                       mot_de_passe_oublie, erreur, base
  static/              style.css et formulaire.js (affiche le champ justificatif)
tests/                 tests pytest, un fichier par domaine (dont test_admin.py,
                       test_compte.py, test_activation.py, test_emails.py et test_calendrier.py)
docs/captures/         captures d'écran de ce README
wsgi.py                point d'entrée pour un serveur de production
requirements.txt       flask, pytest
```

## Règles métier

**Jours et soldes**

- Soldes initiaux d'un salarié : 25 jours de congés payés et 10 jours de RTT.
- Seuls les jours du lundi au vendredi sont comptés, **hors jours fériés** de France métropolitaine (les 11 jours, dont ceux qui dépendent de Pâques).
- **Demi-journées** : « Je commence l'après-midi » et « Je termine à midi » retirent chacune 0,5 jour. Pour une seule journée, une seule des deux cases.
- La date de fin ne peut pas précéder la date de début, et la période doit contenir au moins un jour ouvré.
- Congés payés et RTT : pas de début dans le passé, solde suffisant.
- Maladie et événement familial : pas de solde, dates passées autorisées, justificatif obligatoire.

**Demandes**

- Une personne ne peut pas avoir deux demandes (en attente ou acceptées) qui se chevauchent. Entre collègues, le chevauchement est seulement signalé au manager.
- Seul le salarié peut annuler sa demande, et seulement tant qu'elle est en attente.
- Une demande déjà traitée ne peut plus être acceptée ou refusée (pas de double débit).
- Personne ne peut traiter sa propre demande.
- Les demandes ne sont jamais supprimées (statuts : en attente, acceptée, refusée, annulée).

**Comptes**

- Chaque e-mail est unique. Les soldes vont de 0 à 365 jours, par demi-journées.
- Un compte désactivé ne peut plus se connecter et sa session ouverte est fermée. Ses demandes restent dans l'historique.
- Un administrateur ne peut ni se désactiver ni changer son propre rôle.

Toutes les règles sont vérifiées côté serveur.

## Choix de conception

- Pages générées par le serveur (Jinja), avec un tout petit JavaScript seulement pour afficher le champ justificatif. Pas de framework front.
- Les e-mails partent avec `smtplib` (bibliothèque standard), sans dépendance supplémentaire.
- Les jours **en attente sont réservés** dans le calcul du solde disponible.
- Les jours fériés sont calculés en Python, sans bibliothèque supplémentaire.
- Le manager peut accepter une demande dont la date de début est passée pendant l'attente : la règle sur les dates passées ne s'applique qu'à l'envoi.
- Le serveur vérifie l'extension du fichier **et** ses premiers octets ; renommer un fichier ne suffit pas. Sur disque, le nom est toujours aléatoire.
- Pas de remise à zéro annuelle des soldes.

## Limites

- Les e-mails ne servent qu'aux invitations et aux mots de passe : les nouveautés sur les demandes ne s'affichent que dans l'application.
- **Aucune limite du nombre de demandes « Mot de passe oublié »** : quelqu'un qui connaît une adresse peut lui faire envoyer des e-mails à répétition (et chaque demande annule le lien précédent).
- La réponse à « Mot de passe oublié » est identique, mais elle est plus lente quand un e-mail part réellement.
- Un administrateur peut remplacer l'e-mail d'un compte par le sien puis demander un lien : il reste une personne de confiance.
- Les types de congé sont définis dans le code.
- Une même journée ne peut pas être partagée entre deux demandes (par exemple le matin en RTT et l'après-midi en congés payés).
- Avant de changer le rôle d'un salarié, traitez ses demandes en attente : un manager ne peut plus annuler ses propres demandes depuis l'écran salarié.
- Changer ou réinitialiser un mot de passe ne déconnecte pas les sessions déjà ouvertes ; pour couper l'accès immédiatement, désactivez le compte.
- Pas de jetons CSRF : la protection repose sur les cookies `SameSite=Lax`.
- Jours fériés de métropole uniquement (ni Alsace-Moselle, ni outre-mer).
- La `SECRET_KEY` vaut `"dev"` par défaut : en dehors de votre ordinateur, définissez une vraie clé dans la variable d'environnement `SECRET_KEY`.
- C'est un projet d'apprentissage : n'y saisissez pas de vraies données personnelles (en particulier de vrais justificatifs médicaux).

## Mettre l'appli en ligne sur PythonAnywhere (gratuit)

PythonAnywhere héberge des applications Flask. Dans la suite, remplacez `<pseudo>` par votre nom d'utilisateur PythonAnywhere.

> **Attention :** les mots de passe de démonstration sont écrits dans ce README. Une fois l'appli en ligne, n'importe qui peut les essayer : faites l'étape 7 tout de suite.

**1. Créer un compte** sur https://www.pythonanywhere.com, avec l'offre gratuite « Beginner ».

**2. Récupérer le code.** Onglet **Consoles** → **Bash**, puis :

```bash
git clone https://github.com/imeldamedjo24/Cong-s.git
cd Cong-s
mkvirtualenv --python=python3.11 conges
pip install -r requirements.txt
```

Vous pouvez choisir une autre version de Python proposée par PythonAnywhere (3.11 ou plus récente) : notez-la, il faudra choisir la même à l'étape 3.

**3. Créer l'application web.** Onglet **Web** → **Add a new web app** → **Manual configuration** (pas « Flask ») → la même version de Python. Puis, sur la page de l'onglet Web, renseignez :

- **Source code** : `/home/<pseudo>/Cong-s`
- **Virtualenv** : `/home/<pseudo>/.virtualenvs/conges`

**4. Générer une clé secrète.** Dans la console Bash :

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

Copiez la longue chaîne affichée.

**5. Configurer le fichier WSGI.** Dans l'onglet **Web**, cliquez sur le lien **WSGI configuration file**, remplacez tout son contenu par ceci, puis enregistrez (**Save**) :

```python
import os
import sys

dossier = "/home/<pseudo>/Cong-s"
if dossier not in sys.path:
    sys.path.insert(0, dossier)

os.environ["SECRET_KEY"] = "<une longue chaîne aléatoire>"
os.environ["URL_PUBLIQUE"] = "https://<pseudo>.pythonanywhere.com"
os.environ["MAIL_UTILISATEUR"] = "<adresse Gmail de l'appli>"
os.environ["MAIL_MOT_DE_PASSE"] = "<mot de passe d'application>"

from app import create_app

application = create_app()
```

La clé secrète et le mot de passe d'application restent dans ce fichier, sur le serveur : ne les mettez jamais sur GitHub. Sans les deux lignes `MAIL_...`, l'appli reste en mode console (voir [Configurer l'envoi des e-mails](#configurer-lenvoi-des-e-mails-gmail)).

**6. Lancer.** Dans l'onglet **Web**, activez **Force HTTPS**, cliquez sur le bouton vert **Reload**, puis ouvrez `https://<pseudo>.pythonanywhere.com`.

**7. Changer les mots de passe de démonstration.** Connectez-vous avec chacun des quatre comptes qui ont un mot de passe de démonstration et changez-le dans **Mon compte**. N'oubliez pas celui de Sophie : avec son compte, n'importe qui pourrait faire envoyer des e-mails depuis votre adresse Gmail.

**À savoir**

- L'offre gratuite permet **une seule** application web. Il faut la prolonger régulièrement depuis l'onglet **Web** (bouton de prolongation), environ une fois par mois, sinon elle est désactivée.
- Les données de la démo sont dans `/home/<pseudo>/Cong-s/instance/`, sur le serveur.
- En cas d'erreur, consultez le fichier **Error log** (lien dans l'onglet Web).
- **Mettre à jour** après un changement sur GitHub : dans la console Bash, `cd ~/Cong-s` puis `git pull`, et **Reload** dans l'onglet Web. Si la structure de la base a changé, supprimez d'abord le dossier `instance/` (les données en ligne sont alors perdues).
