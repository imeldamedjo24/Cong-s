# Application de demande de congés : plan d'implémentation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal :** une appli web locale où un salarié demande des congés (avec un justificatif obligatoire pour certains types) et où un manager les accepte ou les refuse.

**Architecture :** une application Flask (factory `create_app`) avec SQLite via le module `sqlite3` standard. Les règles métier sont des fonctions pures dans `regles.py`, sans Flask ni base de données. L'accès aux données et l'application des règles se font dans `demandes.py`, et les vues dans `routes.py`. Les pages sont des gabarits Jinja, avec un seul petit script JS. Les fichiers justificatifs vont dans `instance/uploads/`.

**Tech Stack :** Python 3.11+, Flask 3, sqlite3, Jinja2, pytest.

**Spec :** `docs/superpowers/specs/2026-12-21-application-conges-design.md`

## Global Constraints

- Interface entièrement en français.
- Python + Flask + SQLite ; pas de framework front, pas de bibliothèque CSS lourde.
- Jours comptés : du lundi au vendredi inclus. Pas de jours fériés ni de demi-journées.
- Soldes initiaux par salarié : 25 j de congés payés, 10 j de RTT. Pas de remise à zéro annuelle.
- Justificatif : PDF, JPG ou PNG uniquement, au maximum 5 Mo (5 × 1024 × 1024 octets), vérifié par l'extension **et** par la signature des premiers octets.
- Utilisateurs pré-créés : Alice (salariée), Bruno (salarié), Marc (manager).
- Toutes les règles métier sont vérifiées côté serveur.
- Statuts en base : `en_attente`, `acceptee`, `refusee`, `annulee`. Les demandes ne sont jamais supprimées.

## Review Focus

1. **Formulaire incomplet ou dates mal formées** (champ vide, `2026-13-45`) : message d'erreur en français et formulaire réaffiché, jamais d'erreur 500. Test dans la tâche 5.
2. **Double clic sur « Accepter »**, ou décision sur une demande déjà traitée : refusé, et le solde n'est débité qu'une seule fois. Test dans la tâche 4.
3. **Salarié qui ouvre une URL du manager** (`/manager`, `/demandes/<id>/decider`) : 403. Test dans la tâche 6.
4. **Aucun utilisateur choisi en session** sur une page protégée : redirection vers l'accueil. Test dans la tâche 1.
5. **Fichier vide (0 octet) ou nom de fichier malveillant** (`../../x.pdf`) : le fichier vide est refusé, et le nom stocké sur disque est toujours aléatoire. Test dans la tâche 3.

---

## Structure des fichiers

```
conges/
  requirements.txt          flask, pytest
  README.md
  app/
    __init__.py             create_app(config: dict | None = None) -> Flask
    db.py                   connexion, schéma, données initiales
    schema.sql
    regles.py               règles pures (types, jours ouvrés, validation)
    justificatifs.py        contrôle et enregistrement des fichiers
    demandes.py             accès aux données et application des règles
    auth.py                 utilisateur courant, décorateurs de rôle
    routes.py               blueprint des vues
    templates/  base.html accueil.html salarie.html manager.html
    static/     style.css formulaire.js
  tests/
    conftest.py             fixtures app, client, connexion en tant que X
    test_auth.py test_regles.py test_justificatifs.py test_demandes.py
    test_salarie.py test_manager.py test_telechargement.py
```

---

### Task 1 : Squelette, base de données, choix de l'utilisateur

**Files :**
- Create : `requirements.txt`, `.gitignore` (`instance/`, `__pycache__/`, `.venv/`), `app/__init__.py`, `app/db.py`, `app/schema.sql`, `app/auth.py`, `app/routes.py`, `app/templates/base.html`, `app/templates/accueil.html`, `app/static/style.css`, `tests/conftest.py`, `tests/test_auth.py`

**Interfaces :**
- Produces :
  - `create_app(config: dict | None = None) -> Flask`. La config de test passe `DATABASE` (chemin vers un fichier temporaire), `UPLOAD_FOLDER` (dossier temporaire) et `TESTING=True`. L'appli crée le schéma et les données initiales si la base est vide. `MAX_CONTENT_LENGTH` vaut 6 Mo.
  - `app/db.py` : `get_db() -> sqlite3.Connection` (`row_factory = sqlite3.Row`, fermée en fin de requête), `init_db() -> None`.
  - Tables :
    - `utilisateurs(id, nom, role CHECK IN ('salarie','manager'), solde_conges_payes INT, solde_rtt INT)` ;
    - `demandes(id, utilisateur_id, type, date_debut TEXT ISO, date_fin TEXT ISO, nb_jours INT, motif TEXT, statut, commentaire TEXT, justificatif_chemin TEXT NULL, justificatif_nom TEXT NULL, cree_le TEXT)`.
  - Données initiales : Alice et Bruno (salariés, 25 / 10), Marc (manager, 0 / 0).
  - `app/auth.py` : `utilisateur_courant() -> sqlite3.Row | None` (lit `session["utilisateur_id"]`), décorateurs `@connexion_requise` (redirige vers `/` sans session) et `@role_requis(role: str)` (403 si le rôle est différent).
  - Routes : `GET /` (liste des utilisateurs), `POST /choisir/<int:id>` (met l'id en session, puis redirige vers `/salarie` ou `/manager`), `GET /deconnexion` (vide la session et redirige vers `/`).
  - `tests/conftest.py` : fixtures `app`, `client`, `connecter(client, nom: str)`.

- [ ] **Step 1 : écrire les tests qui échouent** dans `tests/test_auth.py` :
  - `test_accueil_liste_les_utilisateurs` : `GET /` renvoie 200 et contient « Alice », « Bruno » et « Marc » ;
  - `test_choisir_salarie_redirige_vers_salarie` : `POST /choisir/<id d'Alice>` donne une redirection vers `/salarie` ;
  - `test_choisir_manager_redirige_vers_manager` ;
  - `test_page_protegee_sans_session_redirige_accueil` (Review Focus 4) : `GET /salarie` sans session donne une redirection vers `/` ;
  - `test_deconnexion_vide_la_session`.
  
  Pour que ces tests puissent tourner, ajouter des vues `/salarie` et `/manager` provisoires qui renvoient un simple texte. Elles seront remplacées aux tâches 5 et 6.
- [ ] **Step 2 :** lancer `pytest tests/test_auth.py -v`. Résultat attendu : FAIL (impossible d'importer `app`).
- [ ] **Step 3 :** implémenter les fichiers listés. `base.html` contient l'en-tête « Bonjour {{ nom }} » et le lien « Changer d'utilisateur ».
- [ ] **Step 4 :** lancer `pytest tests/test_auth.py -v`. Résultat attendu : 5 tests PASS.
- [ ] **Step 5 : commit**
  ```bash
  git add -A && git commit -m "Squelette Flask, base SQLite et choix de l'utilisateur"
  ```

### Task 2 : Règles métier pures

**Files :**
- Create : `app/regles.py`, `tests/test_regles.py`

**Interfaces :**
- Produces :
  - `TYPES: dict[str, dict]`, avec les clés `conges_payes`, `rtt`, `maladie`, `evenement_familial`. Chaque entrée a la forme `{"libelle": str, "justificatif": bool, "solde": str | None, "passe_autorise": bool}`, avec :
    - libellés : « Congés payés », « RTT », « Maladie », « Événement familial » ;
    - `solde` : `"solde_conges_payes"`, `"solde_rtt"`, `None`, `None` ;
    - justificatif et passé autorisé : `True` uniquement pour la maladie et l'événement familial.
  - `class RegleViolee(Exception)`, avec un message en français destiné à l'utilisateur.
  - `jours_ouvres(debut: date, fin: date) -> int`.
  - `verifier_dates(type_: str, debut: date, fin: date, aujourd_hui: date) -> int` : lève `RegleViolee` si le type est inconnu, si la fin est avant le début, s'il n'y a aucun jour ouvré, ou si la date est passée pour un type qui ne l'autorise pas. Renvoie le nombre de jours ouvrés.
  - `chevauche(debut: date, fin: date, autres: list[tuple[date, date]]) -> bool`.

- [ ] **Step 1 : écrire les tests qui échouent :**
  - `jours_ouvres(date(2027,1,8), date(2027,1,11)) == 2` (du vendredi au lundi) ;
  - `jours_ouvres(date(2027,1,11), date(2027,1,15)) == 5` ;
  - `jours_ouvres(date(2027,1,9), date(2027,1,10)) == 0` (un samedi et un dimanche) ;
  - `verifier_dates` lève une exception quand la fin est avant le début, quand il n'y a que des jours de week-end, et pour des congés payés commençant hier ;
  - `verifier_dates("maladie", hier, hier, aujourd_hui)` renvoie 1 si hier est un jour ouvré (fixer `aujourd_hui = date(2027,1,12)`, un mardi) ;
  - un type inconnu lève une exception ;
  - `chevauche` : vrai si une seule journée est commune, faux si les périodes se touchent sans se recouper.
- [ ] **Step 2 :** lancer `pytest tests/test_regles.py -v`. Résultat attendu : FAIL.
- [ ] **Step 3 :** implémenter `app/regles.py` (aucun import de Flask ni de `db`).
- [ ] **Step 4 :** lancer `pytest tests/test_regles.py -v`. Résultat attendu : PASS.
- [ ] **Step 5 :** commit avec le message « Règles métier : types, jours ouvrés, dates, chevauchement ».

### Task 3 : Justificatifs

**Files :**
- Create : `app/justificatifs.py`, `tests/test_justificatifs.py`

**Interfaces :**
- Consumes : `RegleViolee` (tâche 2).
- Produces :
  - `TAILLE_MAX = 5 * 1024 * 1024` ;
  - `SIGNATURES = {".pdf": b"%PDF", ".jpg": b"\xff\xd8\xff", ".jpeg": b"\xff\xd8\xff", ".png": b"\x89PNG\r\n\x1a\n"}` ;
  - `verifier_fichier(nom: str, contenu: bytes) -> str` : renvoie l'extension en minuscules, ou lève `RegleViolee`. Messages :
    - absent ou vide : « Une pièce justificative est obligatoire pour ce type de congé. » ;
    - mauvais format : « Format accepté : PDF, JPG ou PNG. » ;
    - trop gros : « Le fichier dépasse 5 Mo. » ;
  - `enregistrer(dossier: str, nom: str, contenu: bytes) -> tuple[str, str]` : renvoie `(nom_sur_disque, nom_origine)`. Le nom sur disque est `uuid4().hex + extension`. Le nom d'origine passe par `werkzeug.utils.secure_filename`, puis par `"justificatif" + ext` s'il devient vide.

- [ ] **Step 1 : écrire les tests qui échouent :**
  - un PDF valide (`b"%PDF-1.4..."`, nommé `a.pdf`) est accepté ;
  - un PNG valide est accepté ;
  - `faux.pdf` contenant `b"MZ..."` est refusé ;
  - `a.exe` est refusé ;
  - un contenu vide est refusé (Review Focus 5) ;
  - un fichier de `TAILLE_MAX + 1` octets est refusé ;
  - `enregistrer(tmp, "../../x.pdf", ...)` crée un fichier dont le nom correspond à `^[0-9a-f]{32}\.pdf$`, directement dans `tmp`.
- [ ] **Step 2 :** lancer `pytest tests/test_justificatifs.py -v`. Résultat attendu : FAIL.
- [ ] **Step 3 :** implémenter `app/justificatifs.py`.
- [ ] **Step 4 :** lancer `pytest tests/test_justificatifs.py -v`. Résultat attendu : PASS.
- [ ] **Step 5 :** commit avec le message « Contrôle et enregistrement des justificatifs ».

### Task 4 : Service des demandes

**Files :**
- Create : `app/demandes.py`, `tests/test_demandes.py`

**Interfaces :**
- Consumes : `get_db` (tâche 1), `TYPES`, `verifier_dates`, `chevauche`, `RegleViolee` (tâche 2), `verifier_fichier`, `enregistrer` (tâche 3).
- Produces (toutes les fonctions prennent `db: sqlite3.Connection` en premier argument) :
  - `creer_demande(db, utilisateur_id: int, type_: str, debut: date, fin: date, motif: str, fichier: tuple[str, bytes] | None, dossier_uploads: str, aujourd_hui: date) -> int`. Ordre des contrôles :
    1. `verifier_dates` ;
    2. chevauchement avec les demandes `en_attente` ou `acceptee` du même utilisateur ;
    3. solde : jours demandés ≤ solde − jours `en_attente` du même type ;
    4. justificatif si le type l'exige (un fichier envoyé pour un autre type est ignoré) ;
    5. insertion avec le statut `en_attente`.
    
    Messages : « Cette période chevauche une autre demande. » et « Solde insuffisant : il vous reste N jour(s) disponible(s). »
  - `soldes(db, utilisateur_id) -> dict` : renvoie `{"conges_payes": {"solde": int, "en_attente": int}, "rtt": {...}}`.
  - `demandes_de(db, utilisateur_id) -> list[sqlite3.Row]`, de la plus récente à la plus ancienne.
  - `demandes_en_attente(db) -> list[sqlite3.Row]` et `demandes_traitees(db) -> list[sqlite3.Row]`, avec le nom du salarié.
  - `annuler(db, demande_id: int, utilisateur_id: int) -> None` : lève `RegleViolee` si la demande n'appartient pas à l'utilisateur ou n'est pas `en_attente`.
  - `decider(db, demande_id: int, accepter: bool, commentaire: str) -> None` : lève `RegleViolee` si la demande n'est pas `en_attente`. Si elle est acceptée et que le type a un solde, il débite `nb_jours` dans la même transaction. La mise à jour utilise `WHERE id=? AND statut='en_attente'` pour qu'un double clic ne débite pas deux fois.
  - `get_demande(db, demande_id) -> sqlite3.Row | None`.

- [ ] **Step 1 : écrire les tests qui échouent** (avec `aujourd_hui = date(2027,1,4)`, un lundi) :
  - `test_creation_valide_en_attente` ;
  - `test_chevauchement_refuse` ;
  - `test_chevauchement_avec_refusee_autorise` ;
  - `test_solde_insuffisant` : 26 jours ouvrés de congés payés sont refusés ;
  - `test_jours_en_attente_reserves` : une demande de 20 j en attente, puis une de 10 j, est refusée avec « il vous reste 5 jour(s) » ;
  - `test_maladie_sans_justificatif_refusee` ;
  - `test_maladie_avec_pdf_ok_et_fichier_sur_disque` ;
  - `test_fichier_ignore_pour_conges_payes` ;
  - `test_acceptation_debite_le_solde` ;
  - `test_acceptation_maladie_ne_debite_rien` ;
  - `test_refus_ne_debite_pas` ;
  - `test_double_acceptation_debite_une_fois` (Review Focus 2) : le deuxième `decider` lève une exception et le solde est débité une seule fois ;
  - `test_annuler_en_attente` ;
  - `test_annuler_acceptee_refuse` ;
  - `test_annuler_demande_d_un_autre_refuse` ;
  - `test_acceptation_tardive_autorisee` : on crée une demande, puis on accepte même si sa date de début est passée.
- [ ] **Step 2 :** lancer `pytest tests/test_demandes.py -v`. Résultat attendu : FAIL.
- [ ] **Step 3 :** implémenter `app/demandes.py`.
- [ ] **Step 4 :** lancer `pytest tests/test_demandes.py -v`. Résultat attendu : PASS.
- [ ] **Step 5 :** commit avec le message « Service des demandes : création, annulation, décision ».

### Task 5 : Écran salarié

**Files :**
- Create : `app/templates/salarie.html`, `app/static/formulaire.js`, `tests/test_salarie.py`
- Modify : `app/routes.py` (remplace la vue provisoire `/salarie`)

**Interfaces :**
- Consumes : `creer_demande`, `soldes`, `demandes_de`, `annuler`, `RegleViolee`, `TYPES`, `connexion_requise`, `role_requis`.
- Produces : `GET /salarie`, `POST /salarie/demandes` (multipart : `type`, `date_debut`, `date_fin` au format ISO, `motif`, `justificatif`), `POST /demandes/<int:id>/annuler`.

- [ ] **Step 1 : écrire les tests qui échouent :**
  - la page affiche les soldes au format « Congés payés 25 j » ainsi que « dont N j en attente » ;
  - une demande valide redirige vers `/salarie`, puis apparaît avec le statut « En attente » ;
  - une demande « maladie » sans fichier renvoie 400 avec le message du justificatif, et les dates saisies sont toujours dans le formulaire ;
  - `test_dates_invalides_pas_500` (Review Focus 1) : `date_fin=""`, puis `date_debut="2026-13-45"`, renvoient chacune 400 et « Dates invalides. » ;
  - l'annulation fait passer le statut à « Annulée » ;
  - Marc reçoit 403 sur `GET /salarie`.
  
  Pour rendre les dates déterministes, la route lit `current_app.config.get("AUJOURD_HUI")` (une `date`) et prend `date.today()` par défaut.
- [ ] **Step 2 :** lancer `pytest tests/test_salarie.py -v`. Résultat attendu : FAIL.
- [ ] **Step 3 :** implémenter la vue et le gabarit (voir la maquette 5.3 de la spec), avec des statuts lisibles et des dates au format JJ/MM. Le script `formulaire.js` affiche ou masque le champ justificatif selon `data-justificatif` sur chaque `<option>`. Ajouter un lien 📎 vers `/justificatifs/<id>` ; la route est créée à la tâche 7.
- [ ] **Step 4 :** lancer `pytest tests/test_salarie.py -v`. Résultat attendu : PASS.
- [ ] **Step 5 :** commit avec le message « Écran salarié ».

### Task 6 : Écran manager

**Files :**
- Create : `app/templates/manager.html`, `tests/test_manager.py`
- Modify : `app/routes.py` (remplace la vue provisoire `/manager`)

**Interfaces :**
- Consumes : `demandes_en_attente`, `demandes_traitees`, `decider`, `RegleViolee`, `role_requis`.
- Produces : `GET /manager`, `POST /demandes/<int:id>/decider` (champs : `decision` = `accepter` ou `refuser`, `commentaire`).

- [ ] **Step 1 : écrire les tests qui échouent :**
  - la demande d'Alice en attente apparaît chez Marc ;
  - l'acceptation la fait passer dans l'historique avec « Acceptée », et le solde d'Alice baisse ;
  - le refus avec le commentaire « Justificatif illisible » affiche ce commentaire, y compris côté salarié ;
  - `test_salarie_interdit_manager` (Review Focus 3) : Alice reçoit 403 sur `GET /manager` et sur `POST /demandes/1/decider` ;
  - décider sur une demande déjà traitée affiche un message flash d'erreur, sans erreur 500.
- [ ] **Step 2 :** lancer `pytest tests/test_manager.py -v`. Résultat attendu : FAIL.
- [ ] **Step 3 :** implémenter la vue et le gabarit (voir la maquette 5.4 de la spec).
- [ ] **Step 4 :** lancer `pytest tests/test_manager.py -v`. Résultat attendu : PASS.
- [ ] **Step 5 :** commit avec le message « Écran manager ».

### Task 7 : Téléchargement protégé des justificatifs

**Files :**
- Create : `tests/test_telechargement.py`
- Modify : `app/routes.py`

**Interfaces :**
- Consumes : `get_demande`, `utilisateur_courant`.
- Produces : `GET /justificatifs/<int:demande_id>`. La route sert le fichier avec `send_from_directory(UPLOAD_FOLDER, chemin, download_name=justificatif_nom)`. Elle renvoie 404 s'il n'y a pas de justificatif, et 403 si l'utilisateur n'est ni l'auteur de la demande ni le manager.

- [ ] **Step 1 : écrire les tests qui échouent :**
  - l'auteur reçoit 200 avec le contenu du PDF ;
  - le manager reçoit 200 ;
  - Bruno reçoit 403 pour le justificatif d'Alice ;
  - sans session, il y a une redirection vers `/` ;
  - une demande sans justificatif renvoie 404.
- [ ] **Step 2 :** lancer `pytest tests/test_telechargement.py -v`. Résultat attendu : FAIL.
- [ ] **Step 3 :** implémenter la route.
- [ ] **Step 4 :** lancer `pytest -v` (toute la suite). Résultat attendu : tout PASS.
- [ ] **Step 5 :** commit avec le message « Téléchargement protégé des justificatifs ».

### Task 8 : README et vérification de bout en bout

**Files :**
- Create : `README.md`

- [ ] **Step 1 :** rédiger le README en français :
  - ce que fait l'appli ;
  - installation (`python -m venv .venv`, activation sous Windows et sous macOS/Linux, `pip install -r requirements.txt`) ;
  - lancement (`flask --app app run --debug`, puis ouvrir http://127.0.0.1:5000) ;
  - lancement des tests (`pytest`) ;
  - les choix de la section 6 de la spec ;
  - l'administrateur, prévu pour la version 2.
- [ ] **Step 2 :** lancer l'appli, puis dérouler ce scénario à la main :
  1. Alice demande des congés payés (une semaine) ;
  2. Alice demande un jour de maladie avec un PDF ;
  3. Marc ouvre le PDF, accepte la première demande et refuse la seconde avec un commentaire ;
  4. Alice voit ses statuts et son solde mis à jour.
  
  Résultat attendu : aucune erreur, et des soldes cohérents.
- [ ] **Step 3 :** lancer `pytest -v`. Résultat attendu : tout PASS.
- [ ] **Step 4 :** commit avec le message « README et vérification finale ».
