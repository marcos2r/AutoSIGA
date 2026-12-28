import bot.ofertas as ofertas
from bot.siga_bot import SigaBot


def _bot():
    return SigaBot([], callbacks={}, tipo_lote="ofertas")


def _dados():
    return {
        "conta_id": "33333-3",
        "conta_siga_corrente": "10130",
        "transacoes": [
            {"valor": 100.0, "descricao": "PIX RECEBIDO", "data": "10/08/2026"},
            {"valor": 1500.5, "descricao": "PIX RECEBIDO", "data": "20/08/2026"},
            {"valor": 50.0, "descricao": "RESGATE", "data": "21/08/2026"},
        ],
    }


def test_importar_ofertas_sem_ofertas_retorna_vazio():
    dados = {"conta_siga_corrente": "10130", "transacoes": [{"valor": -5.0, "descricao": "TARIFA", "data": "01/08/2026"}]}
    assert _bot().importar_ofertas_siga(page=None, dados=dados) == "vazio"


def test_importar_ofertas_pula_quando_ja_existe_na_grade(tmp_path, monkeypatch):
    monkeypatch.setattr(ofertas, "diretorio_base", lambda: str(tmp_path))
    bot = _bot()
    monkeypatch.setattr(bot, "_abrir_importacao_extrato", lambda page: object())
    monkeypatch.setattr(bot, "_ler_grade_importacoes",
                        lambda frame: ["100175\t31/08/2026\t2026/8 - 20260901_000000\tR$ 1.600,50"])

    assert bot.importar_ofertas_siga(page=None, dados=_dados()) == "duplicado"

    # O TXT da conta é gravado ao lado do executável, só com as ofertas
    arquivos = list((tmp_path / "ofertas_importadas").glob("OFERTAS_33333-3_202608_*.txt"))
    assert len(arquivos) == 1
    assert arquivos[0].read_text(encoding="utf-8").splitlines() == [
        "10/08/2026;PIX RECEBIDO;100,00",
        "20/08/2026;PIX RECEBIDO;1500,50",
    ]


def test_ja_importado_aceita_data_do_dia_da_importacao():
    # Grade real de 25/11/2026: ofertas de novembro gravadas com 30/11, mas a grade mostra o dia da importação
    linhas = ["100180\n25/11/2026\n2026/10 - 20261125_115915\nR$ 82.979,97"]
    assert ofertas.OfertasMixin._ja_importado(linhas, "11/2026", "R$ 82.979,97")


def test_ja_importado_ignora_valor_igual_de_mes_anterior_ou_valor_diferente():
    linhas = ["100150\n31/10/2026\n2026/9 - 20261031_100000\nR$ 82.979,97",
              "100180\n25/11/2026\n2026/10 - 20261125_115915\nR$ 14.308,76"]
    assert not ofertas.OfertasMixin._ja_importado(linhas, "11/2026", "R$ 82.979,97")


def test_fluxo_ofertas_importa_so_as_contas_da_adm(monkeypatch):
    adm = dict(_dados(), tipo_adm="ADM", nome_adm="DOURADOS - MS", tipo_extrato="CORRENTE")
    dr = dict(_dados(), conta_id="00000-6", conta_siga_corrente="10127", tipo_adm="DR", nome_adm="DOURADOS",
              tipo_extrato="CORRENTE")
    mensagens = []
    bot = SigaBot([adm, dr], callbacks={"show_message": lambda t, tit, m: mensagens.append(m)}, tipo_lote="ofertas")
    bot.browser_aberto = True
    importadas = []
    monkeypatch.setattr(bot, "_verificar_sessao_ativa", lambda page: None)
    monkeypatch.setattr(bot, "_ajustar_localidade_competencia", lambda page, tipo, nome, comp: True)
    monkeypatch.setattr(bot, "contas_permitidas_ofertas", lambda page: None)
    monkeypatch.setattr(bot, "importar_ofertas_siga",
                        lambda page, dados: importadas.append(dados["conta_siga_corrente"]) or "importado")

    bot._fluxo_ofertas(page=None)

    # A DR fica de fora: na ADM o Banco do modal não lista a conta dela
    assert importadas == ["10130"]
    assert "Importadas: 1" in mensagens[0] and "Fora da ADM: 1" in mensagens[0]


def test_fluxo_ofertas_conta_fora_do_banco_e_pulada_sem_contar_falha(monkeypatch):
    manutencao = dict(_dados(), conta_siga_corrente="10123", tipo_adm="ADM", nome_adm="DOURADOS - MS",
                      tipo_extrato="CORRENTE")
    mensagens = []
    bot = SigaBot([manutencao], callbacks={"show_message": lambda t, tit, m: mensagens.append((t, m))},
                  tipo_lote="ofertas")
    bot.browser_aberto = True
    monkeypatch.setattr(bot, "_verificar_sessao_ativa", lambda page: None)
    monkeypatch.setattr(bot, "_ajustar_localidade_competencia", lambda page, tipo, nome, comp: True)
    monkeypatch.setattr(bot, "contas_permitidas_ofertas", lambda page: None)
    monkeypatch.setattr(bot, "importar_ofertas_siga", lambda page, dados: "sem_conta")

    bot._fluxo_ofertas(page=None)

    tipo, msg = mensagens[0]
    assert tipo == "info"
    assert "Conta sem importação: 1" in msg and "Falhas: 0" in msg


class _GradePaginada:
    """Imita o frame da TES05601: grade ngx-datatable com paginador (first/next)."""

    def __init__(self, paginas):
        self.paginas, self.atual = paginas, len(paginas) - 1  # começa fora da 1ª página

    def locator(self, seletor):
        return _LocalizadorGrade(self, seletor)


class _LocalizadorGrade:
    def __init__(self, grade, seletor):
        self.grade, self.seletor = grade, seletor

    @property
    def first(self):
        return self

    def locator(self, _seletor):
        return self

    def count(self):
        return 1

    def all_inner_texts(self):
        return self.grade.paginas[self.grade.atual]

    def inner_text(self):
        return self.grade.paginas[self.grade.atual][0]

    def _alvo(self):
        return 0 if "first page" in self.seletor else self.grade.atual + 1

    def get_attribute(self, _nome):
        desabilitado = self._alvo() in (self.grade.atual, len(self.grade.paginas))
        return "disabled" if desabilitado else ""

    def click(self):
        self.grade.atual = self._alvo()


def test_ler_grade_percorre_todas_as_paginas(monkeypatch):
    monkeypatch.setattr(ofertas.time, "sleep", lambda s: None)
    grade = _GradePaginada([["10005 01/01/2024"], ["100176 31/10/2026"]])

    linhas = _bot()._ler_grade_importacoes(grade)

    # A importação mais nova fica na 2ª página e precisa entrar na checagem de duplicidade
    assert linhas == ["10005 01/01/2024", "100176 31/10/2026"]


def test_fluxo_ofertas_pula_conta_fora_da_lista_sem_abrir_a_tela(monkeypatch):
    regional = dict(_dados(), conta_siga_corrente="10129", tipo_adm="ADM", nome_adm="DOURADOS - MS",
                    tipo_extrato="CORRENTE")
    manutencao = dict(regional, conta_id="00000-1", conta_siga_corrente="10123")
    mensagens = []
    bot = SigaBot([regional, manutencao], callbacks={"show_message": lambda t, tit, m: mensagens.append(m)},
                  tipo_lote="ofertas")
    bot.browser_aberto = True
    leituras, importadas = [], []
    monkeypatch.setattr(bot, "_verificar_sessao_ativa", lambda page: None)
    monkeypatch.setattr(bot, "_ajustar_localidade_competencia", lambda page, tipo, nome, comp: True)
    monkeypatch.setattr(bot, "contas_permitidas_ofertas", lambda page: leituras.append(1) or {"10129", "10130"})
    monkeypatch.setattr(bot, "importar_ofertas_siga",
                        lambda page, dados: importadas.append(dados["conta_siga_corrente"]) or "importado")

    bot._fluxo_ofertas(page=None)

    # A lista é lida uma vez na localidade e a 10123 nem chega a abrir a tela
    assert leituras == [1]
    assert importadas == ["10129"]
    assert "Conta sem importação: 1" in mensagens[0] and "Falhas: 0" in mensagens[0]


class _PaginaImportacao:
    """Imita a page do SIGA: conta goto/reload e diz em quais cargas o botão Novo aparece."""

    def __init__(self, url, novo_por_carga):
        self.url = url
        self.novo_por_carga = list(novo_por_carga)
        self.cargas = []

    def goto(self, url):
        self.url = url
        self.cargas.append("goto")

    def reload(self):
        self.cargas.append("reload")

    def wait_for_load_state(self, _estado):
        pass

    def frame_locator(self, _seletor):
        return "frame"


def _abrir(monkeypatch, page, ja_visivel):
    bot = _bot()
    monkeypatch.setattr(bot, "esperar_loading", lambda p: None)
    monkeypatch.setattr(ofertas.time, "sleep", lambda s: None)
    respostas = iter([ja_visivel] if "TES05601" in page.url else [])

    def visivel(frame, timeout_ms):
        if timeout_ms == 3000:
            return next(respostas)
        return page.novo_por_carga.pop(0)

    monkeypatch.setattr(bot, "_botao_novo_visivel", visivel)
    return bot._abrir_importacao_extrato(page)


def test_importacao_reaproveita_tela_ja_aberta(monkeypatch):
    page = _PaginaImportacao(ofertas.URL_IMPORTACAO_EXTRATO, [])
    assert _abrir(monkeypatch, page, ja_visivel=True) == "frame"
    assert page.cargas == []


def test_importacao_recarrega_quando_front_abre_em_branco(monkeypatch):
    page = _PaginaImportacao("https://siga/Area", [False, True])
    assert _abrir(monkeypatch, page, ja_visivel=None) == "frame"
    assert page.cargas == ["goto", "reload"]


def test_importacao_falha_se_continuar_em_branco(monkeypatch):
    import pytest

    page = _PaginaImportacao("https://siga/Area", [False, False])
    with pytest.raises(RuntimeError, match="TES05601"):
        _abrir(monkeypatch, page, ja_visivel=None)


class _TelaGravacao:
    """Página e iframe da TES05602 depois do Salvar: um roteiro de (janela aberta, avisos)."""

    def __init__(self, roteiro):
        self.roteiro, self.passo = roteiro, 0

    first = property(lambda self: self)

    def get_by_text(self, _texto):
        return self

    def locator(self, _seletor):
        return self

    def is_visible(self):
        return self.roteiro[min(self.passo, len(self.roteiro) - 1)][0]

    def evaluate(self, _js):
        return self.roteiro[min(self.passo, len(self.roteiro) - 1)][1]


def _aguardar(monkeypatch, roteiro, avisos_antes=()):
    tela, relogio, fotos = _TelaGravacao(roteiro), [0.0], []

    def dormir(segundos):
        relogio[0] += segundos
        tela.passo += 1

    monkeypatch.setattr(ofertas.time, "sleep", dormir)
    monkeypatch.setattr(ofertas.time, "monotonic", lambda: relogio[0])
    bot = _bot()
    monkeypatch.setattr(bot, "_capturar_tela_e_log", lambda page, nome: fotos.append(nome))
    try:
        bot._aguardar_gravacao(tela, tela, "10130", list(avisos_antes))
    except RuntimeError as e:
        return str(e), fotos
    return None, fotos


def test_gravacao_recusada_guarda_texto_e_foto_mesmo_se_o_aviso_sumir(monkeypatch):
    erro, fotos = _aguardar(monkeypatch, [(True, ["Campo obrigatório"]), (True, ["Campo obrigatório", "Linha 3 inválida"]),
                                          (True, [])], avisos_antes=["Campo obrigatório"])
    assert erro == "o SIGA mostrou: Linha 3 inválida"
    assert fotos == ["ofertas_aviso_10130"]


def test_gravacao_com_aviso_de_sucesso_e_janela_fechada_nao_e_falha(monkeypatch):
    assert _aguardar(monkeypatch, [(True, []), (True, ["Gravado com sucesso"]), (False, [])])[0] is None


def test_gravacao_sem_resposta_estoura_o_prazo(monkeypatch):
    assert "não fechou em 60 s" in _aguardar(monkeypatch, [(True, [])])[0]


MSG_ADMINISTRATIVO = ("o SIGA mostrou: Ocorreu um erro ao obter os dados: -Não é permitido lançar receitas em cadastro "
                      "administrativo. Código(s) administrativo(s) encontrado(s) no arquivo: BR 10-0533 | Oops!")


def _importar_com_recusa(tmp_path, monkeypatch, mensagem):
    """Importa com o SIGA recusando enquanto o arquivo tiver a casa BR 10-0533; devolve os TXT enviados."""
    from unittest.mock import MagicMock
    monkeypatch.setattr(ofertas, "diretorio_base", lambda: str(tmp_path))
    monkeypatch.setattr(ofertas.time, "sleep", lambda s: None)
    bot, dados, enviados, gravados = _bot(), _dados(), [], []
    dados["transacoes"][0]["casa_oracao"] = "BR 10-0533"
    dados["transacoes"][1]["casa_oracao"] = "BR 10-0064"

    def gravar_txt(dados, _competencia):
        caminho = tmp_path / f"{len(enviados)}.txt"
        ofertas.Exportador.gerar_txt_ofertas(dados["transacoes"], str(caminho))
        enviados.append(caminho.read_text(encoding="utf-8"))
        return str(caminho)

    def aguardar(*_):
        if "BR 10-0533" in enviados[-1]:
            raise RuntimeError(mensagem)
        gravados.append("1\n20/08/2026\tR$ 1.600,50")

    monkeypatch.setattr(bot, "_gravar_txt_ofertas", gravar_txt)
    monkeypatch.setattr(bot, "_aguardar_gravacao", aguardar)
    monkeypatch.setattr(bot, "_abrir_importacao_extrato", lambda page: MagicMock())
    monkeypatch.setattr(bot, "_ler_grade_importacoes", lambda frame: list(gravados))
    monkeypatch.setattr(bot, "_ler_avisos_importacao", lambda page, frame: [])
    monkeypatch.setattr(bot, "_preencher_data_importacao", lambda modal, data: None)
    monkeypatch.setattr(bot, "_selecionar_banco", lambda *a: True)
    monkeypatch.setattr(bot, "_capturar_tela_e_log", lambda *a: None)
    return bot.importar_ofertas_siga(MagicMock(), dados), enviados, getattr(bot, "casas_recusadas", [])


def test_casa_administrativa_e_retirada_e_o_arquivo_reenviado(tmp_path, monkeypatch):
    resultado, enviados, recusadas = _importar_com_recusa(tmp_path, monkeypatch, MSG_ADMINISTRATIVO)
    assert resultado == "importado"
    assert enviados[1].splitlines() == ["10/08/2026;PIX RECEBIDO;100,00", "20/08/2026;PIX RECEBIDO;1500,50;BR 10-0064"]
    assert recusadas == ["BR 10-0533 (conta 10130)"]


def test_recusa_por_outro_motivo_nao_reenvia(tmp_path, monkeypatch):
    resultado, enviados, recusadas = _importar_com_recusa(tmp_path, monkeypatch, "o SIGA mostrou: linha 3 inválida BR 10-0533")
    assert (resultado, len(enviados), recusadas) == ("falha", 1, [])
