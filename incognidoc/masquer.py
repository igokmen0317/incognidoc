"""Détection et masquage des données personnelles."""
import codecs
import re
from pathlib import Path
from typing import NamedTuple

import pymupdf

MODELE = "openai/privacy-filter"
REVISION = "7ffa9a043d54d1be65afb281eddf0ffbe629385b"  # version testée
FICHIERS = ["config.json", "model.safetensors", "tokenizer.json", "tokenizer_config.json"]
FORMATS = (".pdf", ".txt")


class Erreur(Exception):
    """Message destiné à l'utilisateur."""


class Zone(NamedTuple):
    type: str
    texte: str
    debut: int
    fin: int
    page: int | None = None
    rects: tuple = ()
    garde: bool = False  # détecté, mais laissé visible à la demande de l'utilisateur


def telecharger_modele(progression=None):
    """Renvoie le dossier du modèle ; progression(octets, total) suit le premier téléchargement."""
    from huggingface_hub import snapshot_download
    from huggingface_hub.utils import tqdm

    options = {"revision": REVISION, "allow_patterns": FICHIERS}
    try:
        dossier = Path(snapshot_download(MODELE, local_files_only=True, **options))
        if all((dossier / f).exists() for f in FICHIERS):
            return dossier
    except OSError:  # pas encore téléchargé
        pass

    class Barre(tqdm):
        # Hors d'un terminal, tqdm est désactivé et ne compte plus rien : on compte ici.
        def __init__(self, *args, **kwargs):
            self.en_octets, self.recu = kwargs.get("unit") == "B", 0
            super().__init__(*args, **kwargs)

        def update(self, n=1):
            self.recu += n or 0
            if progression and self.en_octets and self.total:
                progression(self.recu, self.total)
            return super().update(n)

    try:
        return Path(snapshot_download(MODELE, tqdm_class=Barre, **options))
    except Exception as e:
        raise Erreur("Le modèle n'a pas pu être téléchargé. Vérifie ta connexion et l'espace disque "
                     f"(3 Go), puis relance. Détail : {e}") from e


def charger_modele(progression=None):
    dossier = telecharger_modele(progression)
    from transformers import pipeline
    return pipeline("token-classification", model=str(dossier),
                    aggregation_strategy="simple", device="cpu")


def motif(mot):
    """Expression qui retrouve le mot, même coupé par un retour à la ligne."""
    return re.compile(r"\s+".join(map(re.escape, mot.split())), re.I)


def trouver(texte, modele, mots):
    """Renvoie les zones (début, fin, type) à masquer."""
    zones = []
    for e in modele(texte) if texte.strip() else []:
        d, f, type_ = e["start"], e["end"], re.sub(r"^[BIES]-", "", e["entity_group"])
        if zones and zones[-1][1:] == (d, type_):  # le modèle coupe parfois un mot en deux
            d = zones.pop()[0]
        zones.append((d, f, type_))
    for mot in filter(str.strip, mots):
        zones += [(m.start(), m.end(), "manuel") for m in motif(mot).finditer(texte)]
    return zones


def cle(texte):
    """Forme commune à « Dupont », « dupont, » et « Dupont. »."""
    return " ".join(texte.split()).strip(" .,;:!?()[]«»\"'").casefold()


def verifier_format(chemin):
    if Path(chemin).suffix.lower() not in FORMATS:
        raise Erreur("Formats acceptés : .pdf et .txt (exporte ton Word ou Pages en PDF).")


def ouvrir_pdf(chemin):
    try:
        doc = pymupdf.open(chemin, filetype="pdf")
    except (pymupdf.FileDataError, pymupdf.EmptyFileError):
        raise Erreur("Ce PDF est illisible ou endommagé.") from None
    if doc.needs_pass:
        doc.close()
        raise Erreur("Ce PDF est protégé par un mot de passe. Enregistre une copie sans mot de passe.")
    return doc


def lire_texte(chemin):
    contenu = Path(chemin).read_bytes()
    utf16 = contenu.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE))
    for encodage in ("utf-16",) if utf16 else ("utf-8-sig", "cp1252"):
        try:
            texte = contenu.decode(encodage)
        except UnicodeDecodeError:
            continue
        if "\0" not in texte:
            return texte
    raise Erreur("Ce fichier texte est illisible. Enregistre-le en UTF-8.")


def masquer(src, dst, modele, mots=(), garder=(), progression=None):
    """Écrit la version masquée dans dst. Renvoie les zones trouvées et les pages sans texte.

    garder : textes détectés par le modèle à laisser visibles. Un mot demandé reste masqué.
    """
    garder = {cle(g) for g in garder}
    verifier_format(src)
    if Path(src).suffix.lower() == ".txt":
        return _masquer_txt(src, dst, modele, mots, garder), []
    return _masquer_pdf(src, dst, modele, mots, garder, progression)


def _masquer_txt(src, dst, modele, mots, garder):
    texte = lire_texte(src)
    car = list(texte)
    zones = [Zone(type_, texte[d:f].strip(), d, f, garde=type_ != "manuel" and cle(texte[d:f]) in garder)
             for d, f, type_ in trouver(texte, modele, mots)]
    for z in zones:
        if z.garde:
            continue
        for i in range(z.debut, z.fin):
            if not car[i].isspace():
                car[i] = "█"
    Path(dst).write_bytes("".join(car).encode())
    return zones


def _masquer_pdf(src, dst, modele, mots, garder, progression):
    zones, sans_texte = [], []
    with ouvrir_pdf(src) as doc:
        doc.bake()  # formulaires et annotations deviennent du contenu normal
        for page in doc:
            if progression:
                progression(page.number + 1, len(doc))
            places, texte, ligne = [], "", None
            for x0, y0, x1, y1, mot, bloc, lig, _ in page.get_text("words", sort=False):
                if texte:
                    texte += " " if ligne == (bloc, lig) else "\n"
                ligne = (bloc, lig)
                places.append((len(texte), len(texte) + len(mot), (x0, y0, x1, y1), mot))
                texte += mot
            if not places:
                sans_texte.append(page.number + 1)
                continue
            for d, f, type_ in trouver(texte, modele, mots):
                touches = [p for p in places if p[0] < f and p[1] > d]
                extrait = " ".join(p[3] for p in touches)
                garde = type_ != "manuel" and cle(extrait) in garder
                zones.append(Zone(type_, extrait, d, f, page.number, tuple(p[2] for p in touches), garde))
                if garde:
                    continue
                for _, _, (x0, y0, x1, y1), _ in touches:
                    marge = (y1 - y0) * 0.15  # évite de mordre sur les lignes voisines
                    page.add_redact_annot((x0 + 0.5, y0 + marge, x1 - 0.5, y1 - marge), fill=(0, 0, 0))
            page.apply_redactions()  # supprime vraiment le texte sous le noir
        doc.set_toc([])
        doc.scrub(hidden_text=False)  # métadonnées, liens, pièces jointes
        doc.save(dst, garbage=4, deflate=True)
    return zones, sans_texte
