"""
Módulo de Leitura de OFX (Model).

Este módulo é responsável por fazer o parsing de arquivos com a extensão .ofx,
comumente gerados por bancos contendo o extrato bancário financeiro.
Utiliza a biblioteca 'ofxparse' para traduzir o XML contido no OFX em objetos Python.
"""

from datetime import date, timedelta
from typing import Any

from ofxparse import OfxParser

# Saldos que o banco põe no OFX quando não informa o saldo real: tratados como ausentes
_SALDOS_DE_ENFEITE = (0.0, 1.0)


def _corrigir_acentos(texto: str) -> str:
    """Desfaz o acento quebrado do OFX que declara CHARSET:1252 mas grava em UTF-8.

    O Sicredi faz isso: "André" chega como "AndrÃ©". Recodificar em cp1252 devolve os bytes
    originais; se eles formam UTF-8 válido, era esse o texto. Um texto já certo ("André" em
    cp1252) não forma UTF-8 válido e volta como está.
    """
    try:
        return texto.encode("cp1252").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return texto


class OfxReader:
    """
    Responsável por processar arquivos físicos OFX em dicionários padronizados.

    A classe encapsula o acesso à biblioteca 'ofxparse', abstraindo seus objetos
    específicos em dicionários nativos do Python que são mais fáceis de serem
    consumidos pela View e Controllers.
    """

    @staticmethod
    def parse_file(caminho):
        """
        Lê um arquivo OFX e extrai dados e transações para um formato estruturado.

        Args:
            caminho (str): Caminho absoluto ou relativo para o arquivo .ofx.

        Returns:
            dict: Dicionário padronizado com os metadados da conta e a lista de
                  transações financeiras. Estrutura de retorno:
                  {
                      "banco": str,
                      "conta_id": str,
                      "moeda": str,
                      "saldo_atual": float ou None (LEDGERBAL/BALAMT; None também com 0,00 ou 1,00),
                      "data_saldo": str (DD/MM/YYYY) ou None (LEDGERBAL/DTASOF),
                      "data_inicial": str (DD/MM/YYYY),
                      "data_final": str (DD/MM/YYYY),
                      "transacoes": [
                          {
                              "id": str,
                              "data": str (DD/MM/YYYY),
                              "valor": float,
                              "tipo": str,
                              "descricao": str
                          },
                          ...
                      ]
                  }

        Raises:
            Exception: Se o arquivo não existir, não tiver permissão de leitura,
                       ou contiver sintaxe OFX inválida.
        """
        # Abre em modo binário ('rb') porque a biblioteca ofxparse espera bytes,
        # para lidar de forma nativa com as quebras de linha e encodes do XML bancário.
        try:
            with open(caminho, 'rb') as f:
                ofx = OfxParser.parse(f)
        except Exception as e:
            raise ValueError(f"O arquivo não é um extrato OFX válido ou está corrompido. Detalhe: {e}") from e

        if not ofx or not hasattr(ofx, 'account') or not ofx.account:
            raise ValueError("O extrato OFX não contém dados de conta válidos.")

        conta = ofx.account
        extrato = conta.statement
        if not extrato:
            raise ValueError("O extrato OFX não contém bloco de movimentações financeiras.")

        # Sem LEDGERBAL o ofxparse não cria 'balance'; o saldo fica None e a prova real
        # por saldo é dispensada, em vez de comparar com um zero que o banco não informou.
        saldo = getattr(extrato, 'balance', None)
        data_saldo = getattr(extrato, 'balance_date', None)
        # Há banco que preenche o BALAMT com um valor de enfeite (0,00 ou 1,00) em vez do saldo
        # real; comparar com ele acusaria na prova real uma diferença que não existe.
        if saldo is not None and float(saldo) in _SALDOS_DE_ENFEITE:
            saldo = None

        # Consolida os cabeçalhos (metadados gerais da conta) em um dicionário simples
        dados_ofx: dict[str, Any] = {
            "banco": getattr(conta, 'routing_number', ''),
            "conta_id": getattr(conta, 'account_id', ''),
            "moeda": getattr(extrato, 'currency', ''),
            "saldo_atual": float(saldo) if saldo is not None else None,
            "data_saldo": data_saldo.strftime("%d/%m/%Y") if saldo is not None and data_saldo else None,
            "data_inicial": extrato.start_date.strftime("%d/%m/%Y") if hasattr(extrato, 'start_date') and extrato.start_date else None,
            "data_final": None,
            "transacoes": []
        }

        # Converte as transações encapsuladas em objetos ofxtransaction para dicionários
        for tx in extrato.transactions:
            memo = _corrigir_acentos((getattr(tx, 'memo', '') or '').strip())
            nome = _corrigir_acentos((getattr(tx, 'payee', '') or '').strip())
            descricao = memo or nome

            dados_ofx["transacoes"].append({
                "id": getattr(tx, 'id', ''),
                "data": tx.date.strftime("%d/%m/%Y") if tx.date else '',
                "valor": float(tx.amount) if tx.amount else 0.0,
                "tipo": getattr(tx, 'type', ''),
                # 'descricao' guarda só o MEMO (tipo da operação) e é a base dos
                # filtros de palavras-chave; nomes de pessoas não podem influenciá-los.
                "descricao": descricao,
                # 'historico' é o texto exibido e exportado. Bancos como o Sicoob
                # enviam um MEMO genérico ("PIX RECEBIDO - OUTRA IF") e o nome do
                # pagador na tag NAME, então ela é anexada quando traz informação nova.
                "historico": OfxReader._montar_historico(descricao, nome)
            })

        fim = getattr(extrato, 'end_date', None)
        datas = [tx.date.date() for tx in extrato.transactions if tx.date]
        inicio = getattr(extrato, 'start_date', None)
        fim_real = OfxReader._fim_do_periodo(fim.date(), datas, inicio.date() if inicio else None) if fim else None
        dados_ofx["data_final"] = fim_real.strftime("%d/%m/%Y") if fim_real else None
        return dados_ofx

    @staticmethod
    def _fim_do_periodo(fim: date, datas: list[date], inicio: date | None = None) -> date:
        """
        Corrige o fim do período quando o banco grava o dia seguinte ao último.

        O Sicredi, com o extrato baixado em 01/12, grava DTEND 01/12 00:00 sem nenhuma
        transação em dezembro; a competência do lote (mês da data final) virava 12 e as
        baixas de 30/11 esbarravam em "fora da Competência". Dia 1º sem transação nele
        volta para o último dia do mês anterior.

        Args:
            fim (date): Data do DTEND.
            datas (list[date]): Datas das transações do extrato.
            inicio (date | None): Data do DTSTART; o fim nunca volta para antes dela.

        Returns:
            date: O fim do período que vale para a competência.
        """
        if fim.day == 1 and fim not in datas and (inicio is None or inicio < fim):
            return fim - timedelta(days=1)
        return fim

    @staticmethod
    def _montar_historico(descricao: str, nome: str) -> str:
        """
        Combina o MEMO e o NAME de uma transação em um único histórico legível.

        Args:
            descricao (str): Texto principal da transação (MEMO, ou NAME na ausência dele).
            nome (str): Conteúdo da tag NAME (pagador/favorecido), podendo ser vazio.

        Returns:
            str: "MEMO - NAME" quando o NAME acrescenta informação; caso contrário, só o MEMO.
        """
        if not nome or nome.upper() in descricao.upper():
            return descricao
        return f"{descricao} - {nome}"
