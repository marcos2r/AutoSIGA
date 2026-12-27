"""
Relatório do lote em Excel: o que fazer, a prova real de cada conta e o detalhe de cada etapa.

Só escreve o que os outros controllers já decidiram; as regras ficam em `acoes_relatorio`
(ações e pares prováveis), `prova_real`, `diferenca_extrato` e `conciliacao_bancaria`.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import openpyxl

from controllers import baixa_contas_pagar as cp
from controllers import baixa_energia as energia
from controllers.acoes_relatorio import PlanoDeAcoes, montar_plano, nome_conta
from controllers.conciliacao_bancaria import escrever_aba as escrever_conciliacao
from controllers.conciliacao_bancaria import montar as montar_conciliacao
from controllers.diferenca_extrato import contar_baixas_efetuadas, itens_da_diferenca, tipo_legivel
from controllers.duracao import formatar_duracao
from controllers.excel_estilo import (
    COR_HEADER,
    FONTE_HEADER,
    FONTE_NEGRITO,
    FONTE_NORMAL,
    FONTE_TITULO,
    MOEDA,
    cabecalho,
    finalizar,
    pintar,
    tabela,
)
from controllers.prova_real import (
    CONFERE,
    DIVERGE,
    NAO_CONFERIDO,
    ResultadoExtrato,
    moeda,
    resumo_resultado,
)
from controllers.provisoes_vencidas import escrever_aba as escrever_provisoes_vencidas

_SITUACAO_BAIXA = {
    cp.BAIXADA: ("Baixado agora", "ok"),
    cp.JA_BAIXADA: ("Já estava pago", "ok"),
    cp.JA_LANCADA: ("Já lançado no SIGA", "ok"),
    energia.ESTORNADO: ("Estornado", "neutro"),
}


def nome_do_arquivo(telemetria: dict[str, Any], agora: datetime | None = None) -> str:
    """Nome sugerido com o mês dos extratos e a hora, para um relatório não substituir o outro.

    Ex.: "Relatorio_AutoSIGA_2026-12_gerado_2026-12-26_15h28.xlsx".
    """
    meses = sorted({f"{r.periodo[-4:]}-{r.periodo[-7:-5]}" for r in telemetria.get("extratos") or [] if r.periodo})
    periodo = f"_{meses[0]}" if meses else ""
    if len(meses) > 1:
        periodo += f"_a_{meses[-1]}"
    return f"Relatorio_AutoSIGA{periodo}_gerado_{agora or datetime.now():%Y-%m-%d_%Hh%M}.xlsx"


def transacoes_com_par(resultados: list[ResultadoExtrato] | None) -> tuple[int, int]:
    """(movimentos do banco com lançamento no SIGA, total) nas contas em que a prova real os apontou."""
    conferidos = [r for r in resultados or [] if r.faltas is not None]
    total = sum(r.itens_banco for r in conferidos)
    return total - sum(len(r.faltas or []) for r in conferidos), total


def gerar(telemetria: dict[str, Any], filepath: str) -> None:
    """Grava a planilha do lote.

    Args:
        telemetria: Contadores do lote e, nos extratos, `extratos` (ResultadoExtrato), provisões
            vencidas e tempos por etapa.
        filepath: Caminho do .xlsx.

    Raises:
        OSError: Pasta sem permissão ou arquivo aberto no Excel.
    """
    wb = openpyxl.Workbook()
    resultados = telemetria.get("extratos") or []
    plano = montar_plano(resultados, telemetria.get("provisoes_vencidas") or [],
                         telemetria.get("reavisos_energia") or [])
    _aba_resumo(wb.active, telemetria, resultados, plano)
    if resultados:
        _aba_acoes(wb, plano)
        _aba_prova_real(wb, resultados, plano)
        _abas_dos_itens(wb, resultados, plano)
        _abas_das_baixas(wb, resultados)
        conciliacoes = [c for c in map(montar_conciliacao, resultados) if c is not None]
        if conciliacoes:
            escrever_conciliacao(wb, conciliacoes, COR_HEADER, FONTE_HEADER, FONTE_NORMAL)
    if telemetria.get("provisoes_vencidas_locais"):
        escrever_provisoes_vencidas(wb, telemetria.get("provisoes_vencidas", []), COR_HEADER, FONTE_HEADER,
                                    FONTE_NORMAL)
    if telemetria.get("tempos"):
        tabela(wb, "Tempos por Etapa", ["Etapa", "Vezes", "Total", "Média"],
               [(etapa, vezes, formatar_duracao(total), formatar_duracao(total / vezes) if vezes else None)
                for etapa, vezes, total in telemetria["tempos"]])
    for ws in wb.worksheets:
        # O resumo e o FOR.TES.02 têm vários blocos: filtro só serve em tabela única
        finalizar(ws, filtro=ws.title not in ("Resumo do Lote", "Conciliação FOR.TES.02"))
    wb.save(filepath)


def _aba_resumo(ws: Any, telemetria: dict[str, Any], resultados: list[ResultadoExtrato], plano: PlanoDeAcoes) -> None:
    """Números do lote e, abaixo, quantas ações de cada tipo ficaram para a pessoa."""
    ws.title = "Resumo do Lote"
    ws["A1"] = "AutoSIGA - Relatório do Lote"
    ws["A1"].font = FONTE_TITULO
    ws.row_dimensions[1].height = 30
    cabecalho(ws, 3, ["Métrica", "Valor"])
    if telemetria.get("tipo_lote") == "energia":
        metricas: list[tuple[str, Any, bool]] = [
            ("Faturas no Lote", telemetria.get("total_contas", 0), False),
            ("Faturas Importadas", telemetria.get("injecoes", 0), False),
            ("Faturas Pendentes", telemetria.get("pendentes", 0), False),
            ("Valor das Faturas Importadas", telemetria.get("volume_financeiro", 0.0), True),
        ]
    else:
        com_par, total = transacoes_com_par(resultados)
        status = [r.saldo.status for r in resultados]
        metricas = [
            ("Extratos Processados", telemetria.get("total_contas", 0), False),
            ("Contas em que o Saldo Confere", status.count(CONFERE), False),
            ("Contas com Diferença", status.count(DIVERGE), False),
            ("Contas sem Conferência do Saldo", status.count(NAO_CONFERIDO), False),
            ("Movimentos do Banco com Par no SIGA", f"{com_par} de {total}", False),
            ("Movimentos do Banco sem Lançamento no SIGA", sum(len(r.faltas or []) for r in resultados), False),
            ("Lançamentos do SIGA sem Par no Banco", sum(len(r.sobras or []) for r in resultados), False),
            ("Lançamentos Feitos pelo Robô", telemetria.get("injecoes", 0), False),
            ("Baixas de Pagamento Efetuadas", contar_baixas_efetuadas(resultados), False),
            ("Entradas mais Saídas nos Extratos", round(telemetria.get("volume_financeiro", 0.0), 2), True),
        ]
    linha = 3
    for rotulo, valor, em_reais in metricas:
        linha += 1
        ws.cell(row=linha, column=1, value=rotulo).font = FONTE_NORMAL
        cell = ws.cell(row=linha, column=2, value=valor)
        cell.font = FONTE_NEGRITO
        cell.alignment = openpyxl.styles.Alignment(horizontal="right")
        if em_reais:
            cell.number_format = MOEDA
    if not plano.acoes:
        return
    linha += 2
    cabecalho(ws, linha, ["O que Ficou para Fazer", "Quantidade", "Valor"])
    for rotulo in dict.fromkeys(a.acao for a in plano.acoes):  # na ordem da aba "O que Fazer"
        do_tipo = [a for a in plano.acoes if a.acao == rotulo]
        linha += 1
        ws.cell(row=linha, column=1, value=rotulo).font = FONTE_NORMAL
        ws.cell(row=linha, column=2, value=len(do_tipo)).font = FONTE_NEGRITO
        cell = ws.cell(row=linha, column=3, value=round(sum(abs(a.valor or 0.0) for a in do_tipo), 2))
        cell.font, cell.number_format = FONTE_NEGRITO, MOEDA


def _aba_acoes(wb: Any, plano: PlanoDeAcoes) -> None:
    linhas: list[tuple[Any, ...]] = [
        (i, a.acao, a.conta, a.data, a.descricao, a.valor, a.detalhe, a.localidade, None)
        for i, a in enumerate(plano.acoes, start=1)]
    if not linhas:
        linhas = [(None, "Nada a fazer: todas as contas conferem", *[None] * 7)]
    tabela(wb, "O que Fazer", ["Nº", "O que Fazer", "Conta SIGA", "Data", "Descrição", "Valor", "Por quê",
                               "Localidade", "Feito?"], linhas, moedas=(6,))


def _aba_prova_real(wb: Any, resultados: list[ResultadoExtrato], plano: PlanoDeAcoes) -> None:
    """Uma linha por conta: saldos, diferença, itens de cada lado e o resultado."""
    ws = tabela(wb, "Prova Real", [
        "Localidade", "Conta SIGA", "Conta Bancária", "Saldo Banco", "Saldo SIGA", "Diferença", "Lançados pelo Robô",
        "Não Gravados pelo Robô", "Resultado", "Tipo", "Período", "Itens no Banco", "Itens no SIGA", "Sem Lançamento no SIGA",
        "Sem Par no Banco", "Diferença após Excluir Repetidos", "Avisos"], [
        (r.localidade, r.conta_siga, r.conta_id, r.saldo.saldo_banco, r.saldo.saldo_siga,
         r.saldo.diferenca if r.saldo.status == DIVERGE else None, r.lancados, r.pendentes, resumo_resultado(r)[1],
         tipo_legivel(r.tipo), r.periodo, r.itens_banco, len(r.movimentos_siga),
         None if r.faltas is None else len(r.faltas), None if r.sobras is None else len(r.sobras),
         plano.diferenca_apos_exclusoes(r), " ".join(r.avisos) or None) for r in resultados], moedas=(4, 5, 6, 16))
    for i, r in enumerate(resultados, start=2):
        pintar(ws.cell(row=i, column=9), resumo_resultado(r)[0])


def _abas_dos_itens(wb: Any, resultados: list[ResultadoExtrato], plano: PlanoDeAcoes) -> None:
    """De onde vem cada diferença: os itens sem par, os pares prováveis e os repetidos a excluir."""
    itens = [(r.localidade, r.conta_siga, *item) for r in resultados for item in itens_da_diferenca(r)]
    if itens:
        tabela(wb, "Itens sem Par", ["Localidade", "Conta SIGA", "Data", "Histórico / Descrição", "Valor", "Origem",
                                     "Efeito na Diferença"], itens, moedas=(5, 7))
    if plano.pares:
        tabela(wb, "Pares Prováveis", [
            "Conta no SIGA", "Data no SIGA", "Lançto", "Histórico no SIGA", "Valor no SIGA", "Conta no Banco",
            "Data no Banco", "Descrição no Banco", "Valor no Banco", "Por que Parece o Mesmo"], [
            (nome_conta(p.extrato_siga), p.siga.data, p.siga.lote, p.siga.historico, p.siga.valor,
             nome_conta(p.extrato_banco), p.banco.data, p.banco.descricao, p.banco.valor, p.motivo)
            for p in plano.pares], moedas=(5, 9))
    if plano.repetidos:
        tabela(wb, "Excluir no SIGA", ["Lançto a Excluir", "Data", "Histórico", "Valor", "Lançto que Fica",
                                       "Data do que Fica", "Transferência a Excluir", "Transferência que Fica",
                                       "Contas Afetadas", "Localidade"], [
            (x.excluir.lote, x.excluir.data, x.excluir.historico, abs(x.excluir.valor), x.original.lote,
             x.original.data, x.rota_excluir or None, x.rota_original or None,
             ", ".join(nome_conta(r) for r, _ in x.contas), x.contas[0][0].localidade)
            for x in plano.repetidos], moedas=(4,))


def _abas_das_baixas(wb: Any, resultados: list[ResultadoExtrato]) -> None:
    pagamentos: list[tuple[Any, ...]] = []
    for r in resultados:
        for b in r.baixas_cp or []:
            pg = b.decisao.pagamento
            base = f"{pg.data} · {moeda(pg.valor)} · {pg.nome} · "
            pagamentos.append((r.localidade, r.conta_siga, pg.data, pg.valor, pg.nome, pg.documento,
                               ", ".join(p.numero for p in b.decisao.parcelas), _situacao(b.situacao)[0],
                               cp.resumo_resultado(b)[1].replace(base, "", 1)))
            if b.situacao == cp.JA_LANCADA:
                continue
            # Uma linha por compra do cartão a provisionar ou por nota a corrigir
            origem = f"compra da fatura do cartão de {pg.data}: " if pg.tipo == cp.CARTAO else ""
            pagamentos += [(r.localidade, r.conta_siga, data, valor, nome, "", "", "Detalhe do pagamento acima",
                            f"{origem}{motivo}") for data, nome, valor, motivo in b.decisao.pendencias]
    if pagamentos:
        _pintar_situacoes(tabela(wb, "Baixas de Boletos e PIX", [
            "Localidade", "Conta SIGA", "Data do Pagamento", "Valor", "Beneficiário", "CNPJ/CPF", "Provisões",
            "Situação", "Resultado"], pagamentos, moedas=(4,)), 8)

    debitos = []
    for r in resultados:
        for e in r.baixas or []:
            d = e.decisao
            fatura = d.provisao.numero if d.provisao else (d.fatura.numero if d.fatura else "")
            base = f"{d.debito.data} · {moeda(d.debito.valor)} · "
            debitos.append((r.localidade, r.conta_siga, d.debito.data, d.debito.valor, d.debito.codigo,
                            d.fatura.uc if d.fatura else "", fatura, _situacao(e.situacao)[0],
                            energia.resumo_baixa(e)[1].replace(base, "", 1), d.debito.descricao))
    if debitos:
        _pintar_situacoes(tabela(wb, "Baixas de Energia", [
            "Localidade", "Conta SIGA", "Data do Débito", "Valor", "Código de Débito", "UC", "Fatura", "Situação",
            "Resultado", "Descrição no Extrato"], debitos, moedas=(4,)), 8)


def _situacao(situacao: str) -> tuple[str, str]:
    """Rótulo para filtrar e o nível da cor; o que não foi resolvido é pendente."""
    return _SITUACAO_BAIXA.get(situacao, ("Pendente", "alerta"))


def _pintar_situacoes(ws: Any, coluna: int) -> None:
    niveis = dict(_SITUACAO_BAIXA.values()) | {"Pendente": "alerta"}
    for i in range(2, ws.max_row + 1):
        cell = ws.cell(row=i, column=coluna)
        pintar(cell, niveis.get(cell.value, "neutro"))
