"""Commande `incognidoc` : l'interface sans argument, le terminal avec un fichier."""
import argparse
import sys
from pathlib import Path


def main():
    for flux in (sys.stdout, sys.stderr):
        flux.reconfigure(errors="replace")  # terminaux Windows sans Unicode
    p = argparse.ArgumentParser(
        prog="incognidoc",
        description="Masque les données personnelles d'un PDF ou d'un .txt, sur ton ordinateur. "
                    "Sans fichier, ouvre l'interface avant / après dans le navigateur.")
    p.add_argument("fichier", nargs="?", help="PDF ou .txt à masquer directement dans le terminal")
    p.add_argument("mots", nargs="*", help="mots ou expressions à masquer en plus")
    p.add_argument("--garder", action="append", default=[], metavar="TEXTE",
                   help="texte détecté à laisser visible (option répétable)")
    p.add_argument("--port", type=int, default=8765, help="port de l'interface (8765 par défaut)")
    p.add_argument("--sans-navigateur", action="store_true", help="ne pas ouvrir le navigateur")
    args = p.parse_args()

    if not args.fichier:
        from .interface import lancer
        return lancer(args.port, not args.sans_navigateur)

    from .masquer import Erreur, charger_modele, masquer, verifier_format
    src = Path(args.fichier).expanduser()
    try:
        verifier_format(src)
        if not src.is_file():
            raise Erreur(f"Fichier introuvable : {src}")
        dst = src.with_name(f"{src.stem}_masque{src.suffix}")
        zones, sans_texte = masquer(src, dst, charger_modele(), args.mots, args.garder)
    except Erreur as e:
        sys.exit(str(e))
    for z in zones:
        page = "" if z.page is None else f"page {z.page + 1} "
        print(f"{page}[{z.type}] {z.texte}{'  (gardé visible)' if z.garde else ''}")
    for n in sans_texte:
        print(f"ATTENTION page {n} : aucun texte (scan ?), RIEN n'est masqué.")
    print(f"Fichier créé : {dst}\nRelis-le avant de le partager.")


if __name__ == "__main__":
    main()
