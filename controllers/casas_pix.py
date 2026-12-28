"""
Casa de oração das ofertas por PIX.

O extrato só traz o pagador; o relatório "Movimentações PIX" do Sicredi traz também o
identificador do QR Code, que é o código da casa sem espaço nem hífen. Este módulo casa os
dois e grava `casa_oracao` ("BR 10-0064") nas transações do extrato, que o `Exportador` leva
para o quarto campo do TXT (IT.TES.05, item 5).
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from controllers.catalogo_contas import so_digitos
from controllers.classificador_extrato import OFERTA, classificar, normalizar

# "IBQR" é o prefixo que o banco põe em parte dos QR Codes; sem as letras, a casa é "BR"
_RE_ID_CASA = re.compile(r"^(?:IBQR)?([A-Z]{2})?(\d{2})(\d{4})$")
_MAX_DIAS_ATE_CREDITO = 5  # feriado emendado com fim de semana

Chave = tuple[int, str, date]


@dataclass
class ResumoCasas:
    """O que o cruzamento conseguiu preencher, para a tela."""

    ofertas: int = 0
    com_casa: int = 0
    em_duvida: list[str] = field(default_factory=list)
    contas_sem_extrato: list[str] = field(default_factory=list)
    codigos: set[str] = field(default_factory=set)


def codigo_da_casa(id_conciliador: str) -> str:
    """Converte o identificador do QR Code no código do SIGA ("IBQRBR100064" vira "BR 10-0064").

    Returns:
        str: O código, ou "" se o identificador não for de uma casa de oração.
    """
    m = _RE_ID_CASA.match(re.sub(r"[\s-]", "", str(id_conciliador or "")).upper())
    return f"{m.group(1) or 'BR'} {m.group(2)}-{m.group(3)}" if m else ""


def _data(texto: Any) -> date | None:
    try:
        return datetime.strptime(str(texto), "%d/%m/%Y").date()
    except ValueError:
        return None


def _dia_util(dia: date) -> date:
    """Sábado e domingo entram no extrato na segunda-feira."""
    return dia + timedelta(days=7 - dia.weekday()) if dia.weekday() >= 5 else dia


def _centavos(valor: Any) -> int:
    return round(float(valor or 0.0) * 100)


def _mesmo_pagador(nome: str, historico: str) -> bool:
    return bool(nome) and f" {nome} " in f" {historico} "


def _preencher(pix: list[dict[str, Any]], transacoes: list[dict[str, Any]], resumo: ResumoCasas) -> None:
    """Grava a casa num grupo de mesmo pagador, valor e dia de crédito.

    Com a mesma quantidade dos dois lados, a ordem dentro do grupo não muda o total de cada
    casa. Com quantidades diferentes, só preenche se todos os PIX forem da mesma casa.
    """
    casas = [codigo_da_casa(p["id_conciliador"]) for p in sorted(pix, key=lambda p: (_data(p["data"]), p["hora"]))]
    if len(pix) != len(transacoes) and (len(set(casas)) > 1 or len(pix) < len(transacoes)):
        if any(casas):
            resumo.em_duvida += [f"{t['data']}, {pix[0]['nome']}, {t['valor']:.2f}".replace(".", ",")
                                 for t in transacoes]
        return
    for transacao, casa in zip(transacoes, casas, strict=False):
        if casa:
            transacao["casa_oracao"] = casa


def _cruzar(recebimentos: list[dict[str, Any]], transacoes: list[dict[str, Any]], resumo: ResumoCasas) -> None:
    """Casa os PIX do relatório com as linhas do extrato por pagador, valor e dia de crédito."""
    por_dia: dict[tuple[int, date], list[dict[str, Any]]] = defaultdict(list)
    for t in transacoes:
        dia = _data(t.get("data"))
        if dia:
            por_dia[(_centavos(t.get("valor")), dia)].append(t)

    def linhas(chave: Chave) -> list[dict[str, Any]]:
        valor, nome, dia = chave
        return [t for t in por_dia.get((valor, dia), [])
                if id(t) not in usadas and _mesmo_pagador(nome, normalizar(t.get("historico") or t.get("descricao")))]

    usadas: set[int] = set()
    grupos: dict[Chave, list[dict[str, Any]]] = defaultdict(list)
    for p in recebimentos:
        dia = _data(p["data"])
        if dia:
            grupos[(_centavos(p["valor"]), normalizar(p["nome"]), _dia_util(dia))].append(p)

    # Primeiro o dia útil esperado; o que sobrar pode ter caído em feriado e entra num dia seguinte
    sobras: list[tuple[Chave, list[dict[str, Any]]]] = []
    for chave, pix in grupos.items():
        achadas = linhas(chave)
        if achadas:
            _preencher(pix, achadas, resumo)
            usadas.update(id(t) for t in achadas)
        else:
            sobras.append((chave, pix))

    adiados: dict[Chave, list[dict[str, Any]]] = defaultdict(list)
    for (valor, nome, dia), pix in sobras:
        for dias in range(1, _MAX_DIAS_ATE_CREDITO + 1):
            chave = (valor, nome, dia + timedelta(days=dias))
            if linhas(chave):
                adiados[chave] += pix
                break
    for chave, pix in adiados.items():
        _preencher(pix, linhas(chave), resumo)


def extrato_do_relatorio(relatorio: dict[str, Any], lote: list[dict[str, Any]]) -> dict[str, Any] | None:
    """O extrato de conta corrente do Sicredi cuja conta termina com os dígitos do relatório.

    Returns:
        dict | None: O extrato, ou None se não houver nenhum ou houver mais de um candidato.
    """
    final = so_digitos(relatorio.get("conta_id"))
    candidatos = [d for d in lote if d.get("tipo_extrato") != "APLICACAO" and final
                  and str(d.get("banco") or "").lstrip("0") in ("", "748")
                  and so_digitos(d.get("conta_id")).endswith(final)]
    return candidatos[0] if len(candidatos) == 1 else None


def preencher_casas(lote: list[dict[str, Any]], relatorios: list[dict[str, Any]]) -> ResumoCasas:
    """
    Preenche `casa_oracao` nas transações das contas correntes do lote.

    Args:
        lote: Extratos lidos; as transações são alteradas no lugar.
        relatorios: Relatórios de `ler_relatorio_pix`.

    Returns:
        ResumoCasas: Totais e pendências. Os relatórios trazem só o final da conta, então um
        relatório vale para o extrato do Sicredi cuja conta termina com esses dígitos.
    """
    resumo = ResumoCasas()
    por_conta: dict[int, tuple[dict[str, Any], dict[tuple[Any, ...], dict[str, Any]]]] = {}
    for relatorio in relatorios:
        extrato = extrato_do_relatorio(relatorio, lote)
        if extrato is None:
            resumo.contas_sem_extrato.append(str(relatorio.get("conta_id") or "sem número"))
            continue
        # O mesmo relatório escolhido duas vezes (ou períodos sobrepostos) não pode dobrar os PIX
        _, pix = por_conta.setdefault(id(extrato), (extrato, {}))
        repeticoes: dict[tuple[Any, ...], int] = defaultdict(int)
        for p in relatorio["recebimentos"]:
            base = (p["nome"], p["data"], p["hora"], p["valor"], p["id_conciliador"])
            repeticoes[base] += 1
            pix[(*base, repeticoes[base])] = p

    for dados, pix in por_conta.values():
        ofertas = [t for t in dados.get("transacoes", []) if classificar(t).categoria == OFERTA]
        _cruzar(list(pix.values()), ofertas, resumo)
        resumo.ofertas += len(ofertas)
        resumo.com_casa += sum(1 for t in ofertas if t.get("casa_oracao"))
        resumo.codigos |= {t["casa_oracao"] for t in ofertas if t.get("casa_oracao")}
    return resumo
