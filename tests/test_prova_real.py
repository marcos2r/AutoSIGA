"""Prova real: saldo do banco × SIGA e lançamentos do SIGA sem par no extrato."""

import pytest

from controllers.prova_real import (
    CONFERE,
    DIVERGE,
    NAO_CONFERIDO,
    conferir_saldo,
    movimentos_do_banco,
    normalizar_linhas_siga,
    parear,
    sobras_no_siga,
    valor_br,
)


def _linha(data, entrada="-", saida="-", historico=""):
    return {"data": data, "entrada": entrada, "saida": saida, "historico": historico, "saldo": ""}


@pytest.mark.parametrize("texto, esperado", [
    ("10.977,40", 10977.40), ("-27,50", -27.50), ("1,00", 1.0), ("-", 0.0), ("", 0.0),
    (None, 0.0), ("abc", None),
])
def test_valor_br(texto, esperado):
    assert valor_br(texto) == esperado


@pytest.mark.parametrize("banco, siga, status, diferenca", [
    (1.00, 1.00, CONFERE, 0.0),
    (1.00, 1.01, CONFERE, 0.0),       # limite da tolerância
    (1.00, 1.02, DIVERGE, 0.02),
    (78772.25, 78730.15, DIVERGE, -42.10),
    (0.0, 0.0, CONFERE, 0.0),
])
def test_conferir_saldo(banco, siga, status, diferenca):
    resultado = conferir_saldo(banco, siga)
    assert resultado.status == status
    assert resultado.diferenca == pytest.approx(diferenca)


@pytest.mark.parametrize("banco, siga", [(None, 1.0), (1.0, None)])
def test_saldo_ausente_nao_e_conferido(banco, siga):
    resultado = conferir_saldo(banco, siga)
    assert resultado.status == NAO_CONFERIDO
    assert resultado.motivo


def test_normalizar_ignora_saldo_anterior_e_da_sinal():
    linhas = [_linha("-", historico="Saldo Anterior"),
              _linha("04/05/2026", saida="20.582,25"),
              _linha("04/05/2026", entrada="6,44"),
              _linha("05/05/2026", saida="-150,00")]   # sinal já na coluna Saída

    movs = normalizar_linhas_siga(linhas)

    assert [(m.data, m.valor) for m in movs] == [
        ("04/05/2026", -20582.25), ("04/05/2026", 6.44), ("05/05/2026", -150.0)]


def test_sem_sobras_quando_tudo_tem_par():
    banco = [("04/05/2026", -27.5), ("12/05/2026", 4000.0)]
    siga = [_linha("04/05/2026", saida="27,50"), _linha("12/05/2026", entrada="4.000,00")]
    assert sobras_no_siga(banco, siga) == []


def test_lancamento_duplicado_no_siga_vira_uma_sobra():
    banco = [("04/05/2026", -27.5)]
    siga = [_linha("04/05/2026", saida="27,50"), _linha("04/05/2026", saida="27,50", historico="DUPLICADO")]

    sobras = sobras_no_siga(banco, siga)

    assert [(s.data, s.valor, s.historico) for s in sobras] == [("04/05/2026", -27.5, "DUPLICADO")]


def test_valor_digitado_errado_vira_sobra():
    sobras = sobras_no_siga([("04/05/2026", -27.5)], [_linha("04/05/2026", saida="275,00")])
    assert [s.valor for s in sobras] == [-275.0]


def test_data_muito_diferente_nao_pareia():
    sobras = sobras_no_siga([("04/05/2026", -27.5)], [_linha("12/05/2026", saida="27,50")])
    assert len(sobras) == 1


def test_movimentos_do_ofx_sao_todas_as_transacoes():
    dados = {"tipo_extrato": "CORRENTE", "transacoes": [{"data": "04/05/2026", "valor": -27.5, "descricao": "TARIFA"},
                                                        {"data": "05/05/2026", "valor": 10.0}]}
    assert movimentos_do_banco(dados) == [("04/05/2026", -27.5, "TARIFA"), ("05/05/2026", 10.0, "")]


def test_movimentos_do_xls_usam_o_sinal_da_conta_de_aplicacao():
    dados = {"tipo_extrato": "APLICACAO", "transacoes": [], "movimentos": [
        {"data": "04/05/2026", "tipo": "RESGATE", "valor": 20582.25},
        {"data": "04/05/2026", "tipo": "RENDIMENTO", "valor": 6.44},
        {"data": "06/05/2026", "tipo": "APLICACAO", "valor": 9999.0}]}
    assert movimentos_do_banco(dados) == [
        ("04/05/2026", -20582.25, "RESGATE"), ("04/05/2026", 6.44, "RENDIMENTO"), ("06/05/2026", 9999.0, "APLICACAO")]


def test_xls_sem_movimentos_completos_nao_aponta_sobras():
    assert movimentos_do_banco({"tipo_extrato": "APLICACAO", "transacoes": [{"data": "x", "valor": 1}]}) is None


def _resultado(situacao="conciliado", saldo=None, sobras=None, pendentes=0):
    from controllers.prova_real import ResultadoExtrato, ResultadoSaldo
    return ResultadoExtrato("12345-6", "10130", "DR - CENTRAL", "CORRENTE", situacao, pendentes=pendentes,
                            saldo=saldo or ResultadoSaldo(NAO_CONFERIDO, motivo="período filtrado à mão"),
                            sobras=sobras)


def test_resumo_de_cada_resultado():
    from controllers.prova_real import MovimentoSiga, ResultadoSaldo, resumo_resultado
    assert resumo_resultado(_resultado(saldo=conferir_saldo(1.0, 1.0))) == ("ok", "✔ Saldo confere (R$ 1,00)")
    nivel, texto = resumo_resultado(_resultado(saldo=conferir_saldo(1.0, 43.1),
                                               sobras=[MovimentoSiga("05/05/2026", 42.1)]))
    assert nivel == "alerta"
    assert texto == "⚠ Diferença de R$ 42,10 (SIGA R$ 43,10 × banco R$ 1,00) · 1 no SIGA sem par no banco"
    assert resumo_resultado(_resultado()) == ("neutro", "— Não conferido: período filtrado à mão")
    assert resumo_resultado(_resultado("conta_nao_encontrada"))[0] == "alerta"
    assert resumo_resultado(_resultado("mes_fechado", pendentes=2)) == (
        "neutro", "— Mês fechado no SIGA: 2 item(ns) pendente(s)")
    # Saldo confere, mas ficou algo pendente: não é "ok"
    assert resumo_resultado(_resultado("pendente", saldo=ResultadoSaldo(CONFERE, 1.0, 1.0), pendentes=1))[0] == "alerta"


def test_resumo_de_extrato_nao_autorizado_na_previa():
    from controllers.prova_real import resumo_resultado
    assert resumo_resultado(_resultado("recusado", pendentes=3)) == (
        "neutro", "— Lançamento não autorizado por você: 3 item(ns) pendente(s)")


def test_lancamento_com_data_do_dia_util_seguinte_nao_e_sobra():
    # Caso real de maio: salário lançado em 09/05 no SIGA, debitado em 11/05 no banco
    banco = [("11/05/2026", -75.0), ("11/05/2026", -1716.52)]
    siga = [_linha("09/05/2026", saida="75,00"), _linha("10/05/2026", saida="1.716,52")]
    assert sobras_no_siga(banco, siga) == []


def test_tolerancia_de_data_tem_limite_e_prefere_o_par_exato():
    # 4 dias de diferença já é sobra
    assert len(sobras_no_siga([("11/05/2026", -75.0)], [_linha("07/05/2026", saida="75,00")])) == 1
    # O par exato fica com o lançamento do mesmo dia; o outro, mesmo perto, sobra
    banco = [("11/05/2026", -75.0)]
    siga = [_linha("10/05/2026", saida="75,00"), _linha("11/05/2026", saida="75,00")]
    assert [s.data for s in sobras_no_siga(banco, siga)] == ["10/05/2026"]


def test_resgate_agrupado_no_banco_casa_com_os_detalhados_do_siga():
    """Sicredi: um resgate do dia no extrato da aplicação, um lançamento por aviso no SIGA."""
    banco = [("12/11/2026", -300.0, "RESGATE"), ("24/11/2026", 50.0, "APLICACAO")]
    siga = [_linha("12/11/2026", saida="100,00"), _linha("12/11/2026", saida="200,00"),
            _linha("24/11/2026", entrada="80,00"), _linha("24/11/2026", entrada="20,00")]
    sobras, livres = parear(banco, siga)
    assert [m.valor for m in sobras] == [80.0, 20.0] and [b.valor for b in livres] == [50.0]


def test_lancamento_agrupado_no_siga_casa_com_o_banco_detalhado():
    banco = [("12/11/2026", -100.0, "RESGATE"), ("12/11/2026", -200.0, "RESGATE")]
    assert parear(banco, [_linha("12/11/2026", saida="300,00")]) == ([], [])


def test_pagamento_fracionado_em_dias_proximos_casa_pelo_favorecido():
    """Caso real: 1 lançamento no SIGA de 1.500 pago em 2 PIX (1.300 dia 10 + 200 dia 11)."""
    banco = [
        ("10/11/2026", -1300.0, "PAGAMENTO PIX-CX641446 32859073809 CLAUDIANE SECCO CAETANO"),
        ("11/11/2026", -200.0, "PAGAMENTO PIX-CX723690 32859073809 CLAUDIANE SECCO CAETANO"),
    ]
    siga = [
        _linha("10/11/2026", saida="1.500,00", historico="NF 1 - CLAUDIANE SECCO CAETANO ALUGUEL ESPLANADA"),
        _linha("17/11/2026", saida="1.176,01", historico="NF 019160682 - ENERGISA MATO GROSSO DO SUL"),
    ]
    sobras, faltas = parear(banco, siga)
    assert [s.valor for s in sobras] == [-1176.01]
    assert faltas == []


def test_soma_em_dias_proximos_funciona_tambem_no_sentido_inverso():
    banco = [("10/11/2026", -1500.0, "PAGAMENTO PIX 12345678000100 FORNECEDOR ALPHA")]
    siga = [
        _linha("10/11/2026", saida="1.000,00", historico="NF 10 - FORNECEDOR ALPHA"),
        _linha("12/11/2026", saida="500,00", historico="NF 11 - FORNECEDOR ALPHA"),
    ]
    assert parear(banco, siga) == ([], [])


def test_soma_em_dias_proximos_nao_casa_favorecidos_diferentes():
    banco = [
        ("10/11/2026", -1300.0, "PAGAMENTO PIX 111 JOAO SILVA"),
        ("11/11/2026", -200.0, "PAGAMENTO PIX 222 JOAO SANTOS"),
    ]
    siga = [_linha("10/11/2026", saida="1.500,00", historico="NF 1 - JOAO PEREIRA")]
    sobras, faltas = parear(banco, siga)
    assert len(sobras) == 1 and len(faltas) == 2


def test_soma_em_dias_proximos_respeita_limite_de_dias():
    banco = [
        ("10/11/2026", -1300.0, "PAGAMENTO PIX 32859073809 CLAUDIANE SECCO CAETANO"),
        ("14/11/2026", -200.0, "PAGAMENTO PIX 32859073809 CLAUDIANE SECCO CAETANO"),
    ]
    siga = [_linha("10/11/2026", saida="1.500,00", historico="NF 1 - CLAUDIANE SECCO CAETANO")]
    sobras, faltas = parear(banco, siga)
    assert len(sobras) == 1 and len(faltas) == 2


def test_soma_em_dias_proximos_nao_casa_quando_ha_ambiguidade():
    banco = [
        ("10/11/2026", -500.0, "PAGAMENTO PIX 32859073809 CLAUDIANE SECCO CAETANO"),
        ("11/11/2026", -500.0, "PAGAMENTO PIX 32859073809 CLAUDIANE SECCO CAETANO"),
        ("12/11/2026", -500.0, "PAGAMENTO PIX 32859073809 CLAUDIANE SECCO CAETANO"),
    ]
    siga = [_linha("10/11/2026", saida="1.000,00", historico="NF 1 - CLAUDIANE SECCO CAETANO")]
    sobras, faltas = parear(banco, siga)
    assert len(sobras) == 1 and len(faltas) == 3


def test_depositos_conta_10130_comprovante_e_atm_apos_feriado():
    """Caso real da 10130: depósitos por comprovante (10x9 dígitos), 1 ATM sem par e diferença de -655."""
    siga = [
        _linha("03/11/2026", entrada="297,00", historico="DEP. BANCÁRIO 3178820230-BR 10-0258 - DISTRITO MACAÚBA"),
        _linha("07/11/2026", entrada="547,00", historico="DEP. BANCÁRIO 3115530013 BR 10-0244 - DISTRITO INDÁPOLIS"),
        _linha("12/11/2026", entrada="672,00", historico="DEP. BANCÁRIO 3856275304-BR 10-0243 - PARQUE NOVA DOURADOS"),
        _linha("14/11/2026", entrada="267,00", historico="DEP. BANCÁRIO 3115529864 BR 10-0244 - DISTRITO INDÁPOLIS"),
        _linha("19/11/2026", entrada="50,00", historico="DEP. BANCÁRIO 3856275134-BR 10-0243 - PARQUE NOVA DOURADOS"),
        _linha("19/11/2026", entrada="30,00", historico="DEP. BANCÁRIO 3254179030-BR 10-0054 - VILA PLANALTO"),
        _linha("21/11/2026", entrada="62,00", historico="DEP. BANCÁRIO 3115529945 BR 10-0244 - DISTRITO INDÁPOLIS"),
        _linha("22/11/2026", entrada="620,00", historico="DEP. BANCÁRIO 3172827518 BR 10-0060 - JARDIM CLÍMAX"),
        _linha("26/11/2026", entrada="37,00", historico="DEP. BANCÁRIO 3856252860-BR 10-0243 - PARQUE NOVA DOURADOS"),
    ]
    banco = [
        ("03/11/2026", 302.0, "DEP DINHEIRO CAIXA AG-317882023"),
        ("04/11/2026", 600.0, "DEP DINHEIRO ATM-386d890f"),
        ("12/11/2026", 547.0, "DEP DINHEIRO CAIXA AG-311553001"),
        ("16/11/2026", 672.0, "DEP DINHEIRO CAIXA AG-385627530"),
        ("23/11/2026", 30.0, "DEP DINHEIRO CAIXA AG-325417903"),
        ("23/11/2026", 50.0, "DEP DINHEIRO CAIXA AG-385627513"),
        ("27/11/2026", 62.0, "DEP DINHEIRO CAIXA AG-311552994"),
        ("27/11/2026", 267.0, "DEP DINHEIRO CAIXA AG-311552986"),
        ("30/11/2026", 37.0, "DEP DINHEIRO CAIXA AG-385625286"),
        ("30/11/2026", 50.0, "DEP DINHEIRO ATM-859b53a4"),
        ("30/11/2026", 620.0, "DEP DINHEIRO CAIXA AG-317282751"),
    ]
    sobras, faltas = parear(banco, siga)
    assert [s.valor for s in sobras] == [297.0]
    assert [f.valor for f in faltas] == [302.0, 600.0, 50.0]
    assert sum(s.valor for s in sobras) - sum(f.valor for f in faltas) == -655.0


def test_deposito_com_comprovante_igual_e_valor_diferente_nao_casa():
    banco = [("03/11/2026", 302.0, "DEP DINHEIRO CAIXA AG-317882023")]
    siga = [_linha("03/11/2026", entrada="297,00", historico="DEP. BANCÁRIO 3178820230-BR")]
    sobras, faltas = parear(banco, siga)
    assert len(sobras) == 1 and len(faltas) == 1


def test_depositos_com_comprovantes_diferentes_em_7_dias_nao_casam():
    banco = [("17/11/2026", 100.0, "DEP DINHEIRO CAIXA AG-999999999")]
    siga = [_linha("12/11/2026", entrada="100,00", historico="DEP. BANCÁRIO 1111111111-BR")]
    sobras, faltas = parear(banco, siga)
    assert len(sobras) == 1 and len(faltas) == 1


def test_deposito_atm_fora_da_janela_de_7_dias_nao_casa():
    banco = [("29/11/2026", 50.0, "DEP DINHEIRO ATM-4c6dd798")]
    siga = [_linha("19/11/2026", entrada="50,00", historico="DEP. BANCÁRIO 3856275134-BR")]
    sobras, faltas = parear(banco, siga)
    assert len(sobras) == 1 and len(faltas) == 1


def test_deposito_atm_codigo_hex_casa_antes_de_outro_credito_igual():
    """Cenário real: 859B53A4 (28/11) deve casar com ATM-859b53a4 (30/11), sem ser roubado por PIX/ATM anterior."""
    banco = [
        ("30/11/2026", 50.0, "RECEBIMENTO PIX-PIX_CRED 50599470178 VILMA ANASTACIO"),
        ("30/11/2026", 50.0, "DEP DINHEIRO ATM-8f626bc8"),
        ("30/11/2026", 50.0, "DEP DINHEIRO ATM-859b53a4"),
    ]
    siga = [_linha("28/11/2026", entrada="50,00", historico="DEP. BANCÁRIO 859B53A4-BR 10-0055 - DISTRITO PANAMBI")]
    sobras, faltas = parear(banco, siga)
    assert sobras == []
    assert [f.descricao for f in faltas] == [
        "RECEBIMENTO PIX-PIX_CRED 50599470178 VILMA ANASTACIO",
        "DEP DINHEIRO ATM-8f626bc8",
    ]


def test_deposito_atm_mesmo_codigo_hex_casa_mesmo_com_data_distante():
    banco = [("25/11/2026", 180.0, "DEP DINHEIRO ATM-4dd1a411")]
    siga = [_linha("10/11/2026", entrada="180,00", historico="DEP. BANCÁRIO 4DD1A411-BR")]
    assert parear(banco, siga) == ([], [])


def test_depositos_atm_no_mesmo_dia_com_codigos_hex_diferentes_nao_casam():
    banco = [("29/11/2026", 100.0, "DEP DINHEIRO ATM-ab0c0e20")]
    siga = [_linha("29/11/2026", entrada="100,00", historico="DEP. BANCÁRIO D666C201-BR")]
    sobras, faltas = parear(banco, siga)
    assert len(sobras) == 1 and len(faltas) == 1


def test_deposito_sem_comprovante_casa_em_ate_7_dias_mas_nao_em_10():
    siga = [_linha("19/11/2026", entrada="50,00", historico="DEP. BANCÁRIO 10-0243 - PARQUE NOVA DOURADOS")]
    assert parear([("23/11/2026", 50.0, "DEP DINHEIRO ATM-4c6dd798")], siga) == ([], [])
    sobras, faltas = parear([("29/11/2026", 50.0, "DEP DINHEIRO ATM-4c6dd798")], siga)
    assert len(sobras) == 1 and len(faltas) == 1


def _siga(*campos):
    from controllers.prova_real import MovimentoSiga

    return MovimentoSiga(*campos)


def _pares(banco, siga):
    from controllers.pareamento_extrato import parear_movimentos
    from controllers.prova_real import MovimentoBanco

    return parear_movimentos([MovimentoBanco(*b) for b in banco], [_siga(*s) for s in siga])


def test_comprovante_so_de_zeros_nao_conta_como_comprovante():
    assert _pares([("11/12/2026", 180.0, "DEP DINHEIRO ATM-5e6f7a9b")],
                  [("09/12/2026", 180.0, "DEP. BANCÁRIO 0000000 BR 10-0999")]) == ([], [])


def test_deposito_sem_comprovante_nao_toma_o_pix_de_mesmo_valor():
    pix, dinheiro = "RECEBIMENTO PIX-PIX_CRED 00000000191 FULANO DE TAL", "DEP DINHEIRO ATM-4d5e6f8a"
    sobras, faltas = _pares([("09/12/2026", 200.0, pix), ("04/12/2026", 200.0, dinheiro)],
                            [("09/12/2026", 200.0, "DEP. BANCÁRIO BR 10-0999"), ("09/12/2026", 200.0, pix)])
    assert [s.historico for s in sobras] == ["DEP. BANCÁRIO BR 10-0999"]
    assert [f.descricao for f in faltas] == [dinheiro]


def test_oferta_importada_e_pix_e_nao_deposito():
    """A importação grava "DEPÓSITO/PIX - OFERTA": casa com o PIX, não com o dinheiro de mesmo valor."""
    pix, dinheiro = "RECEBIMENTO PIX-PIX_CRED 00000000191 FULANO DE TAL", "DEP DINHEIRO ATM-1a2b3c4d"
    sobras, faltas = _pares([("21/12/2026", 50.0, dinheiro), ("21/12/2026", 50.0, pix)],
                            [("21/12/2026", 50.0, "DEPÓSITO/PIX - OFERTA PIEDADE/DIVERSOS")])
    assert sobras == [] and [f.descricao for f in faltas] == [dinheiro]


def test_sem_o_pix_no_siga_o_deposito_ainda_casa_com_outro_credito():
    assert _pares([("09/12/2026", 200.0, "RECEBIMENTO PIX 00000000191 FULANO DE TAL")],
                  [("09/12/2026", 200.0, "DEP. BANCÁRIO BR 10-0999")]) == ([], [])


def test_entre_pix_iguais_casa_o_do_mesmo_nome():
    _, faltas = _pares([("09/12/2026", 200.0, "RECEBIMENTO PIX MARIA SOUZA"), ("09/12/2026", 200.0, "RECEBIMENTO PIX JOAO LIMA")],
                       [("09/12/2026", 200.0, "RECEBIMENTO PIX JOAO LIMA")])
    assert [f.descricao for f in faltas] == ["RECEBIMENTO PIX MARIA SOUZA"]


def test_deposito_creditado_em_duas_partes_do_mesmo_depositante():
    partes = [("21/12/2026", 2825.0, "DEP DINHEIRO ATM-1a2b3c5f 00000000191 FULANO"),
              ("21/12/2026", 50.0, "DEP DINHEIRO ATM-2b3c4d6e 00000000191 FULANO")]
    siga = [("21/12/2026", 2875.0, "DEP. BANCÁRIO 1A2B3C5F BR 10-0999")]
    assert _pares(partes, siga) == ([], [])
    de_outro = [partes[0], ("21/12/2026", 50.0, "DEP DINHEIRO ATM-2b3c4d6e 00000000272 BELTRANO"),
                ("21/12/2026", 700.0, "DEP DINHEIRO ATM-3c4d5e7f")]
    assert len(_pares(de_outro, siga)[0]) == 1


@pytest.mark.parametrize("siga, banco, digitacao", [
    ("123456789", "912345678", True),       # faltou o primeiro dígito (o banco corta o último)
    ("9123056789", "912345678", True),      # um dígito trocado
    ("912345789", "912344578", True),       # faltou um dígito no meio
    ("9123456999", "912999678", False),     # outro comprovante
    ("1A2B3C4D", "912345678", False),       # caixa eletrônico x caixa da agência
    ("1A2B3C4D", "1A2B3C4E", True),
])
def test_compara_o_comprovante_digitado_com_o_do_banco(siga, banco, digitacao):
    from controllers.pareamento_extrato import comparar_comprovantes
    from controllers.prova_real import MovimentoBanco

    texto, parece = comparar_comprovantes(_siga("01/12/2026", 10.0, f"DEP. BANCÁRIO {siga}-BR 10-0999"),
                                          MovimentoBanco("01/12/2026", 10.0, f"DEP DINHEIRO ATM-{banco} 00000000191 FULANO"))
    assert parece is digitacao and ("erro de digitação" in texto) is digitacao
    assert f"no SIGA {siga}, no banco {banco}" in texto
