"""
Aba de extratos: seleção e leitura de arquivos, validação do lote e TXT de ofertas.
"""

import logging
import os
from tkinter import filedialog, messagebox

from controllers.casas_pix import ResumoCasas, preencher_casas
from controllers.catalogo_contas import mesmo_extrato, so_digitos
from controllers.exportador import Exportador
from models.ofx_reader import OfxReader
from models.pdf_extrato_reader import PdfExtratoReader
from models.xls_reader import XlsReader
from ui import tema
from ui.card_conta_extrato import CardContaExtrato


class LoteExtratosMixin:
    """Montagem e validação do lote de extratos na janela principal."""

    def selecionar_arquivo(self, event=None):
        """Diálogo do sistema operacional para capturar múltiplos extratos (OFX, XLS ou PDF)."""
        caminhos_arquivos = filedialog.askopenfilenames(
            title="Selecione os arquivos de extrato (OFX, XLS ou PDF)",
            filetypes=[
                ("Extratos Bancários", "*.ofx;*.xls;*.xlsx;*.pdf"),
                ("Arquivos OFX (*.ofx)", "*.ofx"),
                ("Arquivos Excel (*.xls, *.xlsx)", "*.xls;*.xlsx"),
                ("Arquivos PDF (*.pdf)", "*.pdf"),
                ("Todos os Arquivos", "*.*")
            ]
        )

        if caminhos_arquivos:
            self.processar_multiplos_arquivos(caminhos_arquivos)

    def processar_multiplos_arquivos(self, caminhos):
        """Processa uma lista de caminhos de arquivos e atualiza a UI com o lote de cards."""
        self.dados_processados_lote = []
        self.faturas_cartao = []  # XLS do cartão: não vira card, vai junto para a baixa das compras
        self.relatorios_pix = []  # relatório PIX do Sicredi: só completa as ofertas com a casa de oração
        erros = []

        # Remove os cards anteriores da interface
        for card in self.cards_lote:
            card.destroy()
        self.cards_lote = []

        arquivos_descartados = []

        # OFX primeiro, depois Excel e por fim PDF: na duplicidade dentro do lote, fica sempre
        # o formato mais completo (o OFX traz a descrição inteira e códigos de energia completos)
        ordem_ext = {".ofx": 0, ".xls": 1, ".xlsx": 1, ".pdf": 2}
        for caminho in sorted(caminhos, key=lambda c: ordem_ext.get(os.path.splitext(c)[1].lower(), 3)):
            try:
                extensao = os.path.splitext(caminho)[1].lower()
                if extensao in ['.xls', '.xlsx']:
                    dados = XlsReader.parse_file(caminho)
                elif extensao == '.pdf':
                    dados = PdfExtratoReader.parse_file(caminho)
                else:
                    dados = OfxReader.parse_file(caminho)

                dados["caminho_arquivo"] = caminho
                if dados.get("tipo_extrato") == "FATURA_CARTAO":
                    self.faturas_cartao.append(dados)
                    continue
                if dados.get("tipo_extrato") == "RELATORIO_PIX":
                    self.relatorios_pix.append(dados)
                    continue
                mantido = next((d for d in self.dados_processados_lote if mesmo_extrato(dados, d)), None)
                if mantido is not None:
                    if _prioridade_extrato(dados) < _prioridade_extrato(mantido):
                        _herdar_conta_id(dados, mantido)
                        idx = self.dados_processados_lote.index(mantido)
                        self.dados_processados_lote[idx] = dados
                        arquivos_descartados.append(_aviso_duplicado(mantido["caminho_arquivo"], dados))
                    else:
                        _herdar_conta_id(mantido, dados)
                        arquivos_descartados.append(_aviso_duplicado(caminho, mantido))
                    continue

                self.dados_processados_lote.append(dados)
            except Exception as e:
                nome_arq = os.path.basename(caminho)
                erros.append(f"{nome_arq}: {e}")
                logging.error(f"Erro ao processar arquivo {nome_arq}: {e}")

        if erros:
            msg_erro = "Alguns arquivos não puderam ser lidos:\n\n" + "\n".join(erros)
            messagebox.showwarning("Erro de Leitura Parcial", msg_erro)

        casas = preencher_casas(self.dados_processados_lote, self.relatorios_pix)

        if self.dados_processados_lote:
            self.lbl_no_data.pack_forget()

            # Instancia os novos cards roláveis para cada conta, já com as sugestões do catálogo
            catalogo = self.config_manager.get_catalogo()
            for dados in self.dados_processados_lote:
                card = CardContaExtrato(
                    self.scroll_lote, dados, self.config_manager, self.validar_lote_e_atualizar_botoes,
                    catalogo=catalogo, on_remover=self.remover_extrato_do_lote
                )
                self.cards_lote.append(card)

            # Pendentes no topo: o que pede atenção aparece primeiro. A ordem só é fixada ao
            # carregar, para os cards não pularem de lugar enquanto o usuário confirma
            for card in sorted(self.cards_lote, key=lambda c: c.obter_dados_mapeados()["valido"]):
                card.pack(fill="x", padx=5, pady=5)

            qtd = len(self.dados_processados_lote)
            nomes_arquivos = [os.path.basename(d["caminho_arquivo"]) for d in self.dados_processados_lote]
            if len(nomes_arquivos) > 3:
                texto_arquivos = f"{qtd} arquivo(s) selecionado(s):\n" + ", ".join(nomes_arquivos[:3]) + f" ... (+ {qtd - 3} outros)"
            else:
                texto_arquivos = f"{qtd} arquivo(s) selecionado(s):\n" + ", ".join(nomes_arquivos)
            if self.faturas_cartao:
                texto_arquivos += f" + {len(self.faturas_cartao)} fatura(s) do cartão"
            if self.relatorios_pix:
                texto_arquivos += f" + relatório PIX: {casas.com_casa} de {casas.ofertas} oferta(s) com a casa de oração"
            self.label_arquivo.configure(text=texto_arquivos, text_color=tema.VERDE_TEXTO)

            self.validar_lote_e_atualizar_botoes()
        else:
            self.lbl_no_data.pack(pady=40)
            self.label_arquivo.configure(text="Nenhum arquivo selecionado.", text_color=tema.CINZA_TEXTO)
            self.botao_conectar.configure(state="disabled")
            self.botao_gerar_txt.configure(state="disabled")
            self.botao_importar_ofertas.configure(state="disabled")
            self.atualizar_faixa_catalogo()
            self.atualizar_etapas()
            self.atualizar_status("Nenhum arquivo pôde ser lido.", tema.VERMELHO_TEXTO)

        aviso_casas = _aviso_casas(casas, self.config_manager.get_localidades_energia())
        if aviso_casas:
            self.update_idletasks()
            messagebox.showwarning("Casas de Oração dos PIX", aviso_casas)

        # Depois dos cards, para o aviso não aparecer sobre a tela vazia
        if arquivos_descartados:
            self.update_idletasks()
            messagebox.showinfo(
                "Extrato Repetido no Lote",
                "Estes arquivos trazem o mesmo extrato (mesma conta e período) de outro arquivo do lote. "
                "Para não conciliar duas vezes, entrou só um deles:\n\n" + "\n\n".join(arquivos_descartados))

    def resetar_lote(self, event=None):
        """Limpa toda a seleção de arquivos e reseta o estado da janela principal (atalho Esc).

        Pelo Esc (``event`` presente) pede confirmação quando há cards: um toque acidental
        não pode jogar fora o mapeamento feito na sessão.
        """
        if event is not None and self.cards_lote and not messagebox.askyesno(
                "Limpar o lote",
                f"Tirar os {len(self.cards_lote)} extrato(s) do lote?\n\n"
                "Os mapeamentos já confirmados continuam salvos.", parent=self):
            return
        self.dados_processados_lote = []
        self.faturas_cartao = []
        self.relatorios_pix = []
        for card in self.cards_lote:
            card.destroy()
        self.cards_lote = []
        self.lbl_no_data.pack(pady=40)
        self.label_arquivo.configure(text="Nenhum arquivo selecionado.", text_color=tema.CINZA_TEXTO)
        self.botao_conectar.configure(state="disabled")
        self.botao_gerar_txt.configure(state="disabled")
        self.botao_importar_ofertas.configure(state="disabled")
        self.progress_bar.set(0.0)
        self.atualizar_faixa_catalogo()
        self.atualizar_etapas()
        self.atualizar_status("Lote limpo. Aguardando novos arquivos.", tema.CINZA_TEXTO)

    def remover_extrato_do_lote(self, card):
        """Tira um extrato do lote (ex.: conta que não existe no SIGA) sem apagar mapeamentos."""
        if card not in self.cards_lote:
            return
        self.cards_lote.remove(card)
        if card.dados_extrato in self.dados_processados_lote:
            self.dados_processados_lote.remove(card.dados_extrato)
        card.destroy()

        if not self.cards_lote:
            self.resetar_lote()
            return
        restantes = len(self.cards_lote)
        self.label_arquivo.configure(text=f"{restantes} extrato(s) no lote. Conta {card.conta_id} retirada.",
                                     text_color=tema.CINZA_TEXTO)
        self.validar_lote_e_atualizar_botoes()

    def atualizar_etapas(self):
        """Marca as etapas 1-2-3 como concluída, atual ou futura, pelo estado do lote."""
        tem_cards = bool(self.cards_lote)
        mapeado = tem_cards and all(c.obter_dados_mapeados()["valido"] for c in self.cards_lote)
        etapas = (
            (self.label_instrucao, "1. Importar extratos", tem_cards, True),
            (self.label_instrucao2, "2. Conferir contas", mapeado, tem_cards),
            (self.label_instrucao3, "3. Executar no SIGA", False, mapeado),
        )
        for rotulo, texto, feita, liberada in etapas:
            if feita:
                rotulo.configure(text=f"{texto}  ·  concluída", text_color=tema.VERDE_TEXTO)
            else:
                # Etapa futura fica em cinza; a atual, no azul de título
                rotulo.configure(text=texto, text_color=tema.AZUL_TITULO if liberada else tema.CINZA_TEXTO)

    def validar_lote_e_atualizar_botoes(self):
        """Verifica se todos os cards do lote estão mapeados e gerencia a ativação dos botões."""
        self.atualizar_faixa_catalogo()
        self.atualizar_etapas()
        if not self.cards_lote:
            self.botao_conectar.configure(state="disabled")
            self.botao_gerar_txt.configure(state="disabled")
            self.botao_importar_ofertas.configure(state="disabled")
            return

        # Só um card confirmado e consistente com o catálogo libera a conciliação
        pendentes = [card for card in self.cards_lote if not card.obter_dados_mapeados()["valido"]]
        if not pendentes:
            self.botao_conectar.configure(state="normal")
            self.atualizar_status("Todos os extratos estão configurados. Pronto para conciliar!", tema.VERDE_TEXTO)
        else:
            self.botao_conectar.configure(state="disabled")
            self.atualizar_status(f"{len(pendentes)} card(s) aguardando: confirme as sugestões ou escolha as contas.",
                                  tema.AMARELO_TEXTO)

        tem_conta_corrente = any(not card.is_aplicacao for card in self.cards_lote)
        if tem_conta_corrente:
            self.botao_gerar_txt.configure(state="normal")
            self.botao_importar_ofertas.configure(state="normal")
        else:
            self.botao_gerar_txt.configure(state="disabled")
            self.botao_importar_ofertas.configure(state="disabled")

    def gerar_txt_ofertas(self, event=None):
        """Delega a geração de TXT das transações de Conta Corrente do lote ao Controller Exportador."""
        if not self.dados_processados_lote:
            messagebox.showerror("Erro", "Nenhum arquivo processado.")
            return

        # Garante o salvamento dos mapeamentos de todos os cards ativos na tela
        for card in self.cards_lote:
            card.salvar_e_notificar()

        transacoes_acumuladas = []
        contas_acumuladas = []
        for dados in self.dados_processados_lote:
            if dados.get("tipo_extrato") != "APLICACAO":
                transacoes_acumuladas.extend(dados.get("transacoes", []))
                if dados.get("conta_id") not in contas_acumuladas:
                    contas_acumuladas.append(str(dados.get("conta_id", "")))

        if not transacoes_acumuladas:
            messagebox.showerror("Erro", "Nenhuma transação de Conta Corrente encontrada no lote.")
            return

        nome_sugerido = f"OFERTAS_LOTE_{'_'.join(contas_acumuladas[:3])}.txt"
        filepath = filedialog.asksaveasfilename(
            defaultextension=".txt",
            initialfile=nome_sugerido,
            title="Salvar arquivo de Ofertas SIGA",
            filetypes=[("Arquivos de Texto", "*.txt"), ("Todos os Arquivos", "*.*")]
        )

        if filepath:
            try:
                sucesso, qtd_limpas, qtd_desc = Exportador.gerar_txt_ofertas(transacoes_acumuladas, filepath)
                if sucesso:
                    com_casa = sum(1 for tx in Exportador.filtrar_ofertas(transacoes_acumuladas)[0]
                                   if tx.get("casa_oracao"))
                    # Sem relatório PIX carregado, nenhuma oferta tem casa e a mensagem é a de sempre
                    detalhe = f" ({com_casa} com casa de oração)" if com_casa else ""
                    self.atualizar_status(f"TXT de ofertas salvo: {qtd_limpas} oferta(s) mantida(s){detalhe}, "
                                          f"{qtd_desc} descartada(s).", tema.VERDE_TEXTO)
                else:
                    messagebox.showwarning("Aviso", "Não sobrou nenhuma linha de Oferta para gerar arquivo!")
            except Exception as e:
                messagebox.showerror("Erro ao Salvar", str(e))


def _prioridade_extrato(dados):
    """Prioridade na deduplicação do lote: 0 = OFX, 1 = planilha completa, 2 = PDF completo, 3 = parcial."""
    caminho = str(dados.get("caminho_arquivo", "")).lower()
    if caminho.endswith(".ofx"):
        return 0
    if not bool(dados.get("movimentos_completos", True)):
        return 3
    if caminho.endswith(".pdf"):
        return 2
    return 1


def _herdar_conta_id(vencedor, descartado):
    """Se o extrato mantido veio sem número de conta ('SICOOB') e o descartado tem, aproveita o número."""
    if not so_digitos(vencedor.get("conta_id")) and so_digitos(descartado.get("conta_id")):
        vencedor["conta_id"] = descartado["conta_id"]


def _aviso_casas(casas: ResumoCasas, cadastro: list[dict]) -> str:
    """Texto do que o relatório PIX não resolveu; vazio se não houver nada a conferir."""
    partes = []
    if casas.contas_sem_extrato:
        partes.append("Relatório PIX sem o extrato da conta no lote (selecione os dois juntos): conta final "
                      + ", ".join(casas.contas_sem_extrato))
    if casas.em_duvida:
        partes.append("Ofertas que ficaram sem casa porque há PIX iguais e não dá para saber qual é qual:\n"
                      + "\n".join(f"• {item}" for item in casas.em_duvida))
    conhecidos = {str(loc.get("codigo", "")).upper() for loc in cadastro}
    fora = sorted(casas.codigos - conhecidos) if conhecidos else []
    if fora:
        partes.append("Casas que não estão no cadastro de localidades (confira o código antes de importar): "
                      + ", ".join(fora))
    return "\n\n".join(partes)


def _aviso_duplicado(caminho, mantido):
    """Linha do aviso: o arquivo deixado de fora, o que entrou no lugar e o extrato dos dois."""
    entrou = os.path.basename(mantido.get("caminho_arquivo", ""))
    motivo = " (o OFX traz a descrição completa)" if entrou.lower().endswith(".ofx") else ""
    return (f"• {os.path.basename(caminho)}: ficou de fora; entrou {entrou}{motivo}.\n"
            f"   Conta {mantido.get('conta_id', '')}, {mantido.get('data_inicial', '')} a {mantido.get('data_final', '')}")
