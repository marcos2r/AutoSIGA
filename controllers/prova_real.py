"""
Prova real da conciliação: confere o saldo do SIGA com o do banco e aponta os
lançamentos do SIGA que não têm par no extrato.

Só lê e informa. Nada aqui lança, apaga ou corrige no SIGA: a diferença é mostrada
ao usuário, que decide o que fazer.
"""

import logging
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime
from itertools import combinations
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from controllers.baixa_contas_pagar import ResultadoPagamento
    from controllers.baixa_energia import ResultadoBaixa

CONFERE = "confere"
DIVERGE = "diverge"
NAO_CONFERIDO = "nao_conferido"

# Situação do extrato no fim do lote
CONCILIADO = "conciliado"
PENDENTE = "pendente"
CONTA_NAO_ENCONTRADA = "conta_nao_encontrada"
MES_FECHADO = "mes_fechado"
RECUSADO = "recusado"

TOLERANCIA = 0.01
# Lançamento manual com a data do dia útil seguinte ou anterior (fim de semana, feriado)
DIAS_TOLERANCIA = 3
# Depósito em espécie/ATM lançado na semana anterior e compensado após feriado/fim de semana
DIAS_DEPOSITO = 7

# Sinal de cada movimento do XLS de aplicação na conta 103 do SIGA
_SINAL_MOVIMENTO = {"APLICACAO": 1, "RESGATE": -1, "RENDIMENTO": 1}
_VAZIOS = ("", "-", "0,00", "0.00")
# PIX recebido na conta da DR: pagamento de Bíblias/hinários de uma casa de oração, lançado pela
# própria casa em outro módulo; só chega à Tesouraria no fechamento da casa
_RE_PIX_RECEBIDO = re.compile(r"RECEBIMENTO\s+PIX", re.IGNORECASE)
_RE_DEPOSITO = re.compile(r"\bDEP(?:[OÓ]SITO|\.)?\b", re.IGNORECASE)
_RE_DOC_DEPOSITO = re.compile(r"(?<!\d)\d{7,12}(?!\d)")
_MAX_PARCELAS_SOMA = 6
_MAX_CANDIDATOS_SOMA = 12
_PALAVRAS_GENERICAS = frozenset(
    "PAGAMENTO RECEBIMENTO LIQUIDACAO BOLETO PIX TED DOC DEB CRED DEBITO CREDITO "
    "AUTOMATICO CONVENIOS TRANSF TRANSFERENCIA ENTRE CONTAS DEPOSITO DINHEIRO CAIXA "
    "CHEQUE SAQUE TARIFA APLICACAO RESGATE RENDIMENTO FATURA CARTAO PARCELA PARC REF "
    "SICREDI SICOOB BANCO LTDA EIRELI EPP CIA DOS DAS COM POR PARA SEM DEL PELA PELO".split()
)


@dataclass
class MovimentoSiga:
    """Uma linha de movimento da grade da TES01701, com o valor já com sinal."""

    data: str
    valor: float
    historico: str = ""
    # Coluna "Lançto" da grade: o número que o usuário procura na TES01701 para excluir
    lote: str = ""


@dataclass(frozen=True)
class Duplicidade:
    """Lançamento do SIGA que repete outro já pareado com o banco: provável lançamento em dobro.

    Attributes:
        excluir: A cópia sem par no banco, que o usuário deve conferir e excluir no SIGA.
        original: O lançamento igual que já casou com o extrato e deve ficar.
    """

    excluir: MovimentoSiga
    original: MovimentoSiga


@dataclass
class MovimentoBanco:
    """Um movimento do extrato do banco, com o valor com sinal (saída negativa)."""

    data: str
    valor: float
    descricao: str = ""


@dataclass
class ResultadoSaldo:
    """Comparação do saldo final do banco com o do SIGA.

    Attributes:
        status: CONFERE, DIVERGE ou NAO_CONFERIDO.
        saldo_banco: Saldo final do extrato, ou None.
        saldo_siga: Saldo final da grade do SIGA, ou None.
        diferenca: SIGA menos banco (0.0 quando não conferido).
        motivo: Por que não foi conferido (vazio nos outros casos).
    """

    status: str
    saldo_banco: float | None = None
    saldo_siga: float | None = None
    diferenca: float = 0.0
    motivo: str = ""


@dataclass
class ResultadoExtrato:
    """O que aconteceu com um extrato do lote, para o painel e o relatório."""

    conta_id: str
    conta_siga: str
    localidade: str
    tipo: str
    situacao: str
    lancados: int = 0
    pendentes: int = 0
    saldo: ResultadoSaldo = field(default_factory=lambda: ResultadoSaldo(NAO_CONFERIDO))
    sobras: list[MovimentoSiga] | None = None
    baixas: list["ResultadoBaixa"] | None = None
    # Movimentos do banco sem lançamento no SIGA (None quando não dá para apontá-los)
    faltas: list[MovimentoBanco] | None = None
    periodo: str = ""
    # Boletos e PIX do extrato com provisão na Contas a Pagar (None quando não houve a etapa)
    baixas_cp: list["ResultadoPagamento"] | None = None
    # Avisos que não são erro (rendimento ou tarifa faltando), de controllers/avisos_extrato
    avisos: list[str] = field(default_factory=list)
    # Sobras que repetem um lançamento já pareado: o robô só aponta, quem exclui é o usuário
    duplicidades: list[Duplicidade] = field(default_factory=list)


def valor_br(texto: Any) -> float | None:
    """Converte "10.977,40" ou "-27,50" em float; "-" sozinho é zero.

    Returns:
        O valor, ou None se o texto não for um número.
    """
    limpo = str(texto if texto is not None else "").strip()
    if limpo in ("", "-"):
        return 0.0
    try:
        return float(limpo.replace(".", "").replace(",", "."))
    except ValueError:
        return None


def normalizar_linhas_siga(linhas: list[dict[str, Any]] | None) -> list[MovimentoSiga]:
    """Linhas da grade (texto) em movimentos com sinal: entrada positiva, saída negativa.

    Linhas sem valor em Entrada nem em Saída (ex.: "Saldo Anterior") ficam de fora.
    """
    movimentos = []
    for linha in linhas or []:
        entrada = str(linha.get("entrada", "")).strip()
        saida = str(linha.get("saida", "")).strip()
        texto, sinal = (entrada, 1) if entrada not in _VAZIOS else (saida, -1)
        if texto in _VAZIOS:
            continue
        valor = valor_br(texto)
        if valor is None:
            logging.error(f"Erro ao converter valor numérico do SIGA: {texto}")
            continue
        # abs() evita sinal duplo caso o SIGA já traga o "-" na coluna Saída
        movimentos.append(MovimentoSiga(str(linha.get("data", "")).strip(), sinal * abs(valor),
                                        str(linha.get("historico", "")).strip(), str(linha.get("lote", "")).strip()))
    return movimentos


def conferir_saldo(saldo_banco: float | None, saldo_siga: float | None,
                   tolerancia: float = TOLERANCIA) -> ResultadoSaldo:
    """Compara os saldos finais do banco e do SIGA, com tolerância de 1 centavo."""
    if saldo_banco is None:
        return ResultadoSaldo(NAO_CONFERIDO, None, saldo_siga, motivo="o extrato não traz o saldo")
    if saldo_siga is None:
        return ResultadoSaldo(NAO_CONFERIDO, saldo_banco, None, motivo="saldo do SIGA ilegível")
    diferenca = round(saldo_siga - saldo_banco, 2)
    status = CONFERE if abs(diferenca) <= tolerancia else DIVERGE
    return ResultadoSaldo(status, saldo_banco, saldo_siga, diferenca if status == DIVERGE else 0.0)


def nao_conferido(motivo: str, saldo_banco: float | None = None) -> ResultadoSaldo:
    """Saldo deixado sem conferência, com o motivo para o usuário."""
    return ResultadoSaldo(NAO_CONFERIDO, saldo_banco, motivo=motivo)


def movimentos_do_banco(dados: dict[str, Any]) -> list[tuple[str, float, str]] | None:
    """Movimentos do extrato como (data, valor com sinal, descrição), na visão da conta do SIGA.

    OFX: todas as transações. XLS de aplicação: aplicações, resgates e rendimentos
    (`movimentos`), porque `transacoes` só tem os rendimentos.

    Returns:
        A lista, ou None se o extrato não tiver os movimentos completos.
    """
    if dados.get("movimentos_completos") is False:
        return None
    if dados.get("tipo_extrato") == "APLICACAO":
        movimentos = dados.get("movimentos")
        if movimentos is None:
            return None
        return [(m["data"], _SINAL_MOVIMENTO.get(m.get("tipo", ""), 1) * abs(m["valor"]), m.get("tipo", ""))
                for m in movimentos]
    return [(t.get("data", ""), t.get("valor", 0.0), t.get("descricao", "")) for t in dados.get("transacoes", [])]


def sobras_no_siga(movimentos_banco: list[tuple[Any, ...]],
                   linhas_siga: list[dict[str, Any]] | None) -> list[MovimentoSiga]:
    """Lançamentos do SIGA sem par no extrato (duplicado, valor errado, estorno esquecido)."""
    return parear(movimentos_banco, linhas_siga)[0]


def parear(movimentos_banco: list[tuple[Any, ...]],
           linhas_siga: list[dict[str, Any]] | None) -> tuple[list[MovimentoSiga], list[MovimentoBanco]]:
    """Pareia o SIGA com o banco e devolve o que sobrou de cada lado.

    O pareamento é um para um, por valor: primeiro na mesma data e, numa segunda
    passada, com até `DIAS_TOLERANCIA` dias de diferença (lançamento manual com a data do
    dia útil seguinte ou anterior). Dois lançamentos iguais no SIGA para um só no banco
    deixam uma sobra. Por último, o que sobrou casa pela soma do dia (`casar_pela_soma`).

    Returns:
        tuple: (lançamentos do SIGA sem par no banco, movimentos do banco sem lançamento no SIGA).
    """
    livres = [MovimentoBanco(*mov) for mov in movimentos_banco]
    pendentes = []
    for mov in normalizar_linhas_siga(linhas_siga):
        par = next((i for i, b in enumerate(livres)
                    if b.data == mov.data and abs(b.valor - mov.valor) <= TOLERANCIA), None)
        if par is None:
            pendentes.append(mov)
        else:
            livres.pop(par)

    sobras = []
    for mov in pendentes:
        dia = _data(mov.data)
        perto = [(abs((d - dia).days), i) for i, b in enumerate(livres)
                 if dia and (d := _data(b.data)) and abs((d - dia).days) <= DIAS_TOLERANCIA
                 and abs(b.valor - mov.valor) <= TOLERANCIA]
        if perto:
            livres.pop(min(perto)[1])
        else:
            sobras.append(mov)
    sobras, livres = _parear_depositos(sobras, livres)
    # Um lado agrupado e o outro detalhado (o Sicredi soma os resgates do dia numa linha só
    # no extrato da aplicação, e o SIGA tem um lançamento por aviso): casa pela soma do dia.
    livres, sobras = casar_pela_soma(livres, sobras)
    sobras, livres = casar_pela_soma(sobras, livres)
    # Pagamento único lançado no SIGA e fracionado pelo banco em dias próximos (ou inverso)
    livres, sobras = casar_pela_soma_proxima(livres, sobras)
    sobras, livres = casar_pela_soma_proxima(sobras, livres)
    return sobras, livres


def casar_pela_soma(agrupados: list[Any], detalhados: list[Any]) -> tuple[list[Any], list[Any]]:
    """Casa um movimento com a soma de vários do outro lado, do mesmo dia e do mesmo sentido.

    Roda só sobre o que ficou sem par um para um. Usa todos os detalhados do dia e sentido
    (sem buscar subconjuntos), para não casar por coincidência; precisa de pelo menos dois.

    Args:
        agrupados: Movimentos que podem ser o total de um dia (objetos com `data` e `valor`).
        detalhados: Movimentos do outro lado que podem compor esse total.

    Returns:
        tuple: (agrupados que não casaram, detalhados que não casaram).
    """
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


def _textos_compativeis(texto_a: str, texto_b: str) -> bool:
    """Confirma se os dois movimentos identificam o mesmo favorecido/operação."""
    a, b = _palavras_chave(texto_a), _palavras_chave(texto_b)
    if not a or not b:
        return False
    em_comum = [p for p in a if any(_palavras_parecidas(p, q) for q in b)]
    if len(a) >= 2 and len(b) >= 2:
        return len(em_comum) >= 2
    return len(em_comum) >= 1 and len(em_comum[0]) >= 4


def _texto_do_mov(mov: Any) -> str:
    return str(getattr(mov, "historico", "") or getattr(mov, "descricao", "") or "")


def casar_pela_soma_proxima(agrupados: list[Any], detalhados: list[Any]) -> tuple[list[Any], list[Any]]:
    """Casa um movimento com 2+ parcelas do outro lado em até `DIAS_TOLERANCIA` dias.

    Exige mesmo sentido, janela de data próxima, favorecido/texto compatível e solução
    única (sem ambiguidade entre combinações diferentes somando o mesmo valor).
    """
    restantes_det = list(detalhados)
    restantes_agr = []
    for agr in agrupados:
        dia_agr = _data(agr.data)
        texto_agr = _texto_do_mov(agr)
        if not dia_agr or not texto_agr:
            restantes_agr.append(agr)
            continue
        candidatos = [
            d for d in restantes_det
            if (d.valor > 0) == (agr.valor > 0)
            and (dia_d := _data(d.data)) is not None
            and abs((dia_d - dia_agr).days) <= DIAS_TOLERANCIA
            and _textos_compativeis(texto_agr, _texto_do_mov(d))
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


def duplicidades(sobras: list[MovimentoSiga] | None,
                 linhas_siga: list[dict[str, Any]] | None) -> list[Duplicidade]:
    """Das sobras do SIGA, as que repetem um lançamento que já tem par no banco.

    O pareamento com o banco é um para um, então uma sobra com um "gêmeo" pareado (mesmo
    valor, data até `DIAS_TOLERANCIA` dias e histórico igual ou contido no outro) quer dizer
    que o SIGA tem mais cópias do que o banco mostra. Duas tarifas iguais no mesmo dia que
    também estão duas vezes no banco não viram sobra e não aparecem aqui. Sobra sem gêmeo
    (valor errado, estorno esquecido) continua só como sobra.

    Args:
        sobras: Lançamentos do SIGA sem par no banco (de `parear`).
        linhas_siga: A grade inteira da TES01701 de onde as sobras saíram.

    Returns:
        list[Duplicidade]: Uma por sobra com gêmeo, na ordem das sobras.
    """
    if not sobras:
        return []
    pareados = normalizar_linhas_siga(linhas_siga)
    for s in sobras:
        if s in pareados:
            pareados.remove(s)  # tira a própria sobra; o que fica teve par no banco
    achadas = []
    for s in sobras:
        dia = _data(s.data)
        gemeos = [(abs((d - dia).days), m) for m in pareados
                  if dia and (d := _data(m.data)) and abs((d - dia).days) <= DIAS_TOLERANCIA
                  and abs(m.valor - s.valor) <= TOLERANCIA and _historico_parecido(m.historico, s.historico)]
        if gemeos:
            achadas.append(Duplicidade(s, min(gemeos, key=lambda g: g[0])[1]))
    return achadas


def _historico_parecido(a: str, b: str) -> bool:
    """Históricos iguais sem diferença de caixa e espaços, ou um contido no outro (vazio casa com tudo)."""
    x, y = " ".join(a.split()).casefold(), " ".join(b.split()).casefold()
    return not x or not y or x in y or y in x


def _data(texto: str) -> datetime | None:
    try:
        return datetime.strptime(str(texto).strip(), "%d/%m/%Y")
    except ValueError:
        return None


def moeda(valor: float | None) -> str:
    """Valor no formato do SIGA ("R$ 1.234,56"); "—" quando ausente."""
    if valor is None:
        return "—"
    texto = f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {texto}"


def eh_da_dr(localidade: str) -> bool:
    """Localidade de uma Distribuidora Regional ("DR - DOURADOS")."""
    return localidade.strip().upper().startswith("DR ")


def pix_das_casas(localidade: str, faltas: list[MovimentoBanco] | None) -> list[MovimentoBanco]:
    """PIX recebidos na conta da DR sem lançamento no SIGA: aguardam o fechamento das casas.

    Não é falta de conciliação: cada casa de oração lança o pagamento de Bíblias/hinários no
    próprio módulo, e o lançamento só aparece na Tesouraria quando a casa faz o fechamento.
    """
    if not faltas or not eh_da_dr(localidade):
        return []
    return [f for f in faltas if f.valor > 0 and _RE_PIX_RECEBIDO.search(f.descricao)]


def resumo_resultado(r: ResultadoExtrato) -> tuple[str, str]:
    """Nível ("ok", "alerta" ou "neutro") e a frase do resultado, com ícone e texto.

    O nível só escolhe a cor; a frase sozinha já diz o estado.
    """
    if r.situacao == CONTA_NAO_ENCONTRADA:
        return "alerta", "⛔ Conta não encontrada no SIGA: nada lançado"
    if r.situacao == MES_FECHADO:
        return "neutro", f"— Mês fechado no SIGA: {r.pendentes} item(ns) pendente(s)"
    if r.situacao == RECUSADO:
        return "neutro", f"— Lançamento não autorizado por você: {r.pendentes} item(ns) pendente(s)"
    pendentes = f" · {r.pendentes} item(ns) pendente(s)" if r.pendentes else ""
    if r.saldo.status == CONFERE:
        return ("alerta" if r.pendentes else "ok"), f"✔ Saldo confere ({moeda(r.saldo.saldo_siga)}){pendentes}"
    if r.saldo.status == DIVERGE:
        casas = sum(f.valor for f in pix_das_casas(r.localidade, r.faltas))
        if casas and abs(r.saldo.diferenca + casas) <= TOLERANCIA:
            return "neutro", (f"— Saldo confere, exceto {moeda(casas)} de PIX das casas de oração "
                              f"aguardando o fechamento{pendentes}")
        sobras = f" · {len(r.sobras)} no SIGA sem par no banco" if r.sobras else ""
        if casas:
            sobras += f" · {moeda(casas)} de PIX das casas aguardando o fechamento"
        if r.duplicidades:
            sobras += f" ({len(r.duplicidades)} provável(is) duplicidade(s))"
        return "alerta", (f"⚠ Diferença de {moeda(r.saldo.diferenca)} (SIGA {moeda(r.saldo.saldo_siga)} × "
                          f"banco {moeda(r.saldo.saldo_banco)}){sobras}{pendentes}")
    return ("alerta" if r.pendentes else "neutro"), f"— Não conferido: {r.saldo.motivo}{pendentes}"


def _eh_deposito(mov: Any) -> bool:
    return mov.valor > 0 and bool(_RE_DEPOSITO.search(_texto_do_mov(mov)))


def _docs_deposito(mov: Any) -> list[str]:
    return _RE_DOC_DEPOSITO.findall(_texto_do_mov(mov))


def _mesmo_comprovante(docs_a: list[str], docs_b: list[str]) -> bool:
    return any(abs(len(a) - len(b)) <= 2 and (a == b or a.startswith(b) or b.startswith(a))
               for a in docs_a for b in docs_b)


def _parear_depositos(
    sobras: list[MovimentoSiga], livres: list[MovimentoBanco]
) -> tuple[list[MovimentoSiga], list[MovimentoBanco]]:
    """Pareia depósitos com data distante pelo nº do comprovante e, sem conflito, até `DIAS_DEPOSITO`."""
    restantes: list[MovimentoSiga] = []
    for mov in sobras:
        docs_s = _docs_deposito(mov) if _eh_deposito(mov) else []
        dia_s = _data(mov.data)
        cands = [
            (abs((d_b - dia_s).days) if dia_s and (d_b := _data(b.data)) else 0, i)
            for i, b in enumerate(livres)
            if docs_s and _eh_deposito(b) and abs(b.valor - mov.valor) <= TOLERANCIA
            and _mesmo_comprovante(docs_s, _docs_deposito(b))
        ]
        livres.pop(min(cands)[1]) if cands else restantes.append(mov)

    sobras_finais: list[MovimentoSiga] = []
    for mov in restantes:
        dia_s = _data(mov.data) if _eh_deposito(mov) else None
        docs_s = _docs_deposito(mov)
        cands = [
            ((d_b - dia_s).days, i)
            for i, b in enumerate(livres)
            if dia_s and _eh_deposito(b) and abs(b.valor - mov.valor) <= TOLERANCIA
            and (d_b := _data(b.data)) is not None and 0 <= (d_b - dia_s).days <= DIAS_DEPOSITO
            and not (docs_s and (docs_b := _docs_deposito(b)) and not _mesmo_comprovante(docs_s, docs_b))
        ]
        livres.pop(min(cands)[1]) if cands else sobras_finais.append(mov)
    return sobras_finais, livres
