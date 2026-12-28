"""
Janelas de autorização de lançamentos e dashboard de produtividade ao fim do lote.
"""

import time
from tkinter import filedialog, messagebox

import customtkinter as ctk

from controllers.acoes_relatorio import montar_plano
from controllers.diferenca_extrato import cabecalho_extrato, contar_baixas_efetuadas, linhas_do_extrato
from controllers.duracao import formatar_duracao
from controllers.prova_real import resumo_resultado
from controllers.relatorio_lote import gerar as gerar_relatorio
from controllers.relatorio_lote import nome_do_arquivo, transacoes_com_par
from ui import tema

_CORES = {"ok": tema.VERDE_TEXTO, "alerta": tema.VERMELHO_TEXTO, "neutro": tema.CINZA_TEXTO}
# Coluna das métricas quando o painel abre maximizado; o detalhe ocupa o resto da tela
_LARGURA_RESUMO = 400


class DashboardMixin:
    """Janelas exibidas pela janela principal durante e após a automação."""

    def mostrar_janela_lancamentos(self, lancamentos, contexto=None):
        """
        Prévia (opcional) dos lançamentos que o robô vai gravar num extrato, ou das faturas
        de energia que vai aprovar e baixar (`contexto["tipo"] == "baixas"`).
        A thread do robô espera até o usuário gravar ou pular; fechar a janela é pular.
        """
        contexto = contexto or {}
        tipo = contexto.get("tipo")
        baixas = tipo in ("baixas", "provisoes", "baixas_cp")  # descrição inteira, sem cortar
        qtd = len(lancamentos)
        titulo, rotulo_ok, rotulo_pular = {
            "baixas": (f"Faturas de Energia a Baixar ({qtd})", f"Aprovar e baixar {qtd} fatura(s)", "Pular as baixas"),
            "provisoes": (f"Faturas de Energia a Provisionar ({qtd})", f"Provisionar {qtd} fatura(s)",
                          "Pular as provisões"),
            "baixas_cp": (f"Boletos e PIX a Baixar ({qtd})", f"Aprovar e baixar {qtd} pagamento(s)",
                          "Pular as baixas"),
        }.get(tipo, (f"Lançamentos a Importar ({qtd})", f"Lançar {qtd} itens", "Pular este extrato"))
        janela = ctk.CTkToplevel(self)
        janela.title("Ação Necessária: Lançamentos Pendentes")
        altura_modal = min(500, max(360, self.winfo_screenheight() - 80))
        janela.geometry(f"650x{altura_modal}")
        janela.configure(fg_color=tema.BRANCO)
        janela.lift()
        janela.focus_force()
        janela.attributes('-topmost', True)
        janela.grab_set() # Foca os cliques apenas neste modal

        lbl_titulo = ctk.CTkLabel(janela, text=titulo, font=self.fonte_titulo, text_color=self.cor_azul_header)
        lbl_titulo.pack(pady=(15, 2))
        if contexto:
            cabecalho = "Faturas do e-mail sem provisão no SIGA" if tipo == "provisoes"                 else f"Conta {contexto.get('conta', '')} · {contexto.get('localidade', '')}"
            ctk.CTkLabel(janela, text=cabecalho,
                         font=(tema.FONTE, 12), text_color=tema.CINZA_TEXTO).pack(pady=(0, 6))

        frame_botoes = ctk.CTkFrame(janela, fg_color="transparent")
        frame_botoes.pack(side="bottom", pady=12)

        ctk.CTkButton(frame_botoes, text=rotulo_ok, command=lambda: self.autorizar_lancamentos(janela),
                      fg_color=tema.AZUL_NAVBAR, hover_color=tema.AZUL_NAVBAR_HOVER, height=40).pack(side="left", padx=10)
        ctk.CTkButton(frame_botoes, text=rotulo_pular, command=lambda: self.cancelar_lancamentos(janela),
                      fg_color=tema.BRANCO, hover_color=tema.CINZA_HOVER, text_color=tema.CINZA_TEXTO,
                      border_width=1, border_color=tema.CINZA_BORDA, height=40).pack(side="right", padx=10)

        frame_scroll = ctk.CTkScrollableFrame(janela, width=600, height=160, fg_color=tema.FUNDO_PAINEL, corner_radius=6)
        frame_scroll.pack(padx=20, pady=8, fill="both", expand=True)

        # Dinamicamente cria uma linha colorida (Verde/Vermelho) para cada registro
        for tx in lancamentos:
            frame_item = ctk.CTkFrame(frame_scroll, fg_color=tema.BRANCO, corner_radius=4, border_width=1, border_color=tema.CINZA_BORDA)
            frame_item.pack(fill="x", pady=5, padx=5)

            valor = tx.get("valor", 0.0)
            cor_valor = tema.VERDE_TEXTO if valor >= 0 else tema.VERMELHO_TEXTO
            valor_fmt = f"R$ {valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")

            ctk.CTkLabel(frame_item, text=tx.get("data", ""), font=("Open Sans", 13, "bold"), width=80).pack(side="left", padx=10, pady=5)
            desc = tx.get("historico") or tx.get("descricao", "")
            ctk.CTkLabel(frame_item, text=desc if baixas else desc[:50], font=("Open Sans", 12), anchor="w",
                         justify="left", wraplength=360).pack(side="left", padx=10, pady=5, fill="x", expand=True)
            ctk.CTkLabel(frame_item, text=valor_fmt, font=("Open Sans", 13, "bold"), text_color=cor_valor).pack(side="right", padx=15, pady=5)

        janela.protocol("WM_DELETE_WINDOW", lambda: self.cancelar_lancamentos(janela))

    def autorizar_lancamentos(self, janela):
        """Libera o robô para gravar os lançamentos da prévia."""
        if self.bot_instance:
            self.bot_instance.responder_autorizacao(True)
        janela.destroy()

    def cancelar_lancamentos(self, janela):
        """Pula o extrato da prévia: o robô não grava nada nele e segue para o próximo."""
        if self.bot_instance:
            self.bot_instance.responder_autorizacao(False)
        janela.destroy()

    def _titulo_secao(self, container, texto, resumo=""):
        """Título de seção no padrão do SIGA, com o resumo de relance ao lado."""
        linha = ctk.CTkFrame(container, fg_color="transparent")
        linha.pack(fill="x", padx=8, pady=(10, 4))
        ctk.CTkLabel(linha, text=texto, font=(tema.FONTE, 11, "bold"), text_color=tema.AZUL_TITULO).pack(side="left")
        if resumo:
            ctk.CTkLabel(linha, text=resumo, font=(tema.FONTE, 11), text_color=tema.CINZA_TEXTO).pack(side="right")

    def _cartao(self, container, alerta):
        """Cartão de um item do painel; a borda vermelha marca o que pede ação."""
        cartao = ctk.CTkFrame(container, fg_color=tema.BRANCO, corner_radius=6, border_width=2 if alerta else 1,
                              border_color=tema.VERMELHO_TEXTO if alerta else tema.CINZA_BORDA)
        cartao.pack(fill="x", padx=8, pady=4)
        return cartao

    def _linhas_no_cartao(self, cartao, linhas, largura, topo=1):
        for i, (nivel, texto) in enumerate(linhas):
            ultima = i == len(linhas) - 1
            ctk.CTkLabel(cartao, text=texto, font=(tema.FONTE, 12), text_color=_CORES.get(nivel, tema.CINZA_TEXTO),
                         anchor="w", justify="left", wraplength=largura).pack(
                fill="x", padx=12, pady=(topo if i == 0 else 1, 8 if ultima else 1))

    def _secao_provisoes(self, container, linhas, largura):
        """Provisões de energia do período: o resumo e cada fatura que ficou pendente, com o motivo."""
        self._titulo_secao(container, "PROVISÕES DE ENERGIA (E-MAIL × CONTAS A PAGAR)")
        cartao = self._cartao(container, alerta=linhas[0][0] == "alerta")
        self._linhas_no_cartao(cartao, linhas, largura, topo=8)

    def _secao_provisoes_vencidas(self, container, linhas, largura):
        """Provisões vencidas sem baixa por localidade (conta 2000); o detalhe vai na aba do Excel."""
        self._titulo_secao(container, "PROVISÕES VENCIDAS SEM BAIXA (CONTA 2000)", "detalhe no Excel")
        cartao = self._cartao(container, alerta=any(nivel == "alerta" for nivel, _ in linhas))
        self._linhas_no_cartao(cartao, linhas, largura, topo=8)

    def _secao_prova_real(self, container, resultados, largura):
        """Um cartão por extrato: conta, tipo e período, o saldo e, se não fechar, de onde vem a diferença."""
        niveis = [resumo_resultado(r)[0] for r in resultados]
        conferem = sum(1 for r in resultados if r.saldo.status == "confere")
        atencao = niveis.count("alerta")
        resumo = f"{len(resultados)} extrato(s) · {conferem} conferem" + (f" · {atencao} pedem atenção" if atencao else "")
        self._titulo_secao(container, "PROVA REAL (SALDO DO SIGA × BANCO)", resumo)
        try:
            contas = {c.codigo: c for c in self.config_manager.get_catalogo().contas}
        except Exception:
            contas = {}  # sem catálogo, o cabeçalho mostra o código e o número da conta do extrato
        pares = [p for p in montar_plano(resultados).pares if p.so_a_data]
        for r, nivel in zip(resultados, niveis, strict=True):
            cartao = self._cartao(container, alerta=nivel == "alerta")
            ctk.CTkLabel(cartao, text=cabecalho_extrato(r, contas.get(r.conta_siga)), font=(tema.FONTE, 12, "bold"), text_color=tema.TEXTO,
                         anchor="w", justify="left", wraplength=max(300, largura - 60)).pack(fill="x", padx=12, pady=(8, 2))
            # O resumo do saldo e, abaixo, de onde vem a diferença e as baixas de energia com o motivo
            self._linhas_no_cartao(cartao, [resumo_resultado(r)] + linhas_do_extrato(
                r, [(p.siga, p.banco) for p in pares if p.extrato_siga is r]), largura)

    def mostrar_dashboard_produtividade(self, telemetria, tempo_inicio):
        """Exibe o popup parabenizando a finalização dos trabalhos com métricas e ROI financeiro."""
        janela = ctk.CTkToplevel(self)
        janela.title("Métricas de Produtividade AutoSIGA")
        altura_dash = min(530, max(420, self.winfo_screenheight() - 80))
        janela.geometry(f"540x{altura_dash}")
        janela.configure(fg_color=tema.FUNDO_JANELA)
        janela.lift()
        janela.focus_force()
        janela.attributes("-topmost", True)
        janela.after(150, lambda: janela.attributes("-topmost", False))

        tipo_lote = telemetria.get("tipo_lote", "extrato")

        tempo_total = time.time() - tempo_inicio

        ofx_itens = telemetria.get("ofx_itens", 0)
        injecoes = telemetria.get("injecoes", 0)
        total_contas = telemetria.get("total_contas", 1)
        volume_fin = telemetria.get("volume_financeiro", 0.0)
        pendentes = telemetria.get("pendentes", 0)
        baixas_efetuadas = contar_baixas_efetuadas(telemetria.get("extratos"))

        # Métrica de ROI Humano:
        if tipo_lote == "energia":
            # 120 segundos para preenchimento de provisão e upload manual de PDF por fatura
            tempo_humano_segundos = injecoes * 120
        else:
            # 30 segundos para checagem manual por item do extrato (conciliação visual)
            # + 60 segundos para digitação manual, cliques no select2 e gravação de cada lançamento ou baixa
            tempo_humano_segundos = (ofx_itens * 30) + ((injecoes + baixas_efetuadas) * 60)

        if tempo_humano_segundos < 60:
            tempo_humano_segundos = 60

        economia_segundos = max(0, tempo_humano_segundos - tempo_total)

        # ROI Financeiro (Tarifa de R$ 30,00/hora de trabalho administrativo)
        roi_financeiro = (economia_segundos / 3600.0) * 30.0

        # Faturas importadas (energia) ou movimentos do banco já lançados no SIGA (extratos)
        if tipo_lote == "energia":
            total_acao = injecoes + pendentes
            assertividade = (injecoes / total_acao) * 100.0 if total_acao > 0 else 100.0
        else:
            # Pela prova real, igual ao Excel: "pendentes" só conta o que o robô tentou lançar
            com_par, conferidas = transacoes_com_par(telemetria.get("extratos"))
            assertividade = com_par / conferidas * 100.0 if conferidas else None

        # Formatações brasileiras
        volume_fmt = f"R$ {volume_fin:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        roi_fmt = f"R$ {roi_financeiro:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")

        # Com prova real ou provisões, a tela abre maximizada: métricas à esquerda e o detalhe, que é o que
        # pede ação, à direita, com uma rolagem só. Sem detalhe, fica a janela pequena de sempre.
        tem_detalhe = bool(telemetria.get("extratos") or telemetria.get("provisoes_energia"))
        frame = ctk.CTkFrame(janela, fg_color=tema.BRANCO, corner_radius=8, border_width=1, border_color=tema.CINZA_BORDA)
        frame.pack(fill="both", expand=True, padx=20, pady=20)
        painel = None
        largura_texto = 0
        if tem_detalhe:
            janela.after(20, lambda: janela.state("zoomed"))
            frame.grid_columnconfigure(1, weight=1)
            frame.grid_rowconfigure(0, weight=1)
            coluna = ctk.CTkFrame(frame, fg_color="transparent", width=_LARGURA_RESUMO)
            coluna.grid(row=0, column=0, sticky="ns", padx=(15, 8), pady=10)
            coluna.pack_propagate(False)
            painel = ctk.CTkScrollableFrame(frame, fg_color=tema.FUNDO_PAINEL, corner_radius=6)
            painel.grid(row=0, column=1, sticky="nsew", padx=(8, 15), pady=15)
            largura_texto = max(480, janela.winfo_screenwidth() - _LARGURA_RESUMO - 200)
        else:
            coluna = frame

        ctk.CTkLabel(coluna, text="Lote concluído", font=("Open Sans", 20, "bold"), text_color=tema.VERDE_TEXTO).pack(pady=(12, 4))

        # Painel central de dados
        frame_tabela = ctk.CTkFrame(coluna, fg_color=tema.FUNDO_PAINEL, corner_radius=6)
        frame_tabela.pack(padx=15, pady=8, fill="both", expand=True)

        # Auxiliar de linha
        def add_linha(container, label, valor, cor_valor=tema.TEXTO, negrito=False):
            f_row = ctk.CTkFrame(container, fg_color="transparent")
            f_row.pack(fill="x", padx=12, pady=3)
            font_lbl = ("Open Sans", 11)
            font_val = ("Open Sans", 11, "bold") if negrito else ("Open Sans", 11)

            ctk.CTkLabel(f_row, text=label, font=font_lbl, text_color=tema.CINZA_TEXTO).pack(side="left")
            ctk.CTkLabel(f_row, text=valor, font=font_val, text_color=cor_valor).pack(side="right")

        # Bloco 1: Métricas Operacionais
        lbl_secao1 = ctk.CTkLabel(frame_tabela, text="MÉTRICAS OPERACIONAIS", font=("Open Sans", 10, "bold"), text_color=tema.AZUL_TITULO)
        lbl_secao1.pack(anchor="w", padx=12, pady=(10, 4))

        if tipo_lote == "energia":
            add_linha(frame_tabela, "Total de faturas no lote:", f"{total_contas}")
            add_linha(frame_tabela, "Faturas identificadas com UC mapeada:", f"{ofx_itens}")
            add_linha(frame_tabela, "Faturas importadas com sucesso:", f"{injecoes}")
        else:
            add_linha(frame_tabela, "Contas processadas no lote:", f"{total_contas}")
            add_linha(frame_tabela, "Transações de extrato verificadas:", f"{ofx_itens}")
            add_linha(frame_tabela, "Lançamentos importados no SIGA:", f"{injecoes}")
            add_linha(frame_tabela, "Baixas de pagamento efetuadas:", f"{baixas_efetuadas}")
        add_linha(frame_tabela, "Taxa de assertividade:" if tipo_lote == "energia" else "Movimentos com par no SIGA:",
                  "não conferido" if assertividade is None else f"{assertividade:.1f}%",
                  cor_valor=tema.VERDE_TEXTO if (assertividade or 0) > 95 else tema.AMARELO_TEXTO, negrito=True)

        # Divisor
        div = ctk.CTkFrame(frame_tabela, height=1, fg_color=tema.CINZA_DIVISOR)
        div.pack(fill="x", padx=10, pady=6)

        # Bloco 2: Métricas Financeiras e ROI
        lbl_secao2 = ctk.CTkLabel(frame_tabela, text="RETORNO & ECONOMIA (ROI)", font=("Open Sans", 10, "bold"), text_color=tema.AZUL_TITULO)
        lbl_secao2.pack(anchor="w", padx=12, pady=(2, 4))

        add_linha(frame_tabela, "Volume financeiro total processado:", volume_fmt, cor_valor=tema.TEXTO, negrito=True)
        add_linha(frame_tabela, "Tempo gasto pelo AutoSIGA:", formatar_duracao(tempo_total), cor_valor=tema.AZUL_INFO_TEXTO, negrito=True)
        add_linha(frame_tabela, "Tempo estimado (Manual):", formatar_duracao(tempo_humano_segundos), cor_valor=tema.VERMELHO_TEXTO)
        add_linha(frame_tabela, "Tempo economizado:", formatar_duracao(economia_segundos), cor_valor=tema.VERDE_TEXTO, negrito=True)
        add_linha(frame_tabela, "Retorno financeiro estimado (ROI):", roi_fmt, cor_valor=tema.VERDE_TEXTO, negrito=True)

        if painel is not None:
            # As métricas não ocupam a sobra de altura, para os botões ficarem logo abaixo delas
            frame_tabela.pack_configure(expand=False, fill="x")
            if telemetria.get("provisoes_energia"):
                self._secao_provisoes(painel, telemetria["provisoes_energia"], largura_texto)
            if telemetria.get("extratos"):
                self._secao_prova_real(painel, telemetria["extratos"], largura_texto)
            if telemetria.get("provisoes_vencidas_painel"):
                self._secao_provisoes_vencidas(painel, telemetria["provisoes_vencidas_painel"], largura_texto)

        # Função para salvar a planilha Excel
        def exportar_planilha():
            janela.attributes("-topmost", False)
            filepath = filedialog.asksaveasfilename(
                parent=janela,
                defaultextension=".xlsx",
                initialfile=nome_do_arquivo(telemetria),
                title="Exportar Relatório do Lote",
                filetypes=[("Arquivos Excel", "*.xlsx"), ("Todos os Arquivos", "*.*")]
            )
            if filepath:
                try:
                    gerar_relatorio(telemetria, filepath)
                    # Confirmação no próprio botão, sem outra janela por cima do painel
                    btn_excel.configure(text="Excel salvo")
                    self.atualizar_status(f"Relatório salvo em {filepath}", tema.VERDE_TEXTO)
                except Exception as ex:
                    messagebox.showerror("Erro ao Exportar", str(ex), parent=janela)

        # Espaçador interno
        ctk.CTkLabel(frame_tabela, text="", font=("Open Sans", 2)).pack()

        # Frame horizontal para botões de rodapé da modal
        frame_acoes = ctk.CTkFrame(coluna, fg_color="transparent")
        frame_acoes.pack(pady=(8, 12))

        btn_excel = ctk.CTkButton(
            frame_acoes, text="Exportar Excel (.xlsx)", font=("Open Sans", 13, "bold"),
            fg_color=tema.AZUL_NAVBAR, hover_color=tema.AZUL_NAVBAR_HOVER, height=32, width=155,
            command=exportar_planilha
        )
        btn_excel.grid(row=0, column=0, padx=5)

        btn_fechar = ctk.CTkButton(
            frame_acoes, text="Fechar", font=("Open Sans", 13, "bold"),
            fg_color=tema.AZUL_NAVBAR, hover_color=tema.AZUL_NAVBAR_HOVER, height=32, width=120,
            command=janela.destroy
        )
        btn_fechar.grid(row=0, column=1, padx=5)

        if painel is not None:
            # Ao sair do maximizado, a janela volta num tamanho em que as duas colunas ainda cabem
            w_rest = min(_LARGURA_RESUMO + 760, max(880, janela.winfo_screenwidth() - 40))
            h_rest = min(720, max(500, janela.winfo_screenheight() - 80))
            janela.geometry(f"{w_rest}x{h_rest}")
