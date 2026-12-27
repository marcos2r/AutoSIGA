import openpyxl
import pytest

from controllers.casas_pix import codigo_da_casa, extrato_do_relatorio, preencher_casas
from controllers.exportador import Exportador
from controllers.nome_extrato import nome_relatorio_pix
from models.xls_reader import XlsReader

TITULOS = ["Natureza da transação", "Tipo da transação", "Nome", "Data", "Hora", "Valor", "ID",
           "Origem da transação", "Tipo de iniciação", "Instituição", "Descrição", "Chave", "ID Conciliador"]


def _pix(nome, data, valor, id_casa="", hora="10:00"):
    return {"nome": nome, "data": data, "hora": hora, "valor": valor, "id_conciliador": id_casa}


def _tx(nome, data, valor):
    return {"data": data, "valor": valor, "descricao": f"RECEBIMENTO PIX-PIX_CRED  00000000000 {nome}"}


def _cruzar(pix, transacoes, conta="9030000000123456", final="****5-6"):
    lote = [{"banco": "748", "conta_id": conta, "transacoes": transacoes}]
    return preencher_casas(lote, [{"conta_id": final, "recebimentos": pix}])


@pytest.mark.parametrize("identificador, codigo", [
    ("IBQRBR100064", "BR 10-0064"), ("BR100319", "BR 10-0319"), ("100062", "BR 10-0062"),
    ("br 10-0054", "BR 10-0054"), ("dbd786533eaf42dfb2fcb6f52dac1f8f", ""), ("", ""), (None, ""),
])
def test_codigo_da_casa(identificador, codigo):
    assert codigo_da_casa(identificador) == codigo


def test_fim_de_semana_cai_na_segunda_e_acento_nao_atrapalha():
    transacoes = [_tx("JOSE DA SILVA", "07/12/2026", 50.0), _tx("ANA LIMA", "07/12/2026", 50.0)]
    resumo = _cruzar([_pix("José da Silva", "05/12/2026", 50.0, "IBQRBR100064"),
                      _pix("Ana Lima", "07/12/2026", 50.0)], transacoes)
    assert transacoes[0]["casa_oracao"] == "BR 10-0064"
    assert "casa_oracao" not in transacoes[1]
    assert (resumo.ofertas, resumo.com_casa, resumo.em_duvida) == (2, 1, [])


def test_feriado_cai_no_dia_util_seguinte():
    transacoes = [_tx("ANA LIMA", "28/12/2026", 50.0)]
    _cruzar([_pix("Ana Lima", "25/12/2026", 50.0, "BR100064")], transacoes)
    assert transacoes[0]["casa_oracao"] == "BR 10-0064"


def test_pix_iguais_de_casas_diferentes_preenchem_quando_a_quantidade_bate():
    transacoes = [_tx("ANA LIMA", "07/12/2026", 50.0), _tx("ANA LIMA", "07/12/2026", 50.0)]
    resumo = _cruzar([_pix("Ana Lima", "06/12/2026", 50.0, "BR100064"),
                      _pix("Ana Lima", "05/12/2026", 50.0, "BR100054")], transacoes)
    assert [t["casa_oracao"] for t in transacoes] == ["BR 10-0054", "BR 10-0064"]
    assert resumo.em_duvida == []


def test_quantidade_diferente_com_casas_diferentes_fica_sem_casa_e_avisa():
    transacoes = [_tx("ANA LIMA", "07/12/2026", 50.0)]
    resumo = _cruzar([_pix("Ana Lima", "06/12/2026", 50.0, "BR100064"),
                      _pix("Ana Lima", "05/12/2026", 50.0)], transacoes)
    assert "casa_oracao" not in transacoes[0]
    assert len(resumo.em_duvida) == 1


def test_relatorio_repetido_nao_dobra_os_pix():
    transacoes = [_tx("ANA LIMA", "07/12/2026", 50.0)]
    lote = [{"banco": "748", "conta_id": "12345-6", "transacoes": transacoes}]
    relatorio = {"conta_id": "****5-6", "recebimentos": [_pix("Ana Lima", "07/12/2026", 50.0, "BR100064")]}
    resumo = preencher_casas(lote, [relatorio, relatorio])
    assert (resumo.com_casa, resumo.em_duvida) == (1, [])


def test_relatorio_sem_o_extrato_da_conta_e_apontado():
    transacoes = [_tx("ANA LIMA", "07/12/2026", 50.0)]
    resumo = _cruzar([_pix("Ana Lima", "07/12/2026", 50.0, "BR100064")], transacoes, final="****9-9")
    assert resumo.contas_sem_extrato == ["****9-9"]
    assert "casa_oracao" not in transacoes[0]


def test_txt_leva_a_casa_no_quarto_campo_so_quando_identificada(tmp_path):
    transacoes = [{**_tx("ANA LIMA", "07/12/2026", 1050.0), "casa_oracao": "BR 10-0064"},
                  _tx("JOSE", "07/12/2026", 20.0)]
    arquivo = tmp_path / "ofertas.txt"
    Exportador.gerar_txt_ofertas(transacoes, str(arquivo))
    linhas = arquivo.read_text(encoding="utf-8").splitlines()
    assert linhas[0].endswith("ANA LIMA;1050,00;BR 10-0064")
    assert linhas[1].endswith("JOSE;20,00")


def test_le_o_relatorio_pelo_leitor_de_planilhas(tmp_path):
    livro = openpyxl.Workbook()
    aba = livro.active
    for linha in (["Associado:", "ENTIDADE"], ["Cooperativa:", "****"], ["Conta Corrente:", "****5-6"], [],
                  ["Movimentações PIX"], ["Data Inicio", "01/12/2026"], ["Data Fim", "27/12/2026"], TITULOS):
        aba.append(linha)
    aba.append(["CRÉDITO", "RECEBIMENTO", "Ana Lima", "07/12/2026", "10:00", "R$ 1.050,20", "E1", "Normal",
                "PIX por QR code estático", "BANCO", None, "chave", "IBQRBR100064"])
    aba.append(["DÉBITO", "PAGAMENTO", "Fornecedor", "07/12/2026", "11:00", "R$ 10,00", "E2", "Normal",
                "PIX por chave", "BANCO", None, "chave", None])
    caminho = tmp_path / "pix.xlsx"
    livro.save(caminho)

    dados = XlsReader.parse_file(str(caminho))
    assert (dados["tipo_extrato"], dados["conta_id"]) == ("RELATORIO_PIX", "****5-6")
    assert (dados["data_inicial"], dados["data_final"]) == ("01/12/2026", "27/12/2026")
    assert dados["recebimentos"] == [_pix("Ana Lima", "07/12/2026", 1050.2, "IBQRBR100064")]


def test_sem_relatorio_pix_o_fluxo_e_o_de_antes(tmp_path):
    transacoes = [_tx("ANA LIMA", "07/12/2026", 50.0), _tx("JOSE", "08/12/2026", 20.0)]
    antes, depois = tmp_path / "antes.txt", tmp_path / "depois.txt"
    Exportador.gerar_txt_ofertas(transacoes, str(antes))

    resumo = preencher_casas([{"banco": "748", "conta_id": "12345-6", "transacoes": transacoes}], [])
    Exportador.gerar_txt_ofertas(transacoes, str(depois))

    assert depois.read_bytes() == antes.read_bytes()
    assert all(linha.count(";") == 2 for linha in depois.read_text(encoding="utf-8").splitlines())
    assert (resumo.com_casa, resumo.em_duvida, resumo.contas_sem_extrato) == (0, [], [])


def test_relatorio_pix_ganha_o_nome_da_conta_do_extrato():
    relatorio = {"conta_id": "****5-6", "data_inicial": "01/12/2026", "data_final": "27/12/2026",
                 "caminho_arquivo": "C:/x/sicredi_movimentacoes_pix (1).xlsx"}
    extrato = {"banco": "748", "conta_id": "12345-6", "conta_siga_corrente": "10129"}
    aplicacao = {**extrato, "tipo_extrato": "APLICACAO"}
    assert extrato_do_relatorio(relatorio, [aplicacao, extrato]) is extrato
    assert extrato_do_relatorio(relatorio, [aplicacao]) is None
    nome = "10129 - SICREDI CC 12345-6 - MOVIMENTACOES PIX 01-12-2026 A 27-12-2026.xlsx"
    assert nome_relatorio_pix(relatorio, extrato) == nome
    assert nome_relatorio_pix(relatorio, {**extrato, "conta_id": "9030000000123456"}) == nome  # conta do OFX
