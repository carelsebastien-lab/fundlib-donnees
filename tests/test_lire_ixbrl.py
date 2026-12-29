import io, os, sys, zipfile

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'esef'))
import lire_ixbrl as L  # noqa: E402

LEI = '529900TEST0000000001'


def ctx(ident, periode, dimension=''):
    return (f'<xbrli:context id="{ident}"><xbrli:entity><xbrli:identifier scheme="http://standards.iso.org/iso/17442">{LEI}</xbrli:identifier>'
            f'{dimension}</xbrli:entity><xbrli:period>{periode}</xbrli:period></xbrli:context>')


def fait(nom, contexte, texte, attrs='scale="6" decimals="-6" format="ixt:num-comma-decimal"', unite='eur'):
    return f'<ix:nonFraction name="x:{nom}" contextRef="{contexte}" unitRef="{unite}" {attrs}>{texte}</ix:nonFraction>'


def page(corps):
    dim = '<xbrli:segment><xbrldi:explicitMember dimension="x:Axe">x:Membre</xbrldi:explicitMember></xbrli:segment>'
    return ('<html xmlns="http://www.w3.org/1999/xhtml" xmlns:ix="http://www.xbrl.org/2013/inlineXBRL" xmlns:xbrli="http://www.xbrl.org/2003/instance" '
            'xmlns:ixt="http://www.xbrl.org/inlineXBRL/transformation/2020-02-12" xmlns:iso4217="http://www.xbrl.org/2003/iso4217" '
            'xmlns:xbrldi="http://xbrl.org/2006/xbrldi" xmlns:x="https://xbrl.ifrs.org/taxonomy/2024-03-27/ifrs-full"><body><div>'
            + ctx('an', '<xbrli:startDate>2024-01-01</xbrli:startDate><xbrli:endDate>2024-12-31</xbrli:endDate>')
            + ctx('fin', '<xbrli:instant>2024-12-31</xbrli:instant>')
            + ctx('seg', '<xbrli:instant>2024-12-31</xbrli:instant>', dim)
            + '<xbrli:unit id="eur"><xbrli:measure>iso4217:EUR</xbrli:measure></xbrli:unit>'
            + corps + '</div></body></html>')


def lire(tmp_path, corps, nom='r.xhtml'):
    f = tmp_path / nom
    f.write_text(page(corps), encoding='utf-8')
    r = L.lire(str(f))
    return {(c, p): v for c, p, _, v in r['faits']}, r


AN, FIN = '2024-01-01T00:00:00/2025-01-01T00:00:00', '2025-01-01T00:00:00'


def test_echelle_signe_format_allemand(tmp_path):
    faits, r = lire(tmp_path, fait('Revenue', 'an', '1.234,5') + fait('ProfitLoss', 'an', '7', 'scale="3" sign="-" format="ixt:numcommadecimal"')
                    + fait('Assets', 'fin', '<span>12 </span><!-- 9 --><span>345</span>', 'scale="0" format="ixt:num-dot-decimal"')
                    + fait('Goodwill', 'fin', '-', 'scale="6" format="ixt:fixed-zero"'))
    assert faits[('ifrs-full:Revenue', AN)] == '1234500000'
    assert faits[('ifrs-full:ProfitLoss', AN)] == '-7000'
    assert faits[('ifrs-full:Assets', FIN)] == '12345'
    assert faits[('ifrs-full:Goodwill', FIN)] == '0'
    assert r['leis'] == {LEI}


def test_dimension_ecartee_et_imbrication(tmp_path):
    faits, _ = lire(tmp_path, fait('Assets', 'seg', '5') + fait('Equity', 'fin', fait('Liabilities', 'fin', '8')))
    assert ('ifrs-full:Assets', FIN) not in faits
    assert faits[('ifrs-full:Equity', FIN)] == faits[('ifrs-full:Liabilities', FIN)] == '8000000'


def test_doute_laisse_vide(tmp_path):
    faits, r = lire(tmp_path, fait('Assets', 'fin', '10') + fait('Assets', 'fin', '12') + fait('Equity', 'fin', '3', 'format="ixt:inconnu"')
                    + fait('Liabilities', 'fin', '4') + fait('Liabilities', 'fin', '4.000.400', 'scale="0" decimals="0" format="ixt:num-comma-decimal"'))
    assert list(faits) == [('ifrs-full:Liabilities', FIN)] and faits[('ifrs-full:Liabilities', FIN)] == '4000400'
    assert r['ecartes']


def test_archive(tmp_path):
    interne = io.BytesIO()
    with zipfile.ZipFile(interne, 'w') as z:
        z.writestr('a/reports/r.xhtml', page(fait('Assets', 'fin', '1')))
    f = tmp_path / 'p.zip'
    with zipfile.ZipFile(f, 'w') as z:
        z.writestr('r.xbri', interne.getvalue())
    assert L.lire(str(f))['faits'] == [['ifrs-full:Assets', FIN, 'iso4217:EUR', '1000000']]
    with zipfile.ZipFile(f, 'w') as z:
        z.writestr('../r.xhtml', page(''))
    with pytest.raises(L.RapportRefuse):
        L.lire(str(f))


def test_depot_allemand_seul_le_consolide(tmp_path):
    def paquet(contenu):
        b = io.BytesIO()
        with zipfile.ZipFile(b, 'w') as z:
            z.writestr('a/reports/r.xhtml', contenu)
        return b.getvalue()

    f = tmp_path / 'depot.zip'
    with zipfile.ZipFile(f, 'w') as z:
        z.writestr('Bilanzeid.xhtml', '<html/>')
        z.writestr('JA.zip', paquet('<html xmlns="http://www.w3.org/1999/xhtml"/>'))
        z.writestr('KA.zip', paquet(page(fait('Assets', 'fin', '1'))))
    assert [x[0] for x in L.lire(str(f))['faits']] == ['ifrs-full:Assets']
