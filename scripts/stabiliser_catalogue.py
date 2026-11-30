import json
from pathlib import Path
from copy import deepcopy
import argparse

ROOT = Path(__file__).resolve().parent.parent


def lire(path):
    return json.loads(path.read_text(encoding="utf-8"))


def ids_patreon(episode):
    return {
        str(p["id"])
        for p in episode.get("patreon", [])
        if p.get("id")
    }


def est_public(episode):
    return episode.get("source") != "patreon"


def stabiliser(courant, precedent):
    resultat = deepcopy(courant)
    resultat.pop("rapport_patreon", None)

    anciens = precedent.get("episodes", [])
    anciens_publics = {}
    anciens_patreon = {}

    for e in anciens:
        if est_public(e):
            cle = str(e.get("id_podbean") or e["id"])

            if cle in anciens_publics:
                raise ValueError(
                    "Identifiant Podbean precedent duplique"
                )

            anciens_publics[cle] = str(e["id"])

        else:
            for pid in ids_patreon(e):
                if pid in anciens_patreon:
                    raise ValueError(
                        "Publication Patreon precedente dupliquee"
                    )

                anciens_patreon[pid] = e

    transitions = 0
    ids = set()

    for e in resultat["episodes"]:
        if est_public(e):
            brut = str(e.get("id_podbean") or e["id"])

            candidats = {
                str(anciens_patreon[p]["id"])
                for p in ids_patreon(e)
                if p in anciens_patreon
            }

            if len(candidats) > 1:
                raise ValueError(
                    "Plusieurs anciennes fiches pour un episode public"
                )

            if brut in anciens_publics:
                stable = anciens_publics[brut]

                if candidats and candidats != {stable}:
                    raise ValueError(
                        "Deux fiches historiques a reconcilier"
                    )

            elif candidats:
                ancien = next(
                    anciens_patreon[p]
                    for p in ids_patreon(e)
                    if p in anciens_patreon
                )

                if ancien.get("statut") != "acces_anticipe":
                    raise ValueError(
                        "Exclusivite associee a un episode public"
                    )

                if ancien.get("podcast") != e.get("podcast"):
                    raise ValueError(
                        "Podcast different lors du basculement"
                    )

                stable = next(iter(candidats))
                transitions += 1

            else:
                stable = brut

            e["id_podbean"] = brut
            e["id"] = stable
            e["source"] = "podbean"
            e["statut"] = "public"

        cle = str(e["id"])

        if cle in ids:
            raise ValueError(
                "Identifiant de fiche duplique"
            )

        ids.add(cle)

    publics_actuels = {
        str(e["id_podbean"])
        for e in resultat["episodes"]
        if est_public(e)
    }

    if not set(anciens_publics).issubset(publics_actuels):
        raise ValueError(
            "Episode public historique manquant"
        )

    return resultat, transitions


def autotest(courant):
    precedent, _ = stabiliser(
        courant, {"episodes": []}
    )

    anticipe = next(
        e for e in precedent["episodes"]
        if e.get("statut") == "acces_anticipe"
    )

    exemple = next(
        e for e in precedent["episodes"]
        if est_public(e)
    )

    pid = anticipe["id"]
    brut = "test-nouvel-id-podbean"

    modifie = deepcopy(courant)

    modifie["episodes"] = [
        e for e in modifie["episodes"]
        if e["id"] != pid
    ]

    public = deepcopy(exemple)

    public.update(
        id=brut,
        id_podbean=brut,
        titre=anticipe["titre"],
        podcast=anticipe["podcast"],
        patreon=deepcopy(anticipe["patreon"])
    )

    modifie["episodes"].append(public)

    fusion, n = stabiliser(modifie, precedent)

    fiche = next(
        e for e in fusion["episodes"]
        if e["id"] == pid
    )

    assert n == 1
    assert fiche["id_podbean"] == brut
    assert fiche["statut"] == "public"
    assert fiche["audio"] == public["audio"]
    assert fiche["patreon"] == anticipe["patreon"]

    assert len(fusion["episodes"]) == len(
        precedent["episodes"]
    )

    suivant, n = stabiliser(modifie, fusion)

    assert n == 0
    assert suivant == fusion

    print("Autotest : basculement OK")
    print("Autotest : identifiant conserve")
    print("Autotest : lien audio conserve")
    print("Autotest : aucun doublon")
    print("Autotest : execution repetee OK")


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--autotest",
        action="store_true"
    )

    args = parser.parse_args()

    courant = lire(
        ROOT / "catalogue-previsualisation.json"
    )

    chemin = ROOT / "data" / "catalogue_public.json"

    precedent = (
        lire(chemin)
        if chemin.exists()
        else {"episodes": []}
    )

    if args.autotest:
        autotest(courant)

    resultat, transitions = stabiliser(
        courant, precedent
    )

    sortie = ROOT / "catalogue-stabilise.json"

    sortie.write_text(
        json.dumps(
            resultat,
            ensure_ascii=False,
            indent=2
        ),
        encoding="utf-8"
    )

    print("Fiches :", len(resultat["episodes"]))
    print("Basculements reels :", transitions)
    print("Catalogue source et site inchanges")


if __name__ == "__main__":
    main()
