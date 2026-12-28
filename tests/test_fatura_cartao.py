"""Fatura do cartão: leitura do XLS e decisão da baixa das compras (Fase 4)."""

import pytest

from controllers import baixa_cartao as bc
from controllers.baixa_contas_pagar import BAIXAR, EMPATE, SEM_PROVISAO, ParcelaSiga
from models.xls_fatura_cartao import TIPO_FATURA_CARTAO, eh_fatura_cartao, ler_fatura_cartao


class PlanilhaFalsa:
    """Imita a aba do xlrd (nrows e row_values)."""

    def __init__(self, linhas):
        self._linhas = linhas
        self.nrows = len(linhas)
        self.ncols = max(len(linha) for linha in linhas)

    def cell_value(self, r, c):
        linha = self._linhas[r]
        return linha[c] if c < len(linha) else ""


# Formato do XLS real do Sicredi (dados fictícios)
LINHAS = [
    ["", "", "", ""],
    ["Associado:", "CONGREGACAO CRISTA NO BRASIL", "", ""],
    ["Conta Corrente:", "11111-1", "", ""],
    ["Cartão Sicredi Visa Empresarial - Extrato Mensal", "", "", ""],
    ["Data de Vencimento:", "13/10/2026", "", ""],
    ["Valor Total(R$):", "1.172,12", "", ""],
    ["Histórico de Despesas", "", "", ""],
    ["Cartão: 4960.45XX.XXXX.0119 - PORTADOR TESTE", "", "", ""],
    ["Data", "Descrição", "Parcela", "Valor (R$)"],
    ["24/09/2026", "DELICATESSEN PANIFIC", "01/01", "182,12"],
    ["19/09/2026", "PADARIA EXEMPLO DE", "01/01", "990,00"],
    ["13/09/2026", "Pag Fat Deb Cc", "01/01", "-3.747,26"],
    ["Total R$:", "1.172,12", "", ""],
]


def fatura():
    return ler_fatura_cartao(PlanilhaFalsa(LINHAS), "fatura.xls")


def test_le_a_fatura_e_ignora_o_pagamento_anterior():
    assert eh_fatura_cartao(PlanilhaFalsa(LINHAS))
    f = fatura()
    assert (f["tipo_extrato"], f["conta_id"], f["vencimento"], f["total"]) == (TIPO_FATURA_CARTAO, "11111-1",
                                                                               "13/10/2026", 1172.12)
    assert [(c["descricao"], c["valor"], c["portador"]) for c in f["compras"]] == [
        ("DELICATESSEN PANIFIC", 182.12, "PORTADOR TESTE"), ("PADARIA EXEMPLO DE", 990.0, "PORTADOR TESTE")]


def test_compras_que_nao_somam_o_total_recusam_o_arquivo():
    linhas = [list(linha) for linha in LINHAS]
    linhas[5][1] = "2.000,00"
    with pytest.raises(ValueError):
        ler_fatura_cartao(PlanilhaFalsa(linhas))


def parcela(numero, fornecedor, valor, vencimento="13/10/2026", status="Lançado"):
    return ParcelaSiga(numero, fornecedor, valor, status, f"{numero:0>8}-0000-0000-0000-000000000000", vencimento)


DEBITO = bc.debitos_de_fatura([{"data": "13/10/2026", "valor": -1172.12, "descricao": "DEB.CTA.FATURA-123"}])[0]


def test_reconhece_o_debito_e_a_fatura():
    assert (DEBITO.valor, DEBITO.tipo) == (1172.12, bc.CARTAO)
    assert bc.fatura_do_debito(DEBITO, [fatura()]) is not None
    assert bc.fatura_do_debito(DEBITO, [{**fatura(), "total": 10.0}]) is None


def test_todas_as_compras_com_provisao_baixam_juntas():
    parcelas = [parcela("101", "DELICATESSEN PANIFICADORA LTDA", 182.12),
                parcela("102", "PADARIA EXEMPLO DE MOVEIS", 990.0),
                parcela("103", "OUTRO", 990.0, vencimento="13/12/2026")]   # fora da janela
    d = bc.decidir_fatura(DEBITO, fatura(), parcelas)
    assert d.acao == BAIXAR and [p.numero for p in d.parcelas] == ["101", "102"]


def test_compra_sem_provisao_ou_empate_vira_pendencia():
    so_uma = [parcela("101", "DELICATESSEN PANIFICADORA LTDA", 182.12)]
    d = bc.decidir_fatura(DEBITO, fatura(), so_uma)
    assert d.acao == SEM_PROVISAO and "de 2 compra(s), 1 sem provisão" in d.motivo
    assert d.pendencias == (("19/09/2026", "PADARIA EXEMPLO DE", 990.0, "sem provisão"),)
    duas = so_uma + [parcela("201", "LOJA A", 990.0), parcela("202", "LOJA B", 990.0)]
    assert bc.decidir_fatura(DEBITO, fatura(), duas).acao == EMPATE


def test_empate_desfeito_pela_provisao_ja_paga():
    base = [parcela("101", "DELICATESSEN PANIFICADORA LTDA", 182.12)]
    uma_paga = base + [parcela("201", "PADARIA EXEMPLO A", 990.0, status=bc.PAGO), parcela("202", "PADARIA EXEMPLO B", 990.0)]
    d = bc.decidir_fatura(DEBITO, fatura(), uma_paga)
    assert d.acao == BAIXAR and [p.numero for p in d.parcelas] == ["101", "202"]
    todas_pagas = [parcela("101", "DELICATESSEN PANIFICADORA LTDA", 182.12, status=bc.PAGO),
                   parcela("201", "PADARIA EXEMPLO A", 990.0, status=bc.PAGO), parcela("202", "PADARIA EXEMPLO B", 990.0, status=bc.PAGO)]
    assert bc.decidir_fatura(DEBITO, fatura(), todas_pagas).acao == bc.JA_BAIXADA


def test_sem_xls_da_fatura_avisa():
    d = bc.decidir_fatura(DEBITO, None, [])
    assert d.acao == SEM_PROVISAO and "XLS" in d.motivo


def test_compra_com_desconto_e_identificada_e_fica_para_a_tesouraria():
    parcelas = [parcela("101", "DELICATESSEN PANIFICADORA LTDA", 182.12),
                parcela("102", "PADARIA EXEMPLO DE MOVEIS", 1000.0)]   # nota de 1.000, cartão cobrou 990
    d = bc.decidir_fatura(DEBITO, fatura(), parcelas)
    assert d.acao == bc.COM_DESCONTO and "desconto R$ 10,00" in d.motivo
    assert [p.numero for p in d.parcelas] == ["101", "102"]


def test_desconto_so_com_fornecedor_parecido_e_ate_10_por_cento():
    outro_nome = [parcela("101", "DELICATESSEN PANIFICADORA LTDA", 182.12), parcela("102", "LOJA X", 1000.0)]
    assert bc.decidir_fatura(DEBITO, fatura(), outro_nome).acao == SEM_PROVISAO
    grande = [parcela("101", "DELICATESSEN PANIFICADORA LTDA", 182.12),
              parcela("102", "PADARIA EXEMPLO DE MOVEIS", 1200.0)]
    assert bc.decidir_fatura(DEBITO, fatura(), grande).acao == SEM_PROVISAO


def test_fatura_nao_baixada_vira_alerta_no_painel_e_lista_as_compras_no_excel(tmp_path):
    from openpyxl import load_workbook

    from controllers.baixa_contas_pagar import ResultadoPagamento, linhas_do_painel
    from controllers.prova_real import ResultadoExtrato
    from controllers.relatorio_lote import gerar

    d = bc.decidir_fatura(DEBITO, fatura(), [parcela("101", "DELICATESSEN PANIFICADORA LTDA", 182.12)])
    linhas = linhas_do_painel([ResultadoPagamento(d, d.acao)])
    assert [n for n, _ in linhas] == ["alerta", "alerta"] and "fatura do cartão" in linhas[0][1]
    assert linhas[1][1].strip() == "• 19/09/2026 · PADARIA EXEMPLO DE · R$ 990,00"
    assert linhas_do_painel([ResultadoPagamento(bc.decidir_fatura(DEBITO, None, []), SEM_PROVISAO)])[0][0] == "alerta"

    extrato = ResultadoExtrato("1", "10125", "DR", "CORRENTE", "conciliado", baixas_cp=[ResultadoPagamento(d, d.acao)])
    gerar({"extratos": [extrato]}, str(tmp_path / "lote.xlsx"))
    ws = load_workbook(tmp_path / "lote.xlsx")["Baixas de Boletos e PIX"]
    linhas_excel = list(ws.iter_rows(min_row=2, values_only=True))
    assert len(linhas_excel) == 2
    assert f"{linhas_excel[1][2]:%d/%m/%Y}" == "19/09/2026"
    assert linhas_excel[1][3:5] == (990.0, "PADARIA EXEMPLO DE")
    assert "sem provisão" in linhas_excel[1][8]



def _compra(valor, descricao="PADARIA EXEMPLO DE", data="19/09/2026"):
    return {"data": data, "descricao": descricao, "valor": valor}


def test_uma_provisao_para_cada_compra_igual_nao_e_empate():
    f = {**fatura(), "compras": [_compra(625.0), _compra(625.0, data="25/09/2026")]}
    iguais = [parcela("1", "PAIVA LTDA", 625.0), parcela("2", "PAIVA LTDA", 625.0)]
    # A de outro fornecedor, que não vence com a fatura, não entra na conta
    de_fora = parcela("3", "CONSTRUTORA", 625.0, vencimento="24/10/2026")
    d = bc.decidir_fatura(DEBITO, f, [*iguais, de_fora])
    assert d.acao == BAIXAR and sorted(p.numero for p in d.parcelas) == ["1", "2"]
    assert bc.decidir_fatura(DEBITO, f, [*iguais, parcela("4", "OUTRA", 625.0)]).acao == EMPATE


def test_compra_sem_provisao_aponta_a_de_valor_quase_igual():
    f = {**fatura(), "compras": [_compra(95.25, "MERCADO A"), _compra(989.57, "MERCADO B")]}
    d = bc.decidir_fatura(DEBITO, f, [parcela("4684", "FULANO LTDA", 92.25)])
    assert d.acao == SEM_PROVISAO and "4684 de FULANO LTDA, R$ 92,25" in d.pendencias[0][3]
    assert d.pendencias[1][3] == "sem provisão"
