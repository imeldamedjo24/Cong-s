import os
import re

import pytest

from app.justificatifs import TAILLE_MAX, enregistrer, verifier_fichier
from app.regles import RegleViolee

PDF = b"%PDF-1.4 contenu"
PNG = b"\x89PNG\r\n\x1a\n contenu"


def test_pdf_valide():
    assert verifier_fichier("a.pdf", PDF) == ".pdf"


def test_png_valide():
    assert verifier_fichier("photo.PNG", PNG) == ".png"


def test_faux_pdf_refuse():
    with pytest.raises(RegleViolee, match="Format accepté : PDF, JPG ou PNG."):
        verifier_fichier("faux.pdf", b"MZ...")


def test_extension_interdite():
    with pytest.raises(RegleViolee, match="Format accepté"):
        verifier_fichier("a.exe", PDF)


def test_fichier_vide_refuse():
    with pytest.raises(RegleViolee, match="obligatoire"):
        verifier_fichier("a.pdf", b"")


def test_nom_absent_refuse():
    with pytest.raises(RegleViolee, match="obligatoire"):
        verifier_fichier("", PDF)


def test_fichier_trop_gros():
    contenu = PDF + b"0" * (TAILLE_MAX + 1 - len(PDF))
    assert len(contenu) == TAILLE_MAX + 1
    with pytest.raises(RegleViolee, match="dépasse 5 Mo"):
        verifier_fichier("a.pdf", contenu)


def test_enregistrer_nom_aleatoire(tmp_path):
    sur_disque, origine = enregistrer(str(tmp_path), "../../x.pdf", PDF)
    assert re.fullmatch(r"[0-9a-f]{32}\.pdf", sur_disque)
    assert origine == "x.pdf"
    assert os.listdir(tmp_path) == [sur_disque]
    assert (tmp_path / sur_disque).read_bytes() == PDF
