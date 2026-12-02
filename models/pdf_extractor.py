"""
Módulo de Extração de Dados de PDFs (Model).

Responsável por abrir o arquivo PDF da fatura e extrair os campos necessários
(Número da UC, Valor, Data de Vencimento, Número da Nota Fiscal e Mês de Referência).
"""

import logging
import os
import re

from pypdf import PdfReader

# "dd/mm/aaaa R$ valor", com a referência opcional no meio ("01/09/2026 AGO/2026 R$ 81,41", modelo EnerCB)
_RE_DATA_REF_VALOR = re.compile(r'(\d{2}/\d{2}/\d{4})\s+(?:([A-Za-zÇç]{3}/\d{4})\s+)?R\$\s*[\d\.,]+')
# Origem da fatura que pede atenção: o anexo "EnerCB_..." do e-mail "Alerta de Vencimento" da
# Energisa; guardado em faturas_energisa, o PDF leva o sufixo "_alerta" no nome
ORIGEM_ALERTA = "alerta de vencimento"
SUFIXO_ALERTA = "_alerta"


def origem_pelo_nome(caminho_pdf: str) -> str:
    """Origem da fatura pelo nome do arquivo: ORIGEM_ALERTA para o modelo EnerCB, senão vazio."""
    nome = os.path.basename(caminho_pdf).lower()
    return ORIGEM_ALERTA if "enercb" in nome or os.path.splitext(nome)[0].endswith(SUFIXO_ALERTA) else ""


_MESES_CURTOS = {"JAN": "01", "FEV": "02", "MAR": "03", "ABR": "04", "MAI": "05", "JUN": "06",
                 "JUL": "07", "AGO": "08", "SET": "09", "OUT": "10", "NOV": "11", "DEZ": "12"}
# PDFs baixados do site da Energisa: a referência vem colada no vencimento, por extenso
# ("Novembro / 202626/11/2026 R$ 504,28") ou abreviada antes dele ("OUT/2026 16/11/2026 R$ 299,18")
_RE_REF_EXTENSO_SITE = re.compile(r'([A-Za-zÇç]{4,9})\s*/\s*(\d{4})\s*\d{2}/\d{2}/\d{4}\s+R\$')
_RE_REF_CURTA_SITE = re.compile(r'\b([A-Za-zÇç]{3})/(\d{4})\s+\d{2}/\d{2}/\d{4}\s+R\$')


# Consumo em kWh, só por linhas inequívocas: sem elas fica vazio (melhor que um número errado na
# observação). As regras genéricas antigas ("Consumo kWh ...", "KWH ...") pegavam valores em R$
# da tabela de itens, como o "Custo de Disponibilidade KWH 130,98" da fatura de taxa mínima.
_RES_CONSUMO = (
    # Site: "Consumo em kWh KWH 385.00 1,309830 504,28 ..."
    re.compile(r'Consumo em kWh KWH (\d[\d\.,]*) '),
    # Leitura do medidor, "anterior atual constante consumo":
    # "Energia ativa em kWh Ponta 25.907 26.007 1 100" ou "kWh Total 58 88 1 30"
    re.compile(r'Energia ativa em kWh (?:Ponta )?[\d\.]+ [\d\.]+ \d+ (\d+)\b'),
    re.compile(r'kWh Total \d+ \d+ \d+ (\d+)\b'),
    # E-mail: a quantidade sozinha na linha, "KWH 152,00"
    re.compile(r'^KWH (\d[\d\.]*,\d{2})\s*$', re.MULTILINE),
)


def _consumo_kwh(texto: str) -> str:
    """Consumo em kWh da fatura, sem as casas decimais zeradas ("1,200.00" ou "152,00"); vazio se não achar."""
    for padrao in _RES_CONSUMO:
        achado = padrao.search(texto)
        if achado:
            consumo = achado.group(1).strip()
            # Alguns PDFs do site trazem a quantidade no formato americano: "1,200.00", "385.00"
            if re.fullmatch(r'\d{1,3}(?:,\d{3})*\.\d{2}', consumo):
                consumo = consumo.replace(",", "").removesuffix(".00")
            elif consumo.endswith(",00"):  # pt-BR: "152,00" -> "152"
                consumo = consumo.removesuffix(",00")
            return consumo
    return ""


def _referencia_do_site(texto: str) -> str:
    """Referência "MM/AAAA" dos PDFs baixados do site da Energisa, ou vazio se não achar."""
    for padrao in (_RE_REF_EXTENSO_SITE, _RE_REF_CURTA_SITE):
        for achado in padrao.finditer(texto):
            mes = _MESES_CURTOS.get(achado.group(1)[:3].upper().replace("Ç", "C"))
            if mes:
                return f"{mes}/{achado.group(2)}"
    return ""


class PdfExtractor:
    """
    Extrator de dados estruturados a partir do arquivo PDF da fatura Energisa.
    """

    @staticmethod
    def extrair_dados_fatura(caminho_pdf: str) -> dict:
        """
        Lê o PDF e extrai as informações da fatura.

        Args:
            caminho_pdf (str): Caminho absoluto do PDF na máquina.

        Returns:
            dict: Dados extraídos {"uc", "valor", "vencimento", "numero_fatura", "referencia",
            "codigo_debito", "origem", "texto"}; "origem" vem do nome do arquivo (`origem_pelo_nome`)
        """
        dados = {
            "uc": "",
            "valor": 0.0,
            "vencimento": "",
            "numero_fatura": "",
            "emissao": "",
            "referencia": "",
            "consumo": "",
            "codigo_debito": "",
            "origem": origem_pelo_nome(caminho_pdf),
            "texto": ""
        }

        try:
            reader = PdfReader(caminho_pdf)
            texto = ""
            for page in reader.pages:
                texto_page = page.extract_text()
                if texto_page:
                    texto += texto_page + "\n"

            dados["texto"] = texto

            # 1. Extração do Número da UC (Unidade Consumidora)
            # Padrão da Energisa no PDF: "Número da UC\n890.005.051-36" ou semelhante.
            # Também tentamos o formato com pontos/hífen ou direto.
            uc_match = re.search(r'Número\s+da\s+UC\s*[\r\n]+([\d\.\-]+)', texto, re.IGNORECASE)
            if not uc_match:
                # Fallback Regex para os formatos X.XXX.XXX.XXX-XX, XXX.XXX.XXX-XX ou XX.XXX.XXX-XX
                uc_match = re.search(r'\d+(?:\.\d{3})+-\d{2}', texto)
            if not uc_match:
                # Layout antigo: número puro antes de "DOM.  ENT.:" (ex: "64348DOM.  ENT.:")
                uc_match = re.search(r'(\d{4,8})DOM\.?\s+ENT', texto, re.IGNORECASE)
            if not uc_match:
                # Layout antigo: "MATRÍCULA: 64348-2026-4-1" ou "CADASTRE...CÓDIGO: 0000064348-6"
                uc_match = re.search(r'MATRÍCULA:\s*(\d{4,8})', texto, re.IGNORECASE)

            if uc_match:
                dados["uc"] = uc_match.group(1).strip() if uc_match.groups() else uc_match.group(0).strip()

            # 2. Extração do Mês de Referência (REF: MÊS / ANO)
            # Padrão: "Julho / 2026" ou "07/2026"
            ref_match = re.search(r'REF:\s*MÊS\s*/\s*ANO\s*[\r\n]+([a-zA-Zç]+)\s*/\s*(\d{4})', texto, re.IGNORECASE)
            if ref_match:
                meses_dict = {
                    "janeiro": "01", "fevereiro": "02", "março": "03", "abril": "04",
                    "maio": "05", "junho": "06", "julho": "07", "agosto": "08",
                    "setembro": "09", "outubro": "10", "novembro": "11", "dezembro": "12"
                }
                mes_ext = ref_match.group(1).strip().lower()
                ano = ref_match.group(2).strip()
                mes_num = meses_dict.get(mes_ext, "01")
                dados["referencia"] = f"{mes_num}/{ano}"
            else:
                # Procura por "Referência: 07/2026" no texto (vindo do corpo do e-mail ou do próprio PDF)
                ref_match_alt = re.search(r'Referência:\s*(\d{2}/\d{4})', texto, re.IGNORECASE)
                if ref_match_alt:
                    dados["referencia"] = ref_match_alt.group(1).strip()
                else:
                    ref_curta = re.search(_RE_DATA_REF_VALOR, texto)
                    if ref_curta and ref_curta.group(2) and ref_curta.group(2)[:3].upper() in _MESES_CURTOS:
                        mes, ano = ref_curta.group(2).split("/")
                        dados["referencia"] = f"{_MESES_CURTOS[mes.upper()]}/{ano}"
                    else:
                        dados["referencia"] = _referencia_do_site(texto)

            # 3. Extração da Data de Vencimento
            # Padrão: "VENCIMENTO\n26/07/2026" ou "26/07/2026" perto de vencimento
            venc_match = re.search(r'VENCIMENTO\s*[\r\n]+(\d{2}/\d{2}/\d{4})', texto, re.IGNORECASE)
            if not venc_match:
                # Procura por datas comuns antes da expressão R$ valor (padrão de tabela unida do pypdf).
                # No modelo EnerCB (e-mail "Alerta de Vencimento") a referência vem no meio:
                # "01/09/2026 AGO/2026 R$ 81,41"
                venc_match = re.search(_RE_DATA_REF_VALOR, texto)
            if not venc_match:
                # Procura por datas comuns próximas à palavra "vencimento"
                venc_match = re.search(r'vencimento\b.{1,20}(\d{2}/\d{2}/\d{4})', texto, re.IGNORECASE | re.DOTALL)
            if not venc_match:
                # Fallback para data concatenada na linha de Nº FATURA
                venc_match = re.search(r'Nº\s+FATURA\s*[\r\n]+(?:\d+)?(\d{2}/\d{2}/\d{4})', texto, re.IGNORECASE)
            if venc_match:
                dados["vencimento"] = venc_match.group(1).strip() if venc_match.groups() else venc_match.group(0).strip()

            # 4. Extração do Valor
            # Padrão: "TOTAL A PAGAR\nR$ 167,48"
            valor_match = re.search(r'TOTAL\s+A\s+PAGAR\s*[\r\n]+(?:R\$\s*)?([\d\.,]+)', texto, re.IGNORECASE)
            if not valor_match:
                # Procura por "R$ 167,48" ou similar na linha de total a pagar ou matrícula
                valor_match = re.search(r'TOTAL\s+A\s+PAGAR\s+R\$\s*([\d\.,]+)', texto, re.IGNORECASE)
            if not valor_match:
                # Layout antigo: "R$ 877,69" aparece na mesma linha da referência
                # Captura o valor após "R$" que vem depois de uma data (dd/mm/aaaa R$ nnn,nn)
                valor_match = re.search(_RE_DATA_REF_VALOR, texto)
                if valor_match:
                    valor_match = re.search(r'R\$\s*([\d\.,]+)', valor_match.group(0))
            if not valor_match:
                # Layout antigo: "TOTAL: 877,69" (sem "A PAGAR")
                valor_match = re.search(r'TOTAL:\s*([\d\.,]+)', texto, re.IGNORECASE)
            if valor_match:
                valor_str = valor_match.group(1).strip().replace('.', '').replace(',', '.')
                try:
                    dados["valor"] = float(valor_str)
                except ValueError:
                    pass

            # 5. Extração do Número da Fatura / Nota Fiscal
            # Padrão: "NOTA FISCAL Nº: 017.268.416" ou "Nº FATURA\n17268416"
            nf_match = re.search(r'NOTA\s+FISCAL\s+N[º°o]\.?\s*:?\s*(\d[\d\.]*)', texto, re.IGNORECASE)
            if nf_match:
                dados["numero_fatura"] = nf_match.group(1).strip().replace('.', '')
            else:
                nf_match_alt = re.search(r'Nº\s+FATURA\s*[\r\n]+(\d+)', texto, re.IGNORECASE)
                if nf_match_alt:
                    dados["numero_fatura"] = nf_match_alt.group(1).strip()

            # 6. Extração da Data de Emissão
            # Padrão: "DATA DE EMISSÃO:07/07/2026" ou "Data de Apresentação: 09/07/2026"
            emissao_match = re.search(r'DATA\s+DE\s+EMISSÃO\s*:\s*(\d{2}/\d{2}/\d{4})', texto, re.IGNORECASE)
            if not emissao_match:
                emissao_match = re.search(r'Apresentação\s*:\s*(\d{2}/\d{2}/\d{4})', texto, re.IGNORECASE)
            if not emissao_match:
                # EnerCB: "DATA EMISSÃO/APRESENTAÇÃO:" sai sem a data no texto extraído; a data é a
                # mesma de "fica disponível para pagamento a partir de 10/08/2026"
                emissao_match = re.search(r'dispon[íi]vel\s+para\s+pagamento\s+a\s+partir\s+de\s+(\d{2}/\d{2}/\d{4})',
                                          texto, re.IGNORECASE)
            if emissao_match:
                dados["emissao"] = emissao_match.group(1).strip()

            # 7. Extração do Consumo (kWh)
            dados["consumo"] = _consumo_kwh(texto)

            # 8. Código de débito automático da UC
            # Padrão: "DÉBITO AUTOMÁTICO UTILIZANDO O CÓDIGO: 0009876543-2". Sem o traço, é o
            # "ID" que o banco põe no débito ("DEBITO CONVENIOS-ENERGI 70 ID 00098765432 ...").
            # O modelo EnerCB já traz o número sem o traço: "...UTILIZANDO O CÓDIGO: 00012345678".
            codigo_match = re.search(r'D[ÉE]BITO\s+AUTOM[ÁA]TICO\s+UTILIZANDO\s+O\s+C[ÓO]DIGO\s*:\s*(\d+)(?:\s*-\s*(\d))?',
                                     texto, re.IGNORECASE)
            if codigo_match:
                dados["codigo_debito"] = codigo_match.group(1) + (codigo_match.group(2) or "")

        except Exception as e:
            logging.error(f"Erro ao ler PDF de fatura {caminho_pdf}: {e}", exc_info=True)

        return dados
