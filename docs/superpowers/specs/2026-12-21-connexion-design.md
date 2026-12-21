# Connexion par compte et nouveautés : document de conception

*Date : 21/12/2026. Évolution de l'application de demande de congés (voir `2026-12-21-application-conges-design.md`).*

## 1. Intention

Remplacer le choix d'utilisateur sur la page d'accueil par une **vraie connexion** : chaque salarié se connecte à son compte pour demander un congé, et le manager se connecte pour traiter les demandes. Le manager doit voir d'un coup d'œil les **nouvelles demandes** arrivées depuis sa dernière visite, et le salarié les **décisions** prises sur ses demandes depuis la sienne. Tout cela reste dans l'appli : **pas de vrais e-mails** (choix d'Imelda).

## 2. Objectifs, non-objectifs, anti-objectifs

**Objectifs**
- Une page de connexion (e-mail + mot de passe) remplace la liste des utilisateurs.
- Les mots de passe sont stockés **uniquement sous forme hachée** (jamais en clair).
- Un bouton « Se déconnecter » remplace « Changer d'utilisateur ».
- Manager : un bandeau « N nouvelle(s) demande(s) depuis votre dernière visite » et une étiquette « Nouveau » sur ces demandes.
- Salarié : un bandeau par décision prise depuis sa dernière visite, par exemple « Votre demande du 11/01–15/01 (Congés payés) a été acceptée. ».

**Non-objectifs**
- Pas d'envoi d'e-mails, pas d'inscription, pas de « mot de passe oublié », pas de changement de mot de passe (rôle administrateur, version 2).
- Pas de verrouillage après plusieurs échecs.

**Anti-objectifs**
- Un mot de passe stocké ou affiché en clair (hors comptes de démo documentés dans le README).
- Un message de connexion qui révèle si l'e-mail existe.
- Une page protégée accessible sans être connecté.

## 3. Approches envisagées

| Approche | Avantages | Inconvénients |
|---|---|---|
| **Session Flask + hachage `werkzeug.security`** ✅ | Déjà inclus dans Flask, rien à installer, simple à lire | Fonctionnalités de base seulement |
| Extension Flask-Login | Standard, « se souvenir de moi » | Une dépendance et des concepts de plus pour un besoin simple |
| Vrais e-mails (SMTP) pour les notifications | Notification hors de l'appli | Refusé par Imelda ; configuration d'un serveur d'envoi |

**Choix : la première approche, avec des notifications internes à l'appli.**

## 4. Fonctionnement

### 4.1 Comptes
- Nouvelles colonnes : `email` (unique), `mot_de_passe_hash`, `derniere_visite` (horodatage ou vide) sur `utilisateurs` ; `decide_le` (horodatage ou vide) sur `demandes`.
- Comptes de démo créés au premier lancement :

| Nom | E-mail | Mot de passe | Rôle |
|---|---|---|---|
| Alice | alice@conges.local | alice2026 | salariée |
| Bruno | bruno@conges.local | bruno2026 | salarié |
| Marc | marc@conges.local | marc2026 | manager |

### 4.2 Connexion
- `/` redirige vers l'écran du rôle si l'on est connecté, sinon vers `/connexion`.
- `/connexion` : e-mail (sans tenir compte des majuscules ni des espaces autour) et mot de passe. En cas d'échec, le formulaire est réaffiché (statut 401), l'e-mail saisi est conservé, et le message est toujours « E-mail ou mot de passe incorrect. », que l'e-mail existe ou non.
- Une page protégée sans session redirige vers `/connexion`.
- « Se déconnecter » vide la session et ramène à `/connexion`.
- L'ancienne route `/choisir/<id>` disparaît.

### 4.3 Nouveautés depuis la dernière visite
- La « dernière visite » est mise à jour à chaque affichage de l'écran du rôle (après calcul des nouveautés).
- **Manager** : sont « nouvelles » les demandes en attente créées après sa dernière visite (toutes, s'il n'est jamais venu).
- **Salarié** : sont signalées les demandes acceptées ou refusées après sa dernière visite (aucune, s'il n'est jamais venu).
- Les horodatages sont comparés au format ISO avec une précision à la microseconde.

### 4.4 Base existante
Une base créée par la version précédente (sans colonne `email`) n'est pas migrée : au démarrage, l'appli s'arrête avec le message « Base de données d'une ancienne version : supprimez le dossier instance/ puis relancez l'application. ».

## 5. Décisions prises par Claude (modifiables)
- Les e-mails et mots de passe des comptes de démo (section 4.1).
- La « dernière visite » est mise à jour à chaque affichage de l'écran, et non à la déconnexion. C'est plus simple, et ça marche même si l'on ferme le navigateur sans se déconnecter.
- Pas de migration de l'ancienne base : il s'agit de données de démo.
