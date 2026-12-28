"""De onde vem a diferença da prova real: composição, painel e Excel (dados fictícios)."""

from controllers.baixa_energia import SEM_FATURA, DebitoEnergia, Decisao, ResultadoBaixa
from controllers.diferenca_extrato import (
    ORIGEM_ENERGIA,
    ORIGEM_FALTA,
    ORIGEM_RESTO,
    ORIGEM_SOBRA,
    cabecalho_extrato,
    compor_diferenca,
    itens_da_diferenca,
    linhas_do_extrato,
)
from controllers.prova_real import (
    MovimentoBanco,
    MovimentoSiga,
    ResultadoExtrato,
    conferir_saldo,
    parear,
)

ENERGIA = "DEBITO CONVENIOS-ENERGI 70 ID 00012345678 ENERGISA MS"


def _linha(data, entrada="", saida="", historico=""):
    return {"data": data, "entrada": entrada, "saida": saida, "historico": historico}


def _resultado(saldo_banco, saldo_siga, sobras, faltas, baixas=None):
    return ResultadoExtrato("12345-6", "10123", "ADM - CENTRAL", "CORRENTE", "conciliado",
                            saldo=conferir_saldo(saldo_banco, saldo_siga), sobras=sobras, faltas=faltas,
                            baixas=baixas, periodo="01/10/2026 a 23/10/2026")


def test_parear_devolve_o_que_sobra_de_cada_lado():
    banco = [("05/10/2026", -100.0, "TARIFA"), ("06/10/2026", -50.0, ENERGIA)]
    siga = [_linha("05/10/2026", saida="100,00"), _linha("07/10/2026", saida="30,00", historico="DUPLICADO")]

    sobras, faltas = parear(banco, siga)

    assert [(s.data, s.valor) for s in sobras] == [("07/10/2026", -30.0)]
    assert faltas == [MovimentoBanco("06/10/2026", -50.0, ENERGIA)]


def test_composicao_fecha_com_a_diferenca():
    # SIGA − banco = (−30 da sobra) − (−50 de energia) − (−20 de tarifa) + 5 sem explicação = 45
    sobras = [MovimentoSiga("07/10/2026", -30.0, "DUPLICADO")]
    faltas = [MovimentoBanco("06/10/2026", -50.0, ENERGIA), MovimentoBanco("08/10/2026", -20.0, "TARIFA")]

    c = compor_diferenca(45.0, sobras, faltas)

    assert [f.valor for f in c.energia] == [-50.0] and [f.valor for f in c.outros] == [-20.0]
    assert c.sem_explicacao == 5.0


def test_centavo_de_arredondamento_nao_vira_resto():
    assert compor_diferenca(50.01, [], [MovimentoBanco("06/10/2026", -50.0, ENERGIA)]).sem_explicacao == 0.0


def test_cabecalho_mostra_tipo_e_periodo():
    r = _resultado(1.0, 1.0, [], [])
    assert cabecalho_extrato(r) == "10123 · conta 12345-6 · ADM - CENTRAL · Conta corrente · 01/10/2026 a 23/10/2026"


def test_painel_lista_cada_origem_da_diferenca():
    r = _resultado(100.0, 145.0, [MovimentoSiga("07/10/2026", -30.0, "DUPLICADO")],
                   [MovimentoBanco("06/10/2026", -50.0, ENERGIA), MovimentoBanco("08/10/2026", -20.0, "TARIFA")])

    textos = [t for _, t in linhas_do_extrato(r)]

    assert textos == [
        "   De onde vem a diferença de R$ 45,00:",
        "   • −R$ 30,00: 1 lançamento(s) no SIGA sem par no banco",
        "      07/10/2026 · DUPLICADO · R$ -30,00",
        "   • +R$ 50,00: 1 débito(s) de energia sem baixa no SIGA",
        f"      06/10/2026 · {ENERGIA} · R$ -50,00",
        "   • +R$ 20,00: 1 movimento(s) do banco sem lançamento no SIGA",
        "      08/10/2026 · TARIFA · R$ -20,00",
        "   • +R$ 5,00: sem explicação nos movimentos do período (confira o saldo inicial e lançamentos fora "
        "do período)",
    ]


def test_energia_com_baixas_mostra_so_o_total_e_as_baixas_explicam():
    decisao = Decisao(DebitoEnergia("06/10/2026", 50.0, "00012345678"), SEM_FATURA, "código sem fatura conhecida")
    r = _resultado(100.0, 150.0, [], [MovimentoBanco("06/10/2026", -50.0, ENERGIA)],
                   baixas=[ResultadoBaixa(decisao, SEM_FATURA, decisao.motivo)])

    textos = [t for _, t in linhas_do_extrato(r)]

    assert textos[1] == "   • +R$ 50,00: 1 débito(s) de energia sem baixa no SIGA (detalhe nas baixas abaixo)"
    assert "código sem fatura conhecida" in textos[-1] and len(textos) == 3


def test_saldo_que_confere_nao_mostra_composicao():
    assert linhas_do_extrato(_resultado(1.0, 1.0, [], [])) == []


def test_itens_do_excel_somam_a_diferenca():
    r = _resultado(100.0, 145.0, [MovimentoSiga("07/10/2026", -30.0, "DUPLICADO")],
                   [MovimentoBanco("06/10/2026", -50.0, ENERGIA), MovimentoBanco("08/10/2026", -20.0, "TARIFA")])

    itens = itens_da_diferenca(r)

    assert [i[3] for i in itens] == [ORIGEM_SOBRA, ORIGEM_ENERGIA, ORIGEM_FALTA, ORIGEM_RESTO]
    assert round(sum(i[4] for i in itens), 2) == r.saldo.diferenca


def test_sem_faltas_conhecidas_o_excel_lista_so_as_sobras():
    r = _resultado(1.0, 43.1, [MovimentoSiga("05/05/2026", 42.1, "DUPLICADO")], None)
    assert itens_da_diferenca(r) == [("05/05/2026", "DUPLICADO", 42.1, ORIGEM_SOBRA, 42.1)]


def test_cabecalho_com_a_conta_do_catalogo_mostra_nome_e_banco():
    from controllers.catalogo_contas import ContaSiga
    r = ResultadoExtrato(conta_id="9030000000444444", conta_siga="10123", localidade="ADM - DOURADOS - MS",
                         tipo="CORRENTE", situacao="conciliado", periodo="01/10/2026 a 31/10/2026")
    conta = ContaSiga("10123", "101", "ADM - DOURADOS - MS", "SICREDI", "0903", "444444", "MANUTENCAO")
    assert cabecalho_extrato(r, conta) == ("10123 · MANUTENCAO · SICREDI ag. 0903 c/c 44444-4 · ADM - DOURADOS - MS"
                                           " · Conta corrente · 01/10/2026 a 31/10/2026")


def test_cabecalho_sem_catalogo_mostra_o_numero_da_conta_do_extrato():
    r = ResultadoExtrato(conta_id="444444", conta_siga="10123", localidade="ADM", tipo="", situacao="conciliado")
    assert cabecalho_extrato(r) == "10123 · conta 444444 · ADM · Conta corrente"


PIX_CASA = "RECEBIMENTO PIX-PIX_CRED 03282674147 FULANO DE TAL"


def test_pix_das_casas_na_conta_da_dr_saem_da_diferenca_real():
    """Na DR, o PIX recebido é lançado pela casa no fechamento: aparece à parte, não como falta."""
    from dataclasses import replace

    from controllers.diferenca_extrato import ORIGEM_CASAS
    from controllers.prova_real import resumo_resultado
    faltas = [MovimentoBanco("03/11/2026", 45.0, PIX_CASA), MovimentoBanco("04/11/2026", 25.0, PIX_CASA)]
    r = replace(_resultado(170.0, 100.0, [], faltas), localidade="DR - CENTRAL")

    assert resumo_resultado(r) == ("neutro", "— Saldo confere, exceto R$ 70,00 de PIX das casas de oração "
                                             "aguardando o fechamento")
    linhas = [texto for _, texto in linhas_do_extrato(r)]
    assert any("2 PIX das casas de oração" in t for t in linhas)
    assert not any("sem lançamento no SIGA" in t for t in linhas)
    assert [i[3] for i in itens_da_diferenca(r)] == [ORIGEM_CASAS, ORIGEM_CASAS]

    com_sobra = replace(r, saldo=conferir_saldo(170.0, 110.0), sobras=[MovimentoSiga("12/11/2026", 10.0, "DEP")])
    assert "R$ 70,00 de PIX das casas aguardando o fechamento" in resumo_resultado(com_sobra)[1]


def test_pix_recebido_fora_da_dr_continua_como_falta():
    r = _resultado(145.0, 100.0, [], [MovimentoBanco("03/11/2026", 45.0, PIX_CASA)])
    assert [i[3] for i in itens_da_diferenca(r)] == [ORIGEM_FALTA]


def test_baixa_com_a_data_errada_aparece_uma_vez_com_as_duas_datas():
    from controllers.acoes_relatorio import montar_plano

    siga = MovimentoSiga("07/12/2026", -510.0, "NF 1 - CASA DE LOCACAO DE MAQUINAS")
    banco = MovimentoBanco("14/12/2026", -510.0, "LIQUIDACAO BOLETO- CASA DA LOCACAO DE MAQUINAS")
    outro = MovimentoBanco("14/12/2026", -30.0, "DARF")
    r = _resultado(1.0, 31.0, [siga], [banco, outro])
    pares = [(p.siga, p.banco) for p in montar_plano([r]).pares if p.so_a_data]
    textos = [t for _, t in linhas_do_extrato(r, pares)]
    assert sum("LOCACAO" in t for t in textos) == 1
    assert any("no SIGA 07/12/2026 → no banco 14/12/2026" in t for t in textos)
    assert any("1 movimento(s) do banco sem lançamento" in t for t in textos)
    assert not any("sem par no banco" in t for t in textos)
