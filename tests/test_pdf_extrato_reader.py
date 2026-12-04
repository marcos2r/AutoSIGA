from types import SimpleNamespace

import pytest

from controllers.catalogo_contas import mesmo_extrato
from controllers.classificador_extrato import ENERGIA, classificar
from models import pdf_extrato_reader
from models.pdf_extrato_reader import PdfExtratoReader
from models.xls_reader import ExtratoNaoSuportadoError
from ui.lote_extratos import _prioridade_extrato


def _mock_pdf(monkeypatch, tmp_path, paginas: list[str], nome: str = "extrato.pdf") -> str:
    """Cria arquivo placeholder e substitui pypdf.PdfReader para devolver o texto das páginas."""
    caminho = tmp_path / nome
    caminho.write_bytes(b"%PDF-1.4\n")

    class _FakeReader:
        def __init__(self, _path):
            self.pages = [SimpleNamespace(extract_text=lambda p=txt: p) for txt in paginas]

    monkeypatch.setattr(pdf_extrato_reader, "PdfReader", _FakeReader)
    return str(caminho)


def test_pdf_conta_corrente_multiplas_paginas_energia_e_futuros(monkeypatch, tmp_path):
    p1 = "\n".join([
        "Associado: CONGREGACAO CRISTA NO BRASIL",
        "Cooperativa: 0903",
        "Conta: 58416-3",
        "Extrato (Período de 01/11/2026 a 30/11/2026)",
        "Data Descrição Documento Valor (R$) Saldo (R$)",
        "SALDO ANTERIOR 1,00",
        "03/11/2026 DEBITO CONVENIOS 15413826000150 ENERGISA MS ID 0 ENERGI 70 -168,90 -167,90",
        "09/11/2026 LIQUIDACAO BOLETO 19427033000140 ARQUIVEI SERVIC -280,63 -448,53",
    ])
    p2 = "\n".join([
        "09/11/2026 RESG.APLIC.FIN.AVISO PREV CAPTACAO 448,53 0,00",
        "Lançamentos Futuros (Próximos 30 dias)",
        "14/12/2026 DEB.CTA.FATURA -5.493,85",
        "Sicredi Fone 3003 4770",
    ])
    caminho = _mock_pdf(monkeypatch, tmp_path, [p1, p2], "cc.pdf")

    dados = PdfExtratoReader.parse_file(caminho)

    assert dados["banco"] == "748"
    assert dados["conta_id"] == "58416-3"
    assert dados["data_inicial"] == "01/11/2026"
    assert dados["data_final"] == "30/11/2026"
    assert dados["saldo_atual"] == 0.0
    assert dados["data_saldo"] == "30/11/2026"
    assert len(dados["transacoes"]) == 3
    tx_energia = dados["transacoes"][0]
    assert classificar(tx_energia).categoria == ENERGIA
    assert tx_energia["descricao"] == "DEBITO CONVENIOS-ENERGI 70 15413826000150 ENERGISA MS ID"


def test_pdf_conta_corrente_saldo_divergente_fica_none(monkeypatch, tmp_path):
    p1 = "\n".join([
        "Cooperativa: 0903",
        "Conta: 58416-3",
        "Extrato (Período de 01/11/2026 a 30/11/2026)",
        "SALDO ANTERIOR 10,00",
        "09/11/2026 LIQUIDACAO BOLETO FORNECEDOR -5,00 99,99",
    ])
    caminho = _mock_pdf(monkeypatch, tmp_path, [p1], "cc_div.pdf")

    dados = PdfExtratoReader.parse_file(caminho)

    assert dados["saldo_atual"] is None
    assert dados["data_saldo"] is None


def test_pdf_aplicacao_sicredinvest_deduplica_quebra_de_pagina(monkeypatch, tmp_path):
    p1 = "\n".join([
        "2026-12-01 04:45:13\xa0Impresso em\xa0584163\xa0Conta Corrente:\xa00903Cooperativa:",
        "Associado:\xa0CONGREGACAO CRISTA NO BRASIL",
        "SICREDINVEST AUTOMATICOProduto:",
        "11/2026a11/2026Período de Consulta:",
        "Extrato de Aplicação - Depósito a Prazo - Simplificado -",
        "Consolidado",
        "Data Histórico Valor (R$)",
        "31/10/2026 Saldo Anterior 1.000,00",
        "10/11/2026 Resgates 200,00",
        "10/11/2026 Rendimentos 5,00",
    ])
    p2 = "\n".join([
        "Sicredi Fone 3003 4770 (Capitais e Regiões Metropolitanas)",
        "Ouvidoria 0800 646 2519",
        "10/11/2026 Rendimentos 5,00",
        "12/11/2026 Aplicacoes 300,00",
        "30/11/2026 Saldo Atual 1.105,00",
        "Posição para Saque",
        "Posição em 30/11/2026 Valor (R$)",
        "Saldo Atual 1.105,00",
    ])
    caminho = _mock_pdf(monkeypatch, tmp_path, [p1, p2], "aplic.pdf")

    dados = PdfExtratoReader.parse_file(caminho)

    assert dados["tipo_extrato"] == "APLICACAO"
    assert dados["produto"] == "SICREDINVEST AUTOMATICO"
    assert dados["conta_id"] == "58416-3"
    assert dados["saldo_anterior"] == 1000.00
    assert dados["saldo_atual"] == 1105.00
    assert dados["data_saldo"] == "30/11/2026"
    assert dados["data_inicial"] == "01/11/2026"
    assert dados["data_final"] == "30/11/2026"
    assert len(dados["movimentos"]) == 3
    assert len(dados["transacoes"]) == 1
    assert dados["transacoes"][0]["valor"] == 5.00


def test_pdf_aplicacao_poupanca_quatro_colunas_e_corte_resumo(monkeypatch, tmp_path):
    p1 = "\n".join([
        "58308-2Conta Poupança:",
        "POUPANCA TRADICIONALProduto:",
        "11/2026a11/2026Período de Consulta:",
        "Extrato de Aplicação - Movimento Poupança",
        "Data Histórico Valor (R$) Saldo",
        "31/10/2026 SALDO ANTERIOR 2.715,14 2.715,14",
        "06/11/2026 CAPITALIZ. REND. JR 11,49 2.726,63",
        "06/11/2026 CAPITALIZ. REND. CM 3,69 2.730,32",
        "30/11/2026 SALDO ATUAL 2.730,32 2.730,32",
        "Resumo por Período",
        "06/11/2026 LINHA DO RESUMO 99,99",
    ])
    caminho = _mock_pdf(monkeypatch, tmp_path, [p1], "poupanca.pdf")

    dados = PdfExtratoReader.parse_file(caminho)

    assert dados["tipo_extrato"] == "APLICACAO"
    assert dados["produto"] == "POUPANCA TRADICIONAL"
    assert dados["conta_id"] == "58308-2"
    assert dados["saldo_anterior"] == 2715.14
    assert dados["saldo_atual"] == 2730.32
    assert len(dados["movimentos"]) == 2
    assert [t["valor"] for t in dados["transacoes"]] == [11.49, 3.69]


def test_pdf_erros_e_capital_social(monkeypatch, tmp_path):
    with pytest.raises(FileNotFoundError):
        PdfExtratoReader.parse_file(str(tmp_path / "inexistente.pdf"))

    vazio = _mock_pdf(monkeypatch, tmp_path, [""], "vazio.pdf")
    with pytest.raises(ValueError, match="não contém texto extraível"):
        PdfExtratoReader.parse_file(vazio)

    cap = _mock_pdf(monkeypatch, tmp_path, ["Extrato Capital Social\nConta: 58416-3"], "cap.pdf")
    with pytest.raises(ExtratoNaoSuportadoError, match="Capital Social"):
        PdfExtratoReader.parse_file(cap)

    outro = _mock_pdf(monkeypatch, tmp_path, ["Boleto bancário qualquer"], "outro.pdf")
    with pytest.raises(ValueError, match="não corresponde"):
        PdfExtratoReader.parse_file(outro)


def test_deduplicacao_e_prioridade_ofx_sobre_xls_e_pdf():
    ofx_cc = {
        "caminho_arquivo": "10125.ofx",
        "banco": "748",
        "conta_id": "9030000000584163",
        "data_inicial": "01/11/2026",
        "data_final": "30/11/2026",
        "saldo_atual": 0.0,
        "transacoes": [{"data": "09/11/2026", "valor": -280.63}],
    }
    pdf_cc = {
        "caminho_arquivo": "10125.pdf",
        "banco": "748",
        "conta_id": "58416-3",
        "data_inicial": "01/11/2026",
        "data_final": "30/11/2026",
        "saldo_atual": 0.0,
        "transacoes": [{"data": "09/11/2026", "valor": -280.63}],
    }
    xls_aplic = {
        "caminho_arquivo": "10395.xls",
        "banco": "748",
        "conta_id": "58416-3",
        "tipo_extrato": "APLICACAO",
        "produto": "SICREDINVEST AUTOMATICO",
        "data_inicial": "01/11/2026",
        "data_final": "30/11/2026",
        "saldo_atual": 89938.0,
    }
    pdf_aplic = dict(xls_aplic, caminho_arquivo="10395.pdf")
    parcial = {"caminho_arquivo": "pix.xlsx", "movimentos_completos": False}

    assert mesmo_extrato(ofx_cc, pdf_cc)
    assert mesmo_extrato(xls_aplic, pdf_aplic)
    assert (
        _prioridade_extrato(ofx_cc)
        < _prioridade_extrato(xls_aplic)
        < _prioridade_extrato(pdf_cc)
        < _prioridade_extrato(parcial)
    )
