import os
import json
import re
import html
import unicodedata
import urllib.request
import urllib.parse
from pathlib import Path
from collections import Counter, defaultdict

ROOT = Path(__file__).resolve().parent.parent
CATALOGUE = ROOT / "data" / "episodes.json"
REGLES = ROOT / "data" / "patreon_regles.json"

BASE = "https://www.patreon.com/api/oauth2/v2"
TOKEN = os.environ["PATREON_ACCESS_TOKEN"]


def lire_json(path):
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def normaliser(texte):
    texte = html.unescape(texte or "")
    texte = re.sub(r"<[^>]+>", " ", texte)
    texte = unicodedata.normalize("NFKD", texte.casefold())
    texte = "".join(
        c for c in texte
        if not unicodedata.combining(c)
    )
    texte = re.sub(r"[^\w]+", " ", texte)
    return texte.strip()


def get(url):
    adresse = urllib.parse.urlparse(url)

    if (
        adresse.scheme != "https"
        or adresse.hostname != "www.patreon.com"
    ):
        raise RuntimeError("Adresse API non autorisee")

    req = urllib.request.Request(
        url,
        headers={
            "Authorization": "Bearer " + TOKEN,
            "User-Agent": "PremierVisionnement"
        }
    )

    with urllib.request.urlopen(req, timeout=30) as response:
        return json.load(response)


def recuperer_publications():
    campagnes = get(BASE + "/campaigns")
    publications = {}

    for campagne in campagnes["data"]:
        cid = campagne["id"]

        params = urllib.parse.urlencode({
            "fields[post]":
                "title,published_at,url,is_public,content,is_paid",
            "page[count]": 20
        })

        url = BASE + "/campaigns/" + cid + "/posts?" + params
        visited = set()

        while url:
            if url in visited:
                raise RuntimeError("Boucle de pagination")

            visited.add(url)
            resultat = get(url)

            for post in resultat["data"]:
                publications[str(post["id"])] = (
                    post.get("attributes", {})
                )

            url = resultat.get("links", {}).get("next")

    return publications


def contient(texte, expressions):
    for expression in expressions:
        expression = normaliser(expression)

        if expression and re.search(
            r"\b" + re.escape(expression) + r"\b",
            texte
        ):
            return True

    return False


def main():
    configuration = lire_json(REGLES)
    catalogue = lire_json(CATALOGUE)
    episodes = catalogue["episodes"]

    mots = configuration["mots_cles"]

    classifications = configuration.get(
        "classifications_manuelles", {}
    )

    correspondances = configuration.get(
        "correspondances_manuelles", {}
    )

    versions_uncut = configuration.get(
        "versions_uncut", {}
    )

    podcasts_manuels = configuration.get(
        "podcasts_manuels", {}
    )

    exclusions = set(
        configuration.get("publications_exclues", [])
    )

    index_id = {
        str(e["id"]): e
        for e in episodes
    }

    index_titre = defaultdict(list)

    for episode in episodes:
        titre = normaliser(episode.get("titre"))

        if titre:
            index_titre[titre].append(episode)

    publications = recuperer_publications()

    erreurs = 0

    ids_patreon = (
        set(classifications)
        | set(correspondances)
        | set(versions_uncut)
        | set(podcasts_manuels)
        | exclusions
    )

    print("===== VALIDATION DES REGLES =====")

    for pid in sorted(ids_patreon):
        if pid not in publications:
            print("Identifiant Patreon introuvable :", pid)
            erreurs += 1

    for pid, eid in {
        **correspondances,
        **versions_uncut
    }.items():
        if str(eid) not in index_id:
            print("Identifiant Podbean introuvable :", eid)
            erreurs += 1

    print("Erreurs de validation :", erreurs)

    if erreurs:
        raise SystemExit(
            "Simulation interrompue : regles a corriger"
        )

    stats = Counter()

    for pid, publication in publications.items():

        if pid in exclusions:
            stats["Annonces exclues"] += 1
            continue

        titre = normaliser(publication.get("title"))
        description = normaliser(
            publication.get("content")
        )

        texte = titre + " " + description

        anticipe = contient(
            texte, mots["acces_anticipe"]
        )

        exclusif = contient(
            texte, mots["exclusif"]
        )

        uncut = contient(
            texte, mots["uncut"]
        )

        commentaire = contient(
            titre, mots["commentaire_audio"]
        )

        if pid in classifications:
            statut = classifications[pid]
            exclusif = statut == "exclusif"
            anticipe = statut == "acces_anticipe"

        cible = None

        if pid in versions_uncut:
            cible = index_id[str(versions_uncut[pid])]
            uncut = True

        elif pid in correspondances:
            cible = index_id[str(correspondances[pid])]

        else:
            candidats = index_titre.get(titre, [])

            if pid in podcasts_manuels:
                candidats = [
                    e for e in candidats
                    if e.get("podcast")
                    == podcasts_manuels[pid]
                ]

            if len(candidats) == 1:
                cible = candidats[0]

        if cible is not None:

            if uncut:
                stats["UNCUT a rattacher"] += 1

            elif commentaire:
                stats["Commentaires publics preserves"] += 1

            else:
                stats["Episodes publics preserves"] += 1

        elif uncut:
            stats["UNCUT sans episode correspondant"] += 1

        elif exclusif and anticipe:
            stats["Classification contradictoire"] += 1

        elif exclusif:
            stats["Exclusivites Patreon"] += 1

        elif anticipe:
            stats["Acces anticipes"] += 1

        elif commentaire:
            stats["Commentaires audio a verifier"] += 1

        else:
            stats["Publications a verifier"] += 1

    print("===== RESULTATS DE LA SIMULATION =====")
    print("Episodes existants :", len(episodes))
    print("Publications Patreon :", len(publications))

    for categorie, nombre in stats.most_common():
        print(categorie, ":", nombre)

    print("===== PROTECTION DU CATALOGUE =====")
    print("Episodes supprimes : 0")
    print("Liens publics modifies : 0")
    print("Descriptions privees publiees : 0")
    print("Audio prive publie : 0")
    print("Aucune modification du catalogue")


if __name__ == "__main__":
    main()
