"""
Regras de pareamento entre movimentos do extrato bancário e lançamentos do SIGA.

Concentra a comparação um-para-um (por código de comprovante de depósito, data exata,
tolerância de dias úteis e janela estendida de depósitos) e os casamentos pela soma
(`casar_pela_soma` e `casar_pela_soma_proxima`), usados pela `prova_real` e pelo `conciliador`.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime
from itertools import combinations
from typing import Any, Protocol, TypeVar

TOLERANCIA = 0.01
# Lançamento manual com a data do dia útil seguinte ou anterior (fim de semana, feriado)
DIAS_TOLERANCIA = 3
# Depósito em espécie/ATM lançado na semana anterior e compensado após feriado/fim de semana
DIAS_DEPOSITO = 7

_MAX_PARCELAS_SOMA = 6
_MAX_CANDIDATOS_SOMA = 12
_PALAVRAS_GENERICAS = frozenset(
    "PAGAMENTO RECEBIMENTO LIQUIDACAO BOLETO PIX TED DOC DEB CRED DEBITO CREDITO "
    "AUTOMATICO CONVENIOS TRANSF TRANSFERENCIA ENTRE CONTAS DEPOSITO DINHEIRO CAIXA "
    "CHEQUE SAQUE TARIFA APLICACAO RESGATE RENDIMENTO FATURA CARTAO PARCELA PARC REF "
    "SICREDI SICOOB BANCO LTDA EIRELI EPP CIA DOS DAS COM POR PARA SEM DEL PELA PELO".split()
)

_RE_DEPOSITO = re.compile(r"\bDEP(?:[OÓ]SITO|\.)?\b", re.IGNORECASE)
# A oferta importada chega ao SIGA como "DEPÓSITO/PIX - OFERTA": é PIX, não depósito em dinheiro
_RE_PIX = re.compile(r"\bPIX\b", re.IGNORECASE)
_RE_DOC_NUM = re.compile(r"(?<![A-Za-z0-9])\d{7,12}(?![A-Za-z0-9])")
_RE_DOC_HEX = re.compile(
    r"(?<![A-Za-z0-9])(?=[0-9A-Fa-f]{8}(?![A-Za-z0-9]))"
    r"(?=[0-9A-Fa-f]*\d)(?=[0-9A-Fa-f]*[A-Fa-f])[0-9A-Fa-f]{8}(?![A-Za-z0-9])"
)

_RE_DEPOSITANTE = re.compile(r"(?<![A-Za-z0-9])(?:\d{14}|\d{11})(?![A-Za-z0-9])")


class _MovProtocol(Protocol):
    """Interface mínima de um movimento com data e valor."""

    data: str
    valor: float


_TBanco = TypeVar("_TBanco", bound=_MovProtocol)
_TSiga = TypeVar("_TSiga", bound=_MovProtocol)


def parse_data(texto: str) -> datetime | None:
    """Converte 'dd/mm/aaaa' em datetime, ou None quando inválida."""
    try:
        return datetime.strptime(str(texto).strip(), "%d/%m/%Y")
    except ValueError:
        return None


def _texto_do_mov(mov: Any) -> str:
    return str(getattr(mov, "historico", "") or getattr(mov, "descricao", "") or "")


def _eh_deposito(mov: Any) -> bool:
    texto = _texto_do_mov(mov)
    return mov.valor > 0 and bool(_RE_DEPOSITO.search(texto)) and not _RE_PIX.search(texto)


def _docs_deposito(mov: Any) -> list[str]:
    """Códigos de comprovante numéricos (7-12 dígitos) e hexadecimais de ATM (8 chars)."""
    texto = _texto_do_mov(mov)
    # "0000000" é o coletor sem o número do comprovante em mãos, não um comprovante
    numericos = [c for c in _RE_DOC_NUM.findall(texto) if c.strip("0")]
    return numericos + [c.upper() for c in _RE_DOC_HEX.findall(texto)]


def _mesmo_comprovante(docs_a: list[str], docs_b: list[str]) -> bool:
    for a in docs_a:
        for b in docs_b:
            if a.isdigit() and b.isdigit():
                if abs(len(a) - len(b)) <= 2 and (a == b or a.startswith(b) or b.startswith(a)):
                    return True
            elif a == b:
                return True
    return False


def mesmo_comprovante(mov_a: Any, mov_b: Any) -> bool:
    """Os dois movimentos trazem o mesmo código de comprovante de depósito?"""
    return _mesmo_comprovante(_docs_deposito(mov_a), _docs_deposito(mov_b))


def _um_digito_de_diferenca(a: str, b: str) -> bool:
    """Um caractere trocado, faltando ou sobrando separa os dois códigos?"""
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b, strict=True)) == 1
    maior, menor = (a, b) if len(a) > len(b) else (b, a)
    return len(maior) - len(menor) == 1 and any(maior[:i] + maior[i + 1:] == menor for i in range(len(maior)))


def _erro_de_digitacao(siga: str, banco: str) -> bool:
    """O código digitado no SIGA parece o do banco com um dígito errado?

    O extrato corta o número do comprovante (9 de 10 dígitos): compara com o começo do digitado.
    """
    if siga.isdigit() != banco.isdigit() or len(siga) > len(banco) + 2:
        return False
    if not siga.isdigit():
        return _um_digito_de_diferenca(siga, banco)
    return any(_um_digito_de_diferenca(siga[:n], banco) for n in range(len(banco) - 1, len(banco) + 2))


def comparar_comprovantes(siga: Any, banco: Any) -> tuple[str, bool]:
    """Explica a diferença entre os comprovantes de dois depósitos e diz se parece erro de digitação."""
    docs_s = _docs_deposito(siga)
    depositante = _RE_DEPOSITANTE.findall(_texto_do_mov(banco))
    docs_b = [d for d in _docs_deposito(banco) if d not in depositante]
    if not docs_s:
        return "sem número de comprovante no SIGA", False
    if not docs_b:
        return f"número do comprovante só no SIGA: {docs_s[0]}", False
    digitacao = _erro_de_digitacao(docs_s[0], docs_b[0])
    return (f"número do comprovante diferente: no SIGA {docs_s[0]}, no banco {docs_b[0]}"
            f"{' (parece erro de digitação)' if digitacao else ''}"), digitacao


def _comprovantes_conflitam(mov_a: Any, mov_b: Any) -> bool:
    """Verdadeiro quando dois depósitos trazem códigos de comprovante diferentes."""
    if not (_eh_deposito(mov_a) and _eh_deposito(mov_b)):
        return False
    docs_a, docs_b = _docs_deposito(mov_a), _docs_deposito(mov_b)
    return bool(docs_a and docs_b and not _mesmo_comprovante(docs_a, docs_b))


def parear_movimentos(
    movimentos_banco: list[_TBanco], movimentos_siga: list[_TSiga]
) -> tuple[list[_TSiga], list[_TBanco]]:
    """Pareia movimentos do SIGA e do banco e devolve ``(sobras_siga, faltas_banco)``.

    Ordem das passadas:
    0. Depósitos com o mesmo código de comprovante e mesmo valor (sem limite de dias).
    1. Mesmo dia e mesmo valor (sem conflito de comprovante).
    2. Até ``DIAS_TOLERANCIA`` dias e mesmo valor (sem conflito de comprovante).
    3. Depósitos em até ``DIAS_DEPOSITO`` dias após a data do SIGA (sem conflito de comprovante).
    4. As passadas 1 e 2 de novo, agora entre depósito e outro crédito.
    5. Depósito que o banco creditou em duas partes (`_casar_deposito_dividido`).
    6. Soma do mesmo dia (`casar_pela_soma`).
    7. Soma em datas próximas com favorecido compatível (`casar_pela_soma_proxima`).

    As passadas 1 e 2 só casam depósito com depósito e o resto com o resto: um depósito em
    dinheiro de R$ 200,00 não pode ficar com o PIX de R$ 200,00 do mesmo dia, senão o PIX, que
    está lançado, aparece como falta. Entre candidatos iguais, vale o de favorecido parecido.
    """
    livres = list(movimentos_banco)

    sem_comprovante: list[_TSiga] = []
    for mov in movimentos_siga:
        docs_s = _docs_deposito(mov) if _eh_deposito(mov) else []
        dia_s = parse_data(mov.data)
        cands = [
            (abs((d_b - dia_s).days) if dia_s and (d_b := parse_data(b.data)) else 0, i)
            for i, b in enumerate(livres)
            if docs_s and _eh_deposito(b) and abs(b.valor - mov.valor) <= TOLERANCIA
            and _mesmo_comprovante(docs_s, _docs_deposito(b))
        ]
        if cands:
            livres.pop(min(cands)[1])
        else:
            sem_comprovante.append(mov)

    pendentes = _casar_por_data(sem_comprovante, livres, 0, mesmo_tipo=True)
    apos_tolerancia = _casar_por_data(pendentes, livres, DIAS_TOLERANCIA, mesmo_tipo=True)

    sobras: list[_TSiga] = []
    for mov in apos_tolerancia:
        dia_s = parse_data(mov.data) if _eh_deposito(mov) else None
        perto_dep = [
            ((d_b - dia_s).days, i)
            for i, b in enumerate(livres)
            if dia_s and _eh_deposito(b) and abs(b.valor - mov.valor) <= TOLERANCIA
            and (d_b := parse_data(b.data)) is not None and 0 <= (d_b - dia_s).days <= DIAS_DEPOSITO
            and not _comprovantes_conflitam(mov, b)
        ]
        if perto_dep:
            livres.pop(min(perto_dep)[1])
        else:
            sobras.append(mov)

    sobras = _casar_por_data(sobras, livres, 0, mesmo_tipo=False)
    sobras = _casar_por_data(sobras, livres, DIAS_TOLERANCIA, mesmo_tipo=False)
    sobras = _casar_deposito_dividido(sobras, livres)
    livres, sobras = casar_pela_soma(livres, sobras)
    sobras, livres = casar_pela_soma(sobras, livres)
    livres, sobras = casar_pela_soma_proxima(livres, sobras)
    sobras, livres = casar_pela_soma_proxima(sobras, livres)
    return sobras, livres


def _casar_por_data(movimentos_siga: list[_TSiga], livres: list[Any], dias: int, mesmo_tipo: bool) -> list[_TSiga]:
    """Casa por valor e data em até ``dias``, tira de ``livres`` o que casou e devolve o que sobrou."""
    sobras: list[_TSiga] = []
    for mov in movimentos_siga:
        dia, texto, deposito = parse_data(mov.data), _texto_do_mov(mov), _eh_deposito(mov)
        candidatos = []
        for i, b in enumerate(livres):
            if (abs(b.valor - mov.valor) > TOLERANCIA or (_eh_deposito(b) == deposito) != mesmo_tipo
                    or _comprovantes_conflitam(mov, b)):
                continue
            if b.data == mov.data:
                distancia = 0
            elif dia and (dia_b := parse_data(b.data)) and abs((dia_b - dia).days) <= dias:
                distancia = abs((dia_b - dia).days)
            else:
                continue
            candidatos.append((distancia, not textos_compativeis(texto, _texto_do_mov(b)), i))
        if candidatos:
            livres.pop(min(candidatos)[2])
        else:
            sobras.append(mov)
    return sobras


def _casar_deposito_dividido(sobras: list[_TSiga], livres: list[Any]) -> list[_TSiga]:
    """Casa o depósito que a casa lançou inteiro e o caixa eletrônico creditou em duas partes.

    Exige o mesmo comprovante numa das partes e, na outra, o mesmo dia, o mesmo depositante
    (CPF/CNPJ) e exatamente o valor que falta, sem outra opção.
    """
    restantes: list[_TSiga] = []
    for mov in sobras:
        docs = _docs_deposito(mov) if _eh_deposito(mov) else []
        solucoes = [
            (a, b) for a in livres
            if docs and _eh_deposito(a) and a.valor < mov.valor and _mesmo_comprovante(docs, _docs_deposito(a))
            for b in livres
            if b is not a and _eh_deposito(b) and b.data == a.data
            and set(_RE_DEPOSITANTE.findall(_texto_do_mov(a))) & set(_RE_DEPOSITANTE.findall(_texto_do_mov(b)))
            and abs(a.valor + b.valor - mov.valor) <= TOLERANCIA
        ]
        if len(solucoes) == 1:
            livres[:] = [x for x in livres if not any(x is s for s in solucoes[0])]
        else:
            restantes.append(mov)
    return restantes


def casar_pela_soma(agrupados: list[Any], detalhados: list[Any]) -> tuple[list[Any], list[Any]]:
    """Casa um movimento com a soma de vários do outro lado, do mesmo dia e do mesmo sentido."""
    restantes_det = list(detalhados)
    restantes_agr = []
    for agr in agrupados:
        grupo = [d for d in restantes_det if d.data == agr.data and (d.valor > 0) == (agr.valor > 0)]
        if len(grupo) >= 2 and abs(sum(d.valor for d in grupo) - agr.valor) <= TOLERANCIA:
            restantes_det = [d for d in restantes_det if not any(d is g for g in grupo)]
        else:
            restantes_agr.append(agr)
    return restantes_agr, restantes_det


def _palavras_chave(texto: str) -> list[str]:
    """Tokens alfabéticos representativos do favorecido/histórico (sem código nem termo bancário)."""
    sem_acento = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode("ascii").upper()
    limpo = re.sub(r"[^A-Z0-9]+", " ", sem_acento)
    vistas: list[str] = []
    for tok in limpo.split():
        if len(tok) < 3 or any(ch.isdigit() for ch in tok) or tok in _PALAVRAS_GENERICAS:
            continue
        if tok not in vistas:
            vistas.append(tok)
    return vistas


def _palavras_parecidas(a: str, b: str) -> bool:
    return a == b or (min(len(a), len(b)) >= 4 and (a.startswith(b) or b.startswith(a)))


def textos_compativeis(texto_a: str, texto_b: str) -> bool:
    """Confirma se os dois movimentos identificam o mesmo favorecido/operação."""
    a, b = _palavras_chave(texto_a), _palavras_chave(texto_b)
    if not a or not b:
        return False
    em_comum = [p for p in a if any(_palavras_parecidas(p, q) for q in b)]
    if len(a) >= 2 and len(b) >= 2:
        return len(em_comum) >= 2
    return len(em_comum) >= 1 and len(em_comum[0]) >= 4


def casar_pela_soma_proxima(agrupados: list[Any], detalhados: list[Any]) -> tuple[list[Any], list[Any]]:
    """Casa um movimento com 2+ parcelas do outro lado em até ``DIAS_TOLERANCIA`` dias.

    Exige mesmo sentido, janela de data próxima, favorecido/texto compatível e solução
    única (sem ambiguidade entre combinações diferentes somando o mesmo valor).
    """
    restantes_det = list(detalhados)
    restantes_agr = []
    for agr in agrupados:
        dia_agr = parse_data(agr.data)
        texto_agr = _texto_do_mov(agr)
        if not dia_agr or not texto_agr:
            restantes_agr.append(agr)
            continue
        candidatos = [
            d for d in restantes_det
            if (d.valor > 0) == (agr.valor > 0)
            and (dia_d := parse_data(d.data)) is not None
            and abs((dia_d - dia_agr).days) <= DIAS_TOLERANCIA
            and textos_compativeis(texto_agr, _texto_do_mov(d))
        ]
        if not (2 <= len(candidatos) <= _MAX_CANDIDATOS_SOMA):
            restantes_agr.append(agr)
            continue
        solucoes = [
            comb
            for k in range(2, min(len(candidatos), _MAX_PARCELAS_SOMA) + 1)
            for comb in combinations(candidatos, k)
            if abs(sum(d.valor for d in comb) - agr.valor) <= TOLERANCIA
        ]
        if len(solucoes) == 1:
            escolhidos = solucoes[0]
            restantes_det = [d for d in restantes_det if not any(d is e for e in escolhidos)]
        else:
            restantes_agr.append(agr)
    return restantes_agr, restantes_det
