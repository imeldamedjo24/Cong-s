# Activation des comptes par lien : document de conception

*Date : 30/12/2026. Demande d'Imelda : « c'est à chaque employé de créer son mot de passe ». Elle a choisi le lien d'activation. Les comptes de démo gardent leur mot de passe, et elle veut 3 ou 4 employés en plus.*

## 1. Intention
L'administrateur ne choisit plus le mot de passe des autres. Il crée le compte, obtient un **lien d'activation à usage unique** et le transmet à l'employé, qui choisit lui-même son mot de passe.

## 2. Approches
| Approche | Retenu ? | Pourquoi |
|---|---|---|
| **Lien d'activation à usage unique** | ✅ choisi par Imelda | L'admin ne connaît jamais le mot de passe |
| Mot de passe provisoire à changer | non | L'admin le connaît, et il faut forcer le changement |
| Inscription libre avec l'e-mail | non | Quiconque connaît l'e-mail peut prendre le compte |

## 3. Fonctionnement
- **Création d'un compte** : plus de champ mot de passe. Le compte est créé « À activer », et la page affiche le lien d'activation, en lecture seule avec un bouton « Copier le lien ». Le message est : « Compte créé. Transmettez ce lien à la personne pour qu'elle choisisse son mot de passe. »
- **Page de modification** : le champ « nouveau mot de passe » est remplacé par un bouton « Générer un lien d'activation ». Pour un compte déjà actif, ce lien sert à réinitialiser le mot de passe ; générer un nouveau lien annule l'ancien. Le lien est affiché une seule fois.
- **Le lien** : `/activer/<jeton>`. Le jeton est aléatoire (`secrets.token_urlsafe(32)`). La base n'en stocke que l'empreinte SHA-256, avec une date d'expiration à **7 jours**.
- **Page d'activation** : titre « Choisir mon mot de passe ». Elle affiche le prénom et l'e-mail, puis demande le nouveau mot de passe (8 caractères minimum) et sa confirmation, avec les mêmes messages que « Mon compte ». En cas de succès, le mot de passe est enregistré haché et le jeton effacé. La personne est renvoyée vers `/connexion` avec le message « Mot de passe enregistré. Vous pouvez vous connecter. ».
- **Lien invalide, expiré, déjà utilisé, ou compte désactivé** : la page indique « Ce lien n'est plus valide. Demandez-en un nouveau à votre administrateur. » (statut 400).
- **Connexion** : un compte sans mot de passe ne peut pas se connecter (message d'échec habituel).
- **Liste des comptes** : un état « À activer » s'ajoute à « Actif » et « Désactivé ».
- **Comptes de démo** : Alice, Bruno, Marc et Sophie gardent leur mot de passe. Quatre salariés sont ajoutés **sans mot de passe**, à activer par Sophie : Inès (`ines@conges.local`), Karim (`karim@conges.local`), Léa (`lea@conges.local`), Thomas (`thomas@conges.local`). Soldes 25 et 10.
- La base change encore : il faut supprimer `instance/` (le message existant le demande).

## 4. Décisions de Claude (modifiables)
- Durée de validité de 7 jours, et un seul lien valide à la fois par compte.
- Les prénoms et e-mails des quatre nouveaux employés.
- Le lien n'est montré qu'une fois, puisque la base n'en garde que l'empreinte. S'il est perdu, l'admin en génère un nouveau.
