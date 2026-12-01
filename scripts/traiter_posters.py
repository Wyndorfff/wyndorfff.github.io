import io
import json
import re
import sys

from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from PIL import Image, ImageOps


SITE = "https://wyndorfff.github.io/"

REFERENCE = Path("data/images_reference.json")
MANUEL = Path("images/personnalisees")
AUTO = Path("images/posters-auto")


def lire_json(chemin):
    return json.loads(
        Path(chemin).read_text(encoding="utf-8")
    )


def ecrire_json(chemin, contenu):
    chemin = Path(chemin)
    tmp = chemin.with_suffix(".tmp")

    tmp.write_text(
        json.dumps(
            contenu,
            ensure_ascii=False,
            indent=2
        ),
        encoding="utf-8"
    )

    tmp.replace(chemin)


def initialiser():

    if not REFERENCE.exists():

        episodes = lire_json(
            "data/catalogue_public.json"
        )["episodes"]

        ecrire_json(
            REFERENCE,
            {
                "ids_proteges": sorted(
                    e["id"] for e in episodes
                )
            }
        )

    print(
        "Fiches historiques protegees :",
        len(lire_json(REFERENCE)["ids_proteges"])
    )


def image_valide(chemin):

    try:
        with Image.open(chemin) as im:
            im.verify()

        return True

    except Exception:
        return False


def ouvrir_source(url, eid):

    local = Path("images/patreon") / (eid + ".jpg")

    if url == SITE + local.as_posix():
        return Image.open(local)

    u = urlsplit(url)

    if (
        u.scheme != "https"
        or not u.hostname
        or not u.hostname.endswith(".podbean.com")
        or "/image-logo/" in u.path
    ):
        raise ValueError("Source non compatible")

    req = Request(
        url,
        headers={
            "User-Agent": "PremierVisionnement/1.0"
        }
    )

    with urlopen(req, timeout=20) as response:
        contenu = response.read(
            20 * 1024 * 1024 + 1
        )

    if len(contenu) > 20 * 1024 * 1024:
        raise ValueError("Image trop volumineuse")

    return Image.open(io.BytesIO(contenu))


def decouper(url, eid, destination):

    with ouvrir_source(url, eid) as source:

        im = ImageOps.exif_transpose(source)

        w, h = im.size

        if w != h or w < 1020:
            raise ValueError("Gabarit incompatible")

        x1 = round(321 * w / 1020)
        y1 = round(394 * h / 1020)

        x2 = round(697 * w / 1020)
        y2 = round(770 * h / 1020)

        poster = im.crop(
            (x1, y1, x2, y2)
        ).convert("RGB")

        poster = poster.resize(
            (376, 376),
            Image.Resampling.LANCZOS
        )

        tmp = destination.with_suffix(".tmp")

        poster.save(
            tmp,
            format="JPEG",
            quality=95
        )

        tmp.replace(destination)


def appliquer(ep, chemin):

    ep["image_source"] = ep.get("image") or ""

    ep["image"] = SITE + chemin.as_posix()


def traiter():

    proteges = set(
        lire_json(REFERENCE)["ids_proteges"]
    )

    catalogue = lire_json("catalogue-images.json")

    AUTO.mkdir(parents=True, exist_ok=True)

    stats = Counter()

    for ep in catalogue["episodes"]:

        eid = ep["id"]

        if not re.fullmatch(r"[A-Za-z0-9_-]+", eid):
            raise ValueError("Identifiant invalide")

        choix = [
            MANUEL / (eid + ext)
            for ext in (
                ".jpg",
                ".jpeg",
                ".png",
                ".webp"
            )
        ]

        presents = [
            p for p in choix if p.is_file()
        ]

        # Priorite absolue aux images manuelles.

        if presents:

            if (
                len(presents) == 1
                and image_valide(presents[0])
            ):

                appliquer(ep, presents[0])

                stats["manuelles"] += 1

            else:
                stats["manuelles_a_verifier"] += 1

            continue

        # Protection des anciens episodes.
        # Aucun decoupage pour Autopsie du Jeu Video.
        # Respect des exceptions manuelles.

        if (
            ep.get("podcast") != "premier-visionnement"
            or eid in proteges
            or (
                MANUEL / (eid + ".sans-decoupage")
            ).exists()
        ):

            stats["sources_conservees"] += 1

            continue

        destination = AUTO / (eid + ".jpg")

        # Reutiliser les posters deja generes.

        if destination.is_file():

            if image_valide(destination):

                appliquer(ep, destination)

                stats["reutilises"] += 1

            else:
                stats["a_verifier"] += 1

            continue

        # Conserver la source en cas de probleme.

        if not ep.get("image"):

            stats["a_verifier"] += 1

            continue

        try:

            decouper(
                ep["image"],
                eid,
                destination
            )

            appliquer(ep, destination)

            stats["decoupes"] += 1

        except Exception:

            stats["a_verifier"] += 1

    ecrire_json(
        "catalogue-affichage.json",
        catalogue
    )

    print("===== TRAITEMENT DES POSTERS =====")

    print(
        "Fiches au catalogue :",
        len(catalogue["episodes"])
    )

    for cle in (
        "sources_conservees",
        "manuelles",
        "manuelles_a_verifier",
        "decoupes",
        "reutilises",
        "a_verifier"
    ):

        print(cle, ":", stats[cle])


if __name__ == "__main__":

    if "--initialiser" in sys.argv:

        initialiser()

    else:

        traiter()
