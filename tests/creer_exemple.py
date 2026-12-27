"""Recrée masquer_documents/exemple.pdf (personnes et coordonnées fictives)."""
from pathlib import Path

import pymupdf

HTML = """
<p><b>Camille Moreau</b><br>14 rue des Tilleuls, 69003 Lyon<br>06 39 98 12 34<br>camille.moreau@example.com</p>
<p style="text-align:right">Lyon, le 12 mars 2026</p>
<p><b>Objet : résiliation de mon abonnement</b></p>
<p>Madame, Monsieur,</p>
<p>Je souhaite mettre fin à mon abonnement Horizon, souscrit le 4 septembre 2023 dans votre agence
de Villeurbanne. Mon conseiller, Karim Benali, m'a confirmé par téléphone que la résiliation serait
effective sous trente jours.</p>
<p>Merci de m'envoyer une confirmation écrite par e-mail et de rembourser le trop-perçu sur ce compte :<br>
FR76 3000 6000 0112 3456 7890 189</p>
<p>Le dossier Horizon porte la référence interne « Projet Boréal ».</p>
<p>Cordialement,<br>Camille Moreau</p>
"""
doc = pymupdf.open()
page = doc.new_page()
page.insert_htmlbox(pymupdf.Rect(70, 70, 525, 780), HTML, css="* {font-family: sans-serif; font-size: 12px; line-height: 1.5}")
doc.subset_fonts()
doc.save(Path(__file__).parent.parent / "masquer_documents" / "exemple.pdf", garbage=4, deflate=True)
