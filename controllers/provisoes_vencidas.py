"""
Provisões vencidas e não baixadas na Contas a Pagar (TES01501), para a conciliação da conta 2000.

O saldo da conta de fornecedores é a soma do que foi provisionado e ainda não foi pago. Ao fim de
cada localidade do lote, o robô lê a grade (já com as baixas do lote feitas) e lista as parcelas
vencidas até a data final do extrato que não estão Pagas: Lançado, Aprovado e Pago Parcialmente
(este pelo que falta pagar).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from controllers.prova_real import moeda, valor_br

MESES_ATRAS = 4  # janela de vencimento lida, contando o mês da data final; maior deixa a leitura lenta
_CABECALHO = ["Localidade", "Vencimento", "Dias em Atraso", "Nº Doc.", "Fornecedor", "Vlr. Parcela",
              "Vlr. Pago", "Vlr. a Pagar", "Status"]


@dataclass(frozen=True)
class ProvisaoVencida:
    """Parcela vencida e não paga (inteira ou em parte) de uma localidade."""

    localidade: str
    vencimento: str
    numero: str
    fornecedor: str
    valor: float
    pago: float
    status: str
    dias_atraso: int

    @property
    def a_pagar(self) -> float:
        return round(self.valor - self.pago, 2)


def _data(texto: str) -> datetime | None:
    try:
        return datetime.strptime(texto.strip()[:10], "%d/%m/%Y")
    except (ValueError, AttributeError):
        return None


def periodo_de_leitura(ate: str) -> tuple[str, str] | None:
    """Vencimentos a ler na TES01501: do dia 1º de `MESES_ATRAS` meses (contando o mês de `ate`) até `ate`.

    Ex.: ate = 31/10/2026 lê de 01/07/2026 a 31/10/2026 (julho, agosto, setembro e outubro).
    """
    fim = _data(ate)
    if fim is None:
        return None
    ano, mes = divmod(fim.year * 12 + fim.month - 1 - (MESES_ATRAS - 1), 12)
    return f"01/{mes + 1:02d}/{ano}", fim.strftime("%d/%m/%Y")


def provisoes_vencidas(linhas: list[dict[str, Any]] | None, localidade: str, ate: str) -> list[ProvisaoVencida]:
    """Parcelas da grade com vencimento até `ate` que ainda têm valor a pagar.

    Args:
        linhas: Linhas lidas da grade (vencimento, numero, fornecedor, valor, pago, status).
        localidade: Nome da localidade, para o relatório.
        ate: Data de referência ("dd/mm/aaaa"), a data final do extrato.

    Returns:
        list[ProvisaoVencida]: Da mais antiga para a mais recente.
    """
    limite = _data(ate)
    if limite is None:
        return []
    itens = []
    for linha in linhas or []:
        status = " ".join(str(linha.get("status", "")).split())
        vencimento = _data(str(linha.get("vencimento", "")))
        valor = valor_br(linha.get("valor"))
        pago = valor_br(linha.get("pago")) or 0.0
        if vencimento is None or valor is None or vencimento > limite or status.upper() == "PAGO":
            continue
        if valor - pago <= 0.009:
            continue
        itens.append(ProvisaoVencida(localidade, vencimento.strftime("%d/%m/%Y"), str(linha.get("numero", "")).strip(),
                                     str(linha.get("fornecedor", "")).strip(), round(valor, 2), round(pago, 2),
                                     status, (limite - vencimento).days))
    return sorted(itens, key=lambda p: (_data(p.vencimento) or limite, p.fornecedor))


def linhas_do_painel(itens: list[ProvisaoVencida], localidades: list[str],
                     falhas: dict[str, str] | None = None) -> list[tuple[str, str]]:
    """Resumo por localidade para o painel final: quantas, quanto e a mais antiga."""
    linhas: list[tuple[str, str]] = []
    for loc in localidades:
        if falhas and loc in falhas:
            linhas.append(("alerta", f"⚠️ {loc}: não consegui ler a Contas a Pagar ({falhas[loc]})."))
            continue
        da_loc = [p for p in itens if p.localidade == loc]
        if not da_loc:
            linhas.append(("ok", f"✅ {loc}: nenhuma provisão vencida sem baixa."))
            continue
        total = sum(p.a_pagar for p in da_loc)
        antiga = da_loc[0]
        linhas.append(("alerta", f"📌 {loc}: {len(da_loc)} provisão(ões) vencida(s) sem baixa · {moeda(total)}"
                                 f" · mais antiga {antiga.vencimento} ({antiga.fornecedor})"))
    return linhas


def escrever_aba(wb: Any, itens: list[ProvisaoVencida], cor_header: Any, fonte_header: Any, fonte_normal: Any) -> Any:
    """Aba "Provisões Vencidas": uma linha por parcela, com o total a pagar no fim."""
    ws = wb.create_sheet(title="Provisões Vencidas")
    for col, texto in enumerate(_CABECALHO, start=1):
        cell = ws.cell(row=1, column=col, value=texto)
        cell.fill, cell.font = cor_header, fonte_header
    linha = 2
    for p in itens:
        valores = [p.localidade, p.vencimento, p.dias_atraso, p.numero, p.fornecedor, p.valor, p.pago, p.a_pagar,
                   p.status]
        for col, valor in enumerate(valores, start=1):
            cell = ws.cell(row=linha, column=col, value=valor)
            cell.font = fonte_normal
            if col in (6, 7, 8):
                cell.number_format = 'R$ #,##0.00'
        linha += 1
    if itens:
        from openpyxl.styles import Font
        negrito = Font(name="Segoe UI", size=10, bold=True)
        ws.cell(row=linha, column=7, value="Total").font = negrito
        total = ws.cell(row=linha, column=8, value=round(sum(p.a_pagar for p in itens), 2))
        total.font, total.number_format = negrito, 'R$ #,##0.00'
    return ws
