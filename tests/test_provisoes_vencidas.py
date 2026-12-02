"""Provisões vencidas sem baixa: filtro da grade, resumo do painel, aba do Excel e o gatilho por localidade."""

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

from bot.provisoes_vencidas import ProvisoesVencidasMixin
from controllers.provisoes_vencidas import escrever_aba, linhas_do_painel, periodo_de_leitura, provisoes_vencidas

LINHAS = [
    {"vencimento": "10/10/2026", "numero": "1", "fornecedor": "LOJA A", "valor": "100,00", "pago": "0,00",
     "status": "Lançado"},
    {"vencimento": "05/09/2026", "numero": "2", "fornecedor": "LOJA B", "valor": "1.000,00", "pago": "400,00",
     "status": "Pago Parcialmente"},
    {"vencimento": "12/10/2026", "numero": "3", "fornecedor": "LOJA C", "valor": "50,00", "pago": "50,00",
     "status": "Pago"},
    {"vencimento": "15/11/2026", "numero": "4", "fornecedor": "LOJA D", "valor": "70,00", "pago": "0,00",
     "status": "Aprovado"},   # vence depois do extrato
    {"vencimento": "20/10/2026", "numero": "5", "fornecedor": "LOJA E", "valor": "30,00", "pago": "0,00",
     "status": "Aprovado"},
]


def test_lista_so_as_vencidas_nao_pagas_da_mais_antiga_para_a_mais_nova():
    itens = provisoes_vencidas(LINHAS, "ADM - CENTRO", "31/10/2026")
    assert [(p.numero, p.a_pagar, p.dias_atraso) for p in itens] == [("2", 600.0, 56), ("1", 100.0, 21),
                                                                     ("5", 30.0, 11)]
    assert periodo_de_leitura("31/10/2026") == ("01/07/2026", "31/10/2026")
    assert periodo_de_leitura("15/02/2027") == ("01/11/2026", "15/02/2027")
    assert periodo_de_leitura("") is None


def test_painel_resume_por_localidade_e_avisa_falha():
    itens = provisoes_vencidas(LINHAS, "ADM - CENTRO", "31/10/2026")
    linhas = linhas_do_painel(itens, ["ADM - CENTRO", "ADM - SUL", "ADM - NORTE"], {"ADM - NORTE": "erro x"})
    assert linhas[0][0] == "alerta" and "3 provisão(ões)" in linhas[0][1] and "R$ 730,00" in linhas[0][1]
    assert "05/09/2026 (LOJA B)" in linhas[0][1]
    assert linhas[1] == ("ok", "✅ ADM - SUL: nenhuma provisão vencida sem baixa.")
    assert linhas[2][0] == "alerta" and "erro x" in linhas[2][1]


def test_aba_do_excel_tem_uma_linha_por_parcela_e_o_total():
    itens = provisoes_vencidas(LINHAS, "ADM - CENTRO", "31/10/2026")
    ws = escrever_aba(Workbook(), itens, PatternFill(), Font(), Font())
    linhas = list(ws.iter_rows(min_row=2, values_only=True))
    assert len(linhas) == 4 and linhas[0][3:5] == ("2", "LOJA B") and linhas[-1][6:8] == ("Total", 730.0)


class BotFalso(ProvisoesVencidasMixin):
    browser_aberto = True

    def __init__(self, falhar=False):
        self.lidas, self.falhar = [], falhar

    def update_status(self, *_):
        pass

    def _medir(self, _):
        from contextlib import nullcontext
        return nullcontext()

    def _ler_contas_a_pagar(self, page, periodo):
        self.lidas.append(periodo)
        if self.falhar:
            raise RuntimeError("grade incompleta")
        return LINHAS

    def _capturar_tela_e_log(self, *_):
        pass

    def _fechar_modais(self, *_):
        pass


def test_le_uma_vez_por_localidade_e_falha_vira_alerta():
    bot, tele = BotFalso(), {}
    bot._relatorio_provisoes_vencidas(None, tele, "ADM - CENTRO", "31/10/2026")
    bot._relatorio_provisoes_vencidas(None, tele, "ADM - CENTRO", "31/10/2026")
    assert bot.lidas == [("01/07/2026", "31/10/2026")] and len(tele["provisoes_vencidas"]) == 3
    BotFalso(falhar=True)._relatorio_provisoes_vencidas(None, tele, "ADM - SUL", "31/10/2026")
    assert tele["provisoes_vencidas_painel"][1][0] == "alerta" and tele["provisoes_vencidas_locais"][-1] == "ADM - SUL"


def test_nomes_diferentes_da_mesma_localidade_do_siga_leem_uma_vez():
    # Cartões "DOURADOS - MS" e "DOURADOS": o SIGA casa por "contém" e abre a mesma localidade
    bot, tele = BotFalso(), {}
    bot._ler_contexto = lambda page: ("ADM - DOURADOS - MS", "11/2026")
    bot._relatorio_provisoes_vencidas(None, tele, "ADM - DOURADOS - MS", "30/11/2026")
    bot._relatorio_provisoes_vencidas(None, tele, "ADM - DOURADOS", "30/11/2026")
    assert len(bot.lidas) == 1 and tele["provisoes_vencidas_locais"] == ["ADM - DOURADOS - MS"]
    assert len(tele["provisoes_vencidas_painel"]) == 1
