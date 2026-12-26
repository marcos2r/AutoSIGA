"""Leitura da TES01501: resultado suspeito é consultado de novo (dados fictícios)."""

import pytest
from bot_falso import criar_bot

import bot.grade_contas_pagar as grade

PERIODO = ("01/11/2026", "31/12/2026")


def _linha(guid="g1", vencimento="13/12/2026"):
    return {"guid": guid, "vencimento": vencimento}


def _leitura(*linhas):
    return {"lidas": len(linhas), "total": len(linhas), "linhas": list(linhas)}


class Pagina:
    """Cada consulta à grade devolve a próxima leitura; a última se repete."""

    def __init__(self, *leituras, filtra=True):
        self.leituras, self.filtra, self.consultas = list(leituras), filtra, 0

    def evaluate(self, script, arg=None):
        if script == grade._JS_FILTRAR:
            self.consultas += 1
            return self.filtra
        if script == grade._JS_MOSTRAR_TODAS:
            return self.leituras.pop(0) if len(self.leituras) > 1 else self.leituras[0]
        return []

    def wait_for_load_state(self, estado):
        pass


def _ler(monkeypatch, pagina):
    bot, _ = criar_bot(monkeypatch, grade, "extrato")
    monkeypatch.setattr(bot, "_executar_programa", lambda page, codigo: None)
    return bot._ler_contas_a_pagar(pagina, PERIODO)


@pytest.mark.parametrize("suspeita", [
    {"lidas": 0, "total": 0},
    None,
    {"lidas": 0, "total": 0, "carregando": True},
    _leitura(_linha("g1"), _linha("g1")),
    _leitura(_linha("g9", "13/03/2026")),
])
def test_leitura_suspeita_e_refeita(monkeypatch, suspeita):
    pagina = Pagina(suspeita, _leitura(_linha()))

    assert _ler(monkeypatch, pagina) == [_linha()] and pagina.consultas == 2


def test_leitura_boa_nao_e_repetida(monkeypatch):
    pagina = Pagina(_leitura(_linha("g1"), _linha("g2")))

    assert len(_ler(monkeypatch, pagina)) == 2 and pagina.consultas == 1


def test_localidade_sem_provisao_continua_vazia_com_aviso(monkeypatch, caplog):
    pagina = Pagina({"lidas": 0, "total": 0})

    assert _ler(monkeypatch, pagina) == [] and pagina.consultas == 2
    assert "nenhuma linha" in caplog.text


@pytest.mark.parametrize("pagina, motivo", [
    (Pagina({"lidas": 0, "total": 0, "carregando": True}), "não terminou de carregar"),
    (Pagina(_leitura(_linha("g1"), _linha("g1"))), "repetiu linhas"),
    (Pagina(_leitura(_linha()), filtra=False), "filtro por vencimento"),
])
def test_grade_que_nao_da_para_confiar_interrompe(monkeypatch, pagina, motivo):
    with pytest.raises(grade.GradeIncompletaError, match=motivo):
        _ler(monkeypatch, pagina)


def _atrasadas(monkeypatch, pagamentos, lancadas):
    """`lancadas`: {guid: data de lançamento}; a consulta falsa filtra por ela, como o SIGA."""
    bot, _ = criar_bot(monkeypatch, grade, "extrato")
    consultas = []

    def ler(page, periodo, por_lancamento=False):
        assert por_lancamento
        consultas.append(periodo[0])
        return [{"guid": g} for g, dia in lancadas.items() if grade._data(dia) >= grade._data(periodo[0])]

    monkeypatch.setattr(bot, "_ler_contas_a_pagar", ler)
    return type(bot)._lancadas_depois_do_pagamento(bot, None, pagamentos), consultas


def test_acha_a_provisao_lancada_depois_do_pagamento(monkeypatch):
    pagamentos = [("a", "14/12/2025"), ("b", "10/12/2025"), ("c", "20/12/2025"), ("d", "14/12/2025")]
    lancadas = {"A": "22/12/2025", "B": "01/12/2025", "C": "15/12/2025", "D": "14/12/2025"}

    atrasadas, consultas = _atrasadas(monkeypatch, pagamentos, lancadas)

    # C foi lançada depois do pagamento mais antigo, mas antes do seu; D, no próprio dia
    assert atrasadas == {"A"}
    assert consultas == ["11/12/2025", "15/12/2025", "21/12/2025"]


def test_sem_provisao_atrasada_basta_uma_consulta(monkeypatch):
    atrasadas, consultas = _atrasadas(monkeypatch, [("a", "10/12/2025"), ("b", "14/12/2025")], {"A": "01/12/2025"})

    assert atrasadas == set() and consultas == ["11/12/2025"]


def test_falha_na_conferencia_nao_para_a_baixa(monkeypatch):
    bot, _ = criar_bot(monkeypatch, grade, "extrato")

    def falhar(*args, **kwargs):
        raise grade.GradeIncompletaError("a Contas a Pagar não abriu o filtro por lançamento")

    monkeypatch.setattr(bot, "_ler_contas_a_pagar", falhar)
    assert type(bot)._lancadas_depois_do_pagamento(bot, None, [("a", "10/12/2025")]) == set()
