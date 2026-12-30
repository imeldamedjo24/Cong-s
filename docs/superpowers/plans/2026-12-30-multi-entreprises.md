# Multi-entreprises : plan d'implémentation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal :** un seul site pour plusieurs entreprises, avec une base SQLite par entreprise, la connexion par e-mail via un annuaire, l'inscription libre des entreprises, des paramètres et des types de congé configurables.

**Architecture :** `app/plateforme.py` gère la base « plateforme » (entreprises et annuaire). `get_db()` ouvre la base de l'entreprise courante (`g.entreprise_id`, fixée depuis la session ou par le code d'inscription, de connexion ou d'activation via `utiliser_entreprise(id)`). Les règles restent pures : `regles.py` reçoit les types et les jours non travaillés en paramètres.

**Tech Stack :** Python 3.11+, Flask 3, sqlite3, Jinja2, pytest. Pas de nouvelle dépendance.

**Spec :** `docs/superpowers/specs/2026-12-30-multi-entreprises-design.md`

## Global Constraints
- Interface en français, style existant ; pas de nouvelle dépendance.
- Les 320 tests existants restent verts. Ils ne sont adaptés que pour l'infrastructure (fixtures, chemins, entreprise de démo n° 1) ou pour un changement voulu par la spec.
- Configuration : `DOSSIER_DONNEES` (par défaut `app.instance_path`) contient `plateforme.db` et `entreprises/<id>/` (`conges.db`, `uploads/`, `logo.*`). Les clés `DATABASE` et `UPLOAD_FOLDER` disparaissent.
- Seul `get_db()` ouvre une base d'entreprise, pour l'entreprise de `g.entreprise_id`. Sans entreprise courante, `RuntimeError`.
- Ancienne installation (`<DOSSIER_DONNEES>/conges.db` présent) ou ancien schéma : le `RuntimeError` habituel (supprimer `instance/`).
- Entreprise de démo n° 1 « Démo », avec les comptes actuels.

## Review Focus
1. Un utilisateur de A ouvre `/demandes/1/…`, `/justificatifs/1`, `/admin/comptes/1` : il ne voit que les données de A, même si B a des numéros identiques. Tâche 2.
2. Un jeton d'activation de B utilisé avec le numéro d'entreprise de A, ou un numéro inexistant : lien invalide (400), jamais de 500. Tâche 2.
3. Une session dont l'entreprise a disparu ou a été désactivée : retour à la connexion. Tâche 1.
4. L'inscription avec un e-mail déjà présent dans une autre entreprise est refusée, et rien n'est créé (aucune base orpheline). Tâche 3.
5. Un type de congé désactivé ne peut plus être demandé par un POST forgé, mais ses anciennes demandes s'affichent toujours. Tâche 5.

---

### Task 1 : Fondations multi-entreprises
**Files :** `app/plateforme.py` (nouveau), `app/db.py`, `app/__init__.py`, `app/auth.py`, `app/routes.py`, `app/activation.py`, `app/emails.py`, `tests/conftest.py`, les tests qui ouvrent la base directement.
**Interfaces :**
- `plateforme.get_plateforme() -> sqlite3.Connection` (connexion à `plateforme.db`, fermée en fin de requête) et `init_plateforme()`.
- `plateforme.creer_entreprise(nom) -> int` crée la ligne et le dossier, puis initialise la base de l'entreprise (schéma et données de base).
- `plateforme.entreprise_de_l_email(email) -> int | None`, `plateforme.inscrire_email(email, entreprise_id)` (lève `RegleViolee` « Cet e-mail est déjà utilisé. » sur conflit d'unicité), `plateforme.retirer_email(email)`, `plateforme.get_entreprise(id) -> Row | None`.
- `db.utiliser_entreprise(entreprise_id: int)` règle `g.entreprise_id` et ferme une éventuelle connexion ouverte. `db.get_db()` ouvre la base de `g.entreprise_id` (lève une erreur s'il n'y en a pas). `db.dossier_entreprise(id) -> str` et `db.dossier_uploads() -> str` (entreprise courante).
- Démarrage : `init_plateforme()`. Si aucune entreprise n'existe, création de « Démo » (n° 1) avec les comptes actuels, puis ajout de leurs e-mails dans l'annuaire.
- `auth` :
  - `verifier_identifiants` passe par l'annuaire puis `utiliser_entreprise` (le hachage factice est gardé quand l'e-mail est inconnu) ;
  - `utilisateur_courant()` lit `session["entreprise_id"]` et `session["utilisateur_id"]`, vérifie que l'entreprise existe et est active, sinon vide la session ;
  - à la connexion réussie, la session reçoit les deux numéros.
- Liens d'activation : la route devient `/activer/<int:entreprise_id>/<jeton>`. La route vérifie que l'entreprise existe avant `utiliser_entreprise`, sinon lien invalide. « Mot de passe oublié » passe par l'annuaire.
- `admin.creer_compte` / `modifier_compte` mettent l'annuaire à jour (ajout, puis retrait ou modification de l'e-mail, avec compensation si l'écriture dans la base de l'entreprise échoue).
- Justificatifs : enregistrés dans `dossier_uploads()` et servis depuis ce dossier.
- `conftest` : `app` avec `DOSSIER_DONNEES=tmp_path` ; helper `dans_entreprise(app, entreprise_id=1)`, un gestionnaire de contexte qui ouvre un app_context et appelle `utiliser_entreprise`. Les tests qui faisaient `with app.app_context(): get_db()` l'utilisent.
- [ ] Tests (rouges d'abord) :
  - la démo est créée et l'annuaire contient ses 8 e-mails ;
  - la connexion d'Alice met `entreprise_id = 1` en session ;
  - session sans entreprise valide ou avec une entreprise désactivée → retour à la connexion (Review Focus 3) ;
  - `get_db()` sans entreprise courante lève une erreur ;
  - une ancienne installation (`conges.db` à la racine) donne le RuntimeError ;
  - un e-mail en double entre deux entreprises est refusé par l'admin ;
  - le lien d'activation contient `/activer/1/`.
- [ ] Toute la suite verte, commit « Fondations multi-entreprises ».

### Task 2 : Tests d'isolation entre entreprises
**Files :** `tests/test_isolation.py` (nouveau), plus les corrections nécessaires dans `app/`.
- [ ] Fixture : deux entreprises A (la démo) et B (créée par `creer_entreprise`, avec un admin, un manager et un salarié actifs). Les deux ont une demande n° 1 avec justificatif et des comptes aux mêmes numéros.
- [ ] Pour chaque rôle de A, toutes les routes avec un numéro :
  - le contenu et les fichiers retournés sont ceux de A (texte ou octets distincts dans chaque entreprise) ;
  - aucun nom, e-mail ou motif de B n'apparaît dans les pages de A (listes, calendrier, admin, nouveautés, alertes de chevauchement).
- [ ] Jeton de B avec `/activer/<A>/…` → 400 ; `/activer/999/…` → 400 (Review Focus 1, 2).
- [ ] « Mot de passe oublié » pour un e-mail de B : le lien envoyé pointe vers B, et rien n'est modifié chez A.
- [ ] Commit « Tests d'isolation entre entreprises ».

### Task 3 : Inscription d'une entreprise
**Files :** `app/routes.py`, `app/plateforme.py`, `app/templates/inscription.html` (nouveau), `app/templates/connexion.html`, `tests/test_inscription.py` (nouveau)
- [ ] Route publique `GET/POST /inscription`. Champs `entreprise`, `nom`, `email` (mêmes validations que l'admin : nom obligatoire, format d'e-mail) ; nom d'entreprise obligatoire, 100 caractères maximum.
- [ ] Ordre de création :
  1. vérifier que l'e-mail est libre dans l'annuaire ;
  2. `creer_entreprise` ;
  3. dans la nouvelle base, créer l'admin sans mot de passe ;
  4. `inscrire_email` ;
  5. envoyer l'invitation (7 jours).
  
  Si l'étape 4 échoue (course), supprimer l'entreprise et son dossier. Si l'envoi échoue, garder l'espace et afficher le message d'échec d'envoi en invitant à utiliser « Mot de passe oublié ? ».
- [ ] Messages de la spec 4.3. Lien « Créer l'espace de mon entreprise » sur la page de connexion (sous « Mot de passe oublié ? »).
- [ ] Tests :
  - parcours complet (inscription → e-mail → activation → connexion → /admin avec 1 seul compte) ;
  - e-mail déjà pris dans une autre entreprise → refusé, aucune entreprise ni dossier créé (Review Focus 4) ;
  - champs invalides → 400 avec les valeurs gardées ;
  - la nouvelle entreprise ne voit aucune donnée de la démo.
- [ ] Commit « Inscription d'une entreprise ».

### Task 4 : Paramètres de l'entreprise
**Files :** `app/parametres.py` (nouveau), `app/regles.py`, `app/demandes.py`, `app/routes.py`, `app/templates/parametres.html` (nouveau), `base.html`, `calendrier.html`, `app/static/style.css`, `tests/test_parametres.py` (nouveau)
- [ ] Table `parametres` (une ligne) et `fermetures`, ajoutées à COLONNES_REQUISES. Valeurs par défaut :
  - nom = nom de l'entreprise ;
  - soldes 25 et 10 ;
  - zone `metropole`.
- [ ] `regles.jours_feries(annee, zone="metropole")` : la zone `alsace_moselle` ajoute le Vendredi saint (Pâques − 2) et le 26 décembre.
- [ ] `jours_ouvres(debut, fin, non_travailles: frozenset[date] = frozenset())` et `verifier_dates(..., non_travailles=...)` ; `demandes.jours_non_travailles(db, debut, fin) -> frozenset[date]` (jours fériés de la zone et fermetures).
- [ ] Le calendrier grise les fermetures (classe `ferie`, titre = libellé).
- [ ] Page `GET/POST /admin/parametres` (admin) :
  - nom (obligatoire, 100 caractères maximum) ;
  - soldes par défaut (mêmes validations que les soldes) ;
  - zone ;
  - logo : PNG ou JPG, 1 Mo maximum, vérifié par sa signature, enregistré sous `logo.png` ou `logo.jpg` dans le dossier de l'entreprise, servi par `/logo` (connexion requise, logo de l'entreprise de la session), avec un bouton « Supprimer le logo » ;
  - fermetures : ajouter (date, libellé) et supprimer.
  
  Messages en français ; succès « Paramètres enregistrés. ».
- [ ] L'en-tête affiche le logo et le nom de l'entreprise de la session. Hors connexion, il affiche « Congés ». Lien « Paramètres » dans la page admin.
- [ ] La création de compte par l'admin utilise les soldes par défaut pour pré-remplir le formulaire.
- [ ] Tests : ceux du Vendredi saint et du 26 décembre (Alsace-Moselle) ; une fermeture non décomptée ; un logo valide, un faux PNG refusé, un logo trop gros refusé ; `/logo` d'une autre entreprise impossible ; 403 pour les non-admins.
- [ ] Commit « Paramètres de l'entreprise ».

### Task 5 : Types de congé configurables
**Files :** `app/types_conge.py` (nouveau), `app/regles.py`, `app/demandes.py`, `app/routes.py`, les templates qui utilisent `TYPES` et les couleurs, `app/static/style.css`, `tests/test_types_conge.py` (nouveau)
- [ ] Table `types_conge` remplie avec les 4 types actuels (codes inchangés). `regles.TYPES` n'est plus une constante globale : les fonctions reçoivent le dictionnaire des types (même forme : `libelle`, `justificatif`, `solde` → `"solde_conges_payes"` / `"solde_rtt"` / None, `passe_autorise`), plus `couleur` et `actif`. `types_conge.charger(db) -> dict`.
- [ ] Palette de 8 couleurs (codes CSS nommés). Les couleurs des types passent par une variable CSS `--couleur` dans un attribut `style`, au lieu des classes `.type-<code>`. La couleur est validée dans la palette.
- [ ] Page `GET/POST /admin/types` (admin) :
  - liste avec modifier, désactiver ou réactiver, et supprimer seulement si aucune demande ne l'utilise ;
  - formulaire d'ajout : libellé, couleur, justificatif, décompte, dates passées autorisées ; code généré depuis le libellé (sans accents, unique).
  
  Messages en français.
- [ ] Le formulaire salarié ne propose que les types actifs ; le serveur refuse un type inactif (« Ce type de congé n'est plus disponible. »). Les anciennes demandes d'un type désactivé gardent leur libellé et leur couleur (Review Focus 5).
- [ ] Le décompte du solde suit `decompte` (`conges_payes`, `rtt`, `aucun`).
- [ ] Tests :
  - renommer → le libellé change partout ;
  - ajouter un type sans décompte, avec justificatif → demande possible, solde inchangé ;
  - désactiver → absent du formulaire, POST refusé, ancienne demande toujours visible ;
  - suppression d'un type utilisé refusée ;
  - couleur hors palette refusée ;
  - non-admins → 403.
- [ ] Commit « Types de congé configurables ».

### Task 6 : README et captures
**Files :** `README.md`, `docs/captures/*.jpg`
- [ ] Le README présente le site multi-entreprises (inscription, isolation par base, paramètres, types), l'entreprise de démo, la nouvelle arborescence de `instance/` et les limites (pas de super-administratrice, inscriptions non limitées en nombre). Il indique aussi de supprimer `instance/`.
- [ ] Les captures sont mises à jour : inscription, paramètres, types de congé.
- [ ] Commit « README : multi-entreprises ».
