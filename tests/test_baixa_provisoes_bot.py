"""Aprovação e baixa das provisões de energia pelo bot, com página falsa (dados fictícios)."""

from types import SimpleNamespace

import pytest
from bot_falso import PaginaGravadora, criar_bot

import bot.baixa_provisoes as bp
import bot.grade_contas_pagar as grade
from controllers.baixa_energia import (
    APROVADA_SEM_BAIXA,
    APROVADO,
    BAIXADA,
    BAIXAR,
    FALHOU,
    JA_BAIXADA,
    LANCADO,
    NAO_AUTORIZADA,
    PAGO,
    SEM_FATURA,
    SEM_PROVISAO,
    DebitoEnergia,
    Decisao,
    ProvisaoSiga,
    periodo_de_vencimento,
    provisoes_da_grade,
    valor_siga,
)
from models.indice_faturas_energia import FaturaEnergia

GUID = "C2911CC0-0000-4D59-89EF-000000000001"
GUID_2 = "C2911CC0-0000-4D59-89EF-000000000002"
PERIODO = ("17/07/2026", "05/09/2026")
CONTAS = [{"texto": "101 - BANCOS CONTA MOVIMENTO", "valor": "15", "inativa": False},
          {"texto": "10130 - SICREDI - AG: 0101 CC: 12345-6 CAPTACAO", "valor": "900", "inativa": False},
          {"texto": "10123 - SICREDI - AG: 0101 CC: 12345-6 MANUTENCAO", "valor": "901", "inativa": False}]


class PaginaBaixa(PaginaGravadora):
    """Responde aos scripts do mixin como as telas do SIGA; cada atributo muda uma resposta."""

    def __init__(self, documento="018000001", valor="224,25", apagar="224,25", pagamentos=None,
                 restante="0,00", status_final=PAGO, mes_fechado=False, data_lida=None, avisos=(),
                 gravados=None):
        super().__init__()
        self.data_lida, self.avisos = data_lida, list(avisos)  # a máscara e o calendário podem trocar a data
        self.gravados = gravados if gravados is not None else [["26/08/2026", "224,25", "0,00"]]
        self.teclas = []
        self.keyboard = SimpleNamespace(press=lambda tecla: self.teclas.append(tecla),
                                        type=lambda texto, delay=0: self.teclas.append(texto))
        self.url = "https://siga.exemplo/TES/TES01501.aspx"
        self.cabecalho = {"documento": documento, "valor": valor, "apagar": apagar}
        self.pagamentos = pagamentos if pagamentos is not None else [["DÉBITO AUTOMÁTICO", "10123 - ...", "224,25", ""]]
        self.restante = restante
        self.status_final = status_final
        self.mes_fechado = mes_fechado
        self.visitas = []
        self.escolhas = []

    def goto(self, url):
        self.visitas.append(url)

    def evaluate(self, script, arg=None):
        self.scripts.append(script)
        respostas = {
            bp._JS_LER_CABECALHO: lambda: self.cabecalho,
            bp._JS_FOCAR_DATA: lambda: True,
            bp._JS_AVISOS_ABERTOS: lambda: self.avisos,
            bp._JS_LER_DATA: lambda: "26/08/2026" if self.data_lida is None else self.data_lida,
            bp._JS_PAGAMENTOS_GRAVADOS: lambda: self.gravados,
            bp._JS_MODAL_PAGAMENTO_ABERTO: lambda: True,
            bp._JS_QTD_CONTAS: lambda: len(CONTAS) + 1,
            bp._JS_LER_CONTAS_TES: lambda: CONTAS,
            bp._JS_VALOR_HISTORICO: lambda: "21",
            bp._JS_LER_PAGAMENTOS: lambda: {"linhas": self.pagamentos, "restante": self.restante},
            grade._JS_FILTRAR: lambda: True,
            grade._JS_LER_PROVISOES: lambda: [_linha("018000001", self.status_final, GUID)],
        }
        if script == bp._JS_ESCOLHER:
            self.escolhas.append(tuple(arg))
            return True
        if "Fechamento de competência" in script:
            return self.mes_fechado
        return respostas[script]() if script in respostas else None

    def cliques(self):
        return [s for s, a, _ in self.acoes if a == "click"]


def _linha(numero, status, guid, fornecedor="ENERGISA MATO GROSSO DO SUL", valor="224,25"):
    return {"vencimento": "26/08/2026", "numero": numero, "fornecedor": fornecedor, "valor": valor,
            "status": status, "guid": guid}


def _decisao(status=LANCADO, guid=GUID, acao=BAIXAR):
    provisao = ProvisaoSiga("018000001", 224.25, status, guid)
    return Decisao(DebitoEnergia("26/08/2026", 224.25, "00012345678"), acao, "fatura 018000001", None, provisao)


def _executar(bot, pagina, decisoes, conta, periodo):
    resultados, _ = bot._executar_baixas(pagina, decisoes, conta, periodo)
    return resultados


def _bot(monkeypatch):
    bot, reg = criar_bot(monkeypatch, bp, "extrato")
    return bot, reg


def test_aprova_e_baixa_com_debito_automatico_na_conta_do_extrato(monkeypatch):
    bot, reg = _bot(monkeypatch)
    pagina = PaginaBaixa()

    resultados = _executar(bot, pagina, [_decisao()], "10123", PERIODO)

    assert [r.situacao for r in resultados] == [BAIXADA]
    # Aprova, baixa e reabre a parcela para conferir a data gravada
    assert pagina.visitas == [f"https://siga.exemplo/TES/TES01508.aspx?codigo={GUID}",
                              f"https://siga.exemplo/TES/TES01506.aspx?codigo={GUID}",
                              f"https://siga.exemplo/TES/TES01506.aspx?codigo={GUID}"]
    assert pagina.escolhas == [("f_codigoFormaPgto", "9"), ("f_conta", "901"), ("f_historicobaixa", "21")]
    assert reg.campos == [
        {"f_motivo": "Aprovado automaticamente pelo AutoSIGA: débito automático de R$ 224,25 em 26/08/2026 "
                     "no extrato da conta 10123 (código de débito 00012345678)."},
        {"f_valorpagamento": "224,25", "f_documento_baixa": "018000001", "f_complementobaixa": bp.COMPLEMENTO_BAIXA}]
    # Aprovar, Novo Pagamento, Inserir e Confirmar, nessa ordem, e a TES01501 relida no fim
    assert pagina.cliques() == [bp._SUBMIT_FORMULARIO, "#btn-novo-pagamento", "#btn-confirmar", bp._SUBMIT_FORMULARIO,
                                "#btn_executar_programa"]
    assert reg.gravacoes == 2


def test_provisao_ja_aprovada_so_e_baixada(monkeypatch):
    bot, reg = _bot(monkeypatch)
    pagina = PaginaBaixa()

    _executar(bot, pagina, [_decisao(APROVADO)], "10123", PERIODO)

    assert [u.split("/")[-1].split("?")[0] for u in pagina.visitas] == ["TES01506.aspx", "TES01506.aspx"]
    assert reg.gravacoes == 1


def test_so_executa_decisoes_baixar(monkeypatch):
    bot, reg = _bot(monkeypatch)
    pagina = PaginaBaixa()

    assert _executar(bot, pagina, [_decisao(acao=SEM_FATURA)], "10123", PERIODO) == []
    assert pagina.visitas == [] and reg.gravacoes == 0


@pytest.mark.parametrize("pagina, motivo", [
    (PaginaBaixa(documento="018999999"), "documento"),                    # TES abriu outra fatura
    (PaginaBaixa(valor="230,00", apagar="230,00"), "valor"),              # valor da provisão mudou
])
def test_tela_diferente_nao_aprova_nem_baixa(monkeypatch, pagina, motivo):
    bot, reg = _bot(monkeypatch)

    resultados = _executar(bot, pagina, [_decisao()], "10123", PERIODO)

    assert resultados[0].situacao == FALHOU and motivo in resultados[0].detalhe
    assert reg.gravacoes == 0
    assert reg.capturas == ["baixa_018000001"]


@pytest.mark.parametrize("pagina", [
    PaginaBaixa(apagar="100,00"),                                          # já houve pagamento parcial
    PaginaBaixa(pagamentos=[]),                                            # Inserir não pôs nada
    PaginaBaixa(pagamentos=[["DÉBITO", "10123", "224,25"], ["DÉBITO", "10123", "224,25"]]),
    PaginaBaixa(pagamentos=[["DÉBITO", "10123", "200,00"]]),
    PaginaBaixa(restante="24,25"),
])
def test_baixa_nao_confirma_se_a_grade_de_pagamentos_nao_bate(monkeypatch, pagina):
    bot, reg = _bot(monkeypatch)

    resultados = _executar(bot, pagina, [_decisao()], "10123", PERIODO)

    # Aprovou (1 gravação), mas não clicou em Confirmar na baixa
    assert reg.gravacoes == 1
    assert pagina.cliques().count(bp._SUBMIT_FORMULARIO) == 1
    assert resultados[0].situacao == FALHOU  # status relido não é Aprovado (a página falsa diz Pago)


def test_aprovada_e_baixa_falhou_fica_registrada(monkeypatch):
    bot, _ = _bot(monkeypatch)
    pagina = PaginaBaixa(pagamentos=[], status_final=APROVADO)

    resultados = _executar(bot, pagina, [_decisao()], "10123", PERIODO)

    assert resultados[0].situacao == APROVADA_SEM_BAIXA


def test_conta_que_nao_aparece_na_baixa_nao_e_trocada_por_outra(monkeypatch):
    bot, reg = _bot(monkeypatch)
    pagina = PaginaBaixa()

    resultados = _executar(bot, pagina, [_decisao(APROVADO)], "10999", PERIODO)

    assert resultados[0].situacao == FALHOU and "10999" in resultados[0].detalhe
    assert ("f_conta", "900") not in pagina.escolhas and reg.gravacoes == 0


def test_gravou_mas_nao_ficou_pago_vira_falha(monkeypatch):
    bot, _ = _bot(monkeypatch)
    pagina = PaginaBaixa(status_final=APROVADO)

    resultados = _executar(bot, pagina, [_decisao()], "10123", PERIODO)

    assert resultados[0].situacao == FALHOU and "Aprovado" in resultados[0].detalhe


def test_mes_fechado_interrompe_as_baixas_seguintes(monkeypatch):
    bot, reg = _bot(monkeypatch)

    resultados, fechado = bot._executar_baixas(PaginaBaixa(mes_fechado=True), [_decisao(), _decisao(guid=GUID_2)],
                                               "10123", PERIODO)

    assert fechado and len(resultados) == 1
    assert resultados[0].situacao == FALHOU and "mês fechado" in resultados[0].detalhe


def test_codigo_de_parcela_invalido_nao_vira_url(monkeypatch):
    bot, _ = _bot(monkeypatch)
    pagina = PaginaBaixa()

    resultados = _executar(bot, pagina, [_decisao(guid="x' onload='1")], "10123", PERIODO)

    assert pagina.visitas == [] and resultados[0].situacao == FALHOU


def test_provisoes_da_grade_so_da_energisa_e_com_guid():
    linhas = [_linha("018000001", LANCADO, GUID), _linha("1", LANCADO, GUID_2, fornecedor="OUTRO LTDA"),
              _linha("018000003", PAGO, ""), _linha("018000004", APROVADO, GUID_2, valor="1.234,56")]

    provisoes = provisoes_da_grade(linhas)

    assert [(p.numero, p.valor, p.status) for p in provisoes] == [("018000001", 224.25, LANCADO),
                                                                 ("018000004", 1234.56, APROVADO)]


def test_periodo_de_vencimento_e_valor_no_formato_do_siga():
    assert periodo_de_vencimento("01/08/2026", "31/08/2026") == ("22/06/2026", "05/09/2026")
    assert periodo_de_vencimento("", "31/08/2026") is None
    assert valor_siga(1234.5) == "1.234,50"


# --- Etapa de baixas dentro do lote de extratos ---

COD = "00012345678"
INDICE = {COD: [FaturaEnergia("018000001", "1.234.567.051-00", 224.25, "26/08/2026", COD)]}
DEBITO = {"data": "26/08/2026", "valor": -224.25, "descricao": f"DEBITO CONVENIOS-ENERGI 70 ID {COD} ENERGISA MS"}
SEM_PAR = {"data": "26/08/2026", "valor": -10.0, "descricao": "DEBITO CONVENIOS-ENERGI 70 ID 00099999999 ENERGISA"}


def _extrato(transacoes, tipo="CORRENTE"):
    return {"tipo_extrato": tipo, "data_inicial": "01/08/2026", "data_final": "31/08/2026",
            "transacoes": transacoes}


def _bot_lote(monkeypatch, autorizar=None, provisoes=None):
    bot, reg = _bot(monkeypatch)
    bot.baixar_energia = True
    bot.revisar_antes_de_gravar = autorizar is not None
    bot._indice_energia = INDICE
    lidas = []

    def ler(page, periodo):
        # A segunda leitura é a conferência depois de gravar: a fatura já aparece paga
        lidas.append(periodo)
        status = PAGO if len(lidas) > 1 else LANCADO
        return provisoes if provisoes is not None else [ProvisaoSiga("018000001", 224.25, status, GUID)]

    monkeypatch.setattr(bot, "_ler_provisoes_energisa", ler)
    reg.previas, reg.lidas = [], lidas
    if autorizar is not None:
        def previa(itens, contexto):
            reg.previas.append((itens, contexto))
            bot.responder_autorizacao(autorizar)
        bot.callbacks["request_authorization"] = previa
    return bot, reg


def test_etapa_desligada_ou_sem_debito_de_energia_nao_abre_a_contas_a_pagar(monkeypatch):
    bot, reg = _bot_lote(monkeypatch)
    assert bot._etapa_baixas_energia(PaginaBaixa(), _extrato([DEBITO], "APLICACAO"), "10123") == (None, False)
    assert bot._etapa_baixas_energia(PaginaBaixa(), _extrato([{"data": "01/08/2026", "valor": -5.0,
                                                               "descricao": "TARIFA"}]), "10123") == (None, False)
    bot.baixar_energia = False
    assert bot._etapa_baixas_energia(PaginaBaixa(), _extrato([DEBITO]), "10123") == (None, False)
    assert reg.lidas == []


def test_etapa_com_previa_autorizada_baixa_e_lista_a_pendencia(monkeypatch):
    bot, reg = _bot_lote(monkeypatch, autorizar=True)

    resultados, fechado = bot._etapa_baixas_energia(PaginaBaixa(), _extrato([DEBITO, SEM_PAR]), "10123")

    assert not fechado
    assert [r.situacao for r in resultados] == [BAIXADA, SEM_PROVISAO]  # SEM_PAR: nada de mesmo valor no SIGA
    itens, contexto = reg.previas[0]
    assert contexto["tipo"] == "baixas" and len(itens) == 1
    assert itens[0]["valor"] == -224.25 and "aprovar e baixar fatura 018000001" in itens[0]["historico"]
    assert reg.lidas == [("22/06/2026", "05/09/2026")] * 2


def test_fatura_lancada_depois_do_debito_vira_pendencia_sem_aprovar(monkeypatch):
    bot, reg = _bot_lote(monkeypatch, autorizar=True)
    monkeypatch.setattr(bot, "_lancadas_depois_do_pagamento", lambda page, pagamentos: {GUID.upper()})
    pagina = PaginaBaixa()

    resultados, _ = bot._etapa_baixas_energia(pagina, _extrato([DEBITO]), "10123")

    assert "Data de Lançamento posterior ao débito" in resultados[0].detalhe
    assert reg.previas == [] and pagina.visitas == [] and reg.gravacoes == 0


def test_etapa_com_previa_recusada_nao_grava(monkeypatch):
    bot, reg = _bot_lote(monkeypatch, autorizar=False)
    pagina = PaginaBaixa()

    resultados, _ = bot._etapa_baixas_energia(pagina, _extrato([DEBITO]), "10123")

    assert [r.situacao for r in resultados] == [NAO_AUTORIZADA]
    assert pagina.visitas == [] and reg.gravacoes == 0


def test_etapa_sem_nada_a_baixar_nao_pede_previa(monkeypatch):
    bot, reg = _bot_lote(monkeypatch, autorizar=True, provisoes=[ProvisaoSiga("018000001", 224.25, PAGO, GUID)])

    resultados, _ = bot._etapa_baixas_energia(PaginaBaixa(), _extrato([DEBITO]), "10123")

    assert [r.situacao for r in resultados] == [JA_BAIXADA]
    assert reg.previas == []


def test_etapa_com_falha_ao_ler_a_contas_a_pagar_segue_sem_baixar(monkeypatch):
    # No SIGA real a leitura já falhou por causa do DataTables antigo: o lote não pode parar por isso
    bot, reg = _bot_lote(monkeypatch, autorizar=True)

    def falhar(page, periodo):
        raise RuntimeError("TypeError: $.fn.dataTable.isDataTable is not a function")

    monkeypatch.setattr(bot, "_ler_provisoes_energisa", falhar)
    pagina = PaginaBaixa()

    assert bot._etapa_baixas_energia(pagina, _extrato([DEBITO]), "10123") == (None, False)
    assert reg.capturas == ["erro_ler_provisoes_energia"]
    assert reg.previas == [] and pagina.visitas == [] and reg.gravacoes == 0


def test_etapa_casa_pelo_valor_o_debito_sem_codigo(monkeypatch):
    bot, reg = _bot_lote(monkeypatch, autorizar=True)
    # Convênio 71: fatura paga sem débito automático, sem o "ID" da UC na descrição
    sem_codigo = {"data": "26/08/2026", "valor": -224.25, "descricao": "DEBITO CONVENIOS-ENERGI 71 123 ENERGI 71"}

    resultados, fechado = bot._etapa_baixas_energia(PaginaBaixa(), _extrato([sem_codigo]), "10123")

    assert not fechado and [r.situacao for r in resultados] == [BAIXADA]
    assert reg.lidas and len(reg.previas) == 1


def test_baixa_recusada_fecha_o_aviso_antes_de_reler_o_status(monkeypatch):
    bot, _ = _bot(monkeypatch)
    pagina = PaginaBaixa(pagamentos=[], status_final=APROVADO)

    bot._executar_baixas(pagina, [_decisao()], "10123", PERIODO)

    # O "Formulário Incompleto" cobriria a barra de rotinas usada para reler a TES01501
    assert pagina.scripts.index(bp._JS_FECHAR_MODAIS) < pagina.scripts.index(grade._JS_FILTRAR)


def test_falha_ao_reler_o_status_nao_derruba_o_lote(monkeypatch):
    bot, _ = _bot(monkeypatch)
    pagina = PaginaBaixa(pagamentos=[], status_final=APROVADO)

    def travou(*args):
        raise TimeoutError("barra de rotinas coberta")
    monkeypatch.setattr(bot, "_conferir_status", travou)

    resultados, fechado = bot._executar_baixas(pagina, [_decisao()], "10123", PERIODO)

    assert not fechado
    assert resultados[0].situacao == APROVADA_SEM_BAIXA
    assert "status não relido no SIGA" in resultados[0].detalhe


@pytest.mark.parametrize("pagina", [
    PaginaBaixa(data_lida="24/10/2026"),   # a máscara ou o calendário trocou a data
    PaginaBaixa(avisos=["Data 26/08/2026 está fora da Competência 07/2026!Deseja continuar?"]),
])
def test_data_de_pagamento_diferente_do_debito_nao_confirma(monkeypatch, pagina):
    bot, reg = _bot(monkeypatch)

    resultados = _executar(bot, pagina, [_decisao(APROVADO)], "10123", PERIODO)

    assert reg.gravacoes == 0
    assert "data de pagamento" in resultados[0].detalhe or "SIGA avisou" in resultados[0].detalhe


def test_modal_que_nao_abre_nao_baixa_e_conta_a_data_na_tela(monkeypatch):
    bot, reg = _bot(monkeypatch)
    pagina = PaginaBaixa(status_final=APROVADO)
    respostas = pagina.evaluate

    def modal_fechado(script, arg=None):
        return False if script == bp._JS_MODAL_PAGAMENTO_ABERTO else respostas(script, arg)
    pagina.evaluate = modal_fechado

    resultados = _executar(bot, pagina, [_decisao(APROVADO)], "10123", PERIODO)

    assert reg.gravacoes == 0
    assert "Novo Pagamento não abriu" in resultados[0].detalhe and "26/08/2026" in resultados[0].detalhe


def test_data_e_digitada_como_uma_pessoa(monkeypatch):
    bot, _ = _bot(monkeypatch)
    pagina = PaginaBaixa()

    _executar(bot, pagina, [_decisao(APROVADO)], "10123", PERIODO)

    assert pagina.teclas[:3] == ["Backspace", "26082026", "Tab"]


def test_data_gravada_diferente_vira_pendencia_para_estornar(monkeypatch):
    bot, reg = _bot(monkeypatch)
    pagina = PaginaBaixa(gravados=[["01/10/2026", "224,25", "0,00"]])  # o SIGA gravou o vencimento (visto em 24/10/2026)

    resultados = _executar(bot, pagina, [_decisao(APROVADO)], "10123", PERIODO)

    assert reg.gravacoes == 1  # gravou, mas não é dada como baixada
    assert resultados[0].situacao == FALHOU and "estorne no SIGA" in resultados[0].detalhe


@pytest.mark.parametrize("aviso, esperado", [
    ("Anexo inválido", "o SIGA não gravou a baixa da provisão 018000001: Anexo inválido"),
    ("Informações armazenadas com sucesso!", "o SIGA não gravou a baixa da provisão 018000001"),
    ("", "o SIGA não gravou a baixa da provisão 018000001"),
])
def test_baixa_nao_gravada_traz_o_aviso_do_siga_e_nao_pede_estorno(monkeypatch, aviso, esperado):
    bot, _ = _bot(monkeypatch)
    monkeypatch.setattr(bot, "_confirmar_gravacao", lambda page, timeout_ms: aviso)

    resultados = _executar(bot, PaginaBaixa(gravados=[]), [_decisao(APROVADO)], "10123", PERIODO)

    assert resultados[0].situacao == FALHOU
    assert resultados[0].detalhe.split(";")[0] == esperado and "estorne" not in resultados[0].detalhe


def test_opcao_indisponivel_lista_as_opcoes_da_tela(monkeypatch):
    """Sem o valor no select, o erro mostra o que a tela oferece para achar o código certo."""
    monkeypatch.setattr(bp.time, "sleep", lambda _s: None)
    pagina = SimpleNamespace(evaluate=lambda _script, _arg: ["8=BOLETO", "14=PIX"])
    with pytest.raises(bp.BaixaNaoConferidaError, match=r"forma de pagamento 9 não disponível \(opções: 8=BOLETO; 14=PIX\)"):
        bp.BaixaProvisoesMixin._escolher(None, pagina, "f_formapagamento", "9", "forma de pagamento")


def test_fechar_modais_remove_a_mascara_do_select2():
    """A máscara de um select2 aberto bloqueava o clique em Executar programa (timeout de 30 s)."""
    from bot.siga_helpers import HelpersMixin
    assert "select2-drop-mask" in HelpersMixin._JS_FECHAR_MODAL_ERRO
    assert "select2('close')" in HelpersMixin._JS_FECHAR_MODAL_ERRO
