"""Contrôle et enregistrement des pièces justificatives."""
import os
import uuid

from werkzeug.utils import secure_filename

from app.regles import RegleViolee

TAILLE_MAX = 5 * 1024 * 1024
SIGNATURES = {
    ".pdf": b"%PDF",
    ".jpg": b"\xff\xd8\xff",
    ".jpeg": b"\xff\xd8\xff",
    ".png": b"\x89PNG\r\n\x1a\n",
}


def verifier_fichier(nom: str, contenu: bytes) -> str:
    """Renvoie l'extension en minuscules, ou lève RegleViolee."""
    if not nom or not contenu:
        raise RegleViolee("Une pièce justificative est obligatoire pour ce type de congé.")
    extension = os.path.splitext(nom)[1].lower()
    signature = SIGNATURES.get(extension)
    if signature is None or not contenu.startswith(signature):
        raise RegleViolee("Format accepté : PDF, JPG ou PNG.")
    if len(contenu) > TAILLE_MAX:
        raise RegleViolee("Le fichier dépasse 5 Mo.")
    return extension


def enregistrer(dossier: str, nom: str, contenu: bytes) -> tuple[str, str]:
    """Écrit le fichier sous un nom aléatoire ; renvoie (nom_sur_disque, nom_origine)."""
    extension = verifier_fichier(nom, contenu)
    nom_sur_disque = uuid.uuid4().hex + extension
    nom_origine = secure_filename(nom) or "justificatif" + extension
    os.makedirs(dossier, exist_ok=True)
    with open(os.path.join(dossier, nom_sur_disque), "wb") as f:
        f.write(contenu)
    return nom_sur_disque, nom_origine
