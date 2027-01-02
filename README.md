# Application de demande de congés

Application web écrite en Python avec Flask : un salarié demande des congés, un manager les accepte ou les refuse, un administrateur gère les comptes. L'interface est entièrement en français. C'est un projet personnel, réalisé pour m'entraîner (back-end, SQLite, règles métier, sécurité, tests).

**Un seul site pour plusieurs entreprises.** Chaque entreprise crée son espace, avec ses employés et ses réglages (nom, logo, soldes, jours fériés, fermetures, types de congé).

- **Isolation par conception** : chaque entreprise a **sa propre base SQLite** et son propre dossier de fichiers, au lieu d'une base commune où un seul filtre oublié suffirait à provoquer une fuite.
- **Tests d'attaque** ([tests/test_isolation.py](tests/test_isolation.py)) : deux entreprises reçoivent des comptes et des demandes aux mêmes numéros, puis chaque rôle de l'une essaie d'atteindre les données de l'autre (pages, justificatifs, logo, calendrier, actions, liens d'activation). Rien ne doit être vu ni modifié.

## Aperçu

![Page de connexion](docs/captures/connexion.jpg)
*Une seule page de connexion pour toutes les entreprises.*

![Inscription d'une entreprise](docs/captures/inscription.jpg)
*Inscription : n'importe quelle entreprise peut créer son espace.*

![Espace salarié](docs/captures/salarie.jpg)
*Salarié : décision reçue, soldes (un rond par jour) et nouvelle demande.*

![Espace manager](docs/captures/manager.jpg)
*Manager : demandes en attente, alerte de chevauchement et historique.*

![Calendrier de l'équipe](docs/captures/calendrier.jpg)
*Calendrier de l'équipe : les absences du mois, les demandes en attente sont hachurées.*

![Gestion des comptes](docs/captures/admin.jpg)
*Administrateur : les comptes de son entreprise.*

![Paramètres de l'entreprise](docs/captures/parametres.jpg)
*Paramètres : nom, soldes par défaut, jours fériés, logo et jours de fermeture.*

![Types de congé](docs/captures/types.jpg)
*Types de congé : ici, l'entreprise a ajouté « Télétravail ».*

## Fonctionnalités

**Créer l'espace de mon entreprise**

- Depuis la page de connexion : nom de l'entreprise, votre nom, votre e-mail professionnel.
- Vous en devenez l'administrateur et recevez un lien (valable 7 jours) pour choisir votre mot de passe. Vous **importez** ensuite la liste des employés (voir plus bas) : leurs comptes sont créés et les invitations partent.
- Une inscription abandonnée ne bloque pas votre adresse : une fois le lien expiré sans mot de passe choisi (ou 7 jours après la création si aucun lien n'a pu être envoyé), une nouvelle inscription remplace l'espace vide.
- La connexion se fait avec le seul e-mail : l'application retrouve l'entreprise toute seule. Une adresse ne peut donc appartenir qu'à **une seule** entreprise.

**Pour tous**

- Connexion par e-mail et mot de passe (mots de passe stockés hachés). L'écran affiché dépend du rôle.
- Le nom et le logo de son entreprise dans l'en-tête.
- Page **Mon compte** (clic sur son prénom) pour changer son mot de passe (8 caractères minimum) et choisir de recevoir ou non les notifications.
- **Mot de passe oublié ?** : un lien de réinitialisation est envoyé par e-mail.

**Salarié**

- Voir ses soldes de congés payés et de RTT, avec les jours en attente.
- Déposer une demande, avec **demi-journées** possibles. Les types proposés sont ceux de son entreprise (au départ : congés payés, RTT, maladie, événement familial).
- Joindre un **justificatif** (PDF, JPG ou PNG, 5 Mo maximum) quand le type l'exige.
- Suivre ses demandes et annuler celles qui sont en attente.
- Un bandeau indique les demandes acceptées ou refusées **depuis la dernière visite**.

**Manager**

- Traiter les demandes en attente : accepter ou refuser, avec un commentaire facultatif.
- Ouvrir les justificatifs et consulter l'historique.
- Être prévenu des **nouvelles demandes** depuis sa dernière visite (étiquette « Nouveau »).
- Voir une **alerte de chevauchement** quand d'autres personnes sont absentes sur la même période.
- Consulter le **calendrier de l'équipe**, mois par mois (week-ends, jours fériés et jours de fermeture grisés).

**Administrateur**

- **Importer la liste des employés** (fichier CSV ou Excel exporté du logiciel RH, voir ci-dessous) : les comptes manquants sont créés, **sans mot de passe**, et chacun reçoit une invitation par e-mail. Un nouvel import met les comptes à jour.
- Bouton **« Envoyer les invitations en attente »** : une invitation pour chaque compte « À activer » sans lien valable (jamais parti, ou expiré).
- Sur la fiche d'un compte : modifier le nom, l'e-mail, le rôle et les soldes, renvoyer l'invitation ou envoyer un lien de réinitialisation, désactiver ou réactiver le compte.
- Page **Paramètres** : nom de l'entreprise, logo (PNG ou JPG, 1 Mo maximum), soldes par défaut des nouveaux comptes, jours fériés (France métropolitaine ou Alsace-Moselle), jours de fermeture.
- Page **Types de congé** : ajouter, renommer, désactiver ou supprimer un type, choisir sa couleur (8 au choix), exiger un justificatif, choisir ce qu'il décompte (congés payés, RTT ou rien), autoriser les dates passées.

**Importer la liste des employés**

Dans une entreprise, la liste des employés existe déjà : l'administrateur l'exporte depuis son logiciel RH et la dépose sur la page **Importer la liste des employés** (depuis « Gestion des comptes »). Il n'y a pas de création de compte un par un.

- **Fichier** : `.csv` (UTF-8, avec ou sans BOM, séparateur `;` ou `,` détecté tout seul) ou `.xlsx` (première feuille), en-têtes sur la première ligne, **1 Mo** et **2 000 lignes** au plus. Un **modèle** est à télécharger sur la page (`modele-import.csv`).
- **Colonnes** : les majuscules, les accents, les espaces et l'ordre ne comptent pas ; les autres colonnes sont ignorées.

| Colonne | Obligatoire | Autres en-têtes acceptés | Contenu |
|---|---|---|---|
| Nom | oui | `Nom complet`, `Prénom Nom`, ou deux colonnes `Prénom` et `Nom` (réunies en « Prénom Nom ») | 100 caractères au plus |
| E-mail | oui | `Email`, `Mail`, `Adresse e-mail`, `Courriel` | une seule adresse |
| Rôle | non | `Role`, `Fonction dans l'appli` | salarié(e), employé, manager, admin, administrateur, administratrice ; vide : salarié |
| Congés payés | non | `Solde CP`, `CP` | solde en jours, par demi-journées (« 12,5 » ou « 12.5 ») |
| RTT | non | `Solde RTT` | idem |

- **Synchronisation**, ligne par ligne :
  - adresse inconnue dans l'entreprise : le compte est créé avec le rôle et les soldes du fichier (à défaut, les soldes par défaut des paramètres), puis l'**invitation** part (valable 7 jours) ;
  - adresse déjà présente : le nom, le rôle et les soldes sont mis à jour, seulement pour les cases remplies ; un compte désactivé qui réapparaît est réactivé ;
  - case **« Désactiver les comptes qui ne sont plus dans le fichier »**, décochée par défaut (un fichier partiel ne doit pas bloquer tout le monde) : les comptes absents du fichier sont désactivés. L'administrateur qui importe n'est jamais désactivé ni rétrogradé.
- **Lignes ignorées** : nom ou e-mail manquant ou invalide, rôle ou solde invalide, e-mail en double dans le fichier, ou déjà utilisé par une autre entreprise du site (le message, « Cette adresse ne peut pas être ajoutée. », ne dit pas qu'elle existe ailleurs). Elles sont listées avec leur numéro (« Ligne 7 : Adresse e-mail invalide. ») ; les autres lignes sont traitées.
- **Fichier refusé en entier** (mauvais format, pas en UTF-8, fichier illisible ou abîmé, colonne obligatoire absente, fichier vide, trop gros ou trop volumineux une fois décompressé, plus de 2 500 lignes lues en comptant les lignes vides) : le message dit quoi corriger, et rien n'est modifié.
- **Tout ou rien** : l'import est enregistré en une seule fois. Si une erreur inattendue l'interrompt, rien n'est gardé (ni compte, ni adresse réservée) et la page invite à réessayer. Les invitations ne partent qu'après l'enregistrement.
- **Compte rendu** : par exemple « 12 comptes créés, invitations envoyées », « 3 comptes mis à jour », « 2 comptes désactivés », « 1 ligne ignorée ».
- **Invitations** : si certaines ne partent pas (limite d'envoi atteinte, erreur Gmail), les comptes sont quand même créés, « À activer », et le compte rendu les liste. Le bouton « Envoyer les invitations en attente » les enverra plus tard.

**Notifications**

- **Quoi** : un e-mail à chaque nouvelle demande, et un à chaque décision (acceptée ou refusée), avec un lien vers la page concernée.
- **Qui** : une nouvelle demande prévient tous les managers de l'entreprise ; une décision prévient le salarié. Seuls les comptes actifs et activés sont prévenus.
- **Désabonnement** : dans **Mon compte**, décocher « Recevoir les notifications par e-mail » (cochée par défaut). Les invitations et les liens de mot de passe partent toujours.
- **Aucun texte saisi** (ni nom, ni motif, ni commentaire, ni type de congé, ni entreprise) : seulement des dates, un nombre de jours, le statut et le lien.
- Un envoi qui échoue ou dépasse une limite ne bloque rien : la demande ou la décision est enregistrée, et l'échec est noté dans le journal du serveur.

**Liens envoyés par e-mail**

L'administrateur ne voit jamais les liens : l'application les envoie directement à la personne concernée.

- Le lien (`/activer/<numéro d'entreprise>/<jeton>`) ouvre la page « Choisir mon mot de passe » (8 caractères minimum).
- Il est à **usage unique** et la base n'en garde que l'empreinte SHA-256. Un nouvel envoi annule le lien précédent.
- **Invitation** : valable **7 jours**. **Réinitialisation** : valable **1 heure** ; l'ancien mot de passe reste valable tant que le lien n'est pas utilisé.
- Sur la page **Mot de passe oublié**, la réponse est la même que l'adresse existe ou non. Un e-mail ne part que si le compte est actif.
- Les e-mails commencent par « Bonjour, » et ne reprennent **aucun texte saisi** (ni nom, ni entreprise) : personne ne peut faire partir son propre message depuis l'adresse de l'application.
- Les envois sont **limités**, par heure : 30 e-mails pour les pages publiques (inscription, mot de passe oublié) sur tout le site, **200 par entreprise** pour les envois demandés par un administrateur connecté (import, invitations en attente, boutons de la fiche), **60 notifications par entreprise** (quota à part : les demandes ne bloquent pas les invitations, ni l'inverse) ; 3 vers une même adresse, et 20 pour les notifications (comptées à part) ; enfin **450 sur 24 heures** pour tout le site, tous envois confondus (le quota gratuit de Gmail est d'environ 500 par jour). Au-delà, rien ne part, le lien déjà reçu reste valable, et l'inscription comme la gestion des comptes invitent à réessayer plus tard.
- Désactiver un compte, changer son e-mail ou changer son mot de passe dans « Mon compte » annule le lien en attente.
- Si l'envoi échoue, le compte (ou l'espace de l'entreprise) est quand même créé : corrigez la configuration, puis utilisez « Envoyer les invitations en attente », « Renvoyer l'invitation » ou « Mot de passe oublié ? ».
- Tant qu'il n'est pas activé, un compte apparaît « À activer » et ne peut pas se connecter.

## Comptes de démonstration

Au premier lancement, le site contient une entreprise, **« Démo »**, avec huit comptes (sauf si `CREER_DEMO` vaut `0`, ce qui est conseillé en production).

| Nom    | E-mail              | Mot de passe | Rôle           |
|--------|---------------------|--------------|----------------|
| Alice  | alice@conges.local  | alice2026    | salariée       |
| Bruno  | bruno@conges.local  | bruno2026    | salarié        |
| Marc   | marc@conges.local   | marc2026     | manager        |
| Sophie | sophie@conges.local | sophie2026   | administratrice |

Ce sont des mots de passe de démonstration, stockés hachés dans la base.

Quatre autres comptes salariés n'ont **pas de mot de passe** : ils sont à activer. Sophie leur envoie l'invitation avec le bouton « Envoyer les invitations en attente » (ou, pour un seul compte, « Modifier » → « Renvoyer l'invitation »).

| Nom    | E-mail              | Mot de passe  | Rôle     |
|--------|---------------------|---------------|----------|
| Inès   | ines@conges.local   | à activer     | salariée |
| Karim  | karim@conges.local  | à activer     | salarié  |
| Léa    | lea@conges.local    | à activer     | salariée |
| Thomas | thomas@conges.local | à activer     | salarié  |

Les adresses `@conges.local` sont **fictives** : aucun e-mail ne peut y arriver. Pour essayer un envoi réel, connectez-vous avec Sophie, puis importez un petit fichier avec une vraie adresse (partez du modèle de la page « Importer la liste des employés »), ou remplacez l'e-mail d'un compte de démonstration par une vraie adresse et renvoyez l'invitation.

### Essayer l'inscription d'une entreprise en local

1. Lancez l'application **sans** configurer Gmail (voir « mode console » plus bas).
2. Sur la page de connexion, cliquez sur **Créer l'espace de mon entreprise** et remplissez le formulaire avec une adresse inventée, par exemple `camille@exemple.example`.
3. Regardez le **terminal où tourne l'application** (celui de `flask run`) : l'e-mail s'y affiche, avec un lien `http://127.0.0.1:5000/activer/2/…`.
4. Ouvrez ce lien, choisissez un mot de passe, puis connectez-vous : vous êtes administrateur d'un espace vide, séparé de « Démo ».
5. Cliquez sur **Importer la liste des employés**, téléchargez le modèle, modifiez-le si vous voulez, puis importez-le : les comptes sont créés et les invitations s'affichent dans le terminal.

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

Les données sont dans le dossier `instance/`, créé au premier lancement :

```
instance/
  plateforme.db          entreprises, annuaire e-mail → entreprise, envois récents
  entreprises/
    1/                   entreprise n° 1 (« Démo »)
      conges.db          comptes, demandes, paramètres, fermetures, types de congé
      uploads/           justificatifs
      logo.png           logo (ou logo.jpg), s'il y en a un
    2/                   entreprise suivante, et ainsi de suite
```

**Pour remettre la démo à zéro**, arrêter l'application et supprimer le dossier `instance/` : il sera recréé avec les huit comptes et des soldes neufs. **Toutes les entreprises inscrites sont alors effacées.**

Avec `CREER_DEMO=0`, aucune entreprise n'est créée au lancement : la première vient de « Créer l'espace de mon entreprise ».

**Mise à jour** : si vous aviez lancé une version précédente, supprimez le dossier `instance/` avant de relancer : la structure des données a changé.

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
| `MAIL_LIMITE_HEURE` | e-mails par heure pour tout le site, depuis les pages publiques | `30` |
| `MAIL_LIMITE_ADMIN_HEURE` | e-mails par heure **et par entreprise**, demandés par un administrateur connecté | `200` |
| `MAIL_LIMITE_NOTIFICATION_HEURE` | notifications par heure **et par entreprise** | `60` |
| `MAIL_LIMITE_JOUR` | e-mails sur 24 heures pour tout le site, tous envois confondus | `450` |
| `MAIL_LIMITE_DESTINATAIRE` | e-mails par heure vers une même adresse (hors notifications) | `3` |
| `MAIL_LIMITE_NOTIFICATION_DESTINATAIRE` | notifications par heure vers une même adresse | `20` |
| `CREER_DEMO` | créer « Démo » sur un site vide (`0`, `false` ou `non` : jamais) | `1` |

### Quand les e-mails ne partent pas

Les administrateurs des entreprises voient seulement « l'envoi des e-mails ne fonctionne pas pour le moment » (ils ne peuvent rien régler eux-mêmes) ; les invitations restent en attente. La cause précise est écrite dans le terminal du serveur (ou le journal d'erreurs en ligne), sur une ligne `ERROR … envoi impossible (…)` :

| Message dans le terminal | Que faire |
|---|---|
| `MAIL_MOT_DE_PASSE est vide` | définir le mot de passe d'application **dans le même terminal** que le serveur, avant `flask run` |
| `Gmail a coupé la connexion à l'identification` | le mot de passe d'application n'est plus valable : en créer un nouveau, supprimer l'ancien, le redéfinir |
| `Gmail refuse l'adresse ou le mot de passe d'application` | vérifier `MAIL_UTILISATEUR`, puis même chose |
| `Le certificat du serveur d'envoi n'a pas pu être vérifié` | un antivirus ou un proxy intercepte la connexion |
| `Impossible de joindre le serveur d'envoi` | connexion internet, pare-feu, `MAIL_SERVEUR` / `MAIL_PORT` |

Une fois corrigé, le bouton « Envoyer les invitations en attente » renvoie les invitations restées bloquées. Pour une vraie mise en production, un service d'envoi professionnel (Brevo, Mailjet…) est plus fiable qu'un Gmail gratuit.

## Tests

```
python -m pytest
```

Plus de 700 tests ; la suite complète peut prendre quelques minutes. Les tests n'envoient aucun e-mail. Pour ne lancer que les tests d'isolation entre entreprises :

```
python -m pytest tests/test_isolation.py
```

## Structure du projet

```
app/
  __init__.py          fabrique de l'application (create_app)
  plateforme.py        base commune : liste des entreprises, annuaire des e-mails, création d'un espace
  db.py                base de l'entreprise courante (get_db), dossiers, comptes de démonstration
  schema.sql           schéma d'une entreprise : utilisateurs, demandes, paramètres, fermetures, types
  regles.py            règles métier pures (jours fériés, jours ouvrés, dates)
  parametres.py        paramètres de l'entreprise, jours de fermeture, logo
  types_conge.py       types de congé : lecture et gestion
  justificatifs.py     contrôle (extension, signature, taille) et enregistrement des fichiers
  demandes.py          accès aux données : demandes, soldes, annulation, décision
  admin.py             gestion des comptes : données et validations
  import_employes.py   import de la liste des employés (CSV, Excel) et invitations
  activation.py        liens d'activation : création, vérification, choix du mot de passe
  emails.py            envoi des e-mails (SMTP ou console) et liens envoyés
  notifications.py     e-mails de nouvelle demande et de décision
  auth.py              connexion, mot de passe, utilisateur courant, contrôle des rôles
  routes.py            les pages (connexion, inscription, salarié, manager, calendrier, admin,
                       paramètres, types de congé, activation…)
  templates/           pages HTML (Jinja)
  static/              style.css et formulaire.js (affiche le champ justificatif)
tests/                 tests pytest, un fichier par domaine (dont test_isolation.py,
                       test_multi_entreprises.py, test_inscription.py, test_parametres.py
                       et test_types_conge.py)
docs/captures/         captures d'écran de ce README
wsgi.py                point d'entrée pour un serveur de production
requirements.txt       flask, pytest, openpyxl (lecture des fichiers Excel)
```

## Règles métier

**Jours et soldes**

- Soldes par défaut d'un nouveau compte : 25 jours de congés payés et 10 jours de RTT, modifiables dans les paramètres de l'entreprise.
- Seuls les jours du lundi au vendredi sont comptés, **hors jours fériés** de la zone de l'entreprise (11 jours en métropole ; en Alsace-Moselle, le Vendredi saint et le 26 décembre s'ajoutent) et **hors jours de fermeture**.
- **Demi-journées** : « Je commence l'après-midi » et « Je termine à midi » retirent chacune 0,5 jour. Pour une seule journée, une seule des deux cases.
- La date de fin ne peut pas précéder la date de début, et la période doit contenir au moins un jour ouvré.
- Chaque type de congé dit ce qu'il décompte, s'il exige un justificatif et s'il accepte les dates passées. Par défaut :

| Type | Décompte | Justificatif | Dates passées |
|---|---|---|---|
| Congés payés | solde de congés payés | non | non |
| RTT | solde de RTT | non | non |
| Maladie | aucun | oui | oui |
| Événement familial | aucun | oui | oui |

- Pour un type qui décompte un solde, ce solde doit être suffisant.
- Un type désactivé n'est plus proposé, mais ses anciennes demandes restent affichées. Un type déjà demandé ne peut pas être supprimé, et il reste toujours au moins un type actif.

**Demandes**

- Une personne ne peut pas avoir deux demandes (en attente ou acceptées) qui se chevauchent. Entre collègues, le chevauchement est seulement signalé au manager.
- Seul le salarié peut annuler sa demande, et seulement tant qu'elle est en attente.
- Une demande déjà traitée ne peut plus être acceptée ou refusée (pas de double débit).
- Personne ne peut traiter sa propre demande.
- Les demandes ne sont jamais supprimées (statuts : en attente, acceptée, refusée, annulée).

**Comptes**

- Chaque e-mail est unique **sur tout le site**. Les soldes vont de 0 à 365 jours, par demi-journées.
- Un compte désactivé ne peut plus se connecter et sa session ouverte est fermée. Ses demandes restent dans l'historique.
- Un administrateur ne peut ni se désactiver ni changer son propre rôle, pas même par un import.

Toutes les règles sont vérifiées côté serveur.

## Sécurité

- **Une base par entreprise.** Les données d'une entreprise ne sont ouvertes que par une seule fonction (`get_db`), pour l'entreprise de la personne connectée.
- **Annuaire** : la base commune ne contient que la liste des entreprises, la correspondance e-mail → entreprise et, pour limiter les envois, les destinataires et heures des e-mails récents (effacés après un jour, au fil des envois). Ni mot de passe, ni demande.
- **Session** : le cookie, signé par Flask avec la `SECRET_KEY`, porte le numéro de l'entreprise et celui de l'utilisateur.
- **Tests d'attaque** entre deux entreprises (voir plus haut).
- **Mots de passe** hachés ; liens d'activation à usage unique, dont seule l'empreinte est enregistrée.
- **Liens protégés** : l'en-tête `Referrer-Policy: same-origin` évite que l'adresse d'un lien parte vers un autre site, et la page d'activation n'est pas mise en cache.
- **E-mails** : aucun texte libre dans le sujet ni le corps, et un nombre d'envois limité par heure (les pages publiques ne peuvent pas épuiser la limite des administrateurs).
- **Import** : fichier limité à 1 Mo et 2 000 lignes (2 500 lues au plus, lignes vides comprises), un Excel à 10 Mo une fois décompressé (contre les « bombes » de compression) ; un fichier abîmé est refusé avec un message ; chaque ligne passe par les mêmes contrôles que la fiche d'un compte.
- **Noms** : espaces et sauts de ligne réduits, 100 caractères maximum.
- **En-tête** `X-Content-Type-Options: nosniff` sur toutes les réponses.
- **Fichiers** vérifiés par leur extension et leurs premiers octets ; un justificatif n'est ouvert que par son auteur ou un manager de la même entreprise.

> **Avant toute mise en ligne**, définissez deux variables d'environnement :
> - `SECRET_KEY` : elle vaut `"dev"` par défaut, une valeur publique. Avec elle, n'importe qui peut fabriquer un cookie et **entrer dans n'importe quelle entreprise** : toute l'isolation tombe.
> - `URL_PUBLIQUE` : sans elle, les liens envoyés par e-mail suivent l'adresse de la requête, qu'un visiteur malveillant peut falsifier.

## Choix de conception

- Pages générées par le serveur (Jinja), avec un tout petit JavaScript seulement pour afficher le champ justificatif. Pas de framework front.
- Un fichier SQLite par entreprise : plus simple à isoler (et à sauvegarder ou supprimer une par une) qu'une colonne `entreprise_id` dans chaque requête.
- L'entreprise est reconnue par l'e-mail, sans sous-domaine ni adresse particulière à retenir.
- Les e-mails partent avec `smtplib` (bibliothèque standard), sans dépendance supplémentaire.
- Les comptes viennent d'un **import CSV / Excel** : tous les logiciels RH savent exporter. Une connexion directe à la base RH (toutes différentes, derrière un pare-feu) a été écartée ; une synchronisation SCIM avec l'annuaire (Entra ID, Google, Okta) viendrait plus tard. `openpyxl` lit les fichiers Excel.
- Les jours **en attente sont réservés** dans le calcul du solde disponible.
- Les jours fériés sont calculés en Python, sans bibliothèque supplémentaire.
- Le manager peut accepter une demande dont la date de début est passée pendant l'attente : la règle sur les dates passées ne s'applique qu'à l'envoi.
- Sur disque, les justificatifs ont toujours un nom aléatoire.
- Pas de remise à zéro annuelle des soldes.

## Limites

**Plateforme**

- Pas de super-administrateur : on ne peut ni lister ni supprimer les entreprises depuis l'application.
- **Inscriptions non limitées** et sans captcha : n'importe qui peut créer des espaces à la chaîne, et faire envoyer un e-mail (au texte fixe) à une adresse qui n'est pas la sienne.
- Un espace abandonné n'est supprimé que si quelqu'un se réinscrit avec la même adresse, après expiration du lien (ou après 7 jours s'il n'y a pas de lien).
- Une adresse e-mail n'appartient qu'à une seule entreprise : une personne travaillant pour deux entreprises a besoin de deux adresses.
- L'inscription (comme la fiche d'un compte) révèle qu'une adresse est déjà utilisée sur le site, sans dire dans quelle entreprise. L'import, qui traite 2 000 adresses d'un coup, répond seulement « Cette adresse ne peut pas être ajoutée. ».
- **Risques acceptés pour ce projet d'apprentissage** : une entreprise créée exprès peut **réserver** des adresses en les important (leur vraie entreprise ne pourra plus les ajouter ; aucune libération automatique), et faire partir jusqu'à 200 invitations par heure vers des adresses de son choix depuis le compte Gmail du site. Le plafond de 450 e-mails par jour protège le compte Gmail, mais une entreprise malveillante peut l'épuiser et bloquer les envois de tout le site jusqu'au lendemain. Il faudrait, pour un vrai service, vérifier les entreprises inscrites.
- L'import envoie les invitations pendant la requête : avec Gmail, une longue liste peut prendre du temps (environ une seconde par e-mail). Après une erreur d'envoi, les invitations suivantes ne sont pas tentées : elles restent « en attente ».

**Congés**

- Ajouter un jour de fermeture ou changer de zone **ne recalcule pas** les demandes déjà enregistrées.
- Changer ce que décompte un type s'applique aussi à ses demandes encore en attente.
- Une même journée ne peut pas être partagée entre deux demandes (par exemple le matin en RTT et l'après-midi en congés payés).
- Jours fériés de métropole et d'Alsace-Moselle uniquement (pas d'outre-mer).
- Avant de changer le rôle d'un salarié, traitez ses demandes en attente : un manager ne peut plus annuler ses propres demandes depuis l'écran salarié.

**Sécurité**

- Pas de jetons CSRF : la protection repose sur les cookies `SameSite=Lax`.
- Trois niveaux de limites d'envoi : **par heure** (30 pour les pages publiques sur tout le site, 200 par entreprise pour les administrateurs, 60 par entreprise pour les notifications), **par adresse** (3 par heure, 20 pour les notifications), et **par jour** (450 pour tout le site, tous envois confondus).
- Les limites communes (30 par heure, 450 par jour) peuvent être épuisées par une seule personne : les inscriptions et réinitialisations des autres, voire tous les envois jusqu'au lendemain, sont alors bloqués. Une entreprise ne peut pas épuiser à elle seule la limite horaire des administrateurs des autres.
- Risque accepté : des demandes créées puis annulées en boucle peuvent encore entamer le plafond de 450 e-mails par jour de tout le site.
- Pendant un import, la base de l'entreprise reste réservée en écriture jusqu'à la fin (quelques secondes pour une longue liste) : les actions des autres personnes de **cette** entreprise attendent, et peuvent échouer sur un disque lent. Limite mineure acceptée.
- Quelqu'un qui connaît une adresse peut encore lui faire envoyer 3 e-mails par heure avec « Mot de passe oublié » (chaque envoi annule le lien précédent).
- Des demandes exactement simultanées peuvent dépasser un peu ces limites.
- La réponse à « Mot de passe oublié » est identique, mais elle est plus lente quand un e-mail part réellement.
- Un administrateur peut remplacer l'e-mail d'un compte par le sien puis demander un lien : il reste une personne de confiance.
- Changer ou réinitialiser un mot de passe ne déconnecte pas les sessions déjà ouvertes ; pour couper l'accès immédiatement, désactivez le compte.
- Les notifications partent pendant la requête : avec Gmail et plusieurs managers, l'envoi d'une demande peut prendre quelques secondes. Pas de nouvel essai, et rien à l'annulation d'une demande.
- C'est un projet d'apprentissage : n'y saisissez pas de vraies données personnelles (en particulier de vrais justificatifs médicaux).

## Mettre l'appli en ligne sur PythonAnywhere (gratuit)

PythonAnywhere héberge des applications Flask. Dans la suite, remplacez `<pseudo>` par votre nom d'utilisateur PythonAnywhere.

> **Attention :** les mots de passe de démonstration sont écrits dans ce README : en ligne, gardez la démo désactivée (`CREER_DEMO` à `0`, voir l'étape 5). De plus, **l'inscription est ouverte à tous** : avec Gmail configuré, des inconnus peuvent créer des espaces et faire partir des e-mails depuis votre adresse (voir [Limites](#limites)).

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
os.environ["CREER_DEMO"] = "0"  # pas de comptes de démonstration en ligne
os.environ["URL_PUBLIQUE"] = "https://<pseudo>.pythonanywhere.com"
os.environ["MAIL_UTILISATEUR"] = "<adresse Gmail de l'appli>"
os.environ["MAIL_MOT_DE_PASSE"] = "<mot de passe d'application>"

from app import create_app

application = create_app()
```

`CREER_DEMO = "0"` empêche la création de l'entreprise « Démo », dont les mots de passe sont publics.

La clé secrète et le mot de passe d'application restent dans ce fichier, sur le serveur : ne les mettez jamais sur GitHub. Sans les deux lignes `MAIL_...`, l'appli reste en mode console (voir [Configurer l'envoi des e-mails](#configurer-lenvoi-des-e-mails-gmail)).

**6. Lancer.** Dans l'onglet **Web**, activez **Force HTTPS**, cliquez sur le bouton vert **Reload**, puis ouvrez `https://<pseudo>.pythonanywhere.com`.

**7. Créer la première entreprise.** En production, la démo est désactivée par défaut dans ce fichier WSGI : sur la page de connexion, cliquez sur **Créer l'espace de mon entreprise**, puis importez la liste des employés. Si la démo a déjà été créée (lancement sans `CREER_DEMO`), supprimez le dossier `instance/` puis **Reload** (toutes les données en ligne sont perdues).

**À savoir**

- L'offre gratuite permet **une seule** application web. Il faut la prolonger régulièrement depuis l'onglet **Web** (bouton de prolongation), environ une fois par mois, sinon elle est désactivée.
- Les données de toutes les entreprises sont dans `/home/<pseudo>/Cong-s/instance/`, sur le serveur.
- En cas d'erreur, consultez le fichier **Error log** (lien dans l'onglet Web).
- **Mettre à jour** après un changement sur GitHub : dans la console Bash, `cd ~/Cong-s`, `git pull`, puis `workon conges` et `pip install -r requirements.txt` (au cas où une bibliothèque a été ajoutée, comme `openpyxl` pour l'import Excel), et **Reload** dans l'onglet Web. Si la structure des données a changé (c'est le cas en venant de la version pour une seule entreprise), supprimez d'abord le dossier `instance/` (**toutes les données en ligne sont alors perdues**).
