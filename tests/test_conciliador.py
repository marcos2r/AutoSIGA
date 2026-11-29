from controllers.conciliador import Conciliador


def test_conciliar_ofx_vazio():
    assert Conciliador.conciliar([], [{"data": "12/05/2026", "entrada": "100,00"}]) == []

def test_conciliar_sem_transacoes_investimento():
    # Descrições que não batem com investimentos
    ofx_txs = [
        {"data": "12/05/2026", "valor": 100.00, "descricao": "COMPRA SUPERMERCADO"},
        {"data": "12/05/2026", "valor": -50.00, "descricao": "PIX ENVIADO"}
    ]
    # Siga vazio
    assert Conciliador.conciliar(ofx_txs, []) == []

def test_conciliar_sucesso_par_perfeito():
    ofx_txs = [
        {"data": "12/05/2026", "valor": 500.00, "descricao": "RESGATE AUTOMATICO"}
    ]
    siga_txs = [
        {"data": "12/05/2026", "entrada": "500,00", "saida": "-"}
    ]
    # Deve conciliar (retorna vazio pois não há pendências)
    assert Conciliador.conciliar(ofx_txs, siga_txs) == []

def test_conciliar_com_diferenca_um_centavo():
    ofx_txs = [
        {"data": "12/05/2026", "valor": 500.01, "descricao": "RESGATE AUTOMATICO"}
    ]
    siga_txs = [
        {"data": "12/05/2026", "entrada": "500,00", "saida": "-"}
    ]
    # Diferença de 1 centavo entra na tolerância, então concilia
    assert Conciliador.conciliar(ofx_txs, siga_txs) == []

def test_conciliar_com_diferenca_maior_que_um_centavo():
    ofx_txs = [
        {"data": "12/05/2026", "valor": 500.02, "descricao": "RESGATE AUTOMATICO"}
    ]
    siga_txs = [
        {"data": "12/05/2026", "entrada": "500,00", "saida": "-"}
    ]
    # Diferença de 2 centavos não concilia, retorna como pendência (a lançar)
    resultado = Conciliador.conciliar(ofx_txs, siga_txs)
    assert len(resultado) == 1
    assert resultado[0]["valor"] == 500.02

def test_conciliar_pendencia_nao_encontrada():
    ofx_txs = [
        {"data": "12/05/2026", "valor": 500.00, "descricao": "RESGATE AUTOMATICO"},
        {"data": "13/05/2026", "valor": -100.00, "descricao": "APLICACAO FINANCEIRA"}
    ]
    siga_txs = [
        {"data": "12/05/2026", "entrada": "500,00", "saida": "-"}
    ]
    # Apenas a aplicação de -100.00 no dia 13/05/2026 está pendente
    resultado = Conciliador.conciliar(ofx_txs, siga_txs)
    assert len(resultado) == 1
    assert resultado[0]["valor"] == -100.00
    assert resultado[0]["data"] == "13/05/2026"

def test_conciliar_conversao_valores_siga():
    ofx_txs = [
        {"data": "12/05/2026", "valor": -1500.50, "descricao": "APLICACAO AUTOMATICA"}
    ]
    # Formato brasileiro com pontos de milhar e vírgula decimal
    siga_txs = [
        {"data": "12/05/2026", "entrada": "-", "saida": "1.500,50"}
    ]
    assert Conciliador.conciliar(ofx_txs, siga_txs) == []


def test_fora_do_periodo_aponta_as_linhas_de_outro_mes():
    from controllers.conciliador import fora_do_periodo
    linhas = [{"data": "01/09/2026"}, {"data": "30/09/2026"}, {"data": ""}, {"data": "Total"},
              {"data": "01/10/2026"}, {"data": "31/08/2026"}]

    # Limites incluídos; linhas sem data (total, saldo anterior) não contam
    assert fora_do_periodo(linhas, "01/09/2026", "30/09/2026") == ["01/10/2026", "31/08/2026"]
    assert fora_do_periodo(linhas[:2], "01/09/2026", "30/09/2026") == []
    # Extrato sem período: não há o que conferir
    assert fora_do_periodo(linhas, "", "30/09/2026") == []


def test_conciliar_resgate_agrupado_nao_lanca_em_dobro():
    """Uma linha do banco que soma vários lançamentos do SIGA do dia não é lançada de novo."""
    ofx_txs = [{"data": "12/11/2026", "valor": -300.00, "descricao": "RESG.APLIC.FIN"},
               {"data": "12/11/2026", "valor": 40.00, "descricao": "APLICACAO FINANCEIRA"}]
    siga_txs = [{"data": "12/11/2026", "entrada": "-", "saida": "100,00"},
                {"data": "12/11/2026", "entrada": "-", "saida": "200,00"}]
    assert Conciliador.conciliar(ofx_txs, siga_txs) == [ofx_txs[1]]


def test_conciliar_banco_detalhado_casa_com_lancamento_agrupado_no_siga():
    ofx_txs = [{"data": "12/11/2026", "valor": -100.00, "descricao": "RESG.APLIC.FIN"},
               {"data": "12/11/2026", "valor": -200.00, "descricao": "RESG.APLIC.FIN"}]
    assert Conciliador.conciliar(ofx_txs, [{"data": "12/11/2026", "entrada": "-", "saida": "300,00"}]) == []
