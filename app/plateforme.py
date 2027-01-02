"""Base « plateforme » : la liste des entreprises et l'annuaire des e-mails.

L'annuaire dit à quelle entreprise appartient une adresse : c'est lui qui permet de se
connecter avec son seul e-mail, sans choisir son entreprise. Une adresse n'appartient
qu'à une seule entreprise sur tout le site (contrainte UNIQUE)."""
import os
import shutil
import sqlite3
from datetime import datetime, timedelta

from flask import current_app, g
from werkzeug.security import generate_password_hash

from app import db as base
from app.regles import RegleViolee

# Âge à partir duquel un espace jamais activé, sans lien, est considéré comme abandonné.
AGE_SANS_LIEN = timedelta(days=7)

MESSAGE_EMAIL_PRIS = "Cet e-mail est déjà utilisé."
MESSAGE_PLATEFORME_PERDUE = (
    "Le fichier plateforme.db est introuvable alors que des données d'entreprises "
    "existent dans instance/entreprises/ : restaurez-le (ne supprimez pas le dossier).")
MESSAGE_BASE_ABSENTE = (
    "La base de l'entreprise n° {0} est introuvable (instance/entreprises/{0}/conges.db) : "
    "restaurez-la avant de relancer l'application.")

SCHEMA = """
CREATE TABLE IF NOT EXISTS entreprises (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nom TEXT NOT NULL,
    cree_le TEXT NOT NULL,
    actif INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS annuaire (
    email TEXT PRIMARY KEY,            -- en minuscules, sans espaces autour
    entreprise_id INTEGER NOT NULL REFERENCES entreprises(id)
);
-- E-mails partis récemment, pour limiter les envois.
CREATE TABLE IF NOT EXISTS envois (
    destinataire TEXT NOT NULL,        -- en minuscules, sans espaces autour
    moment TEXT NOT NULL,
    categorie TEXT NOT NULL DEFAULT 'public', -- 'public', 'admin' ou 'notification'
    entreprise_id INTEGER                     -- l'entreprise (envois non publics)
);
"""

COLONNES_REQUISES = {
    "entreprises": ["id", "nom", "cree_le", "actif"],
    "annuaire": ["email", "entreprise_id"],
    "envois": ["destinataire", "moment", "categorie", "entreprise_id"],
}


def _normaliser(email: str) -> str:
    return email.strip().lower()


def get_plateforme() -> sqlite3.Connection:
    """Connexion à plateforme.db pour la requête en cours (fermée en fin de requête)."""
    if "plateforme" not in g:
        chemin = os.path.join(current_app.config["DOSSIER_DONNEES"], "plateforme.db")
        g.plateforme = sqlite3.connect(chemin)
        g.plateforme.row_factory = sqlite3.Row
    return g.plateforme


def close_plateforme(erreur=None):
    connexion = g.pop("plateforme", None)
    if connexion is not None:
        connexion.close()


def init_plateforme():
    """Prépare plateforme.db au démarrage, vérifie chaque base d'entreprise, et crée la
    démo si le site n'a encore aucune entreprise."""
    dossier = current_app.config["DOSSIER_DONNEES"]
    # Une seule base conges.db à la racine : c'est l'ancienne version mono-entreprise.
    if os.path.exists(os.path.join(dossier, "conges.db")):
        raise RuntimeError(base.MESSAGE_ANCIENNE_VERSION)
    plateforme = get_plateforme()
    plateforme.executescript(SCHEMA)
    _completer_les_envois(plateforme)
    base.verifier_colonnes(plateforme, COLONNES_REQUISES, base.MESSAGE_ANCIENNE_VERSION)
    ids = [ligne["id"] for ligne in plateforme.execute("SELECT id FROM entreprises")]
    if not ids:
        # Des dossiers d'entreprises sans plateforme : plateforme.db a été perdue ou vient
        # d'ailleurs. On s'arrête plutôt que de recréer une démo par-dessus ces données.
        dossier_entreprises = os.path.join(dossier, "entreprises")
        if os.path.isdir(dossier_entreprises) and os.listdir(dossier_entreprises):
            raise RuntimeError(MESSAGE_PLATEFORME_PERDUE)
        if current_app.config["CREER_DEMO"]:
            _creer_demo()
        return
    for entreprise_id in ids:
        if not os.path.isfile(base.chemin_base(entreprise_id)):
            raise RuntimeError(MESSAGE_BASE_ABSENTE.format(entreprise_id))
        base.utiliser_entreprise(entreprise_id)
        base.init_db()  # base existante : vérifie seulement son schéma


def _completer_les_envois(plateforme) -> None:
    """Base d'une version précédente : ajoute les colonnes manquantes. Les envois déjà
    notés comptent comme publics."""
    colonnes = [c["name"] for c in plateforme.execute("PRAGMA table_info(envois)")]
    with plateforme:
        if "categorie" not in colonnes:
            plateforme.execute(
                "ALTER TABLE envois ADD COLUMN categorie TEXT NOT NULL DEFAULT 'public'")
        if "entreprise_id" not in colonnes:
            plateforme.execute("ALTER TABLE envois ADD COLUMN entreprise_id INTEGER")


def get_entreprise(entreprise_id):
    """La ligne de l'entreprise, ou None si ce numéro n'existe pas."""
    if not base.id_valide(entreprise_id):  # un numéro énorme ferait planter SQLite
        return None
    return get_plateforme().execute(
        "SELECT * FROM entreprises WHERE id = ?", (entreprise_id,)).fetchone()


def entreprise_active(entreprise_id) -> bool:
    entreprise = get_entreprise(entreprise_id)
    return entreprise is not None and bool(entreprise["actif"])


def _reserver_numero(nom: str) -> tuple[int, str]:
    """Enregistre la ligne de l'entreprise et crée son dossier ; renvoie numéro et dossier.

    La ligne est enregistrée avant le dossier : AUTOINCREMENT ne redonne alors jamais un
    numéro dont le dossier était déjà pris, et l'inscription ne reste pas bloquée dessus."""
    plateforme = get_plateforme()
    os.makedirs(os.path.join(current_app.config["DOSSIER_DONNEES"], "entreprises"),
                exist_ok=True)
    while True:
        with plateforme:
            entreprise_id = plateforme.execute(
                "INSERT INTO entreprises (nom, cree_le) VALUES (?, ?)",
                (nom, datetime.now().isoformat(timespec="seconds")),
            ).lastrowid
        dossier = base.dossier_entreprise(entreprise_id)
        try:
            os.mkdir(dossier)  # échoue si le dossier existe : ses fichiers ne sont pas à nous
            return entreprise_id, dossier
        except OSError as erreur:
            with plateforme:
                plateforme.execute("DELETE FROM entreprises WHERE id = ?", (entreprise_id,))
            if not isinstance(erreur, FileExistsError):
                raise
            current_app.logger.warning(
                "Le dossier %s existe déjà : il est laissé tel quel, numéro suivant.", dossier)


def creer_entreprise(nom: str) -> int:
    """Crée l'entreprise, son dossier et sa base (schéma et données de base).

    L'entreprise créée devient l'entreprise courante. Si un dossier occupe déjà un numéro,
    ce numéro est abandonné et le suivant est pris : ce dossier n'est jamais touché. En cas
    d'échec, ce que cet appel a créé est retiré (ligne et dossier)."""
    entreprise_id, dossier = _reserver_numero(nom)
    try:
        os.mkdir(os.path.join(dossier, "uploads"))
        sqlite3.connect(base.chemin_base(entreprise_id)).close()  # seul endroit qui crée la base
        base.utiliser_entreprise(entreprise_id)
        base.init_db()
        with base.get_db() as db:  # les autres paramètres ont des valeurs par défaut
            db.execute("INSERT INTO parametres (id, nom) VALUES (1, ?)", (nom,))
    except Exception:
        supprimer_entreprise(entreprise_id)
        raise
    return entreprise_id


def supprimer_entreprise(entreprise_id: int) -> None:
    """Retire une entreprise créée par creer_entreprise : sa ligne, ses adresses, son dossier.

    Sans ligne pour ce numéro, rien n'est touché : un dossier resté là n'est pas à nous."""
    base.close_db()
    if g.get("entreprise_id") == entreprise_id:  # get_db() ne doit plus la viser
        g.pop("entreprise_id")
    with get_plateforme() as plateforme:
        plateforme.execute("DELETE FROM annuaire WHERE entreprise_id = ?", (entreprise_id,))
        existait = plateforme.execute(
            "DELETE FROM entreprises WHERE id = ?", (entreprise_id,)).rowcount == 1
    if existait:
        shutil.rmtree(base.dossier_entreprise(entreprise_id), ignore_errors=True)


def liberer_inscription_abandonnee(email: str) -> None:
    """Supprime l'espace de cette adresse s'il n'a jamais servi, pour qu'elle redevienne libre.

    Jamais servi : un seul compte, administrateur, sans mot de passe, et dont le lien
    d'activation a expiré. Sans aucun lien, l'espace doit avoir plus de 7 jours : lors d'un
    double envoi du formulaire, le premier administrateur n'en a pas encore.
    Une entreprise désactivée est conservée."""
    entreprise_id = entreprise_de_l_email(email)
    if entreprise_id is None or not entreprise_active(entreprise_id):
        return
    base.utiliser_entreprise(entreprise_id)
    comptes = base.get_db().execute(
        "SELECT role, mot_de_passe_hash, jeton_expire_le FROM utilisateurs LIMIT 2").fetchall()
    if len(comptes) != 1:
        return
    compte = comptes[0]
    if compte["role"] != "admin" or compte["mot_de_passe_hash"] is not None:
        return
    maintenant = datetime.now()
    if compte["jeton_expire_le"] is None:
        limite = (maintenant - AGE_SANS_LIEN).isoformat(timespec="seconds")
        abandonne = get_entreprise(entreprise_id)["cree_le"] < limite
    else:
        abandonne = compte["jeton_expire_le"] <= maintenant.isoformat(timespec="seconds")
    if abandonne:
        supprimer_entreprise(entreprise_id)


def _creer_demo():
    """Entreprise n° 1 « Démo », avec les comptes de démonstration du README.

    Les comptes sont enregistrés en une transaction, puis tout l'annuaire en une autre :
    un arrêt brutal ne laisse pas une démo à moitié inscrite dans l'annuaire."""
    entreprise_id = creer_entreprise("Démo")
    with base.get_db() as db:
        for nom, email, mot_de_passe, role, solde_cp, solde_rtt in base.UTILISATEURS_INITIAUX:
            db.execute(
                "INSERT INTO utilisateurs"
                " (nom, email, mot_de_passe_hash, role, solde_conges_payes, solde_rtt)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (nom, email, generate_password_hash(mot_de_passe) if mot_de_passe else None,
                 role, solde_cp, solde_rtt),
            )
    with get_plateforme() as plateforme:
        plateforme.executemany(
            "INSERT INTO annuaire (email, entreprise_id) VALUES (?, ?)",
            [(_normaliser(ligne[1]), entreprise_id) for ligne in base.UTILISATEURS_INITIAUX],
        )


def entreprise_de_l_email(email: str):
    """Le numéro de l'entreprise de cette adresse, ou None si elle est inconnue."""
    ligne = get_plateforme().execute(
        "SELECT entreprise_id FROM annuaire WHERE email = ?", (_normaliser(email),)
    ).fetchone()
    return ligne["entreprise_id"] if ligne else None


def compter_envois(destinataire: str, depuis: datetime, categorie: str = "public",
                   entreprise_id: int | None = None) -> tuple[int, int]:
    """E-mails partis après `depuis` : le total de cette catégorie, puis ceux vers cette
    adresse.

    'admin' et 'notification' ont un total commun, celui de cette entreprise. Vers une
    adresse, les notifications sont comptées à part des autres e-mails."""
    categories = ("public", "public") if categorie == "public" else ("admin", "notification")
    ligne = get_plateforme().execute(
        "SELECT COALESCE(SUM(categorie IN (?, ?) AND (? IS NULL OR entreprise_id = ?)), 0),"
        " COALESCE(SUM(destinataire = ?"
        " AND (categorie = 'notification') = (? = 'notification')), 0)"
        " FROM envois WHERE moment > ?",
        (*categories, entreprise_id, entreprise_id, _normaliser(destinataire), categorie,
         depuis.isoformat(timespec="seconds")),
    ).fetchone()
    return ligne[0], ligne[1]


def compter_envois_depuis(depuis: datetime) -> int:
    """Nombre d'e-mails partis après `depuis`, toutes catégories et entreprises confondues."""
    return get_plateforme().execute(
        "SELECT COUNT(*) FROM envois WHERE moment > ?",
        (depuis.isoformat(timespec="seconds"),)).fetchone()[0]


def noter_envoi(destinataire: str, moment: datetime, categorie: str = "public",
                entreprise_id: int | None = None) -> None:
    """Enregistre un e-mail parti, et oublie ceux de plus d'un jour (le plafond quotidien
    porte sur les 24 dernières heures : elles restent toujours)."""
    hier = (moment - timedelta(days=1)).isoformat(timespec="seconds")
    with get_plateforme() as plateforme:
        plateforme.execute("DELETE FROM envois WHERE moment < ?", (hier,))
        plateforme.execute(
            "INSERT INTO envois (destinataire, moment, categorie, entreprise_id)"
            " VALUES (?, ?, ?, ?)",
            (_normaliser(destinataire), moment.isoformat(timespec="seconds"), categorie,
             entreprise_id))


def inscrire_email(email: str, entreprise_id: int) -> None:
    """Réserve l'adresse pour cette entreprise ; lève RegleViolee si elle est déjà prise."""
    try:
        with get_plateforme() as plateforme:
            plateforme.execute(
                "INSERT INTO annuaire (email, entreprise_id) VALUES (?, ?)",
                (_normaliser(email), entreprise_id),
            )
    except sqlite3.IntegrityError:
        raise RegleViolee(MESSAGE_EMAIL_PRIS) from None


def retirer_email(email: str, entreprise_id: int) -> None:
    """Libère l'adresse, seulement si elle appartient à cette entreprise."""
    with get_plateforme() as plateforme:
        plateforme.execute("DELETE FROM annuaire WHERE email = ? AND entreprise_id = ?",
                           (_normaliser(email), entreprise_id))
