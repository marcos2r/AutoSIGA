"""Decisão de baixa das faturas de energia pelo extrato (dados fictícios)."""

import pytest

from controllers.baixa_energia import (
    APROVADO,
    BAIXAR,
    EMPATE,
    ESTORNADO,
    JA_BAIXADA,
    LANCADO,
    OUTRA_FATURA,
    PAGO,
    SEM_FATURA,
    SEM_PROVISAO,
    VALOR_DIFERENTE,
    ProvisaoSiga,
    decidir_baixas,
    ler_debitos,
    resumo_decisao,
)
from models.indice_faturas_energia import FaturaEnergia

COD_A = "00012345678"
COD_B = "00087654321"


def _debito(data, valor, codigo=COD_A):
    return {"data": data, "valor": -valor,
            "descricao": f"DEBITO CONVENIOS-ENERGI 70 ID {codigo} ENERGISA MS 00000000000100"}


def _fatura(numero, valor, vencimento="26/08/2026", codigo=COD_A, uc="1.234.567.051-00"):
    return FaturaEnergia(numero, uc, valor, vencimento, codigo)


def _prov(numero, valor, status=LANCADO, guid=None):
    return ProvisaoSiga(numero, valor, status, guid or f"G-{numero}-{status}")


INDICE = {
    COD_A: [_fatura("017000001", 133.48), _fatura("017000000", 120.00, vencimento="26/07/2026")],
    COD_B: [_fatura("017000002", 133.48, codigo=COD_B, uc="9.876.543.051-00")],
}


def _acoes(decisoes):
    return [(d.acao, d.provisao.numero if d.provisao else None) for d in decisoes]


def test_ler_debitos_ignora_outros_movimentos():
    transacoes = [_debito("26/08/2026", 133.48), {"data": "26/08/2026", "valor": -50.0, "descricao": "PAGAMENTO PIX"}]
    debitos, estornos = ler_debitos(transacoes)
    assert [(d.data, d.valor, d.codigo) for d in debitos] == [("26/08/2026", 133.48, COD_A)]
    assert estornos == []


def test_baixa_quando_codigo_valor_e_numero_apontam_uma_provisao():
    decisoes = decidir_baixas([_debito("26/08/2026", 133.48)], INDICE, [_prov("017000001", 133.48)])

    assert _acoes(decisoes) == [(BAIXAR, "017000001")]
    assert decisoes[0].precisa_aprovar


def test_provisao_ja_aprovada_so_precisa_baixar():
    decisoes = decidir_baixas([_debito("26/08/2026", 133.48)], INDICE, [_prov("017000001", 133.48, APROVADO)])
    assert decisoes[0].acao == BAIXAR and not decisoes[0].precisa_aprovar


def test_mesmo_valor_em_duas_ucs_e_o_codigo_que_desempata():
    provisoes = [_prov("017000001", 133.48), _prov("017000002", 133.48)]

    decisoes = decidir_baixas([_debito("26/08/2026", 133.48, COD_B), _debito("26/08/2026", 133.48)],
                              INDICE, provisoes)

    assert _acoes(decisoes) == [(BAIXAR, "017000002"), (BAIXAR, "017000001")]


def test_numero_sem_zeros_a_esquerda_no_siga_tambem_casa():
    decisoes = decidir_baixas([_debito("26/08/2026", 133.48)], INDICE, [_prov("17000001", 133.48)])
    assert decisoes[0].acao == BAIXAR


@pytest.mark.parametrize("debito, provisoes, acao", [
    (_debito("26/08/2026", 133.48, "00000000001"), [_prov("9", 133.48)], SEM_FATURA),  # lançada à mão?
    (_debito("26/08/2026", 133.48, "00000000001"), [], SEM_PROVISAO),                # nada no SIGA
    (_debito("26/12/2026", 133.48), [], SEM_FATURA),                                 # nenhum vencimento perto
    (_debito("26/08/2026", 140.15), [_prov("017000001", 133.48)], VALOR_DIFERENTE),  # multa ou juros
    (_debito("26/08/2026", 133.48), [], SEM_PROVISAO),                               # fatura não lançada
    (_debito("26/08/2026", 133.48), [_prov("017000001", 133.48, PAGO)], JA_BAIXADA),
    (_debito("26/08/2026", 133.48), [_prov("017000001", 150.00)], VALOR_DIFERENTE),  # provisão com outro valor
    (_debito("26/08/2026", 133.48), [_prov("017000001", 133.48, guid="X"),
                                     _prov("017000001", 133.48, APROVADO, guid="Y")], EMPATE),
])
def test_casos_em_que_nada_e_baixado(debito, provisoes, acao):
    decisoes = decidir_baixas([debito], INDICE, provisoes)
    assert decisoes[0].acao == acao
    assert decisoes[0].motivo


@pytest.mark.parametrize("provisoes, acao, trecho", [
    ([_prov("017000001", 133.48)], VALOR_DIFERENTE, "em aberto no SIGA (lançado): possível multa ou juros"),
    ([_prov("17000001", 133.48, APROVADO)], VALOR_DIFERENTE, "em aberto no SIGA (aprovado)"),
    ([_prov("017000001", 133.48, PAGO)], OUTRA_FATURA, "já está paga no SIGA"),
    ([_prov("017000009", 99.00)], SEM_PROVISAO, "não há provisão no SIGA"),
    # a provisão com o valor do débito pesa mais que a hipótese de multa
    ([_prov("017000001", 133.48), _prov("017000009", 160.15)], OUTRA_FATURA, "provisão 017000009 de R$ 160,15"),
])
def test_valor_diferente_diz_o_que_ha_no_siga_e_o_vencimento(provisoes, acao, trecho):
    decisao = decidir_baixas([_debito("28/08/2026", 160.15)], INDICE, provisoes)[0]
    assert decisao.acao == acao and trecho in decisao.motivo
    assert "fatura 017000001 (vence 26/08/2026) é de R$ 133,48" in decisao.motivo
    assert ("multa" in decisao.motivo) == (acao == VALOR_DIFERENTE)


def test_valor_diferente_cita_a_fatura_que_vence_mais_perto_do_debito():
    indice = {COD_A: list(reversed(INDICE[COD_A]))}  # a mais antiga vem primeiro
    decisao = decidir_baixas([_debito("26/08/2026", 160.15)], indice, [])[0]
    assert decisao.fatura.numero == "017000001"


def test_painel_mostra_o_valor_da_fatura_quando_difere_do_debito():
    from controllers.baixa_energia import linhas_do_painel, resultados_sem_execucao

    decisoes = decidir_baixas([_debito("26/08/2026", 160.15)], INDICE, [])
    assert "é de R$ 133,48 e o débito de R$ 160,15" in linhas_do_painel(resultados_sem_execucao(decisoes))[-1][1]


def test_toda_situacao_de_energia_tem_acao_no_relatorio():
    from controllers.acoes_relatorio import _ACAO_ENERGIA

    assert _ACAO_ENERGIA[OUTRA_FATURA] == "Conferir a fatura de energia"


def test_duas_faturas_da_mesma_uc_com_o_mesmo_valor_e_empate():
    indice = {COD_A: [_fatura("017000001", 133.48, "26/08/2026"), _fatura("017000009", 133.48, "22/08/2026")]}
    decisoes = decidir_baixas([_debito("26/08/2026", 133.48)], indice, [_prov("017000001", 133.48)])
    assert decisoes[0].acao == EMPATE


def test_vencimento_no_limite_da_janela():
    # 40 dias antes do débito ainda vale; 41 não
    indice = {COD_A: [_fatura("017000001", 133.48, "17/07/2026")]}
    assert decidir_baixas([_debito("26/08/2026", 133.48)], indice, [_prov("017000001", 133.48)])[0].acao == BAIXAR
    indice = {COD_A: [_fatura("017000001", 133.48, "16/07/2026")]}
    assert decidir_baixas([_debito("26/08/2026", 133.48)], indice, [_prov("017000001", 133.48)])[0].acao == SEM_FATURA


def test_debito_estornado_nao_e_baixado():
    estorno = dict(_debito("27/08/2026", 133.48), valor=133.48)

    decisoes = decidir_baixas([_debito("26/08/2026", 133.48), estorno], INDICE, [_prov("017000001", 133.48)])

    assert [d.acao for d in decisoes] == [ESTORNADO]


def test_debito_repetido_nao_baixa_a_mesma_provisao_duas_vezes():
    decisoes = decidir_baixas([_debito("26/08/2026", 133.48), _debito("26/08/2026", 133.48)],
                              INDICE, [_prov("017000001", 133.48)])
    assert [d.acao for d in decisoes] == [BAIXAR, VALOR_DIFERENTE]


def test_resumo_da_decisao():
    baixar = decidir_baixas([_debito("26/08/2026", 133.48)], INDICE, [_prov("017000001", 133.48)])[0]
    assert resumo_decisao(baixar) == (
        "ok", "⚡ 26/08/2026 · R$ 133,48 · aprovar e baixar fatura 017000001 da UC 1.234.567.051-00")
    multa = decidir_baixas([_debito("26/08/2026", 140.15)], INDICE, [_prov("017000001", 133.48)])[0]
    nivel, texto = resumo_decisao(multa)
    assert nivel == "alerta" and "possível multa ou juros" in texto


def test_linhas_do_painel_contam_baixadas_e_ja_pagas_e_listam_pendencias():
    from controllers.baixa_energia import BAIXADA, FALHOU, ResultadoBaixa, linhas_do_painel

    baixar = decidir_baixas([_debito("26/08/2026", 133.48)], INDICE, [_prov("017000001", 133.48)])[0]
    paga = decidir_baixas([_debito("26/08/2026", 133.48)], INDICE, [_prov("017000001", 133.48, PAGO)])[0]
    resultados = [ResultadoBaixa(baixar, BAIXADA), ResultadoBaixa(paga, JA_BAIXADA),
                  ResultadoBaixa(baixar, FALHOU, "grade de pagamentos inesperada")]

    linhas = linhas_do_painel(resultados)

    assert linhas[0] == ("ok", "⚡ 1 fatura(s) de energia baixada(s)")
    assert linhas[1][0] == "neutro" and "1 fatura(s) de energia já estavam pagas" in linhas[1][1]
    assert linhas[2] == ("alerta", "⚠ 26/08/2026 · R$ 133,48 · fatura 017000001 não baixada: "
                                   "grade de pagamentos inesperada")
    assert linhas_do_painel(None) == []


def test_debito_sem_codigo_casa_pelo_valor_so_se_uma_fatura_bate():
    # Convênio 71 (fatura paga sem débito automático) não traz o "ID" da UC no OFX
    def sem_codigo(valor, data="26/08/2026"):
        return {"data": data, "valor": -valor, "descricao": "DEBITO CONVENIOS-ENERGI 71 00000000000100 ENERGI 71"}

    unica = decidir_baixas([sem_codigo(120.00, "30/07/2026")], INDICE, [_prov("017000000", 120.00)])[0]
    assert (unica.acao, unica.fatura.numero) == (BAIXAR, "017000000")

    # Duas UCs com fatura de 133,48 vencendo perto: não adivinha
    empate = decidir_baixas([sem_codigo(133.48)], INDICE, [_prov("017000001", 133.48), _prov("017000002", 133.48)])[0]
    assert empate.acao == EMPATE and "não traz o código" in empate.motivo

    nenhuma = decidir_baixas([sem_codigo(99.99)], INDICE, [_prov("9", 99.99)])[0]
    assert nenhuma.acao == SEM_FATURA and "R$ 99,99" in nenhuma.motivo


def test_painel_relaciona_as_contas_pagas_no_extrato_e_fora_do_siga():
    from controllers.baixa_energia import ResultadoBaixa, linhas_do_painel, resultados_sem_execucao

    sem_pdf = {"data": "05/08/2026", "valor": -77.10,
               "descricao": "DEBITO CONVENIOS-ENERGI 71   00000000000100 ENERGI 71"}
    decisoes = decidir_baixas([_debito("26/08/2026", 133.48), sem_pdf], INDICE, [])
    assert [d.acao for d in decisoes] == [SEM_PROVISAO, SEM_PROVISAO]

    linhas = linhas_do_painel(resultados_sem_execucao(decisoes))

    assert linhas[0] == ("alerta", "⚠ 2 conta(s) de energia paga(s) no extrato e não lançada(s) no SIGA "
                                   "(R$ 210,58):")
    assert linhas[1][1].startswith("   26/08/2026 · R$ 133,48 · DEBITO CONVENIOS-ENERGI 70 ID 00012345678")
    assert linhas[1][1].endswith("fatura 017000001 da UC 1.234.567.051-00")
    assert linhas[2] == ("alerta", "   05/08/2026 · R$ 77,10 · DEBITO CONVENIOS-ENERGI 71 00000000000100 ENERGI 71"
                                   " · sem código da UC")
    assert isinstance(resultados_sem_execucao(decisoes)[0], ResultadoBaixa)
