"""
O que o usuário tem de fazer depois do lote, a partir da prova real de cada conta.

Cada item sem par (sobra do SIGA ou falta do banco) entra numa ação só, na ordem em que a
explicação é mais segura: lançamento repetido, par provável, pagamento com provisão a
acertar e, por fim, o que falta lançar ou conferir. São indícios para a pessoa conferir;
nada aqui lança, baixa ou exclui.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import timedelta
from typing import Any

from controllers import baixa_contas_pagar as cp
from controllers import baixa_energia as energia
from controllers.classificador_extrato import DEPOSITO, OFERTA, classificar
from controllers.diferenca_extrato import compor_diferenca
from controllers.pareamento_extrato import (
    DIAS_TOLERANCIA,
    TOLERANCIA,
    comparar_comprovantes,
    mesmo_comprovante,
    parse_data,
    textos_compativeis,
)
from controllers.prova_real import (
    CONTA_NAO_ENCONTRADA,
    DIVERGE,
    MES_FECHADO,
    NAO_CONFERIDO,
    PENDENTE,
    RECUSADO,
    MovimentoBanco,
    MovimentoSiga,
    ResultadoExtrato,
    eh_da_congregacao,
    moeda,
    pix_das_casas,
)
from controllers.provisoes_vencidas import ProvisaoVencida

# Além da tolerância do pareamento, só vira sugestão ("confira"), nunca conciliação
DIAS_PAR_PROVAVEL = 10
DIAS_MESMO_FAVORECIDO = 15  # na mesma conta e com o mesmo favorecido, a data pode estar mais longe
# A partir desta quantidade, saídas do mesmo favorecido viram uma linha só
_MINIMO_GRUPO = 3
# Os depósitos das coletas são lançados pelo coletor no módulo Igreja; a Tesouraria confere
_QUEM_LANCA = ("quem lança é a casa de oração (módulo Igreja): confira de qual casa é e avise; "
               "a Tesouraria só lança se o valor ficou em caixa na administração")
_RE_DOCUMENTO = re.compile(r"(?<!\d)(\d{14}|\d{11})(?!\d)")

_ACAO_PAGAMENTO = {
    cp.SEM_PROVISAO: "Provisionar e baixar",
    cp.EMPATE: "Escolher a provisão e baixar",
    cp.VALOR_DIFERENTE: "Baixar com juros",
    cp.INTERMEDIARIO: "Baixar à mão",
    cp.LANCADA_DEPOIS: "Corrigir a Data de Lançamento",
    cp.APROVADA_SEM_BAIXA: "Baixar à mão",
    cp.FALHOU: "Baixar à mão",
    cp.NAO_AUTORIZADA: "Baixar (não autorizada)",
}
_ACAO_ENERGIA = {
    energia.SEM_FATURA: "Baixar energia à mão",
    energia.VALOR_DIFERENTE: "Baixar energia com multa/juros",
    energia.EMPATE: "Escolher a fatura de energia",
    energia.SEM_PROVISAO: "Provisionar energia e baixar",
    energia.LANCADA_DEPOIS: "Corrigir a Data de Lançamento",
    energia.OUTRA_FATURA: "Conferir a fatura de energia",
    energia.APROVADA_SEM_BAIXA: "Baixar energia à mão", energia.FALHOU: "Baixar energia à mão",
    energia.NAO_AUTORIZADA: "Baixar energia (não autorizada)",
}
_ACAO_SITUACAO = {
    CONTA_NAO_ENCONTRADA: ("Conferir a conta no SIGA", "conta não encontrada: nada foi lançado"),
    MES_FECHADO: ("Abrir o mês no SIGA", "mês fechado ou indisponível: nada foi lançado"),
    RECUSADO: ("Rodar de novo e autorizar", "lançamentos não autorizados na revisão"),
    PENDENTE: ("Conferir e rodar de novo", "há itens que o robô não conseguiu lançar"),
}


@dataclass(frozen=True)
class Acao:
    """Uma linha da aba "O que Fazer"; a ordem menor vem primeiro."""

    ordem: int
    acao: str
    localidade: str
    conta: str
    data: str
    descricao: str
    valor: float | None
    detalhe: str


@dataclass(frozen=True)
class ParProvavel:
    """Um lançamento do SIGA e um movimento do banco que parecem o mesmo, mas não casaram."""

    extrato_siga: ResultadoExtrato
    siga: MovimentoSiga
    extrato_banco: ResultadoExtrato
    banco: MovimentoBanco
    motivo: str

    @property
    def so_a_data(self) -> bool:
        """Mesma conta, valor e favorecido: a baixa foi lançada com a data errada (depósito é da casa)."""
        return (self.extrato_siga is self.extrato_banco and abs(self.siga.valor - self.banco.valor) <= TOLERANCIA
                and not _eh_deposito(self.siga.historico, self.siga.valor))


@dataclass
class Repetido:
    """Um lançamento a excluir no SIGA e o efeito dele em cada conta do lote que o mostra."""

    excluir: MovimentoSiga
    original: MovimentoSiga
    rota_excluir: str = ""
    rota_original: str = ""
    # (extrato, valor com sinal nessa conta): a transferência aparece nas duas pontas
    contas: list[tuple[ResultadoExtrato, float]] = field(default_factory=list)


@dataclass
class PlanoDeAcoes:
    """Tudo o que o relatório mostra além da prova real."""

    acoes: list[Acao]
    pares: list[ParProvavel]
    repetidos: list[Repetido]

    def diferenca_apos_exclusoes(self, r: ResultadoExtrato) -> float | None:
        """Diferença da conta se os repetidos forem excluídos; None se nenhum a afeta."""
        valores = [v for rep in self.repetidos for conta, v in rep.contas if conta is r]
        return round(r.saldo.diferenca - sum(valores), 2) if valores else None


def nome_conta(r: ResultadoExtrato) -> str:
    """Código da conta no SIGA ou, sem ele, o número da conta do banco."""
    return r.conta_siga or r.conta_id


def montar_plano(resultados: list[ResultadoExtrato], vencidas: Iterable[ProvisaoVencida] = (),
                 reavisos: Iterable[tuple[str, str]] = ()) -> PlanoDeAcoes:
    """Distribui os itens sem par do lote em ações, sem repetir nenhum.

    Args:
        resultados: Um por extrato do lote.
        vencidas: Provisões vencidas sem baixa, para sugerir a de mesmo valor.
        reavisos: (matrícula, referência) das cartas de fatura em atraso da Energisa.
    """
    vencidas = list(vencidas)
    _alinhar_duplicidades(resultados)
    sobras = [(r, s) for r in resultados for s in r.sobras or []]
    faltas = [(r, f) for r in resultados for f in r.faltas or []]
    acoes = [a for r in resultados for a in _da_situacao(r)]

    repetidos, sobras = _separar_repetidos(resultados, sobras)
    for rep in repetidos:
        contas = ", ".join(nome_conta(r) for r, _ in rep.contas)
        numero = rep.excluir.lote or "sem número"
        rota = f" · {rep.rota_excluir}" if rep.rota_excluir else ""
        fica = f"lançto {rep.original.lote or 'sem número'} de {rep.original.data}"
        if rep.rota_original and rep.rota_original != rep.rota_excluir:
            motivo = f"o banco só tem uma transferência destas; fica o {fica}, {rep.rota_original}"
        else:
            motivo = f"repete o {fica}, que fica"
        acoes.append(Acao(1, "Excluir lançamento repetido", rep.contas[0][0].localidade, contas, rep.excluir.data,
                          f"Lançto {numero} · {rep.excluir.historico}{rota}", abs(rep.excluir.valor),
                          f"{motivo}; confira antes de excluir"))

    # As casas da DR lançam os próprios PIX: não são falta nem candidatos a par
    das_casas = {id(f) for r in resultados for f in pix_das_casas(r.localidade, r.faltas)}
    casas = [(r, f) for r, f in faltas if id(f) in das_casas]
    pares, sobras, faltas = _pares_provaveis(sobras, [(r, f) for r, f in faltas if id(f) not in das_casas])
    acoes += [_acao_do_par(p) for p in pares]

    for r in resultados:
        acoes += _dos_pagamentos(r, faltas, vencidas) + _da_energia(r, faltas)
    acoes += _das_faltas(faltas)
    acoes += [_acao_da_sobra(r, s) for r, s in sobras]
    acoes += [Acao(3, "Conferir fatura de energia em atraso", "", "", "", f"Matrícula {matricula}", None,
                   f"a Energisa enviou carta de reaviso da referência {referencia or 'não informada'}: "
                   "confira se já foi paga") for matricula, referencia in reavisos]
    acoes += [a for r in resultados for a in _do_resto(r)]
    acoes += _das_casas(casas)
    acoes.sort(key=lambda a: (a.ordem, -abs(a.valor or 0.0)))
    return PlanoDeAcoes(acoes, pares, repetidos)


def repetidos_do_lote(resultados: list[ResultadoExtrato]) -> list[Repetido]:
    """Lançamentos a excluir no SIGA, cada um uma vez só, mesmo aparecendo em duas contas.

    Também acerta as `duplicidades` de cada conta, para o painel pedir o mesmo que o Excel.
    """
    _alinhar_duplicidades(resultados)
    return _separar_repetidos(resultados, [(r, s) for r in resultados for s in r.sobras or []])[0]


def _alinhar_duplicidades(resultados: list[ResultadoExtrato]) -> None:
    """Escolhe a cópia a excluir olhando as duas pontas da transferência e anota o caminho de cada uma.

    Dentro de uma conta as cópias são iguais e o pareamento com o banco fica com qualquer uma. Quem
    distingue é a outra ponta: a transferência lançada para a conta errada sobra lá, e a certa casa
    com o banco. Se a que ia ficar sobra na outra conta e a que ia sair não, as duas são trocadas
    (nas `sobras` também: têm o mesmo valor, a diferença não muda). Repetir a chamada não altera nada.
    """
    for r in resultados:
        novas = []
        for d in r.duplicidades:
            if _sobra_em_outra(resultados, r, d.original) and not _sobra_em_outra(resultados, r, d.excluir):
                r.sobras = [d.original if s is d.excluir else s for s in r.sobras or []]
                d = replace(d, excluir=d.original, original=d.excluir)
            novas.append(replace(d, rota_excluir=_rota(resultados, d.excluir),
                                 rota_original=_rota(resultados, d.original)))
        r.duplicidades = novas


def _sobra_em_outra(resultados: list[ResultadoExtrato], r: ResultadoExtrato, mov: MovimentoSiga) -> bool:
    return any(_mesmo_lancto(s, mov) for outro in resultados if outro is not r for s in outro.sobras or [])


def _rota(resultados: list[ResultadoExtrato], mov: MovimentoSiga) -> str:
    """"10123 → 10124" quando as duas pontas do lançamento estão no lote; vazio se faltar alguma."""
    pontas = [(nome_conta(r), m.valor) for r in resultados for m in r.movimentos_siga if _mesmo_lancto(m, mov)]
    saidas, entradas = [c for c, v in pontas if v < 0], [c for c, v in pontas if v > 0]
    return f"{saidas[0]} → {entradas[0]}" if len(saidas) == len(entradas) == 1 else ""


def _da_situacao(r: ResultadoExtrato) -> list[Acao]:
    """Extrato que não foi conciliado por inteiro, ou cujo saldo não pôde ser conferido."""
    if r.situacao in _ACAO_SITUACAO:
        acao, detalhe = _ACAO_SITUACAO[r.situacao]
        return [Acao(0, acao, r.localidade, nome_conta(r), "", r.periodo, None, f"{detalhe} ({r.pendentes} item(ns))")]
    if r.saldo.status == NAO_CONFERIDO:
        return [Acao(0, "Conferir o saldo", r.localidade, nome_conta(r), "", r.periodo, None,
                     r.saldo.motivo or "saldo não conferido")]
    return []


def _separar_repetidos(resultados, sobras):
    """Junta as duplicidades das contas por lançamento e devolve as sobras que elas não explicam.

    A mesma transferência repetida aparece nas duas contas e vira um item só (as contas já
    concordam sobre a cópia a excluir, por `_alinhar_duplicidades`).
    """
    repetidos: list[Repetido] = []
    usadas: set[int] = set()
    for r in resultados:
        for d in r.duplicidades:
            if id(d.excluir) in usadas:
                continue
            rep = next((x for x in repetidos if _mesmo_lancto(x.excluir, d.excluir)), None)
            if rep is None:
                rep = Repetido(d.excluir, d.original, d.rota_excluir, d.rota_original)
                repetidos.append(rep)
            rep.contas.append((r, d.excluir.valor))
            usadas.add(id(d.excluir))
    # Outra ponta do lançamento, na conta em que ele não foi reconhecido como repetido
    for r, s in sobras:
        rep = next((x for x in repetidos if _mesmo_lancto(x.excluir, s)), None)
        if id(s) not in usadas and rep and all(conta is not r for conta, _ in rep.contas):
            rep.contas.append((r, s.valor))
            usadas.add(id(s))
    return repetidos, [(r, s) for r, s in sobras if id(s) not in usadas]


def _mesmo_lancto(a: MovimentoSiga, b: MovimentoSiga) -> bool:
    return bool(a.lote) and a.lote == b.lote and abs(abs(a.valor) - abs(b.valor)) <= TOLERANCIA


def _pares_provaveis(sobras, faltas):
    """Casa cada sobra com a falta mais provável: a mesma conta e a data mais próxima primeiro."""
    candidatos = []
    for i, (rs, s) in enumerate(sobras):
        for j, (rb, f) in enumerate(faltas):
            achado = _motivo_do_par(rs, s, rb, f)
            if achado:
                candidatos.append((*achado, i, j))
    pares, sobras_usadas, faltas_usadas = [], set(), set()
    for *_, motivo, i, j in sorted(candidatos):
        if i in sobras_usadas or j in faltas_usadas:
            continue
        sobras_usadas.add(i)
        faltas_usadas.add(j)
        (rs, s), (rb, f) = sobras[i], faltas[j]
        pares.append(ParProvavel(rs, s, rb, f, motivo))
    return (pares, [x for i, x in enumerate(sobras) if i not in sobras_usadas],
            [x for j, x in enumerate(faltas) if j not in faltas_usadas])


def _motivo_do_par(rs: ResultadoExtrato, s: MovimentoSiga, rb: ResultadoExtrato,
                   f: MovimentoBanco) -> tuple[int, int, str] | None:
    """(prioridade, dias, motivo) se os dois parecem o mesmo movimento; None se não."""
    dia_s, dia_b = parse_data(s.data), parse_data(f.data)
    if not dia_s or not dia_b or (s.valor > 0) != (f.valor > 0):
        return None
    dias = abs((dia_s - dia_b).days)
    depositos = _eh_deposito(s.historico, s.valor) and _eh_deposito(f.descricao, f.valor)
    if depositos and (dia_s - dia_b).days > DIAS_TOLERANCIA:
        return None  # o banco não credita um depósito dias antes de ele ser feito
    if dias > DIAS_MESMO_FAVORECIDO:
        return None
    mesma_conta = rs is rb
    if dias > DIAS_PAR_PROVAVEL and (depositos or not mesma_conta):
        return None
    if abs(s.valor - f.valor) > TOLERANCIA:
        if mesma_conta and depositos and mesmo_comprovante(s, f):
            return 0, dias, f"mesmo comprovante, valor diferente em {moeda(abs(s.valor - f.valor))}"
        return None
    # Valor igual sozinho é coincidência comum: exige o mesmo favorecido ou, na mesma conta, dois depósitos
    if mesma_conta and depositos:
        diferenca, digitacao = comparar_comprovantes(s, f)
        return 0 if digitacao else 1, dias, f"mesmo valor; {diferenca}"
    if not textos_compativeis(s.historico, f.descricao):
        return None
    if mesma_conta:
        return 1, dias, f"mesmo valor e favorecido, {dias} dia(s) de distância"
    return 2, dias, f"mesmo valor e favorecido, mas lançado na {nome_conta(rs)} e pago pela {nome_conta(rb)}"


def _eh_deposito(texto: str, valor: float) -> bool:
    texto = texto.strip().upper()  # "DEPÓSITO/PIX - OFERTA" é a oferta importada, não um depósito
    return valor > 0 and "PIX" not in texto and (
        texto.startswith("DEP") or classificar({"descricao": texto, "valor": valor}).categoria == DEPOSITO)


def _acao_do_par(p: ParProvavel) -> Acao:
    deposito = _eh_deposito(p.siga.historico, p.siga.valor)
    if p.extrato_siga is not p.extrato_banco:
        acao, conta = "Corrigir a conta no SIGA", f"{nome_conta(p.extrato_siga)}, {nome_conta(p.extrato_banco)}"
    elif abs(p.siga.valor - p.banco.valor) > TOLERANCIA:
        acao = "Conferir o valor com a casa" if deposito else "Conferir o valor no SIGA"
        conta = nome_conta(p.extrato_siga)
    else:
        acao = "Corrigir a data no SIGA" if p.so_a_data else "Conferir par provável"
        conta = nome_conta(p.extrato_siga)
    casa = "; a correção é da casa de oração que lançou" if deposito else ""
    if p.so_a_data:
        casa = f"; se for o mesmo pagamento, a data certa é {p.banco.data}"
    return Acao(2, acao, p.extrato_siga.localidade, conta, p.siga.data, p.siga.historico or "sem histórico",
                p.siga.valor, f"{p.motivo}; no banco: {p.banco.data} · {_limpa(p.banco.descricao)} · "
                              f"{moeda(p.banco.valor)}{casa}")


def _retirar(faltas, r: ResultadoExtrato, data: str, valor: float, documento: str = "") -> bool:
    """Tira da lista a falta deste pagamento. False se ela não está lá (já explicada por outra ação)."""
    for i, (rb, f) in enumerate(faltas):
        if (rb is r and f.data == data and abs(f.valor + valor) <= TOLERANCIA
                and (not documento or documento in f.descricao)):
            faltas.pop(i)
            return True
    return False


def _dos_pagamentos(r: ResultadoExtrato, faltas, vencidas: list[ProvisaoVencida]) -> list[Acao]:
    """Boletos, PIX e fatura do cartão sem baixa que continuam sem lançamento no SIGA."""
    acoes = []
    for b in r.baixas_cp or []:
        rotulo, pg = _ACAO_PAGAMENTO.get(b.situacao), b.decisao.pagamento
        # Sem a lista de faltas (saldo não conferido) não há como saber: fica como pendência
        if rotulo is None or (r.faltas is not None and not _retirar(faltas, r, pg.data, pg.valor, pg.documento)):
            continue
        detalhe = b.detalhe or b.decisao.motivo
        if pg.tipo == cp.CARTAO and b.situacao in (cp.SEM_PROVISAO, cp.EMPATE):
            rotulo = "Acertar provisões do cartão"
        if b.decisao.pendencias:
            detalhe += ": " + "; ".join(f"{nome} {moeda(valor)} ({motivo})"
                                        for _, nome, valor, motivo in b.decisao.pendencias)
        elif b.situacao == cp.SEM_PROVISAO:
            detalhe += _sugestao_vencida(r, pg.valor, pg.nome, vencidas)
        acoes.append(Acao(3, rotulo, r.localidade, nome_conta(r), pg.data, pg.nome, -pg.valor, detalhe))
    return acoes


def _sugestao_vencida(r: ResultadoExtrato, valor: float, nome: str, vencidas: list[ProvisaoVencida]) -> str:
    """Provisão vencida de mesmo valor, se for uma só (o fornecedor pode ser outro), ou as do
    mesmo fornecedor que podem estar juntas num boleto só."""
    da_localidade = [v for v in vencidas if v.localidade == r.localidade]
    iguais = [v for v in da_localidade if abs(v.a_pagar - valor) <= TOLERANCIA]
    if len(iguais) != 1:
        notas = [v for v in da_localidade if cp.mesmo_fornecedor(nome, v.fornecedor)]
        soma = round(sum(v.a_pagar for v in notas), 2)
        if len(notas) < 2 or soma > valor + TOLERANCIA:
            return ""
        falta = f", faltam {moeda(valor - soma)}" if valor - soma > TOLERANCIA else ""
        return (f"; o boleto pode juntar várias notas: há {len(notas)} provisões vencidas deste fornecedor "
                f"({', '.join(v.numero for v in notas)}) que somam {moeda(soma)}{falta}")
    v = iguais[0]
    return f"; há uma provisão de mesmo valor, confira se é ela: {v.numero} de {v.fornecedor}, venceu {v.vencimento}"


def _da_energia(r: ResultadoExtrato, faltas) -> list[Acao]:
    acoes = []
    for b in r.baixas or []:
        rotulo, d = _ACAO_ENERGIA.get(b.situacao), b.decisao.debito
        if rotulo is None or (r.faltas is not None and not _retirar(faltas, r, d.data, d.valor)):
            continue
        acoes.append(Acao(3, rotulo, r.localidade, nome_conta(r), d.data, _limpa(d.descricao) or f"código {d.codigo}",
                          -d.valor, b.detalhe or b.decisao.motivo))
    return acoes


def _das_faltas(faltas) -> list[Acao]:
    """O que falta lançar; depósitos da conta e várias saídas do mesmo favorecido vão numa linha só."""
    grupos: dict[Any, list[tuple[ResultadoExtrato, MovimentoBanco]]] = {}
    for r, f in faltas:
        if _eh_deposito(f.descricao, f.valor):
            chave: Any = (id(r), "deposito")
        else:
            documento = _RE_DOCUMENTO.search(f.descricao)
            chave = (id(r), documento.group(1), f.valor > 0) if documento else (id(r), id(f))
        grupos.setdefault(chave, []).append((r, f))
    acoes = []
    for itens in grupos.values():
        if len(itens) < _MINIMO_GRUPO:
            acoes += [_acao_da_falta(r, f) for r, f in itens]
            continue
        r, primeiro = itens[0]
        deposito = _eh_deposito(primeiro.descricao, primeiro.valor)
        nome = "depósitos" if deposito else f"movimentos de {_favorecido(primeiro.descricao)}"
        rotulo, detalhe = _rotulo_da_falta(primeiro)
        acoes.append(Acao(4, rotulo, r.localidade, nome_conta(r), _intervalo([f.data for _, f in itens]),
                          f"{len(itens)} {nome}", round(sum(f.valor for _, f in itens), 2),
                          f"{detalhe}; lista completa na aba Itens sem Par"))
    return acoes


def _acao_da_falta(r: ResultadoExtrato, f: MovimentoBanco) -> Acao:
    rotulo, detalhe = _rotulo_da_falta(f)
    return Acao(4, rotulo, r.localidade, nome_conta(r), f.data, _limpa(f.descricao), f.valor, detalhe)


def _rotulo_da_falta(f: MovimentoBanco) -> tuple[str, str]:
    """O que fazer com um movimento do banco sem lançamento, conforme quem o lança no SIGA."""
    if _eh_deposito(f.descricao, f.valor):
        return "Conferir depósito com a casa", f"no banco, sem lançamento no SIGA; {_QUEM_LANCA}"
    if eh_da_congregacao(f):
        return "Conferir recebimento da Congregação", (
            "no banco, sem lançamento no SIGA; se veio de outra administração, confirme o recebimento em "
            "Transf. Numerários; se é entre contas próprias, lance a transferência")
    if "PIX" in f.descricao.upper() and classificar({"descricao": f.descricao, "valor": f.valor}).categoria == OFERTA:
        return "Conferir oferta importada", (
            "PIX no banco, sem lançamento no SIGA; oferta entra pela Importação Extrato: confira se ela já está "
            "lá antes de lançar")
    return "Lançar no SIGA", "no banco, sem lançamento no SIGA"


def _acao_da_sobra(r: ResultadoExtrato, s: MovimentoSiga) -> Acao:
    """Lançamento do SIGA sem movimento no banco; depósito do fim do período ainda pode compensar."""
    acao, detalhe = "Conferir no SIGA", "lançamento sem movimento correspondente no banco"
    if _eh_deposito(s.historico, s.valor):
        dia, fim = parse_data(s.data), parse_data(r.periodo[-10:])
        if dia and fim and dia >= fim - timedelta(days=DIAS_TOLERANCIA):
            acao = "Aguardar a compensação do depósito"
            detalhe = "lançado no fim do período e ainda fora do extrato: confira no próximo extrato"
        else:
            acao = "Conferir depósito com a casa"
            detalhe += ": peça o comprovante à casa de oração que lançou"
    return Acao(5, acao, r.localidade, nome_conta(r), s.data, s.historico or "sem histórico", s.valor, detalhe)


def _do_resto(r: ResultadoExtrato) -> list[Acao]:
    if r.saldo.status != DIVERGE or r.sobras is None or r.faltas is None:
        return []
    resto = compor_diferenca(r.saldo.diferenca, r.sobras, r.faltas, r.localidade).sem_explicacao
    return [Acao(5, "Conferir o saldo inicial", r.localidade, nome_conta(r), "", r.periodo, resto,
                 "parte da diferença que os movimentos do período não explicam")] if resto else []


def _das_casas(casas) -> list[Acao]:
    acoes = []
    for r in {id(r): r for r, _ in casas}.values():
        itens = [f for rb, f in casas if rb is r]
        acoes.append(Acao(6, "Aguardar o fechamento das casas", r.localidade, nome_conta(r),
                          _intervalo([f.data for f in itens]), f"{len(itens)} PIX das casas de oração",
                          round(sum(f.valor for f in itens), 2),
                          "nada a fazer agora: cada casa lança no próprio módulo"))
    return acoes


def _intervalo(datas: list[str]) -> str:
    """"01/12/2026 a 24/12/2026", ou a data sozinha quando é uma só."""
    ordenadas = sorted({d for d in datas if parse_data(d)}, key=lambda d: d.split("/")[::-1])
    if not ordenadas:
        return ""
    return ordenadas[0] if len(ordenadas) == 1 else f"{ordenadas[0]} a {ordenadas[-1]}"


def _favorecido(descricao: str) -> str:
    """O nome que vem depois do CNPJ/CPF, sem o identificador do convênio."""
    nome = _RE_DOCUMENTO.split(descricao)[-1]
    return re.sub(r"\s+ID\s+\d+.*$", "", nome).strip() or "mesmo favorecido"


def _limpa(descricao: str) -> str:
    return " ".join((descricao or "").split())
