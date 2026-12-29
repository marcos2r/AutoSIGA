"""Aviso da tela de login do SIGA: manutenção encerra o robô; outro aviso é mostrado e o robô espera."""

from datetime import datetime, timedelta, timezone

import pytest
from playwright.sync_api import TimeoutError as PlaywrightTimeout

from bot.aviso_login import SigaEmManutencao, eh_manutencao, ler_aviso, mensagem_manutencao
from bot.sessao import SessaoMixin

AVISO = ("Prezada(o) Irmã(o) o sistema está temporariamente em manutenção.\n\n"
         "Retorno previsto para às 11:50 PM (Horário de Brasília).")
MS = datetime(2026, 12, 27, 22, 44, tzinfo=timezone(timedelta(hours=-4)))
SP = datetime(2026, 12, 27, 23, 44, tzinfo=timezone(timedelta(hours=-3)))


class _Locator:
    def __init__(self, pagina, seletor):
        self.pagina, self.seletor = pagina, seletor

    @property
    def first(self):
        return self

    def count(self):
        return 1 if self.pagina.aviso else 0

    def inner_text(self, timeout=None):
        return self.pagina.aviso

    def wait_for(self, state, timeout):
        """Cada espera consome um passo: o aviso que passa a valer, ou None quando o login entra."""
        self.pagina.aviso = self.pagina.passos.pop(0)
        if self.pagina.aviso is not None:
            raise PlaywrightTimeout("senha ainda visível")


class _Pagina:
    def __init__(self, *passos):
        self.passos, self.aviso = list(passos), ""

    def locator(self, seletor):
        return _Locator(self, seletor)


class _Bot(SessaoMixin):
    def __init__(self):
        self.status = []

    def update_status(self, msg, color=""):
        self.status.append(msg)


def _aguardar(*passos):
    bot, pagina = _Bot(), _Pagina(*passos)
    bot._aguardar_login(pagina, pagina.locator("senha"))
    return bot.status


def test_manutencao_encerra_a_espera_com_a_previsao():
    with pytest.raises(SigaEmManutencao, match="23:50 de Brasília"):
        _aguardar("", AVISO)


def test_outro_aviso_aparece_uma_vez_e_o_robo_continua_esperando():
    assert _aguardar("", "Senha inválida!", "Senha inválida!", None) == ["Aviso do SIGA no login: Senha inválida!"]


def test_login_sem_aviso_segue():
    assert _aguardar("", "", None) == []


@pytest.mark.parametrize("aviso, agora, trecho", [
    (AVISO, MS, "Retorno previsto: 23:50 de Brasília, 22:50 no horário deste computador."),
    (AVISO, SP, "Retorno previsto: 23:50 de Brasília."),
    ("em manutenção até 12:10 AM", SP, "previsto: 00:10 de Brasília."),
    ("em manutenção até 14:30", SP, "previsto: 14:30 de Brasília."),
])
def test_previsao_em_24_horas_e_no_fuso_do_computador(aviso, agora, trecho):
    assert mensagem_manutencao(aviso, agora).endswith(trecho)


@pytest.mark.parametrize("aviso", ["Sistema em manutenção.", "manutenção até 99:99"])
def test_manutencao_sem_hora_valida_nao_inventa_previsao(aviso):
    assert eh_manutencao(aviso)
    assert "previsto" not in mensagem_manutencao(aviso, SP)


def test_pagina_recarregando_nao_derruba_a_leitura():
    class _Recarregando:
        def locator(self, seletor):
            raise RuntimeError("Execution context was destroyed")

    assert ler_aviso(_Recarregando()) == ""


def test_robo_avisa_a_manutencao_sem_tratar_como_erro(monkeypatch):
    import bot.siga_bot as modulo

    class _Playwright:
        def __enter__(self):
            return None

        def __exit__(self, *args):
            return False

    def _em_manutencao(self, page):
        raise SigaEmManutencao("O SIGA está em manutenção")

    chamadas = []
    monkeypatch.setattr(modulo, "sync_playwright", _Playwright)
    monkeypatch.setattr(modulo.SigaBot, "_iniciar_navegador", lambda self, p: (None, object()))
    monkeypatch.setattr(modulo.SigaBot, "_validar_sessao", _em_manutencao)
    robo = modulo.SigaBot.__new__(modulo.SigaBot)
    robo.lote_processados, robo.tipo_lote = [], "descoberta"
    robo.callbacks = {"update_status": lambda msg, cor: chamadas.append(("status", msg)),
                      "show_message": lambda tipo, titulo, msg: chamadas.append((tipo, msg)),
                      "on_finish": lambda: chamadas.append(("fim", ""))}
    robo.fluxo_automacao()

    assert [c[0] for c in chamadas] == ["status", "warning", "fim"]
    assert not any("Erro" in c[1] for c in chamadas)
