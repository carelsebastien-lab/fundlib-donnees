"""Des noms lisibles : ceux des sociétés dans les dépôts de la SEC (souvent en capitales, avec leur forme juridique) et ceux des ETF dans la liste de Cboe."""
import re

FORMES = (r'(?:incorporated|inc|corporation|corp|company|co|limited|ltd|plc|public limited company|s\.?a\.?/?n\.?v|n\.?v|s\.?a\.?b? de c\.?v|s\.?a\.?|s\.?e\.?|a\.?g\.?|ab|asa|oyj|a/s|kgaa|s\.?p\.?a\.?|'
          r'societe anonyme|aktiengesellschaft|aktiebolag|kabushiki kaisha|k\.?k|holdings?|group|tbk|pt|bhd|berhad|pjsc|qsc|q\.p\.s\.c|psc|jsc|p\.j\.s\.c|the|l\.?p\.?|trust|reit)')
FIN = re.compile(rf'[\s,]+(?:&\s*)?{FORMES}\.?$', re.I)
CATEGORIE = re.compile(r'[\s,/-]+(?:class|series|cl|ser)\.?\s+[a-z0-9]{1,2}$|\s+(?:ord|adr|ads|gdr|reg|registered|preferred|pref|sponsored adr|depositary receipts?|shs|nvdr)\.?$|\s*/[a-z]{2,5}/?$', re.I)
GARDER = {'AT&T', 'IBM', 'HSBC', 'BNP', 'SAP', 'ASML', 'LVMH', 'UBS', 'ING', 'BP', 'GSK', 'RTX', 'AMD', 'KLA', 'CSX', 'AES', 'AON', 'BHP', 'RWE', 'ABB', 'BASF', 'BMW', 'CVS', 'EOG', 'HP', 'HCA', 'CME', 'MSCI', 'NTT', 'SBI',
          'TJX', 'TDK', 'NEC', 'KDDI', 'USA', 'US', 'UK', 'II', 'III', 'IV', 'AIA', 'AXA', 'ACS', 'EDP', 'ENI', 'KBC', 'NRG', 'ON', 'PG&E', 'PNC', 'PPG', 'QBE', 'CSL', 'ANZ', 'CRH', 'DTE', 'CMS', 'CNH', 'DSM', 'DSV', 'DBS',
          'OCBC', 'LG', 'SK', 'KB', 'NXP', 'TSMC', 'JD', 'BYD', 'ICICI', 'HDFC', 'ITC', 'NTPC', 'TKO', 'WEC', 'GE', 'EQT', 'CF', 'CBRE', 'CDW', 'SBA', 'UPM', 'SGS', 'SEB', 'TE', 'IQVIA', 'ITT', 'MGM', 'NVR', 'LKQ', 'XPO', 'VF', 'WW',
          'JX', 'JFE', 'MS&AD', 'T&D', 'SMC', 'AGC', 'ANA', 'IHI', 'NN', 'ASM', 'ASR', 'BE', 'SPIE', 'SEGRO', 'IAG', 'IMI', 'DCC', 'WPP', 'REA', 'NVIDIA', 'AECOM', 'AMETEK', 'PTC', 'RPM', 'IDEX', 'IDEXX', 'FMC'}
PETITS = {'of', 'and', 'de', 'du', 'des', 'la', 'le', 'di', 'da', 'del', 'der', 'van', 'von', 'for', 'et', 'y'}


def nom_societe(brut):
    """« NVIDIA CORPORATION » → « NVIDIA » ; « L'OREAL SA » → « L'Oreal »."""
    n = re.sub(r'\s+', ' ', brut.replace('*', ' ')).strip(' .,')
    n = re.sub(r'\s*\((?:the|ch|uk|us|group|international)\)$', '', n, flags=re.I)
    n = re.sub(r"\s+SOCIETE ANONYME POUR L'ETUDE.*$", '', n, flags=re.I)
    avant = None
    while avant != n:
        avant = n
        court = FIN.sub('', CATEGORIE.sub('', n)).strip(' .,&-')
        court = re.sub(r'\s+(?:and|&)$|,? societa per azioni$|\s+aktiengesellschaft?$|,? s\.a\.b\. de c\.v$', '', court, flags=re.I)
        n = court if len(court) >= 2 and re.search(r'[A-Za-z]{2}', court) else n
    if not re.search(r'[a-z]{2}', n):  # tout en capitales
        mots = []
        for i, m in enumerate(n.split(' ')):
            nu = m.strip('.,()')
            if nu in GARDER or re.search(r'\d', nu) or re.fullmatch(r"(?:[A-Z]\.)+[A-Z]?", m):
                mots.append(m)
            elif i and nu.lower() in PETITS:
                mots.append(m.lower())
            else:
                mots.append(re.sub(r"(^|[-'(/&.])([a-z])", lambda x: x[1] + x[2].upper(), m.lower()))
        n = ' '.join(mots)
        n = re.sub(r"'S\b", "'s", n)
        n = n.replace('.Com', '.com').replace('Jpmorgan', 'JPMorgan').replace('Exxonmobil', 'ExxonMobil').replace('Unitedhealth', 'UnitedHealth').replace('Astrazeneca', 'AstraZeneca')
    return re.sub(r"^The (?=\S+ \S|[A-Z])|(?<=[a-z])'$", '', n)[:60]


# Ce qui, dans le nom d'un ETF, n'est ni l'indice ni ce qui le change : la maison, la forme, la monnaie de cotation, le dividende versé ou gardé.
MAISONS = (r'iShares?|Amundi|Lyxor|Xtrackers|Vanguard|SPDR|State Street|SS|Invesco|BNP Paribas Easy|BNP Easy|HSBC|UBS|Franklin|Fidelity|JPMorgan|JPM|WisdomTree|VanEck|Deka|L&G|Legal & General|Ossiam|Global X|First Trust|'
           r'Scalable|AXA IM|Goldman Sachs|CSIF|ComStage|Expat|HANetf|Market Access|PIMCO|Credit Suisse|UniCredit')
FORME = r'Core|PEA|Easy|Swap|UCITS|ETF|SICAV|II|III|Monde|Emergent|Acc|Dist|EUR|USD|GBP|PLC|Trust|Prime|1C|1D|2C|2D|3C|4C|Index|Funds?|ICAV|DR|\(.*?\)'


def indice_du_nom(nom):
    """Ce qui reste du nom : « iShares Core MSCI World UCITS ETF » → « msci world ». Une variante garde son mot (« msci world esg », « s&p 500 hedged »)."""
    nom = re.sub(r'(?<=ETF) DE$', '', nom)  # « iShares Core DAX UCITS ETF DE » : le pays du fonds
    return re.sub(r'\s+', ' ', re.sub(rf'(?<![\w&])(?:{MAISONS}|{FORME})(?![\w&])|[-–]', ' ', nom)).strip(' .').lower()


def nom_etf(brut):
    """Le nom montré : sans « UCITS ETF », que tous portent."""
    n = re.sub(r'\biShare\b', 'iShares', re.sub(r'\s+', ' ', brut)).strip()
    n = re.sub(r'^SS ', 'State Street ', n)
    n = re.sub(r'\s*\bUCITS\b(\s+ETF\b)?( DE$)?|\s+ETF$', '', n)
    return re.sub(r'\s+', ' ', n).strip(' -')[:80]
