e['id'] = stable
            e['source'] = 'podbean'
            e['statut'] = 'public'
        cle = str(e['id'])
        if cle in ids:
            raise ValueError('Identifiant de fiche duplique')
        ids.add(cle)

    if not set(anciens_publics).issubset({str(e['id_podbean']) for e in resultat['episodes'] if est_public(e)}):
        raise ValueError('Episode public historique manquant')
    return resultat, transitions


def autotest(courant):
    precedent, _ = stabiliser(courant, {'episodes': []})
    anticipe = next(e for e in precedent['episodes']
                    if e.get('statut') == 'acces_anticipe')
    exemple = next(e for e in precedent['episodes'] if est_public(e))
    pid = anticipe['id']
    brut = 'test-nouvel-id-podbean'
    modifie = deepcopy(courant)
    modifie['episodes'] = [e for e in modifie['episodes'] if e['id'] != pid]
    public = deepcopy(exemple)
    public.update(id=brut, id_podbean=brut, titre=anticipe['titre'],
                  podcast=anticipe['podcast'], patreon=deepcopy(anticipe['patreon']))
    # Simulation locale seulement : aucun faux episode n'est exporte.
    modifie['episodes'].append(public)
    fusion, n = stabiliser(modifie, precedent)
    fiche = next(e for e in fusion['episodes'] if e['id'] == pid)
    assert n == 1 and fiche['id_podbean'] == brut
    assert fiche['statut'] == 'public' and fiche['audio'] == public['audio']
    assert fiche['patreon'] == anticipe['patreon']
    assert len(fusion['episodes']) == len(precedent['episodes'])
    suivant, n = stabiliser(modifie, fusion)
    assert n == 0 and suivant == fusion
    print('Autotest : basculement, identifiant, lien audio et execution repetee OK')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--autotest', action='store_true')
    args = parser.parse_args()
    courant = lire(ROOT / 'catalogue-previsualisation.json')
    chemin = ROOT / 'data' / 'catalogue_public.json'
    precedent = lire(chemin) if chemin.exists() else {'episodes': []}
    if args.autotest:
        autotest(courant)
    resultat, transitions = stabiliser(courant, precedent)
    (ROOT / 'catalogue-stabilise.json').write_text(
        json.dumps(resultat, ensure_ascii=False, indent=2), encoding='utf-8')
    print('Fiches :', len(resultat['episodes']))
    print('Basculements reels :', transitions)
    print('Catalogue source et site inchanges')


if __name__ == '__main__':
    main()
