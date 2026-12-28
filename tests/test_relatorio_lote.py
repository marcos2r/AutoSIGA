"""Relatório do lote em Excel: ações, pares prováveis, repetidos e acabamento das abas."""

from datetime import datetime

import openpyxl

from controllers import baixa_contas_pagar as cp
from controllers.acoes_relatorio import montar_plano, repetidos_do_lote
from controllers.prova_real import (
    Duplicidade,
    MovimentoBanco,
    MovimentoSiga,
    ResultadoExtrato,
    conferir_saldo,
)
from controllers.provisoes_vencidas import ProvisaoVencida
from controllers.relatorio_lote import gerar, nome_do_arquivo, transacoes_com_par


def _extrato(conta, sobras=(), faltas=(), localidade="ADM - CENTRAL", **extra):
    """Extrato divergente cuja diferença é exatamente a dos itens sem par."""
    diferenca = sum(s.valor for s in sobras) - sum(f.valor for f in faltas)
    return ResultadoExtrato("1", conta, localidade, "CORRENTE", "conciliado", saldo=conferir_saldo(0.0, diferenca),
                            sobras=list(sobras), faltas=list(faltas), periodo="01/12/2026 a 25/12/2026", **extra)


def _pagamento(situacao, valor=100.0, nome="FORN A", documento="11111111111111", tipo=cp.BOLETO, pendencias=()):
    pg = cp.PagamentoExtrato("10/12/2026", valor, nome, documento, tipo)
    return cp.ResultadoPagamento(cp.DecisaoPagamento(pg, situacao, "motivo", (), tuple(pendencias)), situacao)


def _falta(valor, descricao, data="10/12/2026"):
    return MovimentoBanco(data, valor, descricao)


def _acoes(*resultados, vencidas=()):
    return montar_plano(list(resultados), vencidas).acoes


def test_transferencia_repetida_vira_uma_exclusao_so_com_o_efeito_em_cada_conta():
    fica = MovimentoSiga("14/12/2026", -500.0, "TRANSF.VLR", "1")
    saida, entrada = MovimentoSiga("14/12/2026", -500.0, "TRANSF.VLR", "2"), MovimentoSiga("14/12/2026", 500.0, "T", "2")
    a = _extrato("10123", [saida], duplicidades=[Duplicidade(saida, fica)])
    b = _extrato("10124", [entrada])  # a outra ponta não foi reconhecida como repetida
    plano = montar_plano([a, b])
    assert [(x.acao, x.conta, x.valor) for x in plano.acoes] == [("Excluir lançamento repetido", "10123, 10124", 500.0)]
    assert plano.diferenca_apos_exclusoes(a) == 0.0 and plano.diferenca_apos_exclusoes(b) == 0.0


def test_contas_que_escolhem_copias_trocadas_nao_mandam_excluir_as_duas():
    a1, a2 = MovimentoSiga("14/12/2026", -500.0, "T", "1"), MovimentoSiga("14/12/2026", -500.0, "T", "2")
    b1, b2 = MovimentoSiga("14/12/2026", 500.0, "T", "1"), MovimentoSiga("14/12/2026", 500.0, "T", "2")
    a = _extrato("10123", [a2], duplicidades=[Duplicidade(a2, a1)])
    b = _extrato("10130", [b1], duplicidades=[Duplicidade(b1, b2)])
    plano = montar_plano([a, b])
    assert [x.excluir.lote for x in plano.repetidos] == ["1"] and len(repetidos_do_lote([a, b])) == 1
    assert plano.diferenca_apos_exclusoes(a) == 0.0
    assert plano.diferenca_apos_exclusoes(b) == 0.0


def test_transferencia_para_a_conta_errada_e_a_que_sai_mesmo_se_o_pareamento_escolheu_a_certa():
    # Visto em 14/12/2026: o banco só tem 10123 → 10125; na 10123 as duas saídas são iguais
    certa, errada = (MovimentoSiga("14/12/2026", -500.0, "TRANSF.VLR", n) for n in ("1", "2"))
    na_10124, na_10125 = MovimentoSiga("14/12/2026", 500.0, "T", "2"), MovimentoSiga("14/12/2026", 500.0, "T", "1")
    a = _extrato("10123", [certa], duplicidades=[Duplicidade(certa, errada)], movimentos_siga=[certa, errada])
    b, c = _extrato("10124", [na_10124], movimentos_siga=[na_10124]), _extrato("10125", movimentos_siga=[na_10125])

    for _ in range(2):  # repetir não destroca
        [acao] = _acoes(a, b, c)
        assert (acao.acao, acao.conta) == ("Excluir lançamento repetido", "10123, 10124")
        assert "Lançto 2" in acao.descricao and "10123 → 10124" in acao.descricao
        assert "fica o lançto 1" in acao.detalhe and "10123 → 10125" in acao.detalhe
        assert a.duplicidades[0].excluir.lote == "2" and [s.lote for s in a.sobras or []] == ["2"]


def test_par_provavel_por_data_conta_e_comprovante():
    dep = "DEP. BANCÁRIO 694351094-BR 10-0205"
    a = _extrato("10129", [MovimentoSiga("01/12/2026", -510.0, "NF 1 - CASA DE LOCACAO DE MAQUINAS"),
                           MovimentoSiga("07/12/2026", -181.29, "NF 2 - LUZ NOVA MATERIAIS ELETRICOS")],
                 [_falta(-510.0, "LIQUIDACAO BOLETO- 1 CASA DA LOCACAO DE MAQUINAS", "14/12/2026")])
    b = _extrato("10124", [], [_falta(-181.29, "LIQUIDACAO BOLETO 2 LUZ NOVA MATERIAIS ELETRICOS")])
    c = _extrato("10130", [MovimentoSiga("10/12/2026", 724.0, dep), MovimentoSiga("10/12/2026", 50.0, "DEP. 369000111")],
                 [_falta(724.0, "DEP DINHEIRO CAIXA AG-369435109"), _falta(60.0, "DEP DINHEIRO CAIXA AG-369000111")])
    acoes = _acoes(a, b, c)
    assert sorted((x.acao, x.conta) for x in acoes) == [
        ("Conferir o valor com a casa", "10130"), ("Conferir par provável", "10130"),
        ("Corrigir a conta no SIGA", "10129, 10124"), ("Corrigir a data no SIGA", "10129")]


def test_mesmo_valor_com_favorecido_diferente_nao_e_par():
    a = _extrato("10129", [MovimentoSiga("10/12/2026", -100.0, "NF 1 - PADARIA CENTRAL")],
                 [_falta(-100.0, "PAGAMENTO PIX 1 OFICINA BOA VISTA")])
    assert [x.acao for x in _acoes(a)] == ["Lançar no SIGA", "Conferir no SIGA"]


def test_pagamento_ja_lancado_no_siga_deixa_de_ser_pendencia():
    faltas = [_falta(-100.0, "LIQUIDACAO BOLETO 22222222222222 FORN B")]
    baixas = cp.marcar_ja_lancados([_pagamento(cp.SEM_PROVISAO), _pagamento(cp.SEM_PROVISAO, nome="FORN B",
                                                                            documento="22222222222222")], faltas)
    assert [b.situacao for b in baixas] == [cp.JA_LANCADA, cp.SEM_PROVISAO]
    assert cp.marcar_ja_lancados([_pagamento(cp.SEM_PROVISAO)], None)[0].situacao == cp.SEM_PROVISAO
    assert cp.marcar_ja_lancados([_pagamento(cp.FALHOU)], [])[0].situacao == cp.FALHOU
    acoes = _acoes(_extrato("10129", [], faltas, baixas_cp=baixas))
    assert [(x.acao, x.descricao) for x in acoes] == [("Provisionar e baixar", "FORN B")]


def test_sugere_a_provisao_vencida_de_mesmo_valor_e_lista_as_compras_do_cartao():
    vencida = ProvisaoVencida("ADM - CENTRAL", "09/12/2026", "77", "FULANO", 100.0, 0.0, "Lançado", 16)
    cartao = _pagamento(cp.SEM_PROVISAO, 300.0, "FATURA DO CARTAO", "", cp.CARTAO,
                        [("01/12/2026", "MERCADO", 95.25, "sem provisão")])
    r = _extrato("10129", [], [_falta(-100.0, "LIQUIDACAO BOLETO 11111111111111 FORN A"), _falta(-300.0, "FATURA")],
                 baixas_cp=[_pagamento(cp.SEM_PROVISAO), cartao])
    do_cartao, boleto = _acoes(r, vencidas=[vencida])
    assert do_cartao.acao == "Acertar provisões do cartão" and "MERCADO R$ 95,25 (sem provisão)" in do_cartao.detalhe
    assert "77 de FULANO" in boleto.detalhe


def test_agrupa_depositos_e_saidas_do_mesmo_favorecido():
    faltas = [_falta(10.0 + i, f"DEP DINHEIRO CAIXA AG-36943510{i}", f"0{i + 1}/12/2026") for i in range(3)]
    faltas += [_falta(-5.0, f"DEBITO CONVENIOS-SANESUL 03982931000120 SANESUL ID {i}") for i in range(3)]
    acoes = _acoes(_extrato("10123", [], faltas))
    assert [(x.descricao, x.valor) for x in acoes] == [("3 depósitos", 33.0), ("3 movimentos de SANESUL", -15.0)]
    assert acoes[0].data == "01/12/2026 a 03/12/2026"


def test_pix_das_casas_da_dr_so_aguarda():
    r = _extrato("10127", [], [_falta(30.0, "RECEBIMENTO PIX 1 FULANO")], localidade="DR - CENTRAL")
    assert [x.acao for x in _acoes(r)] == ["Aguardar o fechamento das casas"]


def test_extrato_nao_processado_pede_acao():
    r = ResultadoExtrato("1", "10130", "ADM", "CORRENTE", "mes_fechado", pendentes=4)
    assert [(x.acao, x.ordem) for x in _acoes(r)] == [("Abrir o mês no SIGA", 0)]


def test_nome_do_arquivo_tem_o_mes_e_a_hora():
    agora = datetime(2026, 12, 26, 15, 28)
    assert nome_do_arquivo({"extratos": [_extrato("1")]}, agora) == \
        "Relatorio_AutoSIGA_2026-12_gerado_2026-12-26_15h28.xlsx"
    assert nome_do_arquivo({}, agora) == "Relatorio_AutoSIGA_gerado_2026-12-26_15h28.xlsx"


def test_movimentos_com_par_ignora_conta_nao_conferida():
    a = _extrato("1", [], [_falta(-5.0, "X")], itens_banco=10)
    b = ResultadoExtrato("1", "2", "ADM", "CORRENTE", "mes_fechado", itens_banco=50)
    assert transacoes_com_par([a, b]) == (9, 10) and transacoes_com_par(None) == (0, 0)


def test_acabamento_das_abas(tmp_path):
    caminho = tmp_path / "lote.xlsx"
    r = _extrato("10129", [], [_falta(-5.0, "=PERIGO " + "x" * 200)])
    gerar({"extratos": [r]}, str(caminho))
    wb = openpyxl.load_workbook(caminho)
    assert wb.sheetnames[:3] == ["Resumo do Lote", "O que Fazer", "Prova Real"] and "Detalhamento" not in wb.sheetnames
    ws = wb["Itens sem Par"]
    assert ws.freeze_panes == "A2" and ws.auto_filter.ref == "A1:G2"
    assert ws["C2"].value == datetime(2026, 12, 10) and ws["D2"].data_type == "s"
    assert ws.column_dimensions["D"].width == 60 and ws["D2"].alignment.wrap_text


def test_lote_sem_pendencia_diz_que_nao_ha_o_que_fazer(tmp_path):
    caminho = tmp_path / "lote.xlsx"
    gerar({"extratos": [_extrato("10129")]}, str(caminho))
    assert "Nada a fazer" in openpyxl.load_workbook(caminho)["O que Fazer"]["B2"].value


def test_lote_de_energia_gera_so_o_resumo(tmp_path):
    caminho = tmp_path / "lote.xlsx"
    gerar({"tipo_lote": "energia", "total_contas": 3, "injecoes": 2, "pendentes": 1}, str(caminho))
    wb = openpyxl.load_workbook(caminho)
    assert wb.sheetnames == ["Resumo do Lote"] and wb["Resumo do Lote"]["B5"].value == 2


def test_excel_do_lote_tem_a_aba_prova_real_com_as_sobras(tmp_path):
    from controllers.prova_real import MovimentoSiga, ResultadoExtrato, conferir_saldo

    resultados = [
        ResultadoExtrato("12345-6", "10130", "DR - CENTRAL", "CORRENTE", "conciliado", lancados=1,
                         saldo=conferir_saldo(1.0, 1.0), sobras=[]),
        ResultadoExtrato("12345-6", "10396", "DR - CENTRAL", "APLICACAO", "conciliado",
                         saldo=conferir_saldo(50.0, 92.1), sobras=[MovimentoSiga("05/05/2026", 42.1, "DUPLICADO")]),
    ]
    filepath = tmp_path / "lote.xlsx"

    gerar({"extratos": resultados}, str(filepath))

    ws = openpyxl.load_workbook(filepath)["Prova Real"]
    linhas = list(ws.iter_rows(values_only=True))
    assert linhas[0][:6] == ("Localidade", "Conta SIGA", "Conta Bancária", "Saldo Banco", "Saldo SIGA", "Diferença")
    assert linhas[1][5] is None and linhas[1][8].startswith("✔ Saldo confere")
    assert linhas[2][5] == 42.1
    itens = list(openpyxl.load_workbook(filepath)["Itens sem Par"].iter_rows(values_only=True))
    assert itens[1][:5] == ("DR - CENTRAL", "10396", datetime(2026, 5, 5), "DUPLICADO", 42.1)


def test_excel_do_lote_tem_a_aba_baixas_de_energia(tmp_path):
    from controllers.baixa_energia import (
        BAIXADA,
        BAIXAR,
        SEM_FATURA,
        DebitoEnergia,
        Decisao,
        ProvisaoSiga,
        ResultadoBaixa,
    )
    from controllers.prova_real import ResultadoExtrato
    from models.indice_faturas_energia import FaturaEnergia

    fatura = FaturaEnergia("018000001", "1.234.567.051-00", 224.25, "26/08/2026", "00012345678")
    baixada = Decisao(DebitoEnergia("26/08/2026", 224.25, "00012345678"), BAIXAR, "", fatura,
                      ProvisaoSiga("018000001", 224.25, "Lançado", "G"))
    sem_fatura = Decisao(DebitoEnergia("26/08/2026", 10.0, "00099999999"), SEM_FATURA, "código sem fatura")
    resultados = [ResultadoExtrato("12345-6", "10123", "ADM - CENTRAL", "CORRENTE", "conciliado",
                                   baixas=[ResultadoBaixa(baixada, BAIXADA), ResultadoBaixa(sem_fatura, SEM_FATURA)])]
    filepath = tmp_path / "lote.xlsx"

    gerar({"extratos": resultados}, str(filepath))

    linhas = list(openpyxl.load_workbook(filepath)["Baixas de Energia"].iter_rows(values_only=True))
    assert linhas[1][:7] == ("ADM - CENTRAL", "10123", datetime(2026, 8, 26), 224.25, "00012345678", "1.234.567.051-00",
                             "018000001")
    assert linhas[1][7] == "Baixado agora" and "aprovada e baixada" in linhas[1][8]
    assert linhas[2][6] is None and linhas[2][7] == "Pendente" and "código sem fatura" in linhas[2][8]


def test_excel_sem_baixas_nao_cria_a_aba(tmp_path):
    from controllers.prova_real import ResultadoExtrato

    filepath = tmp_path / "lote.xlsx"
    gerar({"extratos": [ResultadoExtrato("1", "10130", "DR", "CORRENTE", "conciliado")]}, str(filepath))
    assert "Baixas de Energia" not in openpyxl.load_workbook(filepath).sheetnames


def test_resumo_do_lote_conta_apenas_baixas_efetuadas(tmp_path):
    from controllers.baixa_contas_pagar import (
        BOLETO,
        DecisaoPagamento,
        PagamentoExtrato,
        ResultadoPagamento,
    )
    from controllers.baixa_energia import (
        BAIXADA,
        BAIXAR,
        FALHOU,
        JA_BAIXADA,
        DebitoEnergia,
        Decisao,
        ResultadoBaixa,
    )
    from controllers.diferenca_extrato import contar_baixas_efetuadas
    from controllers.prova_real import ResultadoExtrato

    r1 = ResultadoExtrato(
        "12345-6",
        "10123",
        "ADM - CENTRAL",
        "CORRENTE",
        "conciliado",
        baixas=[
            ResultadoBaixa(Decisao(DebitoEnergia("03/11/2026", 100.0, "1"), BAIXAR, ""), BAIXADA),
            ResultadoBaixa(Decisao(DebitoEnergia("04/11/2026", 50.0, "2"), JA_BAIXADA, ""), JA_BAIXADA),
        ],
        baixas_cp=[
            ResultadoPagamento(
                DecisaoPagamento(PagamentoExtrato("05/11/2026", 200.0, "FORN A", "111", BOLETO), BAIXAR, ""),
                BAIXADA,
            ),
            ResultadoPagamento(
                DecisaoPagamento(PagamentoExtrato("06/11/2026", 300.0, "FORN B", "222", BOLETO), BAIXAR, ""),
                BAIXADA,
            ),
            ResultadoPagamento(
                DecisaoPagamento(PagamentoExtrato("07/11/2026", 400.0, "FORN C", "333", BOLETO), BAIXAR, ""),
                FALHOU,
            ),
        ],
    )
    r2 = ResultadoExtrato("67890-1", "10124", "ADM - SUL", "CORRENTE", "conciliado", baixas=None, baixas_cp=None)

    assert contar_baixas_efetuadas(None) == 0
    assert contar_baixas_efetuadas([r1, r2]) == 3

    filepath = tmp_path / "resumo_baixas.xlsx"
    gerar({"extratos": [r1, r2], "injecoes": 1}, str(filepath))

    linhas = dict(
        openpyxl.load_workbook(filepath)["Resumo do Lote"].iter_rows(min_row=4, max_col=2, values_only=True)
    )
    assert linhas["Baixas de Pagamento Efetuadas"] == 3


def test_deposito_e_da_casa_de_oracao_e_a_tesouraria_so_confere():
    r = _extrato("10130", [MovimentoSiga("25/12/2026", 452.0, "DEP. BANCÁRIO 3111111110 BR 10-0999"),
                           MovimentoSiga("05/12/2026", 90.0, "DEP. BANCÁRIO 3111111121 BR 10-0999")],
                 [_falta(480.0, "DEP DINHEIRO CAIXA AG-333333330")])
    acoes = {x.valor: x for x in _acoes(r)}
    assert acoes[480.0].acao == acoes[90.0].acao == "Conferir depósito com a casa"
    assert "caixa na administração" in acoes[480.0].detalhe
    assert acoes[452.0].acao == "Aguardar a compensação do depósito"


def test_deposito_lancado_depois_do_credito_nao_e_par():
    r = _extrato("10130", [MovimentoSiga("25/12/2026", 400.0, "DEP. BANCÁRIO 3222222220 BR 10-0999")],
                 [_falta(400.0, "DEP DINHEIRO CAIXA AG-444444440", "20/12/2026")])
    assert montar_plano([r]).pares == []


def test_credito_da_congregacao_nao_e_pix_das_casas():
    r = _extrato("10127", [], [_falta(4141.0, "RECEBIMENTO PIX-PIX_CRED 00000000000191 CONGREGACAO CRISTA NO BRASIL")],
                 localidade="DR - CENTRAL")
    assert [x.acao for x in _acoes(r)] == ["Conferir recebimento da Congregação"]


def test_pix_de_oferta_manda_conferir_a_importacao():
    assert [x.acao for x in _acoes(_extrato("10130", [], [_falta(200.0, "RECEBIMENTO PIX-PIX_CRED 00000000191 FULANO")]))] \
        == ["Conferir oferta importada"]


def test_boleto_de_varias_notas_mostra_o_que_falta():
    vencidas = [ProvisaoVencida("ADM - CENTRAL", "24/12/2026", n, "PLANOVO CONSTRUTORA LTDA", v, 0.0, "Aprovado", 3)
                for n, v in (("1", 625.0), ("2", 1300.0))]
    r = _extrato("10129", [], [_falta(-2000.0, "LIQUIDACAO BOLETO 11111111111111 PLANOVO CONSTRUTORA LTDA")],
                 baixas_cp=[_pagamento(cp.SEM_PROVISAO, 2000.0, "PLANOVO CONSTRUTORA LTDA")])
    [acao] = _acoes(r, vencidas=vencidas)
    assert "somam R$ 1.925,00, faltam R$ 75,00" in acao.detalhe


def test_reaviso_da_energisa_entra_no_que_fazer(tmp_path):
    from controllers.fatura_energia_controller import dados_do_reaviso

    assert dados_do_reaviso("temp_reaviso9990011202610.pdf") == ("9990011", "10/2026")
    assert dados_do_reaviso("temp_reaviso999001120269.pdf") == ("9990011", "09/2026")
    assert dados_do_reaviso("fatura.pdf") is None
    caminho = tmp_path / "lote.xlsx"
    gerar({"extratos": [_extrato("10129")], "reavisos_energia": [("9990011", "10/2026")]}, str(caminho))
    ws = openpyxl.load_workbook(caminho)["O que Fazer"]
    assert ws["B2"].value == "Conferir fatura de energia em atraso" and "10/2026" in ws["G2"].value
