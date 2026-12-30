# Un seul site pour toutes les entreprises : document de conception

*Date : 30/12/2026. Choix d'Imelda : un seul site pour toutes les entreprises, avec inscription libre, une base de données par entreprise et des paramètres par entreprise.*

## 1. Intention
N'importe quelle entreprise peut créer son espace sur le site et l'utiliser pour gérer les congés de ses employés. Ses données ne doivent **jamais** être visibles par une autre entreprise. Chaque entreprise règle l'appli selon ses besoins : nom, logo, soldes, jours fériés, types de congé.

## 2. Approches
| Sujet | Retenu | Écarté |
|---|---|---|
| Isolation | **Un fichier SQLite par entreprise** (`instance/entreprises/<id>/conges.db`) : une requête ne peut lire que la base de l'entreprise de la session | Une base commune avec une colonne `entreprise_id` partout (un seul oubli = fuite) |
| Reconnaître l'entreprise | **Par l'e-mail** : un annuaire global e-mail → entreprise ; une seule page de connexion | Sous-domaines (impossible sur PythonAnywhere gratuit) ; chemin `/e/<slug>/` (plus lourd à taper) |
| Arrivée d'une entreprise | **Inscription libre** : la personne devient l'admin de l'espace après validation de son e-mail | Création manuelle par la propriétaire du site |

## 3. Données
- **Base « plateforme »** (`instance/plateforme.db`) :
  - `entreprises(id, nom, cree_le, actif)` ;
  - `annuaire(email UNIQUE, entreprise_id)`.
  
  Une adresse e-mail n'appartient qu'à **une seule** entreprise sur tout le site.
- **Base de chaque entreprise** : le schéma actuel (`utilisateurs`, `demandes`), plus :
  - `parametres` : une seule ligne avec le nom affiché, le fichier logo, le solde CP par défaut, le solde RTT par défaut et la zone des jours fériés ;
  - `fermetures(date, libelle)` : les jours de fermeture propres à l'entreprise ;
  - `types_conge(code, libelle, couleur, justificatif, decompte, passe_autorise, actif, ordre)`, où `decompte` vaut `conges_payes`, `rtt` ou `aucun`.
- **Fichiers** : `instance/entreprises/<id>/uploads/` (justificatifs) et `instance/entreprises/<id>/logo.<ext>`.
- **Session** : elle contient `entreprise_id` et `utilisateur_id`. Si l'entreprise n'existe plus ou est désactivée, la personne est déconnectée.
- **Démo** : l'entreprise n° 1, « Démo », contient les comptes actuels (Alice, Bruno, Marc, Sophie, et Inès, Karim, Léa, Thomas à activer).
- **Ancienne version** : si `instance/conges.db` existe encore, l'appli s'arrête avec le message habituel (supprimer `instance/`).

## 4. Fonctionnement

### 4.1 Connexion et liens
- **Connexion** : l'e-mail est cherché dans l'annuaire, puis le mot de passe est vérifié dans la base de l'entreprise. Le message d'échec est le même qu'aujourd'hui, et le temps de réponse reste identique (hachage factice).
- **Mot de passe oublié** : l'annuaire trouve l'entreprise. La réponse est toujours la même.
- **Liens d'activation** : `/activer/<entreprise_id>/<jeton>`. Le jeton n'est cherché que dans la base de cette entreprise.

### 4.2 Gestion des comptes
- La création et la modification d'un compte tiennent l'annuaire à jour.
- « Cet e-mail est déjà utilisé. » s'affiche aussi si l'adresse appartient à une autre entreprise. On accepte que ça révèle seulement qu'un compte existe ailleurs, pas dans quelle entreprise.

### 4.3 Inscription d'une entreprise
- Page `/inscription`, avec le lien « Créer l'espace de mon entreprise » sur la page de connexion.
- Champs : nom de l'entreprise, votre nom, votre e-mail professionnel.
- L'appli crée l'entreprise et sa base, avec les types de congé et les paramètres par défaut. Elle crée un compte **administrateur à activer** et envoie le lien d'activation (7 jours).
- Réponse : « Votre espace « {nom} » est créé. Un e-mail vient d'être envoyé à {email} pour choisir votre mot de passe. »
- Si l'e-mail est déjà utilisé : « Cet e-mail est déjà utilisé. Connectez-vous ou utilisez « Mot de passe oublié ? ». »

### 4.4 Paramètres (administrateur)
- Nouvelle page « Paramètres » avec :
  - le nom de l'entreprise affiché dans l'en-tête ;
  - un logo PNG ou JPG de 1 Mo maximum, vérifié par sa signature, affiché dans l'en-tête et supprimable ;
  - les soldes par défaut des nouveaux comptes ;
  - la zone des jours fériés : « France métropolitaine » ou « Alsace-Moselle », qui ajoute le Vendredi saint et le 26 décembre ;
  - la liste des jours de fermeture (date et libellé), qu'on peut ajouter ou supprimer.
- Les jours de fermeture et les jours fériés de la zone ne sont pas décomptés. Le calendrier les grise.

### 4.5 Types de congé (administrateur)
- Les quatre types actuels sont créés par défaut.
- L'admin peut :
  - renommer un type ;
  - choisir sa couleur parmi une palette de 8 ;
  - exiger ou non un justificatif ;
  - choisir ce qu'il décompte (congés payés, RTT ou rien) ;
  - autoriser ou non les dates passées ;
  - le désactiver ;
  - en ajouter de nouveaux.
- Un type désactivé n'est plus proposé, mais ses anciennes demandes restent affichées. Un type déjà utilisé ne peut pas être supprimé, seulement désactivé.
- Le code d'un type est fixé à sa création.

## 5. Sécurité
- **Isolation** : toutes les fonctions de données passent par `get_db()`, qui ouvre la base de l'entreprise de la session. Aucune autre façon d'ouvrir une base d'entreprise n'est autorisée, sauf pour l'inscription et les outils de démarrage.
- **Tests d'attaque** : deux entreprises A et B ont chacune des données aux mêmes numéros. Un utilisateur de A, quel que soit son rôle, tente toutes les routes avec des numéros, les justificatifs, le calendrier et l'administration. Il ne doit voir que les données de A. Le jeton d'activation de B est aussi essayé avec le numéro de A.
- **Inscription** : la création d'espaces n'est pas limitée en nombre (appli de démo, noté dans les limites). L'e-mail doit être validé avant toute connexion.

## 6. Décisions de Claude (modifiables)
- La reconnaissance de l'entreprise par l'e-mail, une adresse par entreprise sur tout le site, les zones de jours fériés proposées, la palette de 8 couleurs et la taille maximale du logo.
- Pas de super-administratrice de la plateforme pour l'instant : on ne peut pas encore lister ni supprimer les entreprises depuis l'appli.
