"""
Módulo de Exportação Contábil (Controller).

Este módulo contém as regras de formatação e expurgo necessárias para
gerar o arquivo CSV customizado (que leva extensão .txt) de Ofertas,
permitindo a importação manual em lote no sistema legado do SIGA.
"""

import calendar
import logging
from datetime import date, datetime

from controllers.classificador_extrato import OFERTA, classificar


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

            # Formato SIGA Csv: DATA;HISTÓRICO;VALOR, e a casa de oração num quarto campo quando
            # o PIX a identifica (IT.TES.05, itens 5 e 6)
            # O histórico (MEMO + NAME) é o texto exportado; a filtragem usa só o MEMO.
            historico = " ".join((tx.get('historico') or tx.get('descricao', '')).replace(";", ",").splitlines())
            casa = f";{tx['casa_oracao']}" if tx.get("casa_oracao") else ""
            linhas_limpas.append(f"{tx.get('data', '')};{historico.strip()};{valor_fmt}{casa}")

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
