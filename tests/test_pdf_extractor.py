
def test_pdf_extractor_regex_matching():
    # Teste direto dos padrões de regex usados internamente pelo PdfExtractor
    import re
    texto = (
        "Número da UC\n"
        "890.005.051-36\n"
        "REF: MÊS / ANO\n"
        "Julho / 2026\n"
        "VENCIMENTO\n"
        "26/07/2026\n"
        "TOTAL A PAGAR\n"
        "R$ 167,48\n"
        "DATA DE EMISSÃO:07/07/2026\n"
        "NOTA FISCAL Nº: 017.268.416\n"
    )

    # 1. UC
    uc_match = re.search(r'Número\s+da\s+UC\s*[\r\n]+([\d\.\-]+)', texto, re.IGNORECASE)
    assert uc_match is not None
    assert uc_match.group(1).strip() == "890.005.051-36"

    # 2. Ref
    ref_match = re.search(r'REF:\s*MÊS\s*/\s*ANO\s*[\r\n]+([a-zA-Zç]+)\s*/\s*(\d{4})', texto, re.IGNORECASE)
    assert ref_match is not None
    assert ref_match.group(1).strip().lower() == "julho"
    assert ref_match.group(2).strip() == "2026"

    # 3. Vencimento
    venc_match = re.search(r'VENCIMENTO\s*[\r\n]+(\d{2}/\d{2}/\d{4})', texto, re.IGNORECASE)
    assert venc_match is not None
    assert venc_match.group(1).strip() == "26/07/2026"

    # 4. Valor
    valor_match = re.search(r'TOTAL\s+A\s+PAGAR\s*[\r\n]+(?:R\$\s*)?([\d\.,]+)', texto, re.IGNORECASE)
    assert valor_match is not None
    valor_str = valor_match.group(1).strip().replace('.', '').replace(',', '.')
    assert float(valor_str) == 167.48

    # 5. Nota Fiscal
    nf_match = re.search(r'NOTA\s+FISCAL\s+Nº\s*:\s*([\d\.]+)', texto, re.IGNORECASE)
    assert nf_match is not None
    assert nf_match.group(1).strip().replace('.', '') == "017268416"

    # 6. Data de Emissão
    emissao_match = re.search(r'DATA\s+DE\s+EMISSÃO\s*:\s*(\d{2}/\d{2}/\d{4})', texto, re.IGNORECASE)
    assert emissao_match is not None
    assert emissao_match.group(1).strip() == "07/07/2026"

def test_pdf_extractor_new_patterns():
    import re
    # 1. Teste de UC com 10 dígitos (XX.XXX.XXX-XX)
    texto_10_digitos = "Algum texto 56.044.051-73 outro texto"
    uc_match_10 = re.search(r'\d+(?:\.\d{3})+-\d{2}', texto_10_digitos)
    assert uc_match_10 is not None
    assert uc_match_10.group(0) == "56.044.051-73"

    # 2. Teste de UC com 12 dígitos (X.XXX.XXX.XXX-XX)
    texto_12_digitos = "Algum texto 1.020.186.051-43 outro texto"
    uc_match_12 = re.search(r'\d+(?:\.\d{3})+-\d{2}', texto_12_digitos)
    assert uc_match_12 is not None
    assert uc_match_12.group(0) == "1.020.186.051-43"

    # 3. Teste de vencimento concatenado com "R$ valor"
    texto_venc_r = "26/07/2026 R$ 133,48Julho / 2026"
    venc_match = re.search(r'(\d{2}/\d{2}/\d{4})\s+R\$\s*[\d\.,]+', texto_venc_r)
    assert venc_match is not None
    assert venc_match.group(1) == "26/07/2026"

    # 4. Teste de vencimento concatenado com "Nº FATURA"
    texto_venc_fat = "Nº FATURA\n1726284526/07/2026"
    venc_match_fat = re.search(r'Nº\s+FATURA\s*[\r\n]+(?:\d+)?(\d{2}/\d{2}/\d{4})', texto_venc_fat, re.IGNORECASE)
    assert venc_match_fat is not None
    assert venc_match_fat.group(1) == "26/07/2026"



def test_referencia_dos_pdfs_baixados_do_site():
    from models.pdf_extractor import _referencia_do_site
    # Por extenso, colada no vencimento, e abreviada antes dele (dois layouts do site)
    assert _referencia_do_site("1.111.222.051-33\nNovembro / 202626/11/2026 R$ 504,28\n") == "11/2026"
    assert _referencia_do_site("1.444.555.051-66\nOUT/2026 16/11/2026 R$ 299,18\n") == "10/2026"
    assert _referencia_do_site("Março / 202610/03/2026 R$ 10,00") == "03/2026"
    assert _referencia_do_site("sem referência 16/11/2026 R$ 299,18") == ""


def test_consumo_sai_so_das_linhas_inequivocas():
    from models.pdf_extractor import _consumo_kwh
    # Site: quantidade em formato americano na linha do item
    assert _consumo_kwh("Consumo em kWh KWH 1,200.00 1,309830 1.571,80 120,67") == "1200"
    # Taxa mínima: "Custo de Disponibilidade KWH 130,98" é valor em R$; o consumo vem da leitura
    assert _consumo_kwh("Custo de Disponibilidade KWH 130,98 10,05\nkWh Total 58 88 1 30") == "30"
    assert _consumo_kwh("Energia ativa em kWh Ponta 25.907 26.007 1 100 Art. 41") == "100"
    # E-mail: a quantidade sozinha na linha; a tabela de valores antes não conta
    assert _consumo_kwh("Consumo kWh 168,39\nKWH 152,00\nKWH Ponta 152,0012.734,00") == "152"
    assert _consumo_kwh("Custo de Disponibilidade KWH 130,98 10,05") == ""
