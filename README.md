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

- Créer un compte (salarié, manager ou administrateur), **sans choisir son mot de passe** : l'application affiche un lien d'activation à transmettre à la personne.
- Modifier le nom, l'e-mail, le rôle et les soldes d'un compte.
- Générer un nouveau lien d'activation (mot de passe oublié), désactiver ou réactiver un compte.

**Activation par lien**

- Le lien (`/activer/...`) ouvre la page « Choisir mon mot de passe » (8 caractères minimum).
- Il est à **usage unique**, valable **7 jours**, et affiché une seule fois : la base n'en garde que l'empreinte SHA-256. S'il est perdu, on en génère un autre, ce qui annule le précédent.
- Le lien n'est affiché qu'une fois : s'il est perdu ou si la page est actualisée, générez-en un nouveau.
- Désactiver un compte ou changer son mot de passe dans « Mon compte » annule le lien en attente.
- Tant qu'il n'est pas activé, un compte apparaît « À activer » et ne peut pas se connecter.

## Comptes de démonstration

| Nom    | E-mail              | Mot de passe | Rôle           |
|--------|---------------------|--------------|----------------|
| Alice  | alice@conges.local  | alice2026    | salariée       |
| Bruno  | bruno@conges.local  | bruno2026    | salarié        |
| Marc   | marc@conges.local   | marc2026     | manager        |
| Sophie | sophie@conges.local | sophie2026   | administratrice |

Ce sont des mots de passe de démonstration, stockés hachés dans la base.

Quatre autres comptes salariés n'ont **pas de mot de passe** : ils sont à activer par Sophie (« Modifier » → « Générer un lien d'activation »).

| Nom    | E-mail              | Mot de passe  | Rôle     |
|--------|---------------------|---------------|----------|
| Inès   | ines@conges.local   | à activer     | salariée |
| Karim  | karim@conges.local  | à activer     | salarié  |
| Léa    | lea@conges.local    | à activer     | salariée |
| Thomas | thomas@conges.local | à activer     | salarié  |

En local, ouvrez le lien sur le même ordinateur, de préférence dans une fenêtre privée.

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

## Tests

```
python -m pytest
```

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
  auth.py              connexion, mot de passe, utilisateur courant, contrôle des rôles
  routes.py            les pages (connexion, mon compte, salarié, manager, calendrier, admin, activation)
  templates/           pages HTML (Jinja) : connexion, compte, salarie, manager,
                       calendrier, admin, admin_compte, activer, erreur, base
  static/              style.css et formulaire.js (affiche le champ justificatif)
tests/                 tests pytest, un fichier par domaine (dont test_admin.py,
                       test_compte.py, test_activation.py et test_calendrier.py)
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

- Pages générées par le serveur (Jinja), avec un tout petit JavaScript seulement pour afficher le champ justificatif et copier le lien d'activation. Pas de framework front.
- Les jours **en attente sont réservés** dans le calcul du solde disponible.
- Les jours fériés sont calculés en Python, sans bibliothèque supplémentaire.
- Le manager peut accepter une demande dont la date de début est passée pendant l'attente : la règle sur les dates passées ne s'applique qu'à l'envoi.
- Le serveur vérifie l'extension du fichier **et** ses premiers octets ; renommer un fichier ne suffit pas. Sur disque, le nom est toujours aléatoire.
- Pas de remise à zéro annuelle des soldes.

## Limites

- Pas d'envoi d'e-mails : les nouveautés ne s'affichent que dans l'application.
- Pas de « mot de passe oublié » en libre-service : l'administrateur génère un nouveau lien d'activation et le transmet lui-même. L'ancien mot de passe reste valable tant que le lien n'est pas utilisé.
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

from app import create_app

application = create_app()
```

La clé secrète reste dans ce fichier, sur le serveur : ne la mettez jamais sur GitHub.

**6. Lancer.** Dans l'onglet **Web**, activez **Force HTTPS**, cliquez sur le bouton vert **Reload**, puis ouvrez `https://<pseudo>.pythonanywhere.com`.

**7. Changer les mots de passe de démonstration.** Connectez-vous avec chacun des quatre comptes qui ont un mot de passe de démonstration et changez-le dans **Mon compte** (ou connectez-vous avec Sophie et générez un lien d'activation pour les autres depuis « Gestion des comptes »). N'oubliez pas celui de Sophie.

**À savoir**

- L'offre gratuite permet **une seule** application web. Il faut la prolonger régulièrement depuis l'onglet **Web** (bouton de prolongation), environ une fois par mois, sinon elle est désactivée.
- Les données de la démo sont dans `/home/<pseudo>/Cong-s/instance/`, sur le serveur.
- En cas d'erreur, consultez le fichier **Error log** (lien dans l'onglet Web).
- **Mettre à jour** après un changement sur GitHub : dans la console Bash, `cd ~/Cong-s` puis `git pull`, et **Reload** dans l'onglet Web. Si la structure de la base a changé, supprimez d'abord le dossier `instance/` (les données en ligne sont alors perdues).
