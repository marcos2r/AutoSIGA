"""Nomes dos arquivos do lote: extratos e faturas do cartão renomeados na origem."""

from controllers.nome_extrato import conta_siga_da_fatura, nome_extrato, nome_fatura_cartao, renomear

EXTRATO = {"banco": "0748", "conta_id": "11111-1", "tipo_extrato": "CORRENTE", "data_inicial": "01/10/2026",
           "data_final": "31/10/2026", "caminho_arquivo": "C:/Downloads/extrato.OFX", "conta_siga_corrente": "10126"}
FATURA = {"banco": "748", "conta_id": "11111-1", "vencimento": "13/10/2026", "cartoes": ["0119"],
          "caminho_arquivo": "C:/Downloads/Extrato (3).xls"}


def test_nome_do_extrato_tem_conta_siga_banco_cc_e_periodo():
    assert nome_extrato(EXTRATO, "10126") == "10126 - SICREDI CC 11111-1 - EXTRATO 01-10-2026 A 31-10-2026.ofx"
    ofx = {**EXTRATO, "conta_id": "9030000000111111"}  # OFX do Sicredi: agência + zeros + CC
    assert nome_extrato(ofx, "10126") == nome_extrato(EXTRATO, "10126")
    aplicacao = {**EXTRATO, "tipo_extrato": "APLICACAO", "produto": "Poupança Tradicional",
                 "caminho_arquivo": "x.xls"}
    assert nome_extrato(aplicacao, "10127") == ("10127 - SICREDI CC 11111-1 - APLICACAO POUPANCA TRADICIONAL "
                                                "01-10-2026 A 31-10-2026.xls")
    sem_conta = {**EXTRATO, "banco": "756", "conta_id": "", "data_final": None}
    assert nome_extrato(sem_conta, "10200") == "10200 - SICOOB - EXTRATO 01-10-2026.ofx"


def test_nome_da_fatura_usa_a_conta_siga_da_conta_corrente_do_lote():
    conta = conta_siga_da_fatura(FATURA, [EXTRATO])
    assert conta == "10126"
    assert nome_fatura_cartao(FATURA, conta) == "10126 - SICREDI CC 11111-1 - CARTAO 0119 - FATURA 13-10-2026.xls"
    dois = {**FATURA, "cartoes": ["0119", "0220"]}
    assert nome_fatura_cartao(dois, "") == "SICREDI CC 11111-1 - CARTAO 0119 E 0220 - FATURA 13-10-2026.xls"
    assert conta_siga_da_fatura(FATURA, [{**EXTRATO, "conta_id": "99999-9"}]) == ""


def test_renomeia_na_origem_sem_sobrescrever_e_e_estavel(tmp_path):
    origem = tmp_path / "extrato.ofx"
    origem.write_text("a")
    ocupado = tmp_path / "NOVO.ofx"
    ocupado.write_text("outro")
    novo = renomear(str(origem), "NOVO.ofx")
    assert novo.endswith("NOVO (2).ofx") and not origem.exists() and ocupado.read_text() == "outro"
    assert renomear(novo, "NOVO.ofx") == novo           # rodar de novo não muda o nome
    assert renomear(str(tmp_path / "sumiu.ofx"), "X.ofx").endswith("sumiu.ofx")


def test_fatura_travada_sai_por_copia_com_o_nome_novo(tmp_path, monkeypatch):
    import os
    origem = tmp_path / "cartao_22222-2.xls"
    origem.write_text("fatura")

    def travado(*_):
        raise PermissionError("arquivo aberto no Excel")

    monkeypatch.setattr(os, "rename", travado)
    monkeypatch.setattr("tempfile.gettempdir", lambda: str(tmp_path / "tmp"))
    assert renomear(str(origem), "NOVO.xls") == str(origem)            # extrato: fica com o nome antigo
    copia = renomear(str(origem), "NOVO.xls", copiar_se_falhar=True)   # fatura: cópia para o anexo
    assert os.path.basename(copia) == "NOVO.xls" and open(copia).read() == "fatura" and origem.exists()
