"""
Disparo do SigaBot em thread separada (extratos e energia) com callbacks via self.after(0, ...).
"""

import logging
import threading
import time
from tkinter import messagebox

from bot.siga_bot import SigaBot
from controllers.casas_pix import extrato_do_relatorio
from controllers.localidades_siga import padronizar_nomes_do_lote, sincronizar_localidades
from controllers.nome_extrato import (
    conta_siga_da_fatura,
    nome_extrato,
    nome_fatura_cartao,
    nome_relatorio_pix,
    renomear,
)
from controllers.prova_real import moeda
from controllers.tarifas import RegraTarifa
from models.faturas_pendentes import FaturasPendentes
from ui import tema
from ui.modais_energia import ModalPerguntaMapeamentoUC


class AcoesSigaMixin:
    """Inicia as automações no SIGA a partir da janela principal."""

    def iniciar_conexao_siga(self, event=None):
        """
        Valida os dados de todos os cards da tela e instiga a Thread de automação web.
        """
        if not self.verificar_e_solicitar_credenciais():
            return
        lote_valido = self._montar_lote_extratos()
        if not lote_valido:
            return

        # Bloqueia reentrância
        self.botao_conectar.configure(state="disabled")

        # Encerra uma execução anterior que ainda esteja rodando (o Edge continua aberto)
        if getattr(self, 'bot_instance', None) and getattr(self.bot_instance, 'browser_aberto', False):
            self.atualizar_status("Encerrando a execução anterior do robô...", tema.AMARELO_TEXTO)
            self.bot_instance.fechar_browser()
            self.update()
            time.sleep(2)

        self.atualizar_status("Iniciando lote de automação no SIGA...", tema.AMARELO_TEXTO)
        self.progress_bar.set(0.0)

        callbacks = {
            "update_status": self.atualizar_status,
            "update_progress": lambda val: self.after(0, lambda: self.progress_bar.set(val)),
            "show_message": lambda t, tit, m: self.after(0, lambda: self.exibir_mensagem_topo(t, tit, m)),
            "on_localidades_siga": lambda textos: self.after(0, lambda: self.receber_localidades_siga(textos)),
            "request_authorization": lambda pend, ctx: self.after(0, lambda: self.mostrar_janela_lancamentos(pend, ctx)),
            "request_uc_mapping": lambda fat, responder: self.after(0, lambda: self._perguntar_uc_do_lote(fat, responder)),
            "show_dashboard": lambda tel, t: self.after(0, lambda: self.mostrar_dashboard_produtividade(tel, t)),
            "on_finish": lambda: self.after(0, lambda: self.botao_conectar.configure(state="normal"))
        }

        self.bot_instance = SigaBot(lote_valido, callbacks,
                                    revisar_antes_de_gravar=self.config_manager.get_revisar_antes_de_gravar(),
                                    baixar_energia=self.config_manager.get_baixar_energia_pelo_extrato(),
                                    regra_tarifas=RegraTarifa.da_config(self.config_manager.get_tarifas()),
                                    faturas_cartao=list(getattr(self, "faturas_cartao", [])))
        threading.Thread(target=self.bot_instance.fluxo_automacao, daemon=True).start()

    def receber_localidades_siga(self, textos):
        """Grava no cadastro as localidades novas do seletor "Local de Trabalho" do SIGA."""
        try:
            novas, renomeadas = sincronizar_localidades(textos, self.config_manager)
        except Exception as e:
            logging.error(f"Erro ao sincronizar as localidades do SIGA: {e}", exc_info=True)
            return
        if renomeadas:
            logging.info(f"Localidades com o nome do SIGA: {', '.join(renomeadas)}")
        if novas:
            # A barra de status é sobrescrita logo pelo robô: o registro fica no log
            logging.info(f"Localidades novas do SIGA: {', '.join(novas)}")
            self.atualizar_status(f"{len(novas)} localidade(s) nova(s) do SIGA: {', '.join(novas)}", tema.AZUL_INFO_TEXTO)

    def _perguntar_uc_do_lote(self, fatura, responder):
        """Janela de relacionar a UC à localidade, aberta pelo lote de extratos antes de abrir o SIGA."""
        partes = [moeda(float(fatura.get("valor") or 0.0)), f"ref. {fatura.get('referencia', '')}",
                  f"venc. {fatura.get('vencimento', '')}", fatura.get("origem", "")]
        detalhe = " · ".join(p for p in partes if p and not p.endswith(". "))

        def ao_responder(codigo):
            responder(codigo)
            # A fatura saiu (ou continua) na lista de pendentes da aba Energia
            self.after(0, self.panel_energia.atualizar_pendentes)

        ModalPerguntaMapeamentoUC(self, fatura.get("uc", ""), self.config_manager, ao_responder,
                                  caminho_pdf=fatura.get("caminho_arquivo", ""), detalhe=detalhe,
                                  rotulo_confirmar="Relacionar e Seguir", rotulo_pular="Pular por Agora")

    def _montar_lote_extratos(self):
        """
        Coleta os cards da tela e monta o lote para o bot (o período é o do próprio extrato).

        Returns:
            list | None: Extratos prontos para o SigaBot, ou None se houve aviso ao usuário.
        """
        if not self.cards_lote:
            messagebox.showwarning("Atenção", "Nenhum extrato carregado.")
            return None

        # Garante o salvamento explícito de todos os inputs inseridos nos cards antes de coletar os dados
        for card in self.cards_lote:
            card.salvar_e_notificar()

        lote_valido = []
        for card in self.cards_lote:
            info = card.obter_dados_mapeados()
            if not info["valido"]:
                messagebox.showwarning("Atenção", f"O extrato da conta {card.conta_id} possui mapeamento incompleto!")
                return None

            dados_exec = card.dados_extrato.copy()

            dados_exec["conta_siga_corrente"] = info["corrente"]
            dados_exec["conta_siga_aplicacao"] = info["aplicacao"]
            dados_exec["tipo_adm"] = info["tipo_adm"]
            dados_exec["nome_adm"] = info["nome_adm"]
            dados_exec["localidade_selecionada"] = f"{info['tipo_adm']} - {info['nome_adm']}"

            # Extrato sem transação também entra, só para a prova real do saldo
            lote_valido.append(dados_exec)
        trocas = padronizar_nomes_do_lote(lote_valido, self.config_manager.get_localidades_energia())
        if trocas:
            logging.info(f"Localidades com o nome completo do SIGA: {', '.join(trocas)}")
        self._renomear_arquivos_do_lote(lote_valido)
        return lote_valido

    def _renomear_arquivos_do_lote(self, lote_valido):
        """Renomeia na origem os extratos, as faturas do cartão e os relatórios PIX com a conta do SIGA, a CC e o período.

        O banco baixa os arquivos com nomes genéricos; o novo nome volta para o card e para a
        fatura, para o anexo da baixa do cartão sair com ele.
        """
        for card, dados_exec in zip(self.cards_lote, lote_valido, strict=True):
            conta = dados_exec["conta_siga_aplicacao" if dados_exec.get("tipo_extrato") == "APLICACAO"
                               else "conta_siga_corrente"]
            novo = renomear(dados_exec.get("caminho_arquivo", ""), nome_extrato(dados_exec, conta))
            dados_exec["caminho_arquivo"] = card.dados_extrato["caminho_arquivo"] = novo
        for fatura in getattr(self, "faturas_cartao", []):
            nome = nome_fatura_cartao(fatura, conta_siga_da_fatura(fatura, lote_valido))
            # Fatura aberta no Excel não renomeia: o anexo sai de uma cópia com o nome novo
            fatura["caminho_arquivo"] = renomear(fatura.get("caminho_arquivo", ""), nome, copiar_se_falhar=True)
        for relatorio in getattr(self, "relatorios_pix", []):
            extrato = extrato_do_relatorio(relatorio, lote_valido)
            if extrato is not None:  # sem o extrato não há a conta completa: fica o nome do banco
                relatorio["caminho_arquivo"] = renomear(relatorio.get("caminho_arquivo", ""),
                                                        nome_relatorio_pix(relatorio, extrato))

    def iniciar_importacao_ofertas(self, event=None):
        """Importa no SIGA (TES05602) o TXT de ofertas de cada conta corrente do lote."""
        if not self.verificar_e_solicitar_credenciais():
            return
        lote_valido = self._montar_lote_extratos()
        if not lote_valido:
            return
        if not any(d.get("tipo_extrato") != "APLICACAO" and str(d.get("tipo_adm", "")).strip().upper() == "ADM"
                   for d in lote_valido):
            messagebox.showwarning("Atenção", "Nenhuma conta corrente da ADM no lote para importar ofertas.")
            return
        if not messagebox.askyesno("Importar Ofertas no SIGA",
                                   "O robô vai importar no SIGA o TXT de ofertas de cada conta corrente da ADM no lote "
                                   "(as da DR e das demais localidades ficam de fora), "
                                   "com a data do último dia do mês do extrato. Continuar?", parent=self):
            return

        self.botao_importar_ofertas.configure(state="disabled")
        self.atualizar_status("Iniciando importação de ofertas no SIGA...", tema.AMARELO_TEXTO)
        self.progress_bar.set(0.0)
        callbacks = {
            "update_status": self.atualizar_status,
            "update_progress": lambda val: self.after(0, lambda: self.progress_bar.set(val)),
            "show_message": lambda t, tit, m: self.after(0, lambda: self.exibir_mensagem_topo(t, tit, m)),
            "on_localidades_siga": lambda textos: self.after(0, lambda: self.receber_localidades_siga(textos)),
            "on_finish": lambda: self.after(0, lambda: self.botao_importar_ofertas.configure(state="normal"))
        }
        self.bot_instance = SigaBot(lote_valido, callbacks, tipo_lote="ofertas")
        threading.Thread(target=self.bot_instance.fluxo_automacao, daemon=True).start()

    def iniciar_importacao_energia(self):
        """
        Coleta e valida as faturas de energia e inicia a thread do SigaBot para injeção.
        """
        if not self.verificar_e_solicitar_credenciais():
            return

        self.atualizar_status("Obtendo faturas de energia do e-mail...", tema.AZUL_INFO_TEXTO)
        self.progress_bar.configure(mode="indeterminate")
        self.progress_bar.start()
        self.panel_energia.btn_importar.configure(state="disabled")

        # Roda o processamento do controller em uma thread secundária para não travar a GUI
        def rodar_thread_energia():
            """
            Prepara o lote de energia fora da thread da UI e dispara o SigaBot.

            Baixa e extrai as faturas pelo controller; para cada UC sem localidade,
            abre o modal de mapeamento na thread da UI (via after) e bloqueia esta
            thread num Event até o usuário responder. O que não for mapeado continua
            como pendente na aba Energia. Toda mudança de widget passa por self.after.
            """
            try:
                from controllers.fatura_energia_controller import FaturaEnergiaController
                lote_valido, lote_pendente = FaturaEnergiaController.processar_lote_energia(self.atualizar_status)

                if not lote_valido and not lote_pendente:
                    self.atualizar_status("Nenhuma fatura a processar.", tema.AMARELO_TEXTO)
                    self.after(0, lambda: self.progress_bar.stop())
                    self.after(0, lambda: self.progress_bar.configure(mode="determinate"))
                    self.after(0, lambda: self.panel_energia.btn_importar.configure(state="normal"))
                    return

                # Se houver UCs pendentes de mapeamento, resolvemos de forma interativa (um a um).
                # As faturas já estão gravadas como pendentes: quem não for mapeado agora
                # continua na aba Energia para a próxima importação.
                if lote_pendente:
                    self.atualizar_status("Resolvendo UCs não mapeadas...", tema.AMARELO_TEXTO)
                    pendentes = FaturasPendentes(self.config_manager)
                    locs_dict = {l["codigo"]: l["nome"] for l in self.config_manager.get_localidades_energia()}
                    for fat in lote_pendente:
                        uc_num = fat.get("uc", "")
                        # Outra fatura da mesma UC pode ter sido mapeada neste mesmo lote
                        mapeados = {m["uc"]: m["localidade_codigo"] for m in self.config_manager.get_mapeamentos_uc()}
                        codigo = mapeados.get(uc_num)

                        if not codigo:
                            resposta_codigo = [None]
                            thread_blocked = threading.Event()

                            def cb_resposta(codigo_escolhido, resposta=resposta_codigo, evento=thread_blocked):
                                resposta[0] = codigo_escolhido
                                evento.set()

                            # Abre o popup na main thread e espera a resposta do usuário
                            caminho_pdf = fat.get("caminho_arquivo", "")
                            self.after(0, lambda u=uc_num, path=caminho_pdf: ModalPerguntaMapeamentoUC(self, u, self.config_manager, cb_resposta, caminho_pdf=path))
                            thread_blocked.wait()
                            codigo = resposta_codigo[0]

                        if codigo:
                            fat["localidade_codigo"] = codigo
                            fat["localidade_nome"] = locs_dict.get(codigo, "DESCONHECIDA")
                            lote_valido.append(fat)
                            pendentes.remover(fat)
                        else:
                            self.atualizar_status(f"Fatura UC {uc_num} ficou pendente na aba Energia.", tema.AMARELO_TEXTO)

                    self.after(0, self.panel_energia.atualizar_pendentes)

                if not lote_valido:
                    self.atualizar_status("Nenhuma fatura de energia restante para importar.", tema.AMARELO_TEXTO)
                    self.after(0, lambda: self.progress_bar.stop())
                    self.after(0, lambda: self.progress_bar.configure(mode="determinate"))
                    self.after(0, lambda: self.panel_energia.btn_importar.configure(state="normal"))
                    return
            except Exception as e_thread:
                logging.error(f"Erro na thread de energia: {e_thread}", exc_info=True)
                self.atualizar_status(f"Erro: {e_thread}", tema.VERMELHO_TEXTO)
                self.after(0, self.panel_energia.atualizar_pendentes)
                self.after(0, lambda: self.progress_bar.stop())
                self.after(0, lambda: self.progress_bar.configure(mode="determinate"))
                self.after(0, lambda: self.panel_energia.btn_importar.configure(state="normal"))
                # O nome da exceção some ao fim do except: a mensagem precisa ser capturada antes
                msg_erro = f"Ocorreu um erro ao buscar faturas: {e_thread}"
                self.after(0, lambda: messagebox.showerror("Erro", msg_erro, parent=self))
                return

            self.after(0, lambda: self.progress_bar.stop())
            self.after(0, lambda: self.progress_bar.configure(mode="determinate"))
            self.atualizar_status(f"Preparando importação de {len(lote_valido)} faturas no SIGA...", tema.AZUL_INFO_TEXTO)

            # Formata telemetria e inicia o SigaBot no modo energia
            callbacks = {
                "update_status": self.atualizar_status,
                "update_progress": lambda val: self.after(0, lambda: self.progress_bar.set(val)),
                "show_message": lambda t, tit, m: self.after(0, lambda: self.exibir_mensagem_topo(t, tit, m)),
                "on_localidades_siga": lambda textos: self.after(0, lambda: self.receber_localidades_siga(textos)),
                "request_authorization": lambda pend: self.after(0, lambda: self.mostrar_janela_lancamentos(pend)),
                "show_dashboard": lambda tel, t: self.after(0, lambda: self.mostrar_dashboard_produtividade(tel, t)),
                "on_finish": lambda: self.after(0, lambda: [
                    self.panel_energia.btn_importar.configure(state="normal"),
                    self.progress_bar.set(0.0)
                ])
            }

            # Dispara automação do SigaBot
            self.bot_instance = SigaBot(lote_valido, callbacks, tipo_lote="energia")
            threading.Thread(target=self.bot_instance.fluxo_automacao, daemon=True).start()

        threading.Thread(target=rodar_thread_energia, daemon=True).start()
