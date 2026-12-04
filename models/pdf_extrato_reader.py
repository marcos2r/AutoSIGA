"""
Módulo de leitura de extratos bancários em PDF do Sicredi (Model).

Extrai extratos de Conta Corrente e de Aplicação/Poupança gerados em PDF pelo
Internet Banking do Sicredi usando ``pypdf``, devolvendo exatamente a mesma
estrutura de dicionário do ``OfxReader`` e do ``XlsReader``.
"""

from __future__ import annotations

import logging
import os
import re
from typing import Any

from pypdf import PdfReader

from controllers.catalogo_contas import normalizar_texto
from models.xls_conta_corrente import montar_memo
from models.xls_reader import (
    _HISTORICOS_APLICACAO,
    _HISTORICOS_RESGATE,
    _MSG_CAPITAL_SOCIAL,
    ExtratoNaoSuportadoError,
    XlsReader,
)

_TOLERANCIA_SALDO = 0.01

_RE_CONTA_CC = re.compile(r"Conta\s*:\s*(\d[\d.-]*\d)", re.IGNORECASE)
_RE_PERIODO_CC = re.compile(
    r"Per[íi]odo\s+de\s+(\d{2}/\d{2}/\d{4})\s+a\s+(\d{2}/\d{2}/\d{4})",
    re.IGNORECASE,
)
_RE_SALDO_ANTERIOR_CC = re.compile(
    r"^SALDO\s+ANTERIOR\s+(-?\d{1,3}(?:\.\d{3})*,\d{2})$",
    re.IGNORECASE,
)
_RE_MOV_4_COL = re.compile(
    r"^(\d{2}/\d{2}/\d{4})\s+(.+?)\s+(-?\d{1,3}(?:\.\d{3})*,\d{2})\s+(-?\d{1,3}(?:\.\d{3})*,\d{2})$"
)
_RE_MOV_3_COL = re.compile(
    r"^(\d{2}/\d{2}/\d{4})\s+(.+?)\s+(-?\d{1,3}(?:\.\d{3})*,\d{2})$"
)
_RE_DOC_ENERGIA = re.compile(r"\b(ENERGI\s+\d+)$", re.IGNORECASE)

_RE_CONTA_POUPANCA = re.compile(r"(\d{4,6}-\d)\s*Conta\s+Poupan", re.IGNORECASE)
_RE_CONTA_ANTES_ROTULO = re.compile(r"(\d{4,7})\s*Conta\s+(?:Corrente|Poupan[çc]a)\s*:", re.IGNORECASE)
_RE_CONTA_DEPOIS_ROTULO = re.compile(r"Conta\s+(?:Corrente|Poupan[çc]a)\s*:\s*(\d[\d.-]*\d)", re.IGNORECASE)
_RE_PERIODO_APLIC = re.compile(r"Per[íi]odo\s+de\s+Consulta", re.IGNORECASE)

_PREFIXOS_IGNORADOS_APLIC = (
    "SICREDI FONE",
    "0800 ",
    "SAC ",
    "OUVIDORIA ",
    "MOVIMENTACAO",
    "DATA HISTORICO",
    "VALORES DAS OPERACOES",
    "CAPITAIS E REGIOES",
)


def _valor_br(texto: str) -> float:
    """Converte valor numérico brasileiro ('1.234,56' ou '-280,63') em float."""
    return float(texto.replace(".", "").replace(",", ".").strip())


def _formatar_conta_sicredi(texto: str) -> str:
    """Formata conta Sicredi sem hífen (ex.: '584163' -> '58416-3')."""
    limpo = texto.strip()
    if "-" not in limpo and limpo.isdigit() and len(limpo) >= 5:
        return f"{limpo[:-1]}-{limpo[-1]}"
    return limpo


def _montar_memo_cc(corpo: str) -> str:
    """Normaliza a descrição de Conta Corrente e remonta o memo de débitos de energia."""
    texto = " ".join(corpo.split())
    if normalizar_texto(texto).startswith("DEBITO CONVENIOS"):
        m_doc = _RE_DOC_ENERGIA.search(texto)
        if m_doc:
            doc = m_doc.group(1)
            desc = texto[: m_doc.start()].strip()
            return montar_memo(desc, doc)
    return texto


class PdfExtratoReader:
    """Leitor de extratos bancários em PDF do Sicredi (Conta Corrente e Aplicação)."""

    @staticmethod
    def parse_file(caminho: str) -> dict[str, Any]:
        """Lê um extrato bancário Sicredi em PDF e devolve o dicionário padronizado.

        Args:
            caminho: Caminho absoluto ou relativo do arquivo ``.pdf``.

        Returns:
            dict: Estrutura compatível com ``OfxReader`` (Conta Corrente) ou
            ``XlsReader`` (Aplicação/Poupança).

        Raises:
            FileNotFoundError: Se o arquivo não existir.
            ExtratoNaoSuportadoError: Se for um extrato de Capital Social.
            ValueError: Se o PDF não puder ser lido ou não corresponder aos formatos suportados.
        """
        if not os.path.exists(caminho):
            raise FileNotFoundError(f"O arquivo {caminho} não foi encontrado no disco.")

        try:
            reader = PdfReader(caminho)
            paginas = [(p.extract_text() or "") for p in reader.pages]
        except Exception as e:
            raise ValueError(f"Não foi possível abrir o arquivo PDF como extrato válido. Erro: {e}") from e

        if not any(p.strip() for p in paginas):
            raise ValueError("O PDF não contém texto extraível (pode ser imagem escaneada) ou está vazio.")

        cabecalho_norm = normalizar_texto(paginas[0])
        if "CAPITAL SOCIAL" in cabecalho_norm:
            raise ExtratoNaoSuportadoError(_MSG_CAPITAL_SOCIAL)
        if "EXTRATO DE APLICACAO" in cabecalho_norm:
            return PdfExtratoReader._ler_aplicacao_pdf(paginas, caminho)
        if re.search(r"CONTA\s*:", cabecalho_norm) and (
            "EXTRATO (PERIODO DE" in cabecalho_norm
            or ("DATA" in cabecalho_norm and "DESCRICAO" in cabecalho_norm and "VALOR" in cabecalho_norm)
        ):
            return PdfExtratoReader._ler_conta_corrente_pdf(paginas)

        raise ValueError("O arquivo PDF não corresponde a um extrato bancário Sicredi suportado.")

    @staticmethod
    def _ler_conta_corrente_pdf(paginas: list[str]) -> dict[str, Any]:
        """Extrai movimentações e saldo do PDF de Conta Corrente do Sicredi."""
        primeira = paginas[0]
        m_conta = _RE_CONTA_CC.search(primeira)
        if not m_conta:
            raise ValueError("Não foi possível identificar o número da Conta no extrato PDF.")
        conta_id = _formatar_conta_sicredi(m_conta.group(1))

        m_periodo = _RE_PERIODO_CC.search(primeira)
        if not m_periodo:
            raise ValueError("Não foi possível identificar o período do extrato no arquivo PDF.")
        data_inicial, data_final = m_periodo.groups()

        transacoes: list[dict[str, Any]] = []
        saldo_anterior: float | None = None
        ultimo_saldo: float | None = None

        parar = False
        for pagina in paginas:
            if parar:
                break
            for bruta in pagina.splitlines():
                linha = " ".join(bruta.split())
                if not linha:
                    continue
                if normalizar_texto(linha).startswith("LANCAMENTOS FUTUROS"):
                    parar = True
                    break
                m_ant = _RE_SALDO_ANTERIOR_CC.match(linha)
                if m_ant:
                    saldo_anterior = _valor_br(m_ant.group(1))
                    continue
                m_mov = _RE_MOV_4_COL.match(linha)
                if not m_mov:
                    continue
                data, corpo, val_str, saldo_str = m_mov.groups()
                valor = _valor_br(val_str)
                ultimo_saldo = _valor_br(saldo_str)
                memo = _montar_memo_cc(corpo)
                transacoes.append({
                    "id": "",
                    "data": data,
                    "valor": valor,
                    "tipo": "credit" if valor > 0 else "debit",
                    "descricao": memo,
                    "historico": memo,
                })

        saldo_atual: float | None = ultimo_saldo if transacoes else saldo_anterior
        if (
            saldo_anterior is None
            or saldo_atual is None
            or abs(saldo_anterior + sum(t["valor"] for t in transacoes) - saldo_atual) > _TOLERANCIA_SALDO
        ):
            if saldo_anterior is not None and saldo_atual is not None:
                logging.warning(
                    f"Saldos do PDF de conta corrente ({conta_id}) não fecham: "
                    f"anterior={saldo_anterior:.2f}, final={saldo_atual:.2f}."
                )
            saldo_atual = None

        return {
            "banco": "748",
            "conta_id": conta_id,
            "moeda": "BRL",
            "saldo_atual": round(saldo_atual, 2) if saldo_atual is not None else None,
            "data_saldo": data_final if saldo_atual is not None else None,
            "data_inicial": data_inicial,
            "data_final": data_final,
            "transacoes": transacoes,
        }

    @staticmethod
    def _extrair_metadados_aplicacao(primeira_pagina: str) -> tuple[str, str, str]:
        """Extrai (conta_id, produto, dados_periodo) do cabeçalho do PDF de Aplicação."""
        texto = "\n".join(" ".join(l.split()) for l in primeira_pagina.splitlines())

        conta_id = ""
        for regex in (_RE_CONTA_POUPANCA, _RE_CONTA_ANTES_ROTULO, _RE_CONTA_DEPOIS_ROTULO):
            m = regex.search(texto)
            if m:
                conta_id = _formatar_conta_sicredi(m.group(1))
                break
        if not conta_id:
            raise ValueError("Não foi possível identificar o número da Conta no extrato PDF de aplicação.")

        produto = ""
        dados_periodo = ""
        for linha in texto.splitlines():
            if "Produto:" in linha:
                antes, depois = linha.split("Produto:", 1)
                produto = (antes.strip() or depois.strip())
            if _RE_PERIODO_APLIC.search(linha):
                dados_periodo = linha

        if not produto:
            cab_norm = normalizar_texto(texto)
            produto = "POUPANCA TRADICIONAL" if "POUPANCA" in cab_norm else "SICREDINVEST AUTOMATICO"

        return conta_id, produto, dados_periodo

    @staticmethod
    def _ler_aplicacao_pdf(paginas: list[str], caminho: str) -> dict[str, Any]:
        """Extrai movimentações, rendimentos e saldos do PDF de Aplicação/Poupança do Sicredi."""
        conta_id, produto, dados_periodo = PdfExtratoReader._extrair_metadados_aplicacao(paginas[0])

        if "POUPANCA" in normalizar_texto(produto):
            historicos_rendimento = ["CAPITALIZ. REND. JR", "CAPITALIZ. REND. CM", "CAPITALIZ. REND."]
        else:
            historicos_rendimento = ["RENDIMENTOS", "CRED REND", "JUROS"]

        movimentos: list[dict[str, Any]] = []
        transacoes: list[dict[str, Any]] = []
        saldo_anterior: float | None = None
        saldo_atual: float | None = None
        data_saldo: str | None = None
        saldo_corrente: float | None = None

        ultimo_mov_pagina_ant: str | None = None
        parar = False

        for pagina_idx, pagina in enumerate(paginas):
            if parar:
                break
            primeiro_mov_da_pagina = True
            ultimo_mov_pagina_atual: str | None = None

            for bruta in pagina.splitlines():
                linha = " ".join(bruta.split())
                if not linha:
                    continue
                linha_norm = normalizar_texto(linha)
                if linha_norm.startswith(("POSICAO PARA SAQUE", "RESUMO POR PERIODO")):
                    parar = True
                    break
                if linha_norm.startswith(_PREFIXOS_IGNORADOS_APLIC):
                    continue

                m4 = _RE_MOV_4_COL.match(linha)
                m3 = None if m4 else _RE_MOV_3_COL.match(linha)
                if not m4 and not m3:
                    continue

                if m4:
                    data_val, hist_val, val_str, saldo_str = m4.groups()
                    saldo_linha: float | None = _valor_br(saldo_str)
                else:
                    assert m3 is not None
                    data_val, hist_val, val_str = m3.groups()
                    saldo_linha = None

                # O gerador de PDF do Sicredi repete a última linha da página 1 no topo da página 2
                if pagina_idx > 0 and primeiro_mov_da_pagina:
                    primeiro_mov_da_pagina = False
                    if ultimo_mov_pagina_ant == linha:
                        continue
                else:
                    primeiro_mov_da_pagina = False
                ultimo_mov_pagina_atual = linha

                hist_upper = normalizar_texto(hist_val)
                if "TOTAL" in hist_upper:
                    continue
                valor_float = abs(_valor_br(val_str))

                if "SALDO ANTERIOR" in hist_upper:
                    saldo_anterior = valor_float
                    saldo_corrente = saldo_linha if saldo_linha is not None else valor_float
                    continue
                if "SALDO ATUAL" in hist_upper:
                    saldo_atual = saldo_linha if saldo_linha is not None else valor_float
                    data_saldo = data_val
                    continue

                tipo: str | None
                if any(k in hist_upper for k in historicos_rendimento):
                    tipo = "RENDIMENTO"
                elif saldo_linha is not None and saldo_corrente is not None:
                    tipo = "RESGATE" if saldo_linha < saldo_corrente else "APLICACAO"
                elif any(k in hist_upper for k in _HISTORICOS_RESGATE):
                    tipo = "RESGATE"
                elif any(k in hist_upper for k in _HISTORICOS_APLICACAO):
                    tipo = "APLICACAO"
                else:
                    tipo = None
                if saldo_linha is not None:
                    saldo_corrente = saldo_linha

                if tipo is None:
                    logging.warning(f"Linha do PDF com histórico desconhecido ignorada: {hist_val}")
                    continue

                movimentos.append({"data": data_val, "tipo": tipo, "valor": valor_float})
                if tipo == "RENDIMENTO":
                    transacoes.append({
                        "data": data_val,
                        "valor": valor_float,
                        "descricao": hist_val,
                        "documento": "0",
                    })

            if ultimo_mov_pagina_atual is not None:
                ultimo_mov_pagina_ant = ultimo_mov_pagina_atual

        if not XlsReader._saldos_fecham(saldo_anterior, saldo_atual, movimentos, caminho):
            saldo_anterior = saldo_atual = None

        data_in, data_fi = XlsReader._periodo(dados_periodo, data_saldo, transacoes)

        return {
            "banco": "748",
            "conta_id": conta_id,
            "tipo_extrato": "APLICACAO",
            "produto": produto,
            "data_inicial": data_in,
            "data_final": data_fi,
            "saldo_anterior": saldo_anterior,
            "saldo_atual": saldo_atual,
            "data_saldo": data_saldo,
            "movimentos": movimentos,
            "transacoes": transacoes,
        }
