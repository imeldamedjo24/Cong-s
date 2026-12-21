# Connexion par compte et nouveautés : plan d'implémentation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal :** remplacer le choix d'utilisateur par une connexion e-mail + mot de passe, et afficher les nouveautés depuis la dernière visite (nouvelles demandes pour le manager, décisions pour le salarié).

**Architecture :** session Flask existante. Le hachage passe par `werkzeug.security` (`generate_password_hash` / `check_password_hash`). Les nouveautés sont calculées dans `demandes.py` à partir de deux horodatages, `utilisateurs.derniere_visite` et `demandes.decide_le`, et affichées par les vues existantes.

**Tech Stack :** Python 3.11+, Flask 3, sqlite3, Jinja2, pytest.

**Spec :** `docs/superpowers/specs/2026-12-21-connexion-design.md`

## Global Constraints

- Interface entièrement en français ; pas de nouvelle dépendance (ni Flask-Login, ni e-mail).
- Mots de passe jamais stockés en clair : seulement `generate_password_hash(...)`.
- Comptes de démo : Alice `alice@conges.local` / `alice2026` (salarie), Bruno `bruno@conges.local` / `bruno2026` (salarie), Marc `marc@conges.local` / `marc2026` (manager). Soldes inchangés (25 / 10, et 0 / 0 pour Marc).
- Échec de connexion : statut 401, message unique « E-mail ou mot de passe incorrect. ».
- Horodatages : `datetime.now().isoformat(timespec="microseconds")`, via un seul helper `horodatage() -> str` dans `app/demandes.py`. `cree_le` l'utilise aussi désormais.
- Ancienne base sans colonne `email` : `RuntimeError("Base de données d'une ancienne version : supprimez le dossier instance/ puis relancez l'application.")`.
- Les 77 tests existants restent verts, adaptés seulement là où ils dépendent du choix d'utilisateur.

## Review Focus

1. **Mot de passe vide ou champ absent** dans le POST `/connexion` : réponse 401 avec le message, jamais de 500. Testé à la tâche 1.
2. **E-mail en majuscules ou entouré d'espaces** (`  Alice@Conges.Local `) : la connexion réussit. Testé à la tâche 1.
3. **Ancienne route `/choisir/1`** : n'existe plus, donc 404. Testé à la tâche 1.
4. **Demande créée et écran du manager visité dans la même seconde** : la précision à la microseconde évite que la demande soit ratée ou comptée deux fois. Testé à la tâche 2.
5. **Salarié qui se connecte pour la première fois** : aucun bandeau de décision, ni d'erreur sur une `derniere_visite` vide. Testé à la tâche 2.

---

### Task 1 : Connexion par e-mail et mot de passe

**Files :**
- Modify : `app/schema.sql`, `app/db.py`, `app/auth.py`, `app/routes.py`, `app/templates/base.html`, `tests/conftest.py`, `tests/test_auth.py`
- Create : `app/templates/connexion.html`
- Delete : `app/templates/accueil.html`

**Interfaces :**
- Produces :
  - Schéma : `utilisateurs` reçoit `email TEXT NOT NULL UNIQUE`, `mot_de_passe_hash TEXT NOT NULL` et `derniere_visite TEXT`. `demandes` reçoit `decide_le TEXT`.
  - `UTILISATEURS_INITIAUX` contient `(nom, email, mot_de_passe_en_clair, role, solde_cp, solde_rtt)`. Seul le hash est inséré.
  - `init_db()` lève le `RuntimeError` des Global Constraints si `utilisateurs` existe sans colonne `email`.
  - `auth.verifier_identifiants(email: str, mot_de_passe: str) -> sqlite3.Row | None` (e-mail normalisé par `strip().lower()`).
  - Routes :
    - `GET /` redirige vers `/salarie` ou `/manager` si l'on est connecté, sinon vers `/connexion` ;
    - `GET` et `POST /connexion` ;
    - `GET /deconnexion` vide la session et redirige vers `/connexion`.
    
    `/choisir` est supprimée. `connexion_requise` redirige vers `/connexion`.
  - `base.html` affiche le lien « Se déconnecter » seulement quand on est connecté.
  - `tests/conftest.py` : `connecter(client, nom)` poste les identifiants de démo de `nom` vers `/connexion`.

- [ ] **Step 1 : écrire les tests qui échouent** dans `tests/test_auth.py` (remplacer les tests du choix d'utilisateur) :
  - `test_accueil_sans_session_redirige_connexion` ;
  - `test_connexion_salarie_redirige_salarie` et `test_connexion_manager_redirige_manager` ;
  - `test_mauvais_mot_de_passe_401_message` et `test_email_inconnu_meme_message` : même message, e-mail saisi conservé dans le formulaire ;
  - `test_champs_vides_401` (Review Focus 1) ;
  - `test_email_majuscules_espaces_ok` (Review Focus 2) ;
  - `test_mot_de_passe_hache` : `mot_de_passe_hash != "alice2026"` et `check_password_hash` réussit ;
  - `test_deconnexion_redirige_connexion_et_protege` ;
  - `test_choisir_n_existe_plus` (Review Focus 3) ;
  - `test_page_protegee_sans_session_redirige_connexion` ;
  - `test_ancienne_base_message_clair` : crée une base avec l'ancien schéma, puis `create_app` lève `RuntimeError` avec « ancienne version ».
- [ ] **Step 2 :** lancer `python3 -m pytest tests/test_auth.py -v`. Résultat attendu : FAIL.
- [ ] **Step 3 :** implémenter. Le formulaire `connexion.html` a les champs `email` (type email) et `mot_de_passe` (type password, `autocomplete="current-password"`), avec le titre « Connexion ».
- [ ] **Step 4 :** lancer `python3 -m pytest -q`. Résultat attendu : tout PASS, y compris les anciens tests qui utilisent `connecter`.
- [ ] **Step 5 :** commit avec le message « Connexion par e-mail et mot de passe ».

### Task 2 : Nouveautés depuis la dernière visite

**Files :**
- Modify : `app/demandes.py`, `app/routes.py`, `app/templates/manager.html`, `app/templates/salarie.html`, `app/static/style.css`
- Create : `tests/test_nouveautes.py`

**Interfaces :**
- Consumes : colonnes `derniere_visite` et `decide_le` (tâche 1).
- Produces (dans `app/demandes.py`) :
  - `horodatage() -> str`, utilisé aussi pour `cree_le` ;
  - `decider` renseigne `decide_le = horodatage()` dans la même requête UPDATE ;
  - `ids_nouvelles_demandes(db, depuis: str | None) -> set[int]` : les demandes en attente avec `cree_le > depuis`, ou toutes si `depuis` est None ;
  - `decisions_depuis(db, utilisateur_id: int, depuis: str | None) -> list[sqlite3.Row]` : les demandes de cet utilisateur au statut `acceptee` ou `refusee` avec `decide_le > depuis`, ou `[]` si `depuis` est None ;
  - `marquer_visite(db, utilisateur_id: int) -> None` : `derniere_visite = horodatage()` puis commit.
- Vues : `/manager` et `/salarie` calculent les nouveautés **avant** d'appeler `marquer_visite`, puis les passent au gabarit. Le réaffichage en 400 du formulaire salarié ne marque pas de visite et ne montre pas de bandeau.
- Textes :
  - manager : « 1 nouvelle demande depuis votre dernière visite. » ou « N nouvelles demandes depuis votre dernière visite. », rien si N = 0, et une étiquette « Nouveau » sur chaque ligne concernée ;
  - salarié : « Votre demande du {période} ({type}) a été acceptée. » ou « … a été refusée. ».

- [ ] **Step 1 : écrire les tests qui échouent :**
  - `test_manager_premiere_visite_toutes_nouvelles` ;
  - `test_manager_deuxieme_visite_zero` : aucun bandeau ;
  - `test_nouvelle_demande_apres_visite_comptee_et_etiquetee` (Review Focus 4 : créer la demande juste après la visite du manager, sans attente) ;
  - `test_pluriel` ;
  - `test_salarie_premiere_visite_pas_de_bandeau` (Review Focus 5) ;
  - `test_salarie_voit_acceptation_puis_plus` : le bandeau apparaît une fois, puis disparaît à la visite suivante ;
  - `test_salarie_voit_refus` ;
  - `test_decide_le_renseigne`.
- [ ] **Step 2 :** lancer `python3 -m pytest tests/test_nouveautes.py -v`. Résultat attendu : FAIL.
- [ ] **Step 3 :** implémenter.
- [ ] **Step 4 :** lancer `python3 -m pytest -q`. Résultat attendu : tout PASS.
- [ ] **Step 5 :** commit avec le message « Nouveautés depuis la dernière visite ».

### Task 3 : README

**Files :**
- Modify : `README.md`

- [ ] **Step 1 :** mettre à jour le README :
  - présentation de la connexion ;
  - tableau des comptes de démo, avec la mention « mots de passe de démonstration, stockés hachés » ;
  - les nouveautés du manager et du salarié ;
  - pour passer de l'ancienne version, supprimer le dossier `instance/` ;
  - retirer toute mention du choix d'utilisateur ;
  - dans les limites : pas d'e-mails, pas de changement de mot de passe (version 2, administrateur).
- [ ] **Step 2 :** lancer `python3 -m pytest -q`. Résultat attendu : tout PASS.
- [ ] **Step 3 :** commit avec le message « README : connexion et nouveautés ».
