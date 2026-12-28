"""
Importação do TXT de ofertas no SIGA (Importação Extrato, TES05601/TES05602).

A tela fica no front novo do SIGA, carregado num iframe de outro domínio
(siga-front.congregacao.org.br): todo o acesso é feito com frame_locator, e os
seletores são por texto e rótulo porque os IDs internos não são conhecidos.
"""

import logging
import os
import re
import time
from datetime import datetime

from caminhos import diretorio_base
from controllers.exportador import Exportador

SELETOR_IFRAME = 'iframe[src*="siga-front"]'
MAX_PAGINAS_GRADE = 50  # trava contra laço infinito no paginador
URL_IMPORTACAO_EXTRATO ="https://siga.congregacao.org.br/SIS/Programa.aspx?programa=TES05601&f_inicio=S"

ESPERA_GRAVACAO_S = 60        # o SIGA grava centenas de ofertas de uma vez
ESPERA_APOS_AVISO_S = 5       # aviso na tela e a janela continua aberta: foi recusa, não sucesso

# Textos de aviso visíveis no front novo. Os componentes de erro da TES05602 não são conhecidos:
# a busca é ampla, e quem chama compara com o que já estava na tela antes de salvar.
_JS_AVISOS = """() => {
    const seletor = '[role=alert], [role=alertdialog], [class*=toast], [class*=alert], [class*=swal], '
        + '[class*=notif], [class*=error], [class*=invalid-feedback], [class*=text-danger]';
    const janelas = Array.from(document.querySelectorAll('ngb-modal-window')).slice(1);
    return Array.from(document.querySelectorAll(seletor)).concat(janelas)
        .filter(e => e.getClientRects().length)
        .map(e => (e.innerText || '').replace(/\\s+/g, ' ').trim().slice(0, 500))
        .filter(t => t.length > 3);
}"""


class OfertasMixin:
    """Gera o TXT de ofertas de uma conta, importa na TES05602 e audita a grade."""

    def importar_ofertas_siga(self, page, dados):
        """
        Importa as ofertas de um extrato de conta corrente no SIGA.

        Args:
            page: Página do Playwright no SIGA, já na localidade e competência certas.
            dados (dict): Extrato processado (transacoes, conta_id, conta_siga_corrente).

        Returns:
            str: "importado", "duplicado", "vazio", "sem_conta" (conta fora do Banco da TES05602) ou "falha".
        """
        conta_siga = str(dados.get("conta_siga_corrente", "")).strip()
        ofertas, _ = Exportador.filtrar_ofertas(dados.get("transacoes", []))
        total, data_importacao, competencia = Exportador.resumo_ofertas(ofertas)
        if not ofertas or not data_importacao:
            self.update_status(f"Conta {dados.get('conta_id', '')}: nenhuma oferta para importar.", "#F89406")
            return "vazio"

        caminho_txt = self._gravar_txt_ofertas(dados, competencia)
        valor_fmt = Exportador.formatar_moeda(total)
        self.update_status(f"Importando ofertas da conta {conta_siga} ({valor_fmt}, {data_importacao})...", "#428BCA")

        frame = self._abrir_importacao_extrato(page)

        linhas_antes = self._ler_grade_importacoes(frame)
        if self._ja_importado(linhas_antes, competencia, valor_fmt):
            self.update_status(f"⚠️ Ofertas de {data_importacao} ({valor_fmt}) já importadas na conta {conta_siga}. Pulando.", "#F89406")
            return "duplicado"

        try:
            frame.locator('button:has-text("Novo"):visible, a:has-text("Novo"):visible').first.click()
            frame.get_by_text("Importar Extrato").first.wait_for(state="visible", timeout=15000)
            time.sleep(1)
            # Modal do ng-bootstrap (evita o select "Mostrar N" da grade)
            modal = frame.locator("ngb-modal-window").last

            self._preencher_data_importacao(modal, data_importacao)
            if not self._selecionar_banco(frame, modal, conta_siga):
                # O SIGA só aceita importação nas contas listadas no Banco (ex: a de manutenção fica fora)
                self.update_status(f"⏭️ Conta {conta_siga} não recebe importação de ofertas no SIGA. Pulando.", "#F89406")
                self._fechar_modal_importacao(modal)
                return "sem_conta"

            modal.locator('input[type="file"]').first.set_input_files(caminho_txt)
            time.sleep(2)

            # Com o anexo, a prévia das ofertas deixa o modal mais alto que a tela e o Playwright
            # não consegue rolar o iframe até o rodapé ("outside of the viewport"): clique pelo DOM
            salvar = modal.get_by_role("button", name=re.compile("Salvar e Fechar"))
            salvar.wait_for(state="attached", timeout=10000)
            avisos_antes = self._ler_avisos_importacao(page, frame)
            salvar.evaluate("b => b.click()")
            self._aguardar_gravacao(page, frame, conta_siga, avisos_antes)
        except Exception as e:
            logging.error(f"Falha ao importar ofertas da conta {conta_siga}: {e}", exc_info=True)
            self._capturar_tela_e_log(page, f"ofertas_{conta_siga}")
            self.update_status(f"❌ Falha ao importar ofertas da conta {conta_siga}: {str(e)[:200]}", "#D9534F")
            # Com a janela aberta, a próxima conta não conseguiria clicar em Novo
            self._fechar_modal_importacao(frame.locator("ngb-modal-window").last)
            recusadas = self._retirar_casas_recusadas(ofertas, str(e))
            if recusadas:
                # O SIGA recusa o arquivo inteiro: tenta de novo, com essas ofertas sem a casa. A nova
                # passada relê a grade antes de enviar e termina, porque cada uma retira ao menos um código.
                aviso = f"{', '.join(recusadas)} (conta {conta_siga})"
                self.casas_recusadas = [*getattr(self, "casas_recusadas", []), aviso]
                self.update_status(f"⚠️ O SIGA não aceita ofertas em {aviso}: reenviando sem essa casa.", "#F89406")
                return self.importar_ofertas_siga(page, dados)
            return "falha"

        # Auditoria: a grade precisa ganhar uma linha com o valor total do arquivo
        time.sleep(3)
        linhas_depois = self._ler_grade_importacoes(frame)
        if len(linhas_depois) > len(linhas_antes) and any(valor_fmt in l for l in linhas_depois):
            self.update_status(f"✅ Ofertas da conta {conta_siga} importadas e conferidas ({valor_fmt}).", "#3C763D")
            return "importado"

        self.update_status(f"⚠️ Ofertas da conta {conta_siga} enviadas, mas não apareceram na grade. Confira no SIGA.", "#D9534F")
        self._capturar_tela_e_log(page, f"ofertas_auditoria_{conta_siga}")
        return "falha"

    @staticmethod
    def _retirar_casas_recusadas(ofertas, mensagem):
        """
        Tira das ofertas as casas que o SIGA recusou por serem cadastro administrativo.

        Args:
            ofertas (list[dict]): Ofertas do arquivo; `casa_oracao` é removida no lugar.
            mensagem (str): Texto do SIGA, ex: "Não é permitido lançar receitas em cadastro
                administrativo. Código(s) administrativo(s) encontrado(s) no arquivo: BR 10-0000".

        Returns:
            list[str]: Códigos retirados; vazia se a recusa foi por outro motivo.
        """
        if "cadastro administrativo" not in mensagem.lower():
            return []
        codigos = set(re.findall(r"\b[A-Z]{2} \d{2}-\d{4}\b", mensagem))
        retirados = set()
        for tx in ofertas:
            if tx.get("casa_oracao") in codigos:
                retirados.add(tx.pop("casa_oracao"))
        return sorted(retirados)

    @staticmethod
    def _ler_avisos_importacao(page, frame):
        """Textos de aviso visíveis no iframe da importação e na página do SIGA, sem repetir."""
        avisos = []
        for corpo in (frame.locator("body"), page.locator("body")):
            try:
                avisos += corpo.evaluate(_JS_AVISOS)
            except Exception as e:
                logging.debug(f"[Ofertas] Não consegui ler os avisos da tela: {e}")
        return list(dict.fromkeys(avisos))

    def _aguardar_gravacao(self, page, frame, conta_siga, avisos_antes):
        """
        Espera a janela Importar Extrato fechar, registrando o que o SIGA mostrar enquanto isso.

        O aviso pode sumir em segundos: o texto vai para o log e a tela é fotografada assim que
        ele aparece. Aviso com a janela ainda aberta é tratado como recusa.

        Raises:
            RuntimeError: Se o SIGA mostrou um aviso e não fechou a janela, ou se o prazo acabou.
        """
        titulo = frame.get_by_text("Importar Extrato").first
        inicio, visto_em, avisos = time.monotonic(), None, []
        while time.monotonic() - inicio < ESPERA_GRAVACAO_S:
            if not titulo.is_visible():
                return
            novos = [a for a in self._ler_avisos_importacao(page, frame) if a not in avisos_antes and a not in avisos]
            if novos:
                avisos += novos
                logging.warning(f"[Ofertas] Aviso do SIGA na conta {conta_siga}: {' | '.join(novos)}")
                self._capturar_tela_e_log(page, f"ofertas_aviso_{conta_siga}")
                visto_em = visto_em or time.monotonic()
            if visto_em and time.monotonic() - visto_em >= ESPERA_APOS_AVISO_S:
                raise RuntimeError(f"o SIGA mostrou: {' | '.join(avisos)}")
            time.sleep(0.5)
        raise RuntimeError(f"a janela de importação não fechou em {ESPERA_GRAVACAO_S} s, sem mensagem do SIGA")

    @staticmethod
    def _ja_importado(linhas, competencia, valor_fmt):
        """
        Diz se a grade já tem a importação destas ofertas.

        O SIGA não aceita data futura no modal: em 25/11/2026 as
        ofertas de novembro foram digitadas com 30/11/2026 e gravadas com 25/11/2026
        (o dia da importação). Por isso vale o valor total numa linha datada a partir
        do 1º dia da competência, e não a data exata.

        Args:
            linhas (list[str]): Texto das linhas da grade (Número, Data, Arquivo, Valor).
            competencia (str): Competência das ofertas, "mm/aaaa".
            valor_fmt (str): Total no formato do SIGA (ex: "R$ 1.600,50").

        Returns:
            bool: True se alguma linha tem o mesmo valor e data na competência ou depois.
        """
        mes, ano = competencia.split("/")
        inicio = datetime(int(ano), int(mes), 1)
        for linha in linhas:
            m = re.search(r"\b(\d{2}/\d{2}/\d{4})\b", linha)
            if valor_fmt in linha and m and datetime.strptime(m.group(1), "%d/%m/%Y") >= inicio:
                return True
        return False

    def _gravar_txt_ofertas(self, dados, competencia):
        """Grava o TXT da conta em `ofertas_importadas/` ao lado do executável e retorna o caminho."""
        pasta = os.path.join(diretorio_base(), "ofertas_importadas")
        os.makedirs(pasta, exist_ok=True)
        conta = re.sub(r"[^\w-]", "", str(dados.get("conta_id", "conta")))
        mes, ano = competencia.split("/")
        carimbo = datetime.now().strftime("%Y%m%d_%H%M%S")
        caminho = os.path.join(pasta, f"OFERTAS_{conta}_{ano}{mes}_{carimbo}.txt")
        Exportador.gerar_txt_ofertas(dados.get("transacoes", []), caminho)
        return caminho

    def _abrir_importacao_extrato(self, page):
        """Abre a TES05601 pelo link do menu e devolve o frame_locator do front novo."""
        # O campo Executar carrega /TES/TES05601.aspx, que dá 404 (a rotina do front novo só
        # existe em Programa.aspx) e deixa a Área de Trabalho na tela: abre pelo link do menu.
        self.esperar_loading(page)
        frame = page.frame_locator(SELETOR_IFRAME)
        # Já na tela (logo após ler as contas do Banco): reaproveita. Recarregar em seguida
        # deixou o front novo em branco em 01/12/2026, só com o rodapé "TES05601 - Versão".
        if "TES05601" in (page.url or "") and self._botao_novo_visivel(frame, 3000):
            return frame
        for tentativa in (1, 2):
            if tentativa == 1:
                page.goto(URL_IMPORTACAO_EXTRATO)
            else:
                logging.warning("[Ofertas] TES05601 abriu em branco; recarregando a tela.")
                page.reload()
            page.wait_for_load_state("domcontentloaded")
            self.esperar_loading(page)
            if self._botao_novo_visivel(frame, 30000):
                time.sleep(2)
                return frame
        raise RuntimeError("A tela de Importação de Extrato (TES05601) não carregou o botão Novo após recarregar.")

    @staticmethod
    def _botao_novo_visivel(frame, timeout_ms):
        """Espera o botão Novo da TES05601 aparecer; False se não aparecer no prazo."""
        try:
            frame.locator('button:has-text("Novo"):visible, a:has-text("Novo"):visible').first.wait_for(
                state="visible", timeout=timeout_ms)
            return True
        except Exception as e:
            logging.debug(f"[Ofertas] Botão Novo não apareceu em {timeout_ms} ms: {e}")
            return False

    def _ler_grade_importacoes(self, frame):
        """Retorna o texto de cada linha da grade de importações (Número, Data, Arquivo, Valor), em todas as páginas."""
        # Grade do front novo (ngx-datatable): as linhas são datatable-body-row, não <tr>.
        # Mostra 100 por página e as importações novas ficam no fim: percorre todas as páginas.
        # Erro aqui sobe de propósito: grade vazia por falha de leitura faria importar em duplicidade.
        self._ir_para_pagina(frame, "go to first page")
        linhas = []
        for _ in range(MAX_PAGINAS_GRADE):
            linhas += [t for t in frame.locator("datatable-body-row").all_inner_texts() if t.strip()]
            if not self._ir_para_pagina(frame, "go to next page"):
                break
        return linhas

    def _ir_para_pagina(self, frame, rotulo):
        """
        Clica num botão do paginador da grade e espera a página trocar.

        Returns:
            bool: False se o botão estiver desabilitado (já está na primeira ou na última página).
        """
        item = frame.locator(f'datatable-pager li:has(a[aria-label="{rotulo}"])').first
        if not item.count() or "disabled" in (item.get_attribute("class") or ""):
            return False
        primeira = frame.locator("datatable-body-row").first.inner_text()
        item.locator("a").click()
        for _ in range(20):
            time.sleep(0.5)
            if frame.locator("datatable-body-row").first.inner_text() != primeira:
                return True
        raise RuntimeError(f"A grade de importações não trocou de página ({rotulo}).")

    def _preencher_data_importacao(self, modal, data_importacao):
        """Preenche o campo Data do modal (ngbDatepicker sem máscara: a data vai com as barras)."""
        campo = modal.locator("#dataImportacao")
        campo.fill(data_importacao)
        # Fecha o calendário, se abriu, para ele não cobrir o campo Banco. Esc não serve:
        # fecharia o modal inteiro. Clique fora (no título) fecha só o calendário.
        if modal.locator("ngb-datepicker").count():
            modal.locator(".modal-title").click()
        valor = campo.input_value()
        if valor != data_importacao:
            raise RuntimeError(f"Data da importação não aceita pelo SIGA (campo ficou '{valor}').")

    def _selecionar_banco(self, frame, modal, conta_siga):
        """
        Escolhe no campo Banco a opção que contém o código da conta (ex: "10130").

        Returns:
            bool: True se a opção foi encontrada e escolhida.
        """
        if not conta_siga:
            return False
        nativo = modal.locator('select').first
        if nativo.count() and nativo.is_visible():
            for opcao in nativo.locator("option").all():
                if conta_siga in (opcao.text_content() or ""):
                    nativo.select_option(value=opcao.get_attribute("value"))
                    return True
            return False

        # ng-select com busca: digita o código no input dele e clica na opção filtrada.
        # A lista pode ser renderizada fora do modal, então a opção é buscada no frame todo.
        busca = modal.locator('ng-select[name="codigoContaBanco"] input')
        busca.click()
        busca.fill(conta_siga)
        time.sleep(1)
        opcao = frame.locator(".ng-option").filter(has_text=conta_siga).first
        try:
            opcao.wait_for(state="visible", timeout=5000)
        except Exception:
            return False
        opcao.click()
        return True

    def contas_permitidas_ofertas(self, page):
        """
        Lê no Banco do modal Importar Extrato os códigos das contas que aceitam importação.

        Abre o modal, lê as opções do ng-select e fecha sem salvar. Serve para pular de cara
        as contas fora da lista (ex: a de manutenção), sem abrir a tela para cada uma.

        Args:
            page: Página do Playwright no SIGA, já na localidade certa.

        Returns:
            set[str] | None: Códigos (ex: {"10129", "10130"}), ou None se não deu para ler
            (aí cada conta tenta normalmente no modal).
        """
        try:
            frame = self._abrir_importacao_extrato(page)
            frame.locator('button:has-text("Novo"):visible, a:has-text("Novo"):visible').first.click()
            frame.get_by_text("Importar Extrato").first.wait_for(state="visible", timeout=15000)
            modal = frame.locator("ngb-modal-window").last
            modal.locator('ng-select[name="codigoContaBanco"] input').click()
            frame.locator(".ng-option").first.wait_for(state="visible", timeout=10000)
            # Opção no formato "10129 - SICREDI - AG: 0000 CC: 00000-0 REGIONAL"
            codigos = {m.group(1) for t in frame.locator(".ng-option").all_inner_texts()
                       if (m := re.match(r"\s*(\d+)", t))}
            self._fechar_modal_importacao(modal)
            frame.locator("ngb-modal-window").first.wait_for(state="hidden", timeout=10000)
        except Exception as e:
            logging.warning(f"[Ofertas] Não foi possível ler as contas do Banco: {e}")
            # Recarrega a tela para não deixar o modal aberto (nada foi salvo)
            try:
                page.goto(URL_IMPORTACAO_EXTRATO)
            except Exception as e_goto:
                logging.debug(f"[Ofertas] Recarga da TES05601 falhou: {e_goto}")
            return None
        logging.info(f"[Ofertas] Contas que aceitam importação: {sorted(codigos)}")
        return codigos or None

    def _fechar_modal_importacao(self, modal):
        """Fecha o modal sem salvar."""
        try:
            # Com a lista do Banco aberta, o primeiro clique só fecha a lista: fecha ela antes
            modal.locator(".modal-title").click()
            # exact=True: sem ele "Fechar" também casa com "Salvar e Fechar", que vem antes no DOM
            modal.get_by_role("button", name="Fechar", exact=True).click()
        except Exception as e:
            logging.debug(f"[Ofertas] Botão Fechar do modal não encontrado: {e}")
