"""Diagnostic ponctuel : quels concepts de nombre d'actions trois rapports ESEF publient-ils ? (lecture seule)"""
import json, urllib.parse, urllib.request

UA = {'User-Agent': 'Fundlib fundlib-donnees (github.com/carelsebastien-lab/fundlib-donnees)'}
SITE = 'https://filings.xbrl.org'
for lei in ['IOG4E947OATN0KJYCE10', '529900S21EQ1BO4ESM68', '969500AQL58Q5ZSUVL56']:  # LVMH, SAP, Air Liquide
    f = '[{"name":"entity.identifier","op":"eq","val":"%s"}]' % lei
    url = SITE + '/api/filings?filter=' + urllib.parse.quote(f) + '&sort=-period_end&page%5Bsize%5D=1'
    d = json.load(urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60))
    a = d['data'][0]['attributes']
    print(lei, a.get('period_end'), a.get('json_url'))
    brut = json.load(urllib.request.urlopen(urllib.request.Request(SITE + urllib.parse.quote(a['json_url'], safe='/:%'), headers=UA), timeout=120))
    vus = {}
    for x in (brut.get('facts') or {}).values():
        dims = x.get('dimensions') or {}
        c = dims.get('concept', '')
        if 'hare' in c or 'Weighted' in c:
            cle = (c, dims.get('unit'), tuple(sorted(k for k in dims if k not in ('concept', 'entity', 'period', 'unit', 'language'))))
            vus[cle] = vus.get(cle, 0) + 1
    for k, n in sorted(vus.items()):
        print('   ', n, k)
