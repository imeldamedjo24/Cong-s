# Améliorations : plan d'implémentation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal :** ajouter les jours fériés, les demi-journées, la page « Mon compte », le rôle administrateur, le calendrier d'équipe, des captures dans le README et un guide de mise en ligne.

**Architecture :** on garde l'existant (Flask, sqlite3, Jinja, `regles.py` pur, `demandes.py` pour les données, `routes.py` mince). L'admin et le calendrier ont leurs propres fonctions de données. Pas de nouvelle dépendance.

**Tech Stack :** Python 3.11+, Flask 3, sqlite3, Jinja2, pytest.

**Spec :** `docs/superpowers/specs/2026-12-29-ameliorations-design.md`

## Global Constraints
- Interface entièrement en français, style visuel existant (verre dépoli, champs soulignés, couleurs par type) ; pas de nouvelle dépendance.
- Les 102 tests existants restent verts (adaptés seulement si le comportement change volontairement).
- Comptes de démo : Alice, Bruno (salariés), Marc (manager) inchangés ; **Sophie** `sophie@conges.local` / `sophie2026`, rôle `admin`, soldes 0.
- Mots de passe : 8 caractères minimum pour tout nouveau mot de passe ; toujours hachés.
- Durées et soldes décimaux par pas de 0,5 ; affichage via un seul filtre Jinja `jours` (`2.0 → "2 j"`, `2.5 → "2,5 j"`).
- Ancienne base : `init_db` vérifie toutes les colonnes requises et lève le `RuntimeError` existant (« Base de données d'une ancienne version : supprimez le dossier instance/ puis relancez l'application. »).
- Toute route nouvelle est protégée (`connexion_requise` / `role_requis`).

## Review Focus
1. Période contenant seulement des jours fériés et des week-ends (ex. vendredi 1er mai 2026 → dimanche 3 mai 2026) : refus clair. Tâche 1.
2. Double clic / double décision : toujours un seul débit, même avec 0,5 jour. Tâche 1.
3. Admin qui se désactive ou se retire le rôle admin : refus, aucun changement. Tâche 3.
4. Compte désactivé avec session ouverte : la page suivante le renvoie à la connexion. Tâche 3.
5. Calendrier : mois au format invalide dans l'URL (`?mois=2027-13`) → mois courant, pas de 500. Tâche 4.

---

### Task 1 : Jours fériés et demi-journées
**Files :** `app/regles.py`, `app/schema.sql`, `app/db.py`, `app/demandes.py`, `app/routes.py`, `app/templates/salarie.html`, `app/templates/manager.html`, `app/static/style.css`, `tests/test_regles.py`, `tests/test_demandes.py`, `tests/test_salarie.py`
**Interfaces :**
- `regles.paques(annee: int) -> date` (algorithme de Meeus/Jones/Butcher) ; `regles.jours_feries(annee: int) -> frozenset[date]` (mis en cache) ; `jours_ouvres(debut, fin) -> int` exclut week-ends **et** fériés.
- `regles.verifier_dates(type_, debut, fin, aujourd_hui, debut_apres_midi: bool = False, fin_matin: bool = False) -> float`.
- Schéma : `utilisateurs.solde_conges_payes REAL`, `solde_rtt REAL` ; `demandes.nb_jours REAL`, `debut_apres_midi INTEGER NOT NULL DEFAULT 0`, `fin_matin INTEGER NOT NULL DEFAULT 0`.
- `demandes.creer_demande(..., debut_apres_midi: bool = False, fin_matin: bool = False)` (paramètres nommés ajoutés à la fin).
- Filtre Jinja `jours` dans `routes.py` ; message de solde « Solde insuffisant : il vous reste {jours} disponible(s). » avec la même mise en forme (« 2,5 j »).
- Formulaire salarié : deux cases `debut_apres_midi` et `fin_matin`, libellés « Je commence l'après-midi » et « Je termine à midi ». Liste des demandes : mention « (après-midi) » / « (matin) » à côté de la période si coché.
- Soldes : un rond par jour, un demi-rond (`<i class="demi">`) pour 0,5.
- [ ] Tests (rouges d'abord) : `paques(2026) == date(2026,4,5)`, `paques(2027) == date(2027,3,28)` ; 11 jours fériés 2026 ; 14/07/2027 (mercredi) non compté ; semaine du lundi 3 au vendredi 7 mai 2027 = 4 jours (Ascension jeudi 6 mai 2027) ; période uniquement fériée/week-end refusée ; demi-journée début → 4,5 ; un seul jour + une case → 0,5 ; un seul jour + deux cases → refus ; décision d'une demande de 0,5 j débite 0,5 une seule fois ; formulaire : « 4,5 j » affiché ; ancienne base sans `fin_matin` → RuntimeError.
- [ ] Implémenter, `python3 -m pytest -q` vert, commit « Jours fériés et demi-journées ».

### Task 2 : Mon compte
**Files :** `app/auth.py`, `app/routes.py`, `app/templates/compte.html` (nouveau), `app/templates/base.html`, `tests/test_compte.py` (nouveau)
**Interfaces :** `auth.changer_mot_de_passe(db, utilisateur_id: int, actuel: str, nouveau: str, confirmation: str) -> None` (lève `RegleViolee`, messages de la spec 4.3) ; routes `GET/POST /compte` (`connexion_requise`) ; dans l'en-tête le prénom devient un lien vers `/compte`.
- [ ] Tests : succès puis connexion avec le nouveau mot de passe (et échec avec l'ancien) ; chaque message d'erreur (400, formulaire réaffiché, mots de passe jamais réaffichés) ; sans session → `/connexion` ; manager aussi a accès.
- [ ] Implémenter, tests verts, commit « Page Mon compte ».

### Task 3 : Rôle administrateur
**Files :** `app/schema.sql`, `app/db.py`, `app/auth.py`, `app/admin.py` (nouveau : fonctions de données admin), `app/routes.py`, `app/templates/admin.html`, `app/templates/admin_compte.html` (nouveaux), `tests/test_admin.py` (nouveau)
**Interfaces :**
- Schéma : `role CHECK IN ('salarie','manager','admin')`, `actif INTEGER NOT NULL DEFAULT 1`. Seed Sophie.
- `auth.verifier_identifiants` ignore les comptes inactifs ; `utilisateur_courant()` renvoie None pour un compte inactif (et la session est vidée).
- `admin.lister_comptes(db) -> list[Row]` ; `admin.creer_compte(db, nom, email, role, mot_de_passe, solde_cp: float, solde_rtt: float) -> int` ; `admin.modifier_compte(db, compte_id, admin_id, nom, email, role, solde_cp, solde_rtt, actif: bool, nouveau_mot_de_passe: str = "") -> None` — lèvent `RegleViolee` (e-mail vide/dupliqué normalisé `strip().lower()`, rôle inconnu, nom vide, soldes négatifs ou pas multiples de 0,5, mot de passe < 8, auto-désactivation / auto-changement de rôle).
- Routes `role_requis("admin")` : `GET /admin`, `POST /admin/comptes`, `GET/POST /admin/comptes/<int:id>` (404 si inconnu). Connexion d'un admin et `/` → `/admin`. Titre de page « Gestion des comptes ».
- [ ] Tests : connexion Sophie → /admin ; salarié/manager → 403 sur /admin ; création puis connexion du nouveau compte ; e-mail dupliqué (casse différente) refusé ; modification des soldes visible côté salarié ; réinitialisation du mot de passe ; désactivation → connexion refusée ; session ouverte d'un compte désactivé → redirigée vers /connexion (Review Focus 3, 4 : auto-désactivation et auto-changement de rôle refusés).
- [ ] Implémenter, tests verts, commit « Rôle administrateur ».

### Task 4 : Calendrier de l'équipe et alertes de chevauchement
**Files :** `app/demandes.py`, `app/routes.py`, `app/templates/calendrier.html` (nouveau), `app/templates/manager.html`, `app/static/style.css`, `tests/test_calendrier.py` (nouveau)
**Interfaces :**
- `demandes.absences_entre(db, debut: date, fin: date) -> list[Row]` (demandes `en_attente` ou `acceptee` qui chevauchent, avec nom) ; `demandes.salaries_actifs(db) -> list[Row]` ; `demandes.autres_absents(db, demande) -> list[str]` (noms des autres salariés avec une demande `en_attente`/`acceptee` qui chevauche).
- Route `GET /manager/calendrier?mois=AAAA-MM` (`role_requis("manager")`) ; mois par défaut = mois de `AUJOURD_HUI` ou d'aujourd'hui ; format invalide → mois par défaut. Titre « Calendrier de l'équipe », sous-titre « Janvier 2027 » (mois en français), liens « Mois précédent » / « Mois suivant ».
- Cellules : classes `weekend`, `ferie`, `type-…`, `attente`, `demi-matin`/`demi-apres-midi` ; `title` au survol (« Congés payés, en attente »). Légende des types.
- Écran manager : lien « Voir le calendrier de l'équipe » ; sous chaque demande en attente, `Aussi absent(s) sur cette période : Bruno, …` si non vide.
- [ ] Tests : page 200 pour le manager, 403 salarié ; mois invalide → 200 mois courant ; navigation (lien vers 2027-02 depuis 2027-01, et 2026-12 en arrière) ; absence acceptée et en attente visibles avec les bonnes classes ; 14 juillet marqué `ferie` ; alerte de chevauchement présente / absente.
- [ ] Implémenter, tests verts, commit « Calendrier de l'équipe ».

### Task 5 : README (captures, nouvelles fonctions) et mise en ligne
**Files :** `README.md`, `wsgi.py` (nouveau), `docs/captures/*.png`
- [ ] `wsgi.py` : `from app import create_app` puis `application = create_app()`.
- [ ] README : nouvelles fonctionnalités, compte Sophie, captures (connexion, salarié, manager, calendrier, admin), section « Mettre l'appli en ligne sur PythonAnywhere » pas à pas (compte gratuit, clone, virtualenv, fichier WSGI, variable `SECRET_KEY`, rechargement), note « supprimer instance/ » pour passer de l'ancienne version.
- [ ] Tests verts, commit « README, captures et mise en ligne ».
