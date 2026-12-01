import os
import io
import re
import json
import unicodedata
import urllib.request
import xml.etree.ElementTree as ET

from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit
from PIL import Image, ImageOps


RSS_URL = os.environ.get("PATREON_RSS_URL", "")
CATALOGUE = Path("data/catalogue_public.json")
SORTIE = Path("catalogue-images.json")
DOSSIER = Path("images/patreon")
SITE = "https://wyndorfff.github.io/"

NS = {
    "itunes": "http://www.itunes.com/dtds/podcast-1.0.dtd",
    "media": "http://search.yahoo.com/mrss/"
}


def normaliser(texte):
    texte = unicodedata.normalize("NFKD", texte)
    texte = "".join(
        c for c in texte
        if not unicodedata.combining(c)
    )
    return " ".join(texte.casefold().split())


def lire_url(url, limite):
    if urlsplit(url).scheme != "https":
        raise ValueError("Adresse incompatible")

    requete = urllib.request.Request(
        url,
        headers={
            "User-Agent": "PremierVisionnement/1.0"
        }
    )

    with urllib.request.urlopen(
        requete, timeout=30
    ) as reponse:
        contenu = reponse.read(limite + 1)

    if len(contenu) > limite:
        raise ValueError("Fichier trop volumineux")

    return contenu


def identifiant_publication(url):
    try:
        adresse = urlsplit(url)

        if adresse.hostname not in (
            "patreon.com", "www.patreon.com"
        ):
            return ""

        resultat = re.search(
            r"/posts/(?:[^/]*-)?(\d+)/?$",
            adresse.path
        )

        return resultat.group(1) if resultat else ""

    except Exception:
        return ""


def adresse_image(item):
    image = item.find("itunes:image", NS)

    if image is not None:
        adresse = image.get("href", "")
        if adresse:
            return adresse

    image = item.find("media:thumbnail", NS)

    if image is not None:
        return image.get("url", "")

    return ""


def enregistrer_image(url, destination):
    contenu = lire_url(url, 20 * 1024 * 1024)

    with Image.open(io.BytesIO(contenu)) as image:
        image = ImageOps.exif_transpose(image)

        if min(image.size) < 200:
            raise ValueError("Resolution insuffisante")

        image = image.convert("RGB")

        temporaire = destination.with_suffix(".tmp")

        image.save(
            temporaire,
            format="JPEG",
            quality=92
        )

        temporaire.replace(destination)


if not RSS_URL:
    raise SystemExit("Secret RSS absent")

try:
    racine = ET.fromstring(
        lire_url(RSS_URL, 50 * 1024 * 1024)
    )
except Exception as erreur:
    raise SystemExit(
        "Lecture RSS impossible : "
        + type(erreur).__name__
    )

canal = racine.find("channel")

if canal is None:
    raise SystemExit("Flux RSS non reconnu")

logo = adresse_image(canal)
publications = []

for item in canal.findall("item"):
    titre = item.findtext("title", "")
    image = adresse_image(item)

    if not image or image == logo:
        continue

    pid = identifiant_publication(
        item.findtext("link", "")
    )

    if not pid:
        pid = identifiant_publication(
            item.findtext("guid", "")
        )

    publications.append({
        "titre": normaliser(titre),
        "id": pid,
        "image": image
    })


with CATALOGUE.open(encoding="utf-8") as fichier:
    catalogue = json.load(fichier)

episodes = catalogue["episodes"]

titres_catalogue = Counter(
    normaliser(e.get("titre", ""))
    for e in episodes
)

DOSSIER.mkdir(parents=True, exist_ok=True)

statistiques = Counter()

for episode in episodes:

    # Ne jamais remplacer une image existante.
    if episode.get("image"):
        statistiques["images_protegees"] += 1
        continue

    eid = str(episode.get("id", ""))

    if not re.fullmatch(r"[A-Za-z0-9_-]+", eid):
        statistiques["identifiants_invalides"] += 1
        continue

    destination = DOSSIER / (eid + ".jpg")

    # Reutiliser une image deja enregistree.
    if destination.is_file():
        episode["image"] = SITE + destination.as_posix()
        statistiques["images_reutilisees"] += 1
        continue

    liens = episode.get("patreon") or []

    if not isinstance(liens, list) or not liens:
        continue

    ids_patreon = {
        str(p.get("id"))
        for p in liens
        if isinstance(p, dict)
        and p.get("id")
        and not p.get("uncut")
    }

    correspondances = [
        p for p in publications
        if p["id"] and p["id"] in ids_patreon
    ]

    # Sinon, utiliser uniquement un titre exact
    # et non ambigu.
    if not correspondances:
        titre = normaliser(
            episode.get("titre", "")
        )

        if titre and titres_catalogue[titre] == 1:
            correspondances = [
                p for p in publications
                if p["titre"] == titre
            ]

            if any(
                p["id"]
                and p["id"] not in ids_patreon
                for p in correspondances
            ):
                correspondances = []

    adresses = {
        p["image"] for p in correspondances
    }

    if len(adresses) != 1:
        statistiques["sans_correspondance_certaine"] += 1
        continue

    try:
        enregistrer_image(
            next(iter(adresses)),
            destination
        )

        episode["image"] = SITE + destination.as_posix()

        statistiques["images_telechargees"] += 1

    except Exception:
        statistiques["echecs_telechargement"] += 1


with SORTIE.open("w", encoding="utf-8") as fichier:
    json.dump(
        catalogue,
        fichier,
        ensure_ascii=False,
        indent=2
    )


print("===== RESULTATS =====")
print("Episodes au catalogue :", len(episodes))
print("Publications RSS avec image :", len(publications))

for cle, libelle in [
    ("images_protegees", "Images existantes protegees"),
    ("images_reutilisees", "Images reutilisees"),
    ("images_telechargees", "Nouvelles images telechargees"),
    ("sans_correspondance_certaine", "Correspondances a verifier"),
    ("echecs_telechargement", "Echecs de telechargement"),
    ("identifiants_invalides", "Identifiants invalides")
]:
    print(libelle + " :", statistiques[cle])

print("Catalogue original inchange")
print("Aucune adresse RSS privee exportee")
