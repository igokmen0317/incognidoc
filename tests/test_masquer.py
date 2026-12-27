"""Tests sans le vrai modèle : un faux repère le nom et l'e-mail."""
import http.client
import json
import re
import threading

import pymupdf
import pytest

from masquer_documents import interface, masquer as module
from masquer_documents.masquer import Erreur, lire_texte, masquer

TEXTE = "Marie Lefevre, marie@example.com\nLe projet Orion avance.\n"


def faux_modele(texte):
    motifs = {"private_person": "Marie Lefevre", "private_email": r"\S+@\S+"}
    return [{"start": m.start(), "end": m.end(), "entity_group": type_}
            for type_, motif in motifs.items() for m in re.finditer(motif, texte)]


@pytest.fixture
def pdf(tmp_path):
    doc = pymupdf.open()
    doc.new_page().insert_text((60, 80), TEXTE.splitlines(), fontsize=14)
    page = doc.new_page()
    page.insert_text((60, 80), "Orion et Marie Lefevre")
    page.set_rotation(90)
    doc.new_page()
    doc.set_metadata({"author": "Marie Lefevre"})
    doc.save(tmp_path / "a.pdf")
    return tmp_path / "a.pdf"


def test_pdf_texte_supprime(pdf, tmp_path):
    zones, sans_texte = masquer(pdf, tmp_path / "b.pdf", faux_modele, ["projet orion", " "])
    with pymupdf.open(tmp_path / "b.pdf") as doc:
        texte = "".join(p.get_text() for p in doc)
        assert not doc.metadata["author"]
    assert not re.search("Marie|Lefevre|@|projet", texte)
    assert "avance." in texte and texte.count("Orion") == 1
    assert sans_texte == [3]
    assert [z.type for z in zones].count("manuel") == 1
    assert b"Lefevre" not in (tmp_path / "b.pdf").read_bytes()


def test_txt(tmp_path):
    (tmp_path / "a.txt").write_bytes(TEXTE.encode())
    masquer(tmp_path / "a.txt", tmp_path / "b.txt", faux_modele, ["ORION"])
    assert (tmp_path / "b.txt").read_text(encoding="utf-8") == (
        "█████ ███████, █████████████████\nLe projet █████ avance.\n")


def test_garder_visible(pdf, tmp_path):
    zones, _ = masquer(pdf, tmp_path / "b.pdf", faux_modele, ["marie@example.com"],
                       garder=["marie lefevre", "marie@example.com"])
    with pymupdf.open(tmp_path / "b.pdf") as doc:
        texte = "".join(p.get_text() for p in doc)
    assert texte.count("Marie Lefevre") == 2
    assert "@" not in texte  # un mot demandé l'emporte
    assert interface.regrouper(zones)[0] == {
        "cle": "marie lefevre", "texte": "Marie Lefevre", "type": "private_person", "nombre": 2, "garde": True}

    (tmp_path / "a.txt").write_text(TEXTE)
    masquer(tmp_path / "a.txt", tmp_path / "b.txt", faux_modele, garder=["Marie Lefevre."])
    assert (tmp_path / "b.txt").read_text(encoding="utf-8").startswith("Marie Lefevre, ███")


def test_surlignage_page_pivotee(pdf, tmp_path):
    zones, _ = masquer(pdf, tmp_path / "b.pdf", faux_modele)
    with pymupdf.open(pdf) as doc:
        rects = [z["rect"] for z in interface.surlignages(doc[1], zones)]
    # Texte en haut à gauche avant rotation, donc en haut à droite et vertical ensuite.
    assert rects and all(x > 0.8 and y < 0.5 and h > w * 0.5 for x, y, w, h in rects)


def test_mot_coupe_en_deux_est_recolle(tmp_path):
    (tmp_path / "a.txt").write_text("Lefevre")
    modele = lambda t: [{"start": 0, "end": 5, "entity_group": "p"}, {"start": 5, "end": 7, "entity_group": "p"}]
    zones, _ = masquer(tmp_path / "a.txt", tmp_path / "b.txt", modele)
    assert [z.texte for z in zones] == ["Lefevre"]


@pytest.mark.parametrize("encodage", ["utf-8", "utf-8-sig", "cp1252", "utf-16"])
def test_encodages(tmp_path, encodage):
    (tmp_path / "a.txt").write_bytes("Été à Orléans".encode(encodage))
    assert lire_texte(tmp_path / "a.txt") == "Été à Orléans"


def test_utf16_sans_bom_refuse(tmp_path):
    (tmp_path / "a.txt").write_bytes("Marie".encode("utf-16-le"))
    with pytest.raises(Erreur):
        lire_texte(tmp_path / "a.txt")


def test_pdf_refuses(pdf, tmp_path):
    (tmp_path / "faux.pdf").write_text("pas un pdf")
    (tmp_path / "vide.pdf").write_bytes(b"")
    with pymupdf.open(pdf) as doc:
        doc.save(tmp_path / "code.pdf", encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="x", owner_pw="y")
    for nom in ("faux.pdf", "vide.pdf", "code.pdf", "a.docx"):
        with pytest.raises(Erreur):
            masquer(tmp_path / nom, tmp_path / "b.pdf", faux_modele)


@pytest.fixture
def requete(tmp_path):
    modele = interface.Modele(lambda progression: faux_modele)
    modele.fil.join()
    serveur = interface.ouvrir_serveur(18765, interface.creer_handler(modele, tmp_path))
    threading.Thread(target=serveur.serve_forever, daemon=True).start()

    def envoyer(methode, url, corps=None, **entetes):
        c = http.client.HTTPConnection("127.0.0.1", serveur.server_address[1], timeout=20)
        c.request(methode, url, corps, {k.replace("_", "-"): v for k, v in entetes.items()})
        r = c.getresponse()
        contenu = r.read()
        c.close()
        return r.status, contenu

    yield envoyer
    serveur.shutdown()
    serveur.server_close()


def test_interface(requete, pdf):
    assert requete("GET", "/")[0] == 200
    assert requete("GET", "/exemple")[1].startswith(b"%PDF")
    code, corps = requete("POST", "/ouvrir", pdf.read_bytes(), X_Masquer="1", X_Nom="%C3%A9t%C3%A9.pdf")
    doc = json.loads(corps)
    assert code == 200 and doc["nom"] == "été.pdf" and len(doc["pages"]) == 3
    demande = json.dumps({"id": doc["id"], "mots": ["orion", "absent"]})
    assert json.loads(requete("POST", "/mots", demande, X_Masquer="1")[1])["mots"] == [["orion", 2], ["absent", 0]]
    for cote in ("avant", "apres"):
        assert requete("GET", f"/image?id={doc['id']}&cote={cote}&page=0")[1].startswith(b"\x89PNG")
    masque = requete("GET", f"/telecharger?id={doc['id']}")[1]
    with pymupdf.open(stream=masque) as resultat:
        assert "Orion" not in resultat[0].get_text()


def test_interface_refuse_les_autres_sites(requete):
    assert requete("GET", "/", Host="exemple.com")[0] == 403
    assert requete("POST", "/mots", "{}")[0] == 403
    assert requete("GET", "/telecharger?id=inconnu")[0] == 400


def test_port_occupe():
    a = interface.ouvrir_serveur(18900, None)
    b = interface.ouvrir_serveur(18900, None)
    assert a.server_address != b.server_address
    a.server_close()
    b.server_close()


def test_erreur_de_chargement_visible():
    def echoue(progression):
        progression(1, 10)
        raise Erreur("pas de réseau")
    modele = interface.Modele(echoue)
    modele.fil.join()
    assert modele.etat == {"modele": "erreur", "erreur": "pas de réseau"}


@pytest.mark.parametrize("terminal", [True, False])
def test_progression_du_telechargement(monkeypatch, tmp_path, terminal):
    hub = pytest.importorskip("huggingface_hub")

    def telechargement(*args, local_files_only=False, tqdm_class=None, **kwargs):
        if local_files_only:
            raise FileNotFoundError
        barre = tqdm_class(total=0, unit="B", disable=not terminal)
        barre.total += 10
        barre.update(4)
        barre.update(6)
        tqdm_class(total=2, disable=not terminal).update(1)  # nombre de fichiers : ignoré
        return str(tmp_path)

    monkeypatch.setattr(hub, "snapshot_download", telechargement)
    suivi = []
    assert module.telecharger_modele(lambda *a: suivi.append(a)) == tmp_path
    assert suivi == [(4, 10), (10, 10)]
