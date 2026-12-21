# Application de demande de congés

Petite application web locale, écrite en Python avec Flask : un salarié demande des congés, un manager les accepte ou les refuse. Projet personnel réalisé pour s'entraîner (back-end, SQLite, règles métier, tests).

## Fonctionnalités

- Choix de l'utilisateur sur la page d'accueil : **Alice** et **Bruno** (salariés), **Marc** (manager). Pas de mot de passe.
- **Salarié** : voir ses soldes, déposer une demande, suivre ses statuts, annuler une demande en attente.
- **Manager** : voir les demandes en attente, ouvrir les justificatifs, accepter ou refuser (avec un commentaire facultatif), consulter l'historique.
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

Puis ouvrir http://127.0.0.1:5000 dans le navigateur.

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
  auth.py              utilisateur courant et décorateurs de rôle
  routes.py            les pages (accueil, salarié, manager, téléchargement)
  templates/           pages HTML (Jinja)
  static/              style.css et formulaire.js (affiche le champ justificatif)
tests/                 tests pytest, un fichier par domaine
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

- **Pas de vraie authentification** : on choisit simplement un utilisateur. Convient pour une démo locale uniquement.
- La `SECRET_KEY` vaut `"dev"` : à changer avant tout usage hors de la machine locale.
- Pas de jours fériés ni de demi-journées.
- Un **rôle administrateur** (gestion des utilisateurs et des soldes) est prévu pour la version 2.
