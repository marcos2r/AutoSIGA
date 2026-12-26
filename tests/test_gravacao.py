import pytest

import bot.siga_helpers as siga_helpers
from bot.siga_bot import SigaBot


class LocatorFalso:
    def __init__(self, pagina, seletor):
        self.pagina = pagina
        self.seletor = seletor

    @property
    def first(self):
        return self

    def wait_for(self, state="visible", timeout=None):
        self.pagina.esperas.append((self.seletor, state))
        if self.seletor.startswith(".modal.in"):
            aberta = self.pagina.modal_aberta
            if (state == "visible" and not aberta) or (state == "hidden" and aberta):
                raise TimeoutError(f"{self.seletor} não ficou {state}")

    def evaluate(self, script):
        self.pagina.cliques += 1
        # Os primeiros cliques podem cair na animação de abertura e ser ignorados
        if self.pagina.cliques > self.pagina.cliques_ignorados:
            self.pagina.modal_aberta = False


class PaginaGravacao:
    """Imita a modal "Ok" que o SIGA mostra depois de gravar um lançamento."""

    def __init__(self, modal_aberta=True, cliques_ignorados=0, aviso="Informações armazenadas com sucesso!"):
        self.aviso = aviso
        self.modal_aberta = modal_aberta
        self.cliques_ignorados = cliques_ignorados
        self.cliques = 0
        self.esperas = []

    def locator(self, seletor):
        return LocatorFalso(self, seletor)

    def evaluate(self, script):
        return self.aviso if script == SigaBot._JS_LER_AVISO_GRAVACAO else None

    def wait_for_function(self, script, timeout=None):
        # esperar_loading: todas as camadas .blockUI escondidas
        if ".blockUI" in script:
            self.esperas.append((".blockUI", "hidden"))


def _bot(monkeypatch):
    bot = SigaBot([], callbacks={}, tipo_lote="extrato")
    monkeypatch.setattr(siga_helpers.time, "sleep", lambda s: None)
    return bot


def test_clica_ok_e_espera_o_loading(monkeypatch):
    pagina = PaginaGravacao()

    _bot(monkeypatch)._confirmar_gravacao(pagina, timeout_ms=10000)

    assert pagina.cliques == 1
    assert not pagina.modal_aberta
    assert (".blockUI", "hidden") in pagina.esperas


def test_clica_de_novo_quando_o_primeiro_clique_e_ignorado(monkeypatch):
    pagina = PaginaGravacao(cliques_ignorados=1)

    _bot(monkeypatch)._confirmar_gravacao(pagina, timeout_ms=10000)

    assert pagina.cliques == 2
    assert not pagina.modal_aberta


def test_sem_modal_de_sucesso_segue_sem_erro(monkeypatch):
    pagina = PaginaGravacao(modal_aberta=False)

    _bot(monkeypatch)._confirmar_gravacao(pagina, timeout_ms=10000)

    assert pagina.cliques == 0
    assert (".blockUI", "hidden") in pagina.esperas


def test_recusa_do_siga_vai_para_o_log_com_captura_antes_de_fechar(monkeypatch, caplog):
    bot, pagina, capturas = _bot(monkeypatch), PaginaGravacao(aviso="Tipo de arquivo\n não permitido"), []
    monkeypatch.setattr(bot, "_capturar_tela_e_log", lambda page, ident: capturas.append((ident, page.modal_aberta)))

    aviso = bot._confirmar_gravacao(pagina, timeout_ms=10000)

    assert aviso == "Tipo de arquivo não permitido" and aviso in caplog.text
    assert capturas == [("aviso_gravacao", True)] and not pagina.modal_aberta


def test_gravacao_com_sucesso_nao_gera_alerta(monkeypatch, caplog):
    bot, capturas = _bot(monkeypatch), []
    monkeypatch.setattr(bot, "_capturar_tela_e_log", lambda *a: capturas.append(a))

    assert "sucesso" in bot._confirmar_gravacao(PaginaGravacao(), timeout_ms=10000)
    assert capturas == [] and "Aviso ao gravar" not in caplog.text


@pytest.mark.parametrize("aviso, sucesso", [
    ("Informações armazenadas com sucesso!", True),
    ("O arquivo não foi enviado com sucesso", False),
    ("Anexo inválido", False),
])
def test_reconhece_o_aviso_de_sucesso(aviso, sucesso):
    assert siga_helpers.gravou_com_sucesso(aviso) is sucesso
