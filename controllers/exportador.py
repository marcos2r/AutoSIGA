"""
Módulo de Exportação Contábil (Controller).

Este módulo contém as regras de formatação e expurgo necessárias para
gerar o arquivo CSV customizado (que leva extensão .txt) de Ofertas,
permitindo a importação manual em lote no sistema legado do SIGA.
"""

import calendar
import logging
from datetime import date, datetime

from controllers.baixa_contas_pagar import resumo_resultado as resumo_resultado_cp
from controllers.baixa_energia import resumo_baixa
from controllers.classificador_extrato import OFERTA, classificar
from controllers.conciliacao_bancaria import escrever_aba as escrever_conciliacao
from controllers.conciliacao_bancaria import montar as montar_conciliacao
from controllers.diferenca_extrato import contar_baixas_efetuadas, itens_da_diferenca, itens_para_excluir, tipo_legivel
from controllers.duracao import formatar_duracao
from controllers.prova_real import DIVERGE, resumo_resultado
from controllers.provisoes_vencidas import escrever_aba as escrever_provisoes_vencidas


class Exportador:
    """
    Responsável por processar e exportar transações bancárias para formato texto.

    Ele filtra as transações não pertinentes a Ofertas de igrejas (ex: Saques,
    Rendimentos, etc.) e formata os números no padrão brasileiro exigido pelo
    importador ASP do SIGA.
    """

    @staticmethod
    def gerar_txt_ofertas(transacoes, filepath):
        """
        Compilador léxico em conformidade com as regras IT.TES.05.

        Realiza a leitura da lista nativa de transações OFX carregada, itera
        sobre as descrições e expurga registros indesejados usando uma
        cartilha de Blacklist.

        Args:
            transacoes (list): Lista de dicionários contendo transações do OFX.
            filepath (str): Caminho físico absoluto onde o arquivo TXT será salvo.

        Returns:
            tuple: Uma tupla contendo 3 elementos:
                   - sucesso (bool): True se gerou arquivo, False se não sobrou dados.
                   - linhas_validas (int): Quantidade de ofertas mantidas no arquivo.
                   - qtd_descartadas (int): Quantidade de transações ignoradas.

        Raises:
            Exception: Caso ocorra problema de I/O na gravação do disco ou falta
                       de permissão na pasta de destino escolhida.
        """
        # Proteção contra lista vazia ou nula
        if not transacoes:
            return False, 0, 0

        ofertas, qtd_descartadas = Exportador.filtrar_ofertas(transacoes)
        if not ofertas:
            return False, 0, qtd_descartadas

        linhas_limpas = []
        for tx in ofertas:
            # FORMATAR VALOR (sem separador de milhar, virgula p/ centavos. ex: 1530,50)
            # O SIGA legado em ASP classic quebra se mandarmos '1.530,50' ou '1530.50'
            valor_fmt = f"{tx.get('valor', 0.0):.2f}".replace(".", ",")

            # Formato SIGA Csv: DATA;HISTÓRICO;VALOR
            # O histórico (MEMO + NAME) é o texto exportado; a filtragem usa só o MEMO.
            historico = " ".join((tx.get('historico') or tx.get('descricao', '')).replace(";", ",").splitlines())
            linhas_limpas.append(f"{tx.get('data', '')};{historico.strip()};{valor_fmt}")

        try:
            # Utiliza utf-8 padrão (sem BOM) para evitar que o importador web ASP do SIGA
            # leia a assinatura invisível do arquivo e devolva um erro bizarro na linha 1
            # com os caracteres de controle 'ï»¿'.
            with open(filepath, 'w', encoding='utf-8') as f:
                for l in linhas_limpas:
                    f.write(l + "\n")
            return True, len(linhas_limpas), qtd_descartadas
        except Exception as e:
            logging.error(f"Erro ao salvar arquivo TXT das ofertas: {e}", exc_info=True)
            raise e

    @staticmethod
    def filtrar_ofertas(transacoes):
        """
        Separa as transações que são ofertas puras (regras IT.TES.05).

        Quem decide é o classificador único do extrato: oferta é crédito que não é
        aplicação, resgate, rendimento, depósito em espécie nem transferência (inclusive
        a de outra administração, identificada pelo pagador no histórico do Sicoob).

        Args:
            transacoes (list): Lista de dicionários contendo transações do OFX.

        Returns:
            tuple: (ofertas, qtd_descartadas), onde ofertas é a lista das transações mantidas.
        """
        ofertas = [tx for tx in transacoes or [] if classificar(tx).categoria == OFERTA]
        return ofertas, len(transacoes or []) - len(ofertas)

    @staticmethod
    def resumo_ofertas(ofertas, hoje=None):
        """
        Calcula o total e a data de importação (último dia do mês da oferta mais recente).

        Com o mês ainda em curso, a data é a da última oferta: o SIGA não aceita data
        futura (25/11/2026: digitado 30/11, gravado 25/11). O mês do Nome Arquivo da
        grade sai desta data.

        Args:
            ofertas (list): Transações já filtradas por `filtrar_ofertas`, com data "dd/mm/aaaa".
            hoje (date | None): Data de referência (padrão: hoje), para os testes.

        Returns:
            tuple: (total, data_importacao "dd/mm/aaaa", competencia "mm/aaaa"); datas vazias se nenhuma for válida.
        """
        total = round(sum(tx.get("valor", 0.0) for tx in ofertas), 2)
        datas = []
        for tx in ofertas:
            try:
                datas.append(datetime.strptime(tx.get("data", ""), "%d/%m/%Y"))
            except ValueError:
                continue
        if not datas:
            return total, "", ""
        mais_recente = max(datas)
        ultimo_dia = calendar.monthrange(mais_recente.year, mais_recente.month)[1]
        fim_do_mes = mais_recente.date().replace(day=ultimo_dia)
        data_importacao = fim_do_mes if fim_do_mes <= (hoje or date.today()) else mais_recente.date()
        return total, f"{data_importacao:%d/%m/%Y}", f"{mais_recente:%m/%Y}"

    @staticmethod
    def formatar_moeda(valor):
        """Formata um valor no padrão exibido pelo SIGA (ex: 'R$ 1.234,56')."""
        texto = f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        return f"R$ {texto}"

    @staticmethod
    def gerar_excel_lote(telemetria, dados_lote, filepath):
        """
        Gera uma planilha Excel formatada (.xlsx) com o resumo do lote de conciliação,
        incluindo transações processadas, status de conferência e pendências.
        """
        import openpyxl
        from openpyxl.styles import Alignment, Font, PatternFill

        wb = openpyxl.Workbook()

        # 1. Planilha de Resumo Geral
        ws_resumo = wb.active
        ws_resumo.title = "Resumo do Lote"
        ws_resumo.views.sheetView[0].showGridLines = True

        # Cores e Estilos (Alinhado com a identidade visual)
        cor_header = PatternFill(start_color="438EB9", end_color="438EB9", fill_type="solid")
        cor_zebra = PatternFill(start_color="F9FBFD", end_color="F9FBFD", fill_type="solid")
        fonte_titulo = Font(name="Segoe UI", size=16, bold=True, color="438EB9")
        fonte_header = Font(name="Segoe UI", size=11, bold=True, color="FFFFFF")
        fonte_normal = Font(name="Segoe UI", size=10)
        fonte_bold = Font(name="Segoe UI", size=10, bold=True)

        # Título
        ws_resumo["A1"] = "AutoSIGA - Relatório de Produtividade do Lote"
        ws_resumo["A1"].font = fonte_titulo
        ws_resumo.row_dimensions[1].height = 30

        # Métricas Gerais
        ws_resumo["A3"] = "Métrica"
        ws_resumo["B3"] = "Valor"
        for col in ["A", "B"]:
            ws_resumo[f"{col}3"].fill = cor_header
            ws_resumo[f"{col}3"].font = fonte_header
            ws_resumo[f"{col}3"].alignment = Alignment(horizontal="center")

        dados_metrica = [
            ("Total de Extratos Processados", telemetria.get("total_contas", 0)),
            ("Transações no Extrato (OFX)", telemetria.get("ofx_itens", 0)),
            ("Transações Localizadas no SIGA", telemetria.get("siga_itens", 0)),
            ("Lançamentos Injetados", telemetria.get("injecoes", 0)),
            ("Baixas de Pagamento Efetuadas", contar_baixas_efetuadas(telemetria.get("extratos"))),
            ("Pendências Finais não Conciliadas", telemetria.get("pendentes", 0)),
            ("Volume Financeiro Conciliado (R$)", telemetria.get("volume_financeiro", 0.0)),
        ]

        for idx, (m, v) in enumerate(dados_metrica, start=4):
            ws_resumo[f"A{idx}"] = m
            ws_resumo[f"B{idx}"] = v
            ws_resumo[f"A{idx}"].font = fonte_normal
            ws_resumo[f"B{idx}"].font = fonte_bold
            if "Volume" in m:
                ws_resumo[f"B{idx}"].number_format = 'R$ #,##0.00'
                ws_resumo[f"B{idx}"].alignment = Alignment(horizontal="right")
            else:
                ws_resumo[f"B{idx}"].alignment = Alignment(horizontal="right")

            # Linha zebrada
            if idx % 2 == 0:
                ws_resumo[f"A{idx}"].fill = cor_zebra
                ws_resumo[f"B{idx}"].fill = cor_zebra

        # 2. Planilha de Detalhamento por Extrato
        ws_detalhe = wb.create_sheet(title="Detalhamento")
        ws_detalhe.views.sheetView[0].showGridLines = True

        headers_det = ["Localidade", "Tipo Extrato", "Conta Bancária", "Total Transações", "Transações SIGA", "Injetados", "Status Final"]
        ws_detalhe.row_dimensions[1].height = 25
        for col_idx, text in enumerate(headers_det, start=1):
            cell = ws_detalhe.cell(row=1, column=col_idx, value=text)
            cell.fill = cor_header
            cell.font = fonte_header
            cell.alignment = Alignment(horizontal="center", vertical="center")

        for row_idx, d in enumerate(dados_lote, start=2):
            ws_detalhe.row_dimensions[row_idx].height = 20
            loc = f"{d.get('tipo_adm', '')} - {d.get('nome_adm', '')}"
            tipo = d.get('tipo_extrato', 'CONTA CORRENTE')
            conta = d.get('conta_id', '')
            total_tx = len(d.get('transacoes', []))
            total_siga = len(d.get('extrato_siga', []))

            # Tenta pegar a quantidade injetada de forma condicional se existirem pendências
            inj = total_tx - len(d.get('pendentes', [])) if 'pendentes' in d else total_tx
            status = "Conciliado 100%" if not d.get('pendentes') else f"{len(d.get('pendentes'))} pendentes"

            ws_detalhe.cell(row=row_idx, column=1, value=loc).font = fonte_normal
            ws_detalhe.cell(row=row_idx, column=2, value=tipo).font = fonte_normal
            ws_detalhe.cell(row=row_idx, column=3, value=conta).font = fonte_normal
            ws_detalhe.cell(row=row_idx, column=4, value=total_tx).font = fonte_normal
            ws_detalhe.cell(row=row_idx, column=5, value=total_siga).font = fonte_normal
            ws_detalhe.cell(row=row_idx, column=6, value=inj).font = fonte_normal

            status_cell = ws_detalhe.cell(row=row_idx, column=7, value=status)
            status_cell.font = fonte_bold
            if "100%" in status:
                status_cell.fill = PatternFill(start_color="DFF0D8", end_color="DFF0D8", fill_type="solid")
                status_cell.font = Font(name="Segoe UI", size=10, bold=True, color="3C763D")
            else:
                status_cell.fill = PatternFill(start_color="F2DEDE", end_color="F2DEDE", fill_type="solid")
                status_cell.font = Font(name="Segoe UI", size=10, bold=True, color="A94442")

            if row_idx % 2 == 0:
                for c in range(1, 7):
                    ws_detalhe.cell(row=row_idx, column=c).fill = cor_zebra

        abas = [ws_resumo, ws_detalhe]
        if telemetria.get("extratos"):
            abas.append(Exportador._aba_prova_real(wb, telemetria["extratos"], cor_header, fonte_header, fonte_normal))
            # Formulário de conciliação (FOR.TES.02) das contas com saldo conferido
            conciliacoes = [c for c in map(montar_conciliacao, telemetria["extratos"]) if c is not None]
            if conciliacoes:
                abas.append(escrever_conciliacao(wb, conciliacoes, cor_header, fonte_header, fonte_normal))
            if any(r.baixas for r in telemetria["extratos"]):
                abas.append(Exportador._aba_baixas_energia(wb, telemetria["extratos"], cor_header, fonte_header,
                                                           fonte_normal))
            if any(r.baixas_cp for r in telemetria["extratos"]):
                abas.append(Exportador._aba_baixas_contas_pagar(wb, telemetria["extratos"], cor_header,
                                                                fonte_header, fonte_normal))
            if any(r.duplicidades for r in telemetria["extratos"]):
                abas.append(Exportador._aba_excluir_no_siga(wb, telemetria["extratos"], cor_header, fonte_header,
                                                            fonte_normal))
        if telemetria.get("provisoes_vencidas_locais"):
            abas.append(escrever_provisoes_vencidas(wb, telemetria.get("provisoes_vencidas", []), cor_header,
                                                    fonte_header, fonte_normal))
        if telemetria.get("tempos"):
            abas.append(Exportador._aba_tempos(wb, telemetria["tempos"], cor_header, fonte_header, fonte_normal))

        # Redimensionamento dinâmico das colunas
        for sheet in abas:
            for col in sheet.columns:
                max_len = 0
                for cell in col:
                    if cell.value:
                        max_len = max(max_len, len(str(cell.value)))
                col_letter = openpyxl.utils.get_column_letter(col[0].column)
                sheet.column_dimensions[col_letter].width = max(max_len + 3, 12)

        wb.save(filepath)

    @staticmethod
    def _aba_prova_real(wb, resultados, cor_header, fonte_header, fonte_normal):
        """Aba "Prova Real": saldo do banco × SIGA por extrato e, abaixo, cada item que compõe a diferença."""
        from openpyxl.styles import Alignment

        ws = wb.create_sheet(title="Prova Real")
        cabecalho = ["Localidade", "Conta SIGA", "Conta Bancária", "Saldo Banco", "Saldo SIGA", "Diferença",
                     "Lançados", "Pendentes", "Resultado", "Tipo", "Período"]
        for col, texto in enumerate(cabecalho, start=1):
            cell = ws.cell(row=1, column=col, value=texto)
            cell.fill, cell.font = cor_header, fonte_header
            cell.alignment = Alignment(horizontal="center")

        linha = 2
        for r in resultados:
            valores = [r.localidade, r.conta_siga, r.conta_id, r.saldo.saldo_banco, r.saldo.saldo_siga,
                       r.saldo.diferenca if r.saldo.status == DIVERGE else None, r.lancados, r.pendentes,
                       resumo_resultado(r)[1], tipo_legivel(r.tipo), r.periodo]
            for col, valor in enumerate(valores, start=1):
                cell = ws.cell(row=linha, column=col, value=valor)
                cell.font = fonte_normal
                if 4 <= col <= 6:
                    cell.number_format = 'R$ #,##0.00'
            linha += 1

        itens = [(r, item) for r in resultados for item in itens_da_diferenca(r)]
        if itens:
            linha += 1
            for col, texto in enumerate(["Itens sem par (de onde vem a diferença)", "Conta SIGA", "Data",
                                         "Histórico / Descrição", "Valor", "Origem", "Efeito na Diferença"], start=1):
                cell = ws.cell(row=linha, column=col, value=texto)
                cell.fill, cell.font = cor_header, fonte_header
            for r, (data, descricao, valor, origem, efeito) in itens:
                linha += 1
                for col, celula in enumerate([r.localidade, r.conta_siga, data, descricao, valor, origem, efeito],
                                             start=1):
                    ws.cell(row=linha, column=col, value=celula).font = fonte_normal
                ws.cell(row=linha, column=5).number_format = 'R$ #,##0.00'
                ws.cell(row=linha, column=7).number_format = 'R$ #,##0.00'
        return ws

    @staticmethod
    def _tabela(wb, titulo, cabecalho, linhas, cor_header, fonte_header, fonte_normal, colunas_moeda=()):
        """Aba simples: cabeçalho colorido e uma linha por item; `colunas_moeda` (base 1) em R$."""
        ws = wb.create_sheet(title=titulo)
        for col, texto in enumerate(cabecalho, start=1):
            cell = ws.cell(row=1, column=col, value=texto)
            cell.fill, cell.font = cor_header, fonte_header
        for i, valores in enumerate(linhas, start=2):
            for col, valor in enumerate(valores, start=1):
                cell = ws.cell(row=i, column=col, value=valor)
                cell.font = fonte_normal
                if col in colunas_moeda:
                    cell.number_format = 'R$ #,##0.00'
        return ws

    @staticmethod
    def _aba_excluir_no_siga(wb, resultados, cor_header, fonte_header, fonte_normal):
        """Aba "Excluir no SIGA": prováveis duplicidades, com o nº do lançamento a excluir e o que fica."""
        linhas = [(r.localidade, r.conta_siga, *item) for r in resultados for item in itens_para_excluir(r)]
        return Exportador._tabela(wb, "Excluir no SIGA", [
            "Localidade", "Conta SIGA", "Lançto a Excluir", "Data", "Histórico", "Valor", "Lançto que Fica",
            "Data do que Fica"], linhas, cor_header, fonte_header, fonte_normal, colunas_moeda=(6,))

    @staticmethod
    def _aba_tempos(wb, tempos, cor_header, fonte_header, fonte_normal):
        """Aba "Tempos por Etapa": quanto o lote gastou em cada etapa, da mais demorada para a mais rápida."""
        linhas = [(etapa, vezes, formatar_duracao(total), formatar_duracao(total / vezes) if vezes else None)
                  for etapa, vezes, total in tempos]
        return Exportador._tabela(wb, "Tempos por Etapa", ["Etapa", "Vezes", "Total", "Média"], linhas,
                                  cor_header, fonte_header, fonte_normal)

    @staticmethod
    def _aba_baixas_energia(wb, resultados, cor_header, fonte_header, fonte_normal):
        """Aba "Baixas de Energia": cada débito de energia dos extratos e o que foi feito com ele."""
        ws = wb.create_sheet(title="Baixas de Energia")
        cabecalho = ["Localidade", "Conta SIGA", "Data do Débito", "Valor", "Código de Débito", "UC", "Fatura",
                     "Resultado", "Descrição no Extrato"]
        for col, texto in enumerate(cabecalho, start=1):
            cell = ws.cell(row=1, column=col, value=texto)
            cell.fill, cell.font = cor_header, fonte_header

        linha = 2
        for r in resultados:
            for b in r.baixas or []:
                d = b.decisao
                fatura = d.provisao.numero if d.provisao else (d.fatura.numero if d.fatura else "")
                valores = [r.localidade, r.conta_siga, d.debito.data, d.debito.valor, d.debito.codigo,
                           d.fatura.uc if d.fatura else "", fatura, resumo_baixa(b)[1], d.debito.descricao]
                for col, valor in enumerate(valores, start=1):
                    ws.cell(row=linha, column=col, value=valor).font = fonte_normal
                ws.cell(row=linha, column=4).number_format = 'R$ #,##0.00'
                linha += 1
        return ws

    @staticmethod
    def _aba_baixas_contas_pagar(wb, resultados, cor_header, fonte_header, fonte_normal):
        """Aba "Baixas de Boletos e PIX": cada pagamento com provisão possível e o que foi feito com ele."""
        ws = wb.create_sheet(title="Baixas de Boletos e PIX")
        cabecalho = ["Localidade", "Conta SIGA", "Data do Pagamento", "Valor", "Beneficiário", "CNPJ/CPF",
                     "Provisões", "Resultado"]
        for col, texto in enumerate(cabecalho, start=1):
            cell = ws.cell(row=1, column=col, value=texto)
            cell.fill, cell.font = cor_header, fonte_header

        linha = 2
        for r in resultados:
            for b in r.baixas_cp or []:
                pg = b.decisao.pagamento
                valores = [r.localidade, r.conta_siga, pg.data, pg.valor, pg.nome, pg.documento,
                           ", ".join(p.numero for p in b.decisao.parcelas), resumo_resultado_cp(b)[1]]
                for col, valor in enumerate(valores, start=1):
                    ws.cell(row=linha, column=col, value=valor).font = fonte_normal
                ws.cell(row=linha, column=4).number_format = 'R$ #,##0.00'
                linha += 1
                # Fatura do cartão não baixada: uma linha por compra, para a tesouraria provisionar
                for data, estabelecimento, valor, motivo in b.decisao.pendencias:
                    valores = [r.localidade, r.conta_siga, data, valor, estabelecimento, "", "",
                               f"compra da fatura do cartão de {pg.data}: {motivo}"]
                    for col, valor_celula in enumerate(valores, start=1):
                        ws.cell(row=linha, column=col, value=valor_celula).font = fonte_normal
                    ws.cell(row=linha, column=4).number_format = 'R$ #,##0.00'
                    linha += 1
        return ws
