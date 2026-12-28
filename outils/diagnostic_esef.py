"""Diagnostic ponctuel (lecture seule) : parmi les sociétés non reliées, lesquelles ont des rapports sur filings.xbrl.org, d'après leur LEI (table ISIN-LEI de la GLEIF) ?"""
import csv, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'esef')); sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
import construire_comptes_europe as c
lei = c.liste_rapports()
n = 0
for r in csv.DictReader(open('outils/liens-a-verifier.tsv', encoding='utf-8'), delimiter='\t'):
    x = lei.get(r['lei'])
    if x:
        n += 1
        print('AVEC', r['symbole'], r['lei'], len(x['rapports']), max(y['fin'] or '' for y in x['rapports']), sorted(p or '' for p in x['pays']), x['nom'], flush=True)
print('total avec rapports :', n)
