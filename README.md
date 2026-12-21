# Application de demande de congés

Petite application web locale, écrite en Python avec Flask : un salarié demande des congés, un manager les accepte ou les refuse. Projet personnel réalisé pour s'entraîner (back-end, SQLite, règles métier, tests).

## Fonctionnalités

- **Connexion** par e-mail et mot de passe (mots de passe stockés hachés). Chaque utilisateur accède à son propre compte ; l'écran affiché dépend de son rôle.
- **Salarié** : voir ses soldes, déposer une demande, suivre ses statuts, annuler une demande en attente. Un bandeau indique les demandes acceptées ou refusées depuis sa dernière visite (rien à la toute première connexion).
- **Manager** : voir les demandes en attente, ouvrir les justificatifs, accepter ou refuser (avec un commentaire facultatif), consulter l'historique. Un message compte les nouvelles demandes depuis sa dernière visite, et chacune porte l'étiquette « Nouveau ».
- Quatre types de congé : congés payés, RTT, maladie et événement familial.
- Justificatif (PDF, JPG ou PNG, 5 Mo maximum, message en français au-delà) obligatoire pour la maladie et l'événement familial.
- Interface entièrement en français.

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

Puis ouvrir http://127.0.0.1:5000 dans le navigateur et se connecter avec l'un des comptes de démonstration :

| Nom   | E-mail             | Mot de passe | Rôle    |
|-------|--------------------|--------------|---------|
| Alice | alice@conges.local | alice2026    | salarié |
| Bruno | bruno@conges.local | bruno2026    | salarié |
| Marc  | marc@conges.local  | marc2026     | manager |

Ce sont des mots de passe de démonstration, stockés hachés dans la base.

**Mise à jour** : si vous aviez lancé l'ancienne version, supprimez le dossier `instance/` avant de relancer (la base n'a pas les comptes de connexion).

Les données (base SQLite et justificatifs) sont dans le dossier `instance/`, créé au premier lancement. **Pour remettre la démo à zéro**, arrêter l'application et supprimer le dossier `instance/` : il sera recréé avec Alice, Bruno et Marc et des soldes neufs.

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
  regles.py            règles métier pures (types, jours ouvrés, validation des dates)
  justificatifs.py     contrôle (extension, signature, taille) et enregistrement des fichiers
  demandes.py          accès aux données : création, soldes, annulation, décision
  auth.py              connexion (vérification du mot de passe), utilisateur courant, décorateurs de rôle
  routes.py            les pages (connexion, salarié, manager, téléchargement)
  templates/           pages HTML (Jinja) : connexion.html, salarie.html, manager.html…
  static/              style.css et formulaire.js (affiche le champ justificatif)
tests/                 tests pytest, un fichier par domaine (dont test_nouveautes.py)
requirements.txt       flask, pytest
```

## Règles métier

- Soldes initiaux par salarié : 25 jours de congés payés et 10 jours de RTT.
- Seuls les jours du lundi au vendredi sont comptés.
- La date de fin ne peut pas précéder la date de début, et la période doit contenir au moins un jour ouvré.
- Congés payés et RTT : pas de début dans le passé, solde suffisant.
- Maladie et événement familial : pas de solde, dates passées autorisées, justificatif obligatoire.
- Aucune demande ne peut chevaucher une autre demande en attente ou acceptée.
- Seul le salarié peut annuler sa demande, et seulement tant qu'elle est en attente.
- Une demande déjà traitée ne peut plus être acceptée ou refusée (pas de double débit).
- Les demandes ne sont jamais supprimées (statuts : en attente, acceptée, refusée, annulée).
- Toutes les règles sont vérifiées côté serveur.

## Choix de conception

- Pages générées par le serveur (Jinja), avec un tout petit JavaScript seulement pour afficher le champ justificatif. Pas de framework front.
- Les jours **en attente sont réservés** dans le calcul du solde. L'écran salarié affiche le solde réel et les jours en attente, par exemple « Congés payés 18 j (dont 5 j en attente) ».
- Le manager peut accepter une demande dont la date de début est passée pendant l'attente : la règle sur les dates passées ne s'applique qu'à l'envoi.
- Le serveur vérifie l'extension du fichier **et** ses premiers octets (PDF, JPG, PNG) ; renommer un fichier ne suffit pas. Sur disque, le nom est toujours aléatoire.
- Seuls les types qui exigent un justificatif l'acceptent ; pour les autres, un fichier envoyé est ignoré.
- Pas de remise à zéro annuelle des soldes en version 1.

## Limites et suite

- Pas d'envoi d'e-mails : les nouveautés ne s'affichent que dans l'application.
- Pas de changement de mot de passe ni d'inscription : les comptes sont ceux de la démo (gestion des comptes prévue avec le rôle administrateur en version 2).
- La `SECRET_KEY` vaut `"dev"` par défaut : hors de la machine locale, définissez une vraie clé dans la variable d'environnement `SECRET_KEY`.
- Pas de jours fériés ni de demi-journées.
- Un **rôle administrateur** (gestion des utilisateurs et des soldes) est prévu pour la version 2.
