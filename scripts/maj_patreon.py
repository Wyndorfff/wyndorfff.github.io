import os
import json
import re
import html
import unicodedata
import urllib.request
import urllib.parse
from pathlib import Path
from collections import Counter, defaultdict
from copy import deepcopy

ROOT = Path(__file__).resolve().parent.parent
CATALOGUE = ROOT / "data" / "episodes.json"
REGLES = ROOT / "data" / "patreon_regles.json"

PREVISUALISATION = ROOT / "catalogue-previsualisation.json"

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


def titre_comparable(titre):
    titre = normaliser(titre)

    titre = re.sub(
        r"\b(patreon exclusif|exclusif patreon|uncut|version integrale)\b",
        " ",
        titre
    )

    return " ".join(titre.split())


def lien_patreon(url):
    url = url or ""

    if url.startswith("/"):
        url = "https://www.patreon.com" + url

    adresse = urllib.parse.urlparse(url)

    if (
        adresse.scheme == "https"
        and adresse.hostname in {
            "www.patreon.com",
            "patreon.com"
        }
        and adresse.path.startswith("/posts/")
    ):
        return urllib.parse.urlunparse((
            adresse.scheme,
            adresse.netloc,
            adresse.path,
            "",
            "",
            ""
        ))

    return ""


def main():
    configuration = lire_json(REGLES)
    original = lire_json(CATALOGUE)
    catalogue = deepcopy(original)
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
        titre = titre_comparable(
            episode.get("titre")
        )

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

    if erreurs:
        raise SystemExit("Regles a corriger")

    stats = Counter()
    a_verifier = []
    associations = []

    for pid, publication in publications.items():

        titre_original = publication.get("title") or ""
        titre = normaliser(titre_original)

        description = normaliser(
            publication.get("content")
        )

        texte = titre + " " + description

        annonce = bool(re.search(
            r"\bchoix du prochain\b|"
            r"\bchoix de trois films\b|"
            r"\bchoix d un film\b|"
            r"\bapercu de l horaire\b",
            titre
        )) or titre == "patreon"

        if pid in exclusions or annonce:
            stats["Annonces exclues"] += 1
            continue

        anticipe = contient(
            texte, mots["acces_anticipe"]
        )

        exclusif = contient(
            texte, mots["exclusif"]
        )

        uncut = contient(
            titre, mots["uncut"]
        ) or pid in versions_uncut

        commentaire = contient(
            titre, mots["commentaire_audio"]
        )

        if pid in classifications:
            statut = classifications[pid]
            exclusif = statut == "exclusif"
            anticipe = statut == "acces_anticipe"

        cible = None
        methode = ""
        candidats = []

        if pid in versions_uncut:
            cible = index_id[str(versions_uncut[pid])]
            methode = "manuelle_uncut"

        elif pid in correspondances:
            cible = index_id[str(correspondances[pid])]
            methode = "manuelle"

        else:
            candidats = list(index_titre.get(
                titre_comparable(titre_original), []
            ))

            if pid in podcasts_manuels:
                candidats = [
                    e for e in candidats
                    if e.get("podcast")
                    == podcasts_manuels[pid]
                ]

            candidats = [
                e for e in candidats
                if contient(
                    normaliser(e.get("titre")),
                    mots["commentaire_audio"]
                ) == commentaire
            ]

            if len(candidats) == 1:
                cible = candidats[0]
                methode = "titre_exact"

        lien = lien_patreon(
            publication.get("url")
        )

        if not lien:
            stats["Liens Patreon a verifier"] += 1
            a_verifier.append({
                "id_patreon": pid,
                "titre": titre_original,
                "raison": "Lien Patreon absent ou invalide"
            })
            continue

        metadata = {
            "id": pid,
            "lien": lien,
            "public": publication.get("is_public"),
            "uncut": uncut,
            "commentaire_audio": commentaire
        }

        if cible is not None:

            cible.setdefault("patreon", [])

            if not any(
                p.get("id") == pid
                for p in cible["patreon"]
            ):
                cible["patreon"].append(metadata)

            associations.append({
                "id_patreon": pid,
                "titre_patreon": titre_original,
                "id_podbean": cible["id"],
                "titre_podbean": cible.get("titre"),
                "methode": methode,
                "uncut": uncut
            })

            if uncut:
                stats["Versions UNCUT rattachees"] += 1
            else:
                stats["Episodes publics preserves"] += 1

            continue

        raison = ""

        if len(candidats) > 1:
            raison = "Correspondances multiples"

        elif exclusif and anticipe:
            raison = "Classification contradictoire"

        elif publication.get("is_public") is True:
            raison = "Publication publique sans correspondance"

        elif not exclusif and not anticipe:
            raison = "Classification non confirmee"

        if raison:
            a_verifier.append({
                "id_patreon": pid,
                "titre": titre_original,
                "raison": raison
            })

            stats["Publications a verifier"] += 1
            continue

        podcast = podcasts_manuels.get(
            pid, "premier-visionnement"
        )

        statut = (
            "exclusif"
            if exclusif
            else "acces_anticipe"
        )

        episode = {
            "id": "patreon-" + pid,
            "podcast": podcast,
            "podcast_nom": (
                "Autopsie du Jeu Video"
                if podcast == "autopsie-du-jeu-video"
                else "Premier Visionnement"
            ),
            "titre": titre_original,
            "date": publication.get("published_at") or "",
            "description": "",
            "lien": lien,
            "audio": "",
            "image": "",
            "categories_rss": [],
            "source": "patreon",
            "statut": statut,
            "patreon": [metadata]
        }

        episodes.append(episode)

        if exclusif:
            stats["Exclusivites ajoutees"] += 1
        else:
            stats["Acces anticipes ajoutes"] += 1

    # Verifier que toutes les donnees historiques
    # sont conservees sans modification.

    index_final = {
        str(e["id"]): e
        for e in episodes
    }

    if len(index_final) != len(episodes):
        raise RuntimeError("Identifiants dupliques")

    for ancien in original["episodes"]:
        actuel = index_final.get(str(ancien["id"]))

        if actuel is None:
            raise RuntimeError("Episode historique manquant")

        for champ, valeur in ancien.items():
            if champ == "patreon":
                continue

            if actuel.get(champ) != valeur:
                raise RuntimeError(
                    "Modification historique interdite"
                )

    catalogue["rapport_patreon"] = {
        "statistiques": dict(stats),
        "associations": associations,
        "a_verifier": a_verifier
    }

    with PREVISUALISATION.open(
        "w", encoding="utf-8"
    ) as f:
        json.dump(
            catalogue,
            f,
            ensure_ascii=False,
            indent=2
        )

    print("===== RESULTATS =====")
    print("Episodes historiques :", len(original["episodes"]))
    print("Publications Patreon :", len(publications))
    print("Episodes en previsualisation :", len(episodes))

    for categorie, nombre in stats.most_common():
        print(categorie, ":", nombre)

    print("===== PROTECTION DU CATALOGUE =====")
    print("Episodes historiques supprimes : 0")
    print("Liens historiques modifies : 0")
    print("Descriptions Patreon exportees : 0")
    print("Audio Patreon exporte : 0")
    print("Catalogue de previsualisation genere")
    print("Catalogue original inchange")


if __name__ == "__main__":
    main()
