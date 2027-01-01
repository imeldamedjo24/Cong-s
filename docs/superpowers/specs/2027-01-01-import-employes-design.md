# Import de la liste des employés : document de conception

*Date : 01/01/2027. Demande d'Imelda : en entreprise, la liste des employés existe déjà. L'administrateur ne crée plus les comptes un par un : il importe la liste, et les invitations partent automatiquement. Choix d'Imelda : on supprime le formulaire de création de compte ; pas d'écran d'aperçu, les invitations partent dès l'import.*

## 1. Intention
L'administrateur exporte la liste des employés depuis son logiciel RH (fichier CSV ou Excel) et la dépose dans l'appli. L'appli crée les comptes manquants, envoie les invitations et met à jour les comptes existants. Un nouvel import refait la synchronisation.

## 2. Approches
| Approche | Retenu ? | Pourquoi |
|---|---|---|
| **Import CSV / Excel** | ✅ | Tous les logiciels RH savent exporter ; marche pour toutes les entreprises |
| Connexion directe à la base de l'entreprise | non | Bases toutes différentes, derrière un pare-feu ; il faudrait confier des accès aux données RH |
| Synchronisation SCIM avec l'annuaire (Entra ID, Google, Okta) | plus tard | Solution « pro » mais longue, à configurer par chaque entreprise |

## 3. Fonctionnement

### 3.1 Le fichier
- **Formats** : `.csv` (UTF-8, avec ou sans BOM, séparateur `;` ou `,` détecté automatiquement) ou `.xlsx` (première feuille), avec une première ligne d'en-têtes. Taille maximale 1 Mo, 2 000 lignes au plus.
- **Colonnes reconnues** (en-têtes sans tenir compte des majuscules, des accents ni des espaces) :
  - **nom** (obligatoire) : `nom`, `nom complet`, `prénom nom`. Si des colonnes `prénom` et `nom` séparées existent, elles sont réunies en « Prénom Nom ».
  - **e-mail** (obligatoire) : `email`, `e-mail`, `mail`, `adresse e-mail`, `courriel`.
  - **rôle** (facultatif) : `rôle`, `role`, `fonction dans l'appli`. Valeurs acceptées : salarié, salariée, salarie, employé ; manager ; admin, administrateur, administratrice. Vide = salarié.
  - **soldes** (facultatifs) : `congés payés`, `solde cp`, `cp` ; `rtt`, `solde rtt`. Décimaux acceptés, par demi-journées (« 12,5 » ou « 12.5 »).
- Un modèle est téléchargeable depuis la page : `modele-import.csv`.

### 3.2 Synchronisation (ligne par ligne)
- **E-mail inconnu dans l'entreprise** : création du compte, **sans mot de passe**, avec le rôle et les soldes du fichier (à défaut, les soldes par défaut des paramètres), puis **envoi de l'invitation** (7 jours).
- **E-mail déjà présent dans l'entreprise** : mise à jour du nom, du rôle et des soldes, seulement pour les colonnes présentes et non vides. Un compte désactivé qui réapparaît est réactivé.
- **Départs** : case « Désactiver les comptes qui ne sont plus dans le fichier », **décochée par défaut**. Un fichier partiel ne doit pas bloquer tout le monde par erreur. L'administrateur qui importe n'est jamais désactivé ni rétrogradé par l'import.
- **Lignes refusées** : l'e-mail manque ou est invalide, le nom manque, le rôle ou un solde est invalide, l'e-mail apparaît en double dans le fichier, ou il appartient déjà à une autre entreprise du site. La ligne est ignorée et signalée avec son numéro et la raison. Les autres lignes sont traitées.
- **Fichier refusé en entier** : mauvais format, colonnes obligatoires absentes, fichier vide ou trop gros. Le message dit quoi corriger, et rien n'est modifié.

### 3.3 Compte rendu
Après l'import, la page affiche par exemple : « 12 comptes créés, invitations envoyées », « 3 comptes mis à jour », « 2 comptes désactivés », « 1 ligne ignorée », puis la liste « Ligne 7 : adresse e-mail invalide ».

### 3.4 Invitations et limite d'envoi
- Les invitations déclenchées par un administrateur connecté (import et boutons de la fiche) ont leur propre limite, **200 par heure sur le site**, distincte de la limite des pages publiques (30 par heure). La limite par destinataire (3 par heure) s'applique toujours.
- Si des invitations n'ont pas pu partir (limite atteinte, erreur Gmail), les comptes sont quand même créés, « À activer » sans lien. Le compte rendu le dit. Un bouton **« Envoyer les invitations en attente »** sur la page des comptes envoie une invitation à tous les comptes à activer qui n'ont pas de lien valide.

### 3.5 Ce qui disparaît
- Le formulaire « Créer un compte » de la page admin et la route `POST /admin/comptes`. La fiche d'un compte reste : modifier, désactiver, renvoyer l'invitation ou le lien de réinitialisation.
- Une entreprise qui vient de s'inscrire importe sa liste pour créer ses comptes.

## 4. Décisions de Claude (modifiables)
- Les colonnes et alias reconnus, les limites de taille, la case « Désactiver les absents » décochée par défaut.
- Support de `.xlsx` via la bibliothèque `openpyxl` (nouvelle dépendance).
- Une limite de 200 invitations par heure pour les administrateurs, et le bouton « Envoyer les invitations en attente ».
