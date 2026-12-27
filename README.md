# Incognidoc

[![Tests](https://github.com/igokmen0317/incognidoc/actions/workflows/tests.yml/badge.svg)](https://github.com/igokmen0317/incognidoc/actions/workflows/tests.yml)
[![Licence Apache 2.0](https://img.shields.io/badge/licence-Apache_2.0-17594a)](LICENSE)
![Python 3.11 ou plus](https://img.shields.io/badge/python-3.11%2B-3776ab?logo=python&logoColor=white)
![macOS, Windows et Linux](https://img.shields.io/badge/macOS_%7C_Windows_%7C_Linux-5b6662)
![Traitement 100 % local](https://img.shields.io/badge/traitement-100_%25_local-17594a)
[![Modèle OpenAI Privacy Filter](https://img.shields.io/badge/mod%C3%A8le-OpenAI_Privacy_Filter-ffd84d)](https://huggingface.co/openai/privacy-filter)

Retire les données personnelles d'un PDF ou d'un fichier .txt avant de le partager.
Tout se passe sur ton ordinateur : le document n'est envoyé nulle part.

*Redact personal data from PDF and text files, entirely on your own machine, with a before / after preview. The interface is in French.*

![Le même courrier avant et après masquage](docs/apercu.jpg)

- **Détection automatique** des noms, e-mails, téléphones, adresses, dates, liens, numéros de compte et mots de passe, avec un modèle d'IA qui tourne en local.
- **Tes propres mots** : ajoute un nom de projet ou de client, l'aperçu se met à jour.
- **Tu gardes la main** : un clic sur un passage masqué à tort le laisse visible.
- **Suppression réelle** : dans le PDF, le texte sous les rectangles noirs est effacé, ainsi que les métadonnées, les liens et les pièces jointes.

## Installer et lancer

Fonctionne sur macOS (Apple Silicon), Windows et Linux. Il faut environ 4 Go d'espace disque.

**1. Installe [uv](https://docs.astral.sh/uv/getting-started/installation/)**, qui s'occupe de Python et du reste.

macOS et Linux :

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Windows (PowerShell) :

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

**2. Installe l'outil**, dans un nouveau terminal (il faut aussi [git](https://git-scm.com/downloads)) :

```bash
uv tool install --python 3.12 git+https://github.com/igokmen0317/incognidoc
```

**3. Lance-le** :

```bash
incognidoc
```

Le navigateur s'ouvre. La première fois, le modèle (2,8 Go) est téléchargé depuis Hugging Face ; ensuite, l'outil marche sans connexion. `Ctrl+C` dans le terminal pour arrêter.

Mettre à jour : `uv tool upgrade incognidoc`. Désinstaller : `uv tool uninstall incognidoc`.
Le modèle reste dans le cache de Hugging Face (`~/.cache/huggingface/hub/models--openai--privacy-filter`), à supprimer à part.

## Sans interface

```bash
incognidoc document.pdf "nom du projet" "autre mot"
```

Pour laisser visible un texte détecté à tort : `--garder "Lyon"` (répétable).

Le résultat est créé à côté de l'original : `document_masque.pdf`. Toutes les options : `incognidoc --help`.

## Limites à connaître

**Relis toujours le résultat avant de le partager.** Cet outil aide à anonymiser, il ne garantit pas une anonymisation complète.

- Le modèle peut oublier des données, ou en masquer trop. Vérifie surtout les numéros coupés par un retour à la ligne : la fin peut rester visible.
- Le texte contenu dans les images et les scans n'est pas analysé. Une page sans aucun texte est signalée.
- Un mot ajouté est aussi cherché à l'intérieur des autres : « Ali » touche « qualité ».
- Le nom du fichier est conservé : renomme-le s'il contient une donnée personnelle.
- Word, Pages et les autres formats doivent d'abord être exportés en PDF.

## Confidentialité

L'interface n'est accessible que depuis ta machine (`127.0.0.1`) et refuse les requêtes venant d'autres sites. Les copies de travail sont dans un dossier temporaire, effacé à l'arrêt avec `Ctrl+C`. Le seul accès à internet est le téléchargement du modèle.

## Développer

```bash
git clone https://github.com/igokmen0317/incognidoc
cd incognidoc
uv run --extra dev pytest
uv run incognidoc
```

Les tests utilisent un faux modèle et ne téléchargent pas les 2,8 Go. Un bug ou une idée : ouvre une [issue](https://github.com/igokmen0317/incognidoc/issues), sans y joindre de document confidentiel.

## Licence et crédits

Code sous licence [Apache 2.0](LICENSE).

- Modèle : [openai/privacy-filter](https://huggingface.co/openai/privacy-filter), Apache 2.0.
- PDF : [PyMuPDF](https://github.com/pymupdf/PyMuPDF), sous AGPL 3.0 ou licence commerciale. Si tu redistribues l'outil avec PyMuPDF ou en fais un service en ligne, ses conditions s'appliquent.
