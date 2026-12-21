# Application de demande de congés : document de conception

*Date : 21/12/2026. Projet personnel d'Imelda Medjo.*

## 1. Intention

Une petite application web où un salarié demande des congés et où un manager les accepte ou les refuse. C'est un projet personnel, le premier d'une série. Il sert à s'entraîner sur une vraie architecture web (un serveur, une base de données, des règles métier vérifiées côté serveur) et doit pouvoir figurer dans un portfolio. Il faut donc qu'il soit simple, propre et lisible, plutôt que riche en fonctionnalités.

## 2. Objectifs, non-objectifs, anti-objectifs

**Objectifs**
- Un salarié peut créer une demande, voir ses demandes avec leur statut et son solde, et annuler une demande en attente.
- Un manager voit les demandes en attente, consulte les justificatifs, accepte ou refuse.
- Certains types de congé exigent un justificatif (fichier) téléversé avec la demande.
- Les règles métier (section 5) sont appliquées **par le serveur**.

**Non-objectifs (version 1)**
- Pas de vraie authentification (mot de passe, inscription).
- Pas de jours fériés, demi-journées, équipes, plusieurs managers, e-mails, calendrier, export.
- Pas de déploiement en ligne : l'appli tourne en local.
- Pas de rôle **administrateur** (gestion des comptes, des soldes et des types de congé) : il est prévu pour la version 2. En version 1, ces données sont créées au premier lancement.

**Anti-objectifs** (ce qui serait un échec même si ça marche)
- Une règle qu'on peut contourner en court-circuitant la page (par exemple une demande « Maladie » enregistrée sans justificatif).
- Un code trop lourd pour un projet de cette taille (framework front, architecture en couches excessive) : il doit rester lisible par une étudiante qui le relit.

## 3. Contraintes

- Langage : **Python**, framework **Flask** (choix d'Imelda).
- Base de données : **SQLite** (un seul fichier, rien à installer).
- Interface en **français**.
- Développé et lancé en local depuis VS Code.

## 4. Approches envisagées

| Approche | Avantages | Inconvénients |
|---|---|---|
| Page web unique, données dans le navigateur (localStorage) | Rien à installer, très rapide | Ni serveur ni base, données propres à chaque navigateur, peu formateur |
| **Petite appli complète : serveur Flask, SQLite, pages HTML** ✅ | Vraie architecture, règles côté serveur, valorisable en portfolio, reste petite | Un peu plus de mise en place |
| Gros framework (React avec une API, ou Spring Boot) | Très professionnel | Beaucoup de configuration pour une appli basique |

**Choix d'Imelda : la deuxième approche, en Python.**

## 5. Fonctionnement

### 5.1 Utilisateurs et « connexion »
- Des utilisateurs pré-créés au premier lancement : par exemple 2 salariés (Alice, Bruno) et 1 manager (Marc).
- La page d'accueil liste ces utilisateurs. Un clic sur l'un d'eux le choisit, et ce choix est gardé en session. Un lien « Changer d'utilisateur » ramène à l'accueil.
- Un seul manager, qui traite les demandes de tous les salariés.
- *Il ne s'agit pas d'une vraie sécurité ; c'est assumé pour la version 1.*

### 5.2 Types de congé

| Type | Justificatif | Décompte du solde |
|---|---|---|
| Congés payés | non | solde « Congés payés » |
| RTT | non | solde « RTT » |
| Maladie | **obligatoire** | aucun |
| Événement familial | **obligatoire** | aucun |

Soldes initiaux par salarié : 25 jours de congés payés et 10 jours de RTT.

### 5.3 Écran salarié
```
Bonjour Alice                         [Changer d'utilisateur]
Soldes : Congés payés 18 j · RTT 6 j

Nouvelle demande
Du [__/__/____] au [__/__/____]   Type : [Congés payés ▾]
Motif (optionnel) : [__________]
Pièce justificative * : [Choisir un fichier]   ← seulement si le type l'exige
                                               [Envoyer]

Mes demandes
12–16 janv.  5 j  Congés payés  ⏳ En attente  [Annuler]
3–4 nov.     2 j  RTT           ✅ Acceptée
8 oct.       1 j  Maladie  📎    ❌ Refusée — « Justificatif illisible »
```
- Le champ justificatif apparaît ou disparaît selon le type choisi (petit script). Le serveur revérifie dans tous les cas.
- En cas d'erreur, le formulaire est réaffiché avec un message clair et les valeurs déjà saisies.

### 5.4 Écran manager
```
Bonjour Marc                          [Changer d'utilisateur]

Demandes en attente
Alice   12–16 janv.  5 j  Congés payés            [Accepter] [Refuser]
Bruno   2–3 févr.    2 j  Maladie  📎 arret.pdf   [Accepter] [Refuser]
                                    Commentaire (optionnel) : [_______]

Historique (demandes traitées)
...
```

### 5.5 Statuts
`en attente` → `acceptée` | `refusée` (par le manager) | `annulée` (par le salarié, uniquement depuis `en attente`). Les demandes ne sont jamais supprimées.

### 5.6 Règles métier (toutes vérifiées par le serveur)
1. La date de fin est égale ou postérieure à la date de début.
2. **Nombre de jours** = jours du lundi au vendredi entre les deux dates incluses. Les jours fériés sont ignorés. Une demande qui ne contient aucun jour ouvré est refusée.
3. **Pas de chevauchement** avec une autre demande du même salarié qui est `en attente` ou `acceptée`.
4. **Dates passées** : interdites pour les congés payés et les RTT (la date de début doit être aujourd'hui ou plus tard). Autorisées pour la maladie et l'événement familial, car un arrêt peut être déclaré après coup.
5. **Solde** (congés payés et RTT uniquement) : à l'envoi, le nombre de jours demandés ne doit pas dépasser le solde moins les jours déjà en attente du même type. Le solde n'est réellement débité qu'au moment de l'acceptation.
6. **Justificatif** obligatoire pour les types qui l'exigent. Seuls les formats PDF, JPG et PNG sont acceptés, jusqu'à 5 Mo.
7. Seul le salarié auteur peut annuler sa demande, et seulement si elle est `en attente`.
8. Seul le manager peut accepter ou refuser, et seulement une demande `en attente`. Le commentaire est facultatif.

### 5.7 Justificatifs
- Les fichiers sont enregistrés dans un dossier du serveur, en dehors des fichiers statiques publics, sous un nom généré aléatoirement. Le nom d'origine est gardé en base pour l'affichage et le téléchargement.
- La base ne stocke que le chemin et le nom d'origine, pas le contenu.
- Un justificatif ne peut être ouvert que par le salarié auteur de la demande et par le manager. Pour toute autre personne, la réponse est 403.

## 6. Ce qui a été décidé par Claude (modifiable)
- Les quatre types de congé et les soldes initiaux (25 j de congés payés, 10 j de RTT).
- Les pages HTML sont générées par le serveur (gabarits Jinja), avec un tout petit peu de JavaScript seulement pour afficher le champ justificatif. Pas de framework front.
- Les dates passées sont autorisées seulement pour la maladie et l'événement familial.
- Les jours en attente sont réservés dans le calcul du solde.
- **Affichage du solde** : l'écran salarié montre le solde réel et, à côté, les jours en attente. Par exemple : « Congés payés 18 j (dont 5 j en attente) ».
- **Validation tardive** : le manager peut accepter une demande même si sa date de début est passée pendant l'attente. La règle 4 ne s'applique qu'à l'envoi de la demande.
- **Contrôle des fichiers** : le serveur vérifie l'extension du fichier **et** ses premiers octets (signatures PDF, JPG et PNG). Renommer un fichier ne suffit donc pas à contourner la règle 6.
- **Justificatif sur les autres types** : seuls les types qui exigent un justificatif l'acceptent. Pour les autres, un fichier éventuellement envoyé est ignoré.
- **Pas de remise à zéro annuelle des soldes** en version 1.

## 7. Laissé au développeur
- La structure exacte des fichiers et des tables.
- Le choix entre `sqlite3` brut et une bibliothèque comme SQLAlchemy, tant que le code reste simple.
- Le style visuel : sobre et lisible, sans bibliothèque CSS lourde.
- Les tests automatisés (pytest), qui doivent couvrir au minimum chaque règle de la section 5.6 et le contrôle d'accès aux justificatifs.
- Un README qui explique comment installer et lancer le projet.
