"""Interface locale avant / après.

Le serveur n'écoute que sur cette machine. Les documents restent dans un dossier
temporaire, effacé à l'arrêt.
"""
import json
import os
import secrets
import sys
import tempfile
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlsplit

import pymupdf

from .masquer import Erreur, charger_modele, cle, lire_texte, masquer, motif, ouvrir_pdf, verifier_format

PAGE = Path(__file__).with_name("interface.html")
EXEMPLE = Path(__file__).with_name("exemple.pdf")
TAILLE_MAX = 100 * 1024 * 1024

verrou = threading.Lock()  # ni PyMuPDF ni le modèle ne se partagent entre threads
documents = {}


class Modele:
    """Charge le modèle en arrière-plan pour que l'interface s'ouvre tout de suite."""

    def __init__(self, charger=charger_modele):
        self.pret = None
        self.etat = {"modele": "chargement"}
        self.fil = threading.Thread(target=self._charger, args=(charger,), daemon=True)
        self.fil.start()

    def _charger(self, charger):
        try:
            self.pret = charger(self._progression)
            self.etat = {"modele": "pret"}
            print("Modèle prêt.", flush=True)
        except Exception as e:
            self.etat = {"modele": "erreur", "erreur": str(e)}
            print(f"Erreur : {e}", file=sys.stderr)

    def _progression(self, recu, total):
        recu = max(recu, self.etat.get("recu", 0))
        self.etat = ({"modele": "telechargement", "recu": recu, "total": total}
                     if recu < total else {"modele": "chargement"})

    def page(self, numero, total):
        self.etat = {"modele": "pret", "page": numero, "pages": total}

    def __call__(self, texte):
        if self.pret is None:
            raise Erreur("Le modèle n'est pas encore prêt.")
        return self.pret(texte)


class Document:
    def __init__(self, nom, contenu, dossier, modele):
        self.nom = Path(nom.replace("\\", "/")).name
        self.ext = Path(self.nom).suffix.lower()
        verifier_format(self.nom)
        self.id = secrets.token_urlsafe(16)
        self.src = dossier / f"{self.id}{self.ext}"
        self.dst = dossier / f"{self.id}_masque{self.ext}"
        self.src.write_bytes(contenu)
        self.analyses = {}  # texte -> entités : ajouter un mot ne relance pas le modèle
        self.modele = modele

    def _analyser(self, texte):
        if texte not in self.analyses:
            self.analyses[texte] = self.modele(texte)
        return self.analyses[texte]

    def masquer(self, mots, garder=()):
        reponse = {"id": self.id, "nom": self.nom, "ext": self.ext}
        zones, reponse["sans_texte"] = masquer(
            self.src, self.dst, self._analyser, mots, garder, self.modele.page)
        if self.ext == ".pdf":
            with ouvrir_pdf(self.src) as pdf:
                reponse["pages"] = [{"taille": [p.rect.width, p.rect.height],
                                     "zones": surlignages(p, zones)} for p in pdf]
        if self.ext == ".txt":
            reponse["segments"] = segments(lire_texte(self.src), zones)
            reponse["apres"] = self.dst.read_text(encoding="utf-8")
        reponse["trouves"] = regrouper(zones)
        reponse["mots"] = [[m, sum(len(motif(m).findall(t)) for t in self.analyses)] for m in mots]
        return reponse

    def image(self, cote, numero):
        with ouvrir_pdf(self.src if cote == "avant" else self.dst) as pdf:
            return pdf[numero].get_pixmap(dpi=130).tobytes("png")


def regrouper(zones):
    """Une ligne par information détectée, avec son nombre d'apparitions."""
    groupes = {}
    for z in zones:
        if z.type != "manuel":
            g = groupes.setdefault(cle(z.texte), {"cle": cle(z.texte), "texte": z.texte.strip(" .,;:"),
                                                  "type": z.type, "nombre": 0, "garde": z.garde})
            g["nombre"] += 1
    return list(groupes.values())


def surligner(z):
    return {"cle": None if z.type == "manuel" else cle(z.texte), "garde": z.garde}


def surlignages(page, zones):
    """Rectangles à surligner, en fractions de la page telle qu'elle est affichée."""
    l, h = page.rect.width, page.rect.height
    resultat = []
    for z in zones:
        for rect in z.rects if z.page == page.number else ():
            r = (pymupdf.Rect(rect) * page.rotation_matrix).normalize()
            resultat.append({**surligner(z), "rect": [r.x0 / l, r.y0 / h, r.width / l, r.height / h]})
    return resultat


def segments(texte, zones):
    """Découpe le texte en [morceau, surlignage ou None]."""
    types = [None] * len(texte)
    for z in sorted(zones, key=lambda z: not z.garde):  # ce qui est masqué passe devant
        types[z.debut:z.fin] = [surligner(z)] * (z.fin - z.debut)
    morceaux, debut = [], 0
    for i in range(1, len(texte) + 1):
        if i == len(texte) or types[i] != types[debut]:
            morceaux.append([texte[debut:i], types[debut]])
            debut = i
    return morceaux


def creer_handler(modele, dossier):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def envoyer(self, corps, type_="application/json", code=200, **entetes):
            if not isinstance(corps, bytes):
                corps = json.dumps(corps, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", type_)
            self.send_header("Content-Length", str(len(corps)))
            self.send_header("Cache-Control", "no-store")
            for nom, valeur in entetes.items():
                self.send_header(nom.replace("_", "-"), valeur)
            self.end_headers()
            self.wfile.write(corps)

        def traiter(self, action):
            # Un autre site ouvert dans le navigateur ne doit pas pouvoir parler au serveur.
            port = self.server.server_address[1]
            if self.headers.get("Host") not in (f"127.0.0.1:{port}", f"localhost:{port}"):
                return self.envoyer({"erreur": "Accès refusé."}, code=403)
            try:
                action()
            except Erreur as e:
                self.envoyer({"erreur": str(e)}, code=400)
            except (BrokenPipeError, ConnectionResetError):
                pass
            except Exception as e:
                print(f"Erreur : {type(e).__name__}: {e}", file=sys.stderr)
                self.envoyer({"erreur": f"Erreur inattendue : {e}"}, code=500)

        def do_GET(self):
            self.traiter(self.get)

        def do_POST(self):
            self.traiter(self.post)

        def document(self, id_):
            if id_ not in documents:
                raise Erreur("Document introuvable, rouvre le fichier.")
            return documents[id_]

        def get(self):
            url = urlsplit(self.path)
            q = {k: v[0] for k, v in parse_qs(url.query).items()}
            if url.path == "/":
                self.envoyer(PAGE.read_bytes(), "text/html; charset=utf-8")
            elif url.path == "/etat":
                self.envoyer(modele.etat)
            elif url.path == "/exemple":
                self.envoyer(EXEMPLE.read_bytes(), "application/pdf")
            elif url.path == "/image":
                doc = self.document(q.get("id"))
                with verrou:
                    png = doc.image(q["cote"], int(q["page"]))
                self.envoyer(png, "image/png")
            elif url.path == "/telecharger":
                doc = self.document(q.get("id"))
                with verrou:
                    contenu = doc.dst.read_bytes()
                nom = quote(f"{Path(doc.nom).stem}_masque{doc.ext}")
                self.envoyer(contenu, "application/octet-stream",
                             Content_Disposition=f"attachment; filename*=UTF-8''{nom}")
            else:
                self.envoyer({"erreur": "Page inconnue."}, code=404)

        def post(self):
            if self.headers.get("X-Masquer") != "1":
                return self.envoyer({"erreur": "Accès refusé."}, code=403)
            taille = int(self.headers.get("Content-Length", 0))
            if taille > TAILLE_MAX:
                self.close_connection = True
                raise Erreur("Fichier trop volumineux (100 Mo maximum).")
            corps = self.rfile.read(taille)
            if self.path == "/ouvrir":
                mots = json.loads(unquote(self.headers.get("X-Mots", "%5B%5D")))
                doc = Document(unquote(self.headers.get("X-Nom", "")), corps, dossier, modele)
                with verrou:
                    reponse = doc.masquer(mots)
                documents[doc.id] = doc
            elif self.path == "/mots":
                demande = json.loads(corps)
                doc = self.document(demande["id"])
                with verrou:
                    reponse = doc.masquer(demande["mots"], demande.get("garder", []))
            else:
                return self.envoyer({"erreur": "Page inconnue."}, code=404)
            self.envoyer(reponse)

    return Handler


class Serveur(ThreadingHTTPServer):
    daemon_threads = True
    # Sous Windows, cette option laisserait deux programmes prendre le même port.
    allow_reuse_address = os.name != "nt"


def ouvrir_serveur(port, handler):
    """Prend le port demandé, ou l'un des suivants s'il est occupé."""
    for p in range(port, port + 20):
        try:
            return Serveur(("127.0.0.1", p), handler)
        except OSError:
            continue
    raise SystemExit(f"Aucun port libre entre {port} et {port + 19}. Essaie avec --port.")


def lancer(port=8765, navigateur=True):
    with tempfile.TemporaryDirectory(prefix="incognidoc_") as dossier:
        serveur = ouvrir_serveur(port, creer_handler(Modele(), Path(dossier)))
        adresse = f"http://127.0.0.1:{serveur.server_address[1]}"
        print(f"Interface : {adresse}  (Ctrl+C pour arrêter)", flush=True)
        if navigateur:
            webbrowser.open(adresse)
        try:
            serveur.serve_forever()
        except KeyboardInterrupt:
            print("\nArrêt, fichiers temporaires effacés.")
