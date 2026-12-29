# Améliorations : jours fériés, demi-journées, mon compte, administrateur, calendrier, mise en ligne

*Date : 29/12/2026. Évolution demandée par Imelda (« on fait tout ça ») à partir de la liste proposée par Claude. Toutes les décisions de détail ci-dessous sont des propositions de Claude, modifiables.*

## 1. Intention
Rendre l'appli plus réaliste (jours fériés, demi-journées), plus complète (chacun change son mot de passe, un administrateur gère les comptes et les soldes), plus utile au manager (calendrier de l'équipe, alertes de chevauchement), et la rendre montrable (captures dans le README, mise en ligne).

## 2. Non-objectifs
- Pas d'envoi d'e-mails ; pas de « mot de passe oublié » par e-mail (l'admin réinitialise).
- Les types de congé restent définis dans le code (pas de configuration par l'admin).
- Pas de jours fériés locaux (Alsace-Moselle, outre-mer).

## 3. Approches
| Sujet | Retenu | Écarté |
|---|---|---|
| Jours fériés | Calcul en Python (dates fixes + dates liées à Pâques) | Bibliothèque externe `holidays` (une dépendance pour 11 dates) |
| Demi-journées | Deux cases : « je commence l'après-midi » (1er jour), « je termine à midi » (dernier jour) | Choix matin/après-midi pour chaque jour (trop lourd) |
| Administrateur | Troisième rôle `admin`, pages dédiées | Interface d'admin générique (Flask-Admin : dépendance, peu lisible pour apprendre) |
| Calendrier | Tableau HTML mois par mois (lignes = salariés, colonnes = jours) | Bibliothèque JS de calendrier |
| Mise en ligne | PythonAnywhere (gratuit, fait pour Flask) avec un fichier `wsgi.py` et un guide | Docker, Render (plus de configuration) |

## 4. Fonctionnement

### 4.1 Jours fériés (France métropolitaine)
1er janvier, lundi de Pâques, 1er mai, 8 mai, Ascension (Pâques + 39 j), lundi de Pentecôte (Pâques + 50 j), 14 juillet, 15 août, 1er novembre, 11 novembre, 25 décembre. Ils ne sont pas comptés comme jours ouvrés. Une période qui ne contient que des week-ends et des jours fériés est refusée (« La période choisie ne contient aucun jour ouvré. »).

### 4.2 Demi-journées
- Cases « Je commence l'après-midi » et « Je termine à midi ». Chacune retire 0,5 jour si le jour concerné est ouvré.
- Pour une seule journée, au plus une case : sinon « Pour une seule journée, cochez au plus une demi-journée. »
- Les durées et les soldes deviennent décimaux (0,5). Affichage : « 2 j », « 2,5 j » (virgule française). Dans les soldes, un demi-jour s'affiche comme un demi-rond.

### 4.3 Mon compte
Page « Mon compte » pour tous les rôles (lien sur le prénom dans l'en-tête) : mot de passe actuel, nouveau mot de passe (8 caractères minimum), confirmation. Messages : « Mot de passe actuel incorrect. », « Le nouveau mot de passe doit contenir au moins 8 caractères. », « La confirmation ne correspond pas au nouveau mot de passe. », succès : « Mot de passe modifié. »

### 4.4 Administrateur
- Nouveau rôle `admin`, compte de démo **Sophie**, `sophie@conges.local` / `sophie2026`. Après connexion, l'admin arrive sur « Gestion des comptes ».
- Liste des comptes : nom, e-mail, rôle, soldes, actif ou désactivé.
- Créer un compte : nom, e-mail, rôle, mot de passe initial (8 caractères minimum), soldes (25 et 10 par défaut).
- Modifier un compte : nom, e-mail, rôle, soldes, actif ; nouveau mot de passe facultatif (réinitialisation).
- Règles : e-mail unique (« Cet e-mail est déjà utilisé. ») ; l'admin ne peut ni se désactiver ni changer son propre rôle (« Vous ne pouvez pas désactiver votre compte ni changer votre propre rôle. »).
- Un compte désactivé ne peut plus se connecter (même message d'échec que d'habitude) et une session ouverte est fermée. Ses demandes restent dans l'historique.

### 4.5 Calendrier de l'équipe (manager)
- Page « Calendrier de l'équipe », lien depuis l'écran manager. Un mois à la fois, navigation « Mois précédent » / « Mois suivant ».
- Lignes : salariés actifs ; colonnes : jours du mois. Week-ends et jours fériés grisés. Absences en couleur du type ; acceptées pleines, en attente hachurées ; demi-journée sur une demi-case.
- Dans les demandes en attente, alerte « Aussi absent(s) sur cette période : Bruno » quand d'autres salariés ont une demande en attente ou acceptée qui chevauche.

### 4.6 README et mise en ligne
- Captures d'écran (connexion, salarié, manager, calendrier, admin) dans `docs/captures/` et dans le README.
- Fichier `wsgi.py` et guide pas à pas « Mettre l'appli en ligne sur PythonAnywhere » dans le README. La `SECRET_KEY` est lue dans l'environnement.

### 4.7 Base existante
Le schéma change encore : une base d'une version précédente s'arrête avec le message déjà prévu (supprimer `instance/`). La détection vérifie toutes les colonnes nécessaires.
