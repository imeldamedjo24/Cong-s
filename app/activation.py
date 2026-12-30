"""Activation d'un compte par lien à usage unique : l'employé choisit son mot de passe."""
import hashlib
import secrets
from datetime import datetime, timedelta

from werkzeug.security import generate_password_hash

from app.auth import verifier_nouveau_mot_de_passe
from app.regles import RegleViolee

VALIDITE_INVITATION = timedelta(days=7)
VALIDITE_REINITIALISATION = timedelta(hours=1)
MESSAGE_LIEN_INVALIDE = (
    "Ce lien n'est plus valide. Utilisez « Mot de passe oublié ? » "
    "ou demandez-en un nouveau à votre administrateur.")


def _empreinte(jeton: str) -> str:
    return hashlib.sha256(jeton.encode()).hexdigest()


def _iso(moment: datetime) -> str:
    return moment.isoformat(timespec="seconds")


def generer_lien_activation(db, compte_id: int, maintenant: datetime | None = None,
                            duree: timedelta = VALIDITE_INVITATION) -> str:
    """Renvoie un nouveau jeton, qui remplace le précédent. La base n'en garde que l'empreinte."""
    jeton = secrets.token_urlsafe(32)
    expire_le = (maintenant or datetime.now()) + duree
    with db:
        db.execute(
            "UPDATE utilisateurs SET jeton_activation = ?, jeton_expire_le = ? WHERE id = ?",
            (_empreinte(jeton), _iso(expire_le), compte_id),
        )
    return jeton


def annuler_lien(db, jeton: str) -> None:
    """Rend ce jeton inutilisable ; un jeton plus récent du même compte est conservé."""
    with db:
        db.execute(
            "UPDATE utilisateurs SET jeton_activation = NULL, jeton_expire_le = NULL"
            " WHERE jeton_activation = ?",
            (_empreinte(jeton),),
        )


def compte_pour_jeton(db, jeton: str, maintenant: datetime | None = None):
    """Le compte actif auquel le jeton, non expiré, donne accès ; sinon None."""
    return db.execute(
        "SELECT * FROM utilisateurs"
        " WHERE jeton_activation = ? AND jeton_expire_le > ? AND actif = 1",
        (_empreinte(jeton), _iso(maintenant or datetime.now())),
    ).fetchone()


def activer(db, jeton: str, nouveau: str, confirmation: str,
            maintenant: datetime | None = None) -> None:
    """Enregistre le mot de passe choisi et consomme le jeton ; lève RegleViolee."""
    compte = compte_pour_jeton(db, jeton, maintenant)
    if compte is None:
        raise RegleViolee(MESSAGE_LIEN_INVALIDE)
    verifier_nouveau_mot_de_passe(nouveau, confirmation)
    with db:
        # La condition sur le jeton empêche deux envois simultanés de l'utiliser deux fois.
        curseur = db.execute(
            "UPDATE utilisateurs SET mot_de_passe_hash = ?,"
            " jeton_activation = NULL, jeton_expire_le = NULL"
            " WHERE id = ? AND jeton_activation = ?",
            (generate_password_hash(nouveau), compte["id"], _empreinte(jeton)),
        )
    if curseur.rowcount == 0:
        raise RegleViolee(MESSAGE_LIEN_INVALIDE)
