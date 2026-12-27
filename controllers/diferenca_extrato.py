"""
De onde vem a diferença da prova real de um extrato, para o painel e o Excel.

A diferença (SIGA menos banco) é a soma do que não tem par: cada lançamento do SIGA sem
par no banco conta com o próprio valor, e cada movimento do banco sem lançamento no SIGA
conta com o valor trocado de sinal. O que sobra depois disso não está nos movimentos do
período (saldo inicial diferente, lançamento fora do período) e aparece como "sem
explicação". Só lê e explica; nada aqui decide lançar.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass, field, replace

from controllers.baixa_contas_pagar import linhas_do_painel as linhas_dos_pagamentos
from controllers.baixa_energia import BAIXADA, linhas_do_painel
from controllers.catalogo_contas import ContaSiga
from controllers.prova_real import (
    DIVERGE,
    TOLERANCIA,
    MovimentoBanco,
    MovimentoSiga,
    ResultadoExtrato,
    moeda,
    pix_das_casas,
)

_RE_ENERGIA = re.compile(r"DEBITO\s+CONVENIOS-ENERGI", re.IGNORECASE)
_RECUO = "   "

ORIGEM_SOBRA = "No SIGA sem par no banco"
ORIGEM_ENERGIA = "Débito de energia sem baixa no SIGA"
ORIGEM_FALTA = "No banco sem lançamento no SIGA"
ORIGEM_CASAS = "PIX das casas de oração, aguardando o fechamento"
ORIGEM_RESTO = "Sem explicação nos movimentos do período"


@dataclass(frozen=True)
class Composicao:
    """A diferença de um extrato separada pela origem.

    Attributes:
        sobras: Lançamentos do SIGA sem par no banco.
        energia: Débitos de energia do banco sem a saída no SIGA (fatura não baixada).
        outros: Os demais movimentos do banco sem lançamento no SIGA.
        sem_explicacao: Parte da diferença que os movimentos do período não explicam.
    """

    sobras: list[MovimentoSiga]
    energia: list[MovimentoBanco]
    outros: list[MovimentoBanco]
    sem_explicacao: float
    # PIX recebidos na conta da DR, que a casa lança no próprio módulo (não é falta de conciliação)
    casas: list[MovimentoBanco] = field(default_factory=list)


def compor_diferenca(diferenca: float, sobras: list[MovimentoSiga], faltas: list[MovimentoBanco],
                     localidade: str = "") -> Composicao:
    """Separa a diferença em sobras do SIGA, débitos de energia, PIX das casas (conta da DR),
    outras faltas e o resto."""
    casas = pix_das_casas(localidade, faltas)
    energia = [f for f in faltas if _RE_ENERGIA.search(f.descricao)]
    outros = [f for f in faltas if not _RE_ENERGIA.search(f.descricao) and not any(f is c for c in casas)]
    explicado = sum(s.valor for s in sobras) - sum(f.valor for f in faltas)
    resto = round(diferenca - explicado, 2)
    return Composicao(sobras, energia, outros, resto if abs(resto) > TOLERANCIA else 0.0, casas)


def tipo_legivel(tipo: str) -> str:
    """Nome do tipo para o usuário. O OFX não traz o tipo: o que não é aplicação é conta corrente."""
    return "Aplicação" if tipo == "APLICACAO" else "Conta corrente"


def cabecalho_extrato(r: ResultadoExtrato, conta: ContaSiga | None = None) -> str:
    """Conta, localidade, tipo e período do extrato, na ordem em que o usuário procura.

    Com a conta do catálogo, entram também o nome dela no SIGA e banco, agência e conta: só o
    código contábil ("10123") não diz ao usuário qual conta corrente é.
    """
    if conta is not None:
        nome = f"{conta.codigo} · {conta.finalidade}" if conta.finalidade else conta.codigo
        banco = conta.rotulo_banco
    else:
        nome, banco = r.conta_siga or r.conta_id, f"conta {r.conta_id}" if r.conta_siga and r.conta_id else ""
    partes = [nome, banco, r.localidade, tipo_legivel(r.tipo), r.periodo]
    return " · ".join(p for p in partes if p)


def itens_da_diferenca(r: ResultadoExtrato) -> list[tuple[str, str, float | None, str, float]]:
    """Cada item sem par do extrato, para o Excel: (data, descrição, valor, origem, efeito na diferença).

    Os itens entram também com o saldo conferindo (podem se compensar); o resto sem
    explicação, só com o saldo divergente.
    """
    if r.sobras is None or r.faltas is None:
        return [(s.data, s.historico, s.valor, ORIGEM_SOBRA, s.valor) for s in r.sobras or []]
    c = compor_diferenca(r.saldo.diferenca, r.sobras, r.faltas, r.localidade)
    itens: list[tuple[str, str, float | None, str, float]] = [
        (s.data, s.historico, s.valor, ORIGEM_SOBRA, s.valor) for s in c.sobras]
    itens += [(f.data, f.descricao, f.valor, ORIGEM_ENERGIA, -f.valor) for f in c.energia]
    itens += [(f.data, f.descricao, f.valor, ORIGEM_FALTA, -f.valor) for f in c.outros]
    itens += [(f.data, f.descricao, f.valor, ORIGEM_CASAS, -f.valor) for f in c.casas]
    if c.sem_explicacao and r.saldo.status == DIVERGE:
        itens.append(("", "", None, ORIGEM_RESTO, c.sem_explicacao))
    return itens


def linhas_do_extrato(r: ResultadoExtrato,
                      datas_erradas: Sequence[tuple[MovimentoSiga, MovimentoBanco]] = ()) -> list[tuple[str, str]]:
    """Linhas de detalhe de um extrato no painel: a composição da diferença e as baixas de energia,
    de boletos e de PIX.

    Args:
        r: Resultado do extrato.
        datas_erradas: Pares (SIGA, banco) em que só a data difere: saem das duas listas de itens
            sem par e aparecem juntos, porque se anulam na diferença.

    Returns:
        list[tuple[str, str]]: (nível, texto); o nível só escolhe a cor.
    """
    baixas = linhas_do_painel(r.baixas) + linhas_dos_pagamentos(r.baixas_cp)
    avisos = linhas_das_duplicidades(r) + [("alerta", f"{_RECUO}Aviso: {a}") for a in r.avisos]
    if r.saldo.status != DIVERGE or r.sobras is None or r.faltas is None:
        return avisos + baixas
    c = compor_diferenca(r.saldo.diferenca, r.sobras, r.faltas, r.localidade)
    com_par = {id(m) for par in datas_erradas for m in par}
    c = replace(c, sobras=[s for s in c.sobras if id(s) not in com_par],
                energia=[f for f in c.energia if id(f) not in com_par],
                outros=[f for f in c.outros if id(f) not in com_par])
    linhas = [("neutro", f"{_RECUO}De onde vem a diferença de {moeda(r.saldo.diferenca)}:")]
    if datas_erradas:
        linhas.append(("alerta", f"{_RECUO}• {len(datas_erradas)} lançamento(s) com a data diferente da do banco "
                                 "(não mudam a diferença). Confira e corrija a data no SIGA:"))
        linhas += [("alerta", f"{_RECUO * 2}{s.historico or 'sem histórico'} · {moeda(s.valor)} · "
                              f"no SIGA {s.data} → no banco {b.data}") for s, b in datas_erradas]
    if c.sobras:
        linhas.append(("alerta", f"{_RECUO}• {_efeito(sum(s.valor for s in c.sobras))}: "
                                 f"{len(c.sobras)} lançamento(s) no SIGA sem par no banco"))
        linhas += [("alerta", f"{_RECUO * 2}{s.data} · {s.historico or 'sem histórico'} · {moeda(s.valor)}")
                   for s in c.sobras]
    if c.energia:
        # Cada débito já aparece nas baixas logo abaixo, com o motivo; aqui só o total
        detalhe = " (detalhe nas baixas abaixo)" if r.baixas else ""
        linhas.append(("alerta", f"{_RECUO}• {_efeito(-sum(f.valor for f in c.energia))}: "
                                 f"{len(c.energia)} débito(s) de energia sem baixa no SIGA{detalhe}"))
        if not r.baixas:
            linhas += [("alerta", f"{_RECUO * 2}{f.data} · {_curta(f.descricao)} · {moeda(f.valor)}")
                       for f in c.energia]
    if c.outros:
        linhas.append(("alerta", f"{_RECUO}• {_efeito(-sum(f.valor for f in c.outros))}: "
                                 f"{len(c.outros)} movimento(s) do banco sem lançamento no SIGA"))
        linhas += [("alerta", f"{_RECUO * 2}{f.data} · {_curta(f.descricao)} · {moeda(f.valor)}")
                   for f in c.outros]
    if c.casas:
        # Esperado até as casas fecharem: só o total, o detalhe fica no Excel
        linhas.append(("neutro", f"{_RECUO}• {_efeito(-sum(f.valor for f in c.casas))}: {len(c.casas)} PIX das "
                                 "casas de oração (Bíblias/hinários), aguardando o fechamento das casas; "
                                 "não é falta de conciliação (detalhe no Excel)"))
    if c.sem_explicacao:
        linhas.append(("alerta", f"{_RECUO}• {_efeito(c.sem_explicacao)}: sem explicação nos movimentos do "
                                 "período (confira o saldo inicial e lançamentos fora do período)"))
    return linhas + avisos + baixas


def linhas_das_duplicidades(r: ResultadoExtrato) -> list[tuple[str, str]]:
    """O pedido de exclusão das prováveis duplicidades, com o nº do lançamento para achar na TES01701."""
    if not r.duplicidades:
        return []
    linhas = [("alerta", f"{_RECUO}🗑 Excluir no SIGA (provável duplicidade, confira antes): "
                         f"{len(r.duplicidades)} lançamento(s)")]
    linhas += [("alerta", f"{_RECUO * 2}{_lancto(d.excluir)}{d.excluir.data} · {d.excluir.historico or 'sem histórico'}"
                          f" · {moeda(d.excluir.valor)}{_rota(d.rota_excluir)} (repete o lançamento "
                          f"{_numero(d.original)}de {d.original.data}{_rota(d.rota_original)})")
               for d in r.duplicidades]
    return linhas


def itens_para_excluir(r: ResultadoExtrato) -> list[tuple[str, str, str, float, str, str]]:
    """Cada provável duplicidade para o Excel: (lançto a excluir, data, histórico, valor, lançto que fica, data dele)."""
    return [(d.excluir.lote, d.excluir.data, d.excluir.historico, d.excluir.valor, d.original.lote, d.original.data)
            for d in r.duplicidades]


def _lancto(mov: MovimentoSiga) -> str:
    return f"lançto {mov.lote} · " if mov.lote else ""


def _rota(rota: str) -> str:
    return f" · {rota}" if rota else ""


def _numero(mov: MovimentoSiga) -> str:
    return f"{mov.lote} " if mov.lote else ""


def _efeito(valor: float) -> str:
    """Quanto o item soma à diferença, com sinal explícito."""
    return f"{'+' if valor >= 0 else '−'}{moeda(abs(valor))}"


def contar_baixas_efetuadas(extratos: list[ResultadoExtrato] | None) -> int:
    """Total de baixas de pagamento efetivamente executadas no SIGA (energia, boletos, PIX e cartão)."""
    total = 0
    for r in extratos or []:
        total += sum(1 for b in (r.baixas or []) if b.situacao == BAIXADA)
        total += sum(1 for b in (r.baixas_cp or []) if b.situacao == BAIXADA)
    return total


def _curta(descricao: str, limite: int = 60) -> str:
    texto = " ".join((descricao or "sem descrição").split())
    return texto if len(texto) <= limite else texto[: limite - 1] + "…"
