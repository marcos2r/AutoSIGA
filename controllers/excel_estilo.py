"""Aparência comum das abas do relatório em Excel: tabela, datas de verdade, filtro e larguras."""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from datetime import datetime
from math import ceil
from typing import Any

from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

MOEDA = 'R$ #,##0.00;[Red]-R$ #,##0.00'
COR_HEADER = PatternFill(start_color="438EB9", end_color="438EB9", fill_type="solid")
FONTE_TITULO = Font(name="Segoe UI", size=16, bold=True, color="438EB9")
FONTE_HEADER = Font(name="Segoe UI", size=11, bold=True, color="FFFFFF")
FONTE_NORMAL = Font(name="Segoe UI", size=10)
FONTE_NEGRITO = Font(name="Segoe UI", size=10, bold=True)
# Mesmas cores de aviso do painel; o texto da célula sozinho já diz o estado
_NIVEIS = {
    "ok": ("DFF0D8", "3C763D"),
    "alerta": ("F2DEDE", "A94442"),
    "neutro": ("F5F5F5", "555555"),
}
_LARGURA_MINIMA, _LARGURA_MAXIMA = 8, 60
# A largura do Excel é em dígitos da fonte padrão; letra maiúscula em Segoe UI ocupa mais
_FATOR_FONTE = 1.2
_ALTURA_LINHA = 15
_RE_DATA = re.compile(r"\d{2}/\d{2}/\d{4}")


def cabecalho(ws: Any, linha: int, textos: Sequence[str]) -> None:
    """Escreve uma linha de cabeçalho a partir da coluna A."""
    for col, texto in enumerate(textos, start=1):
        cell = ws.cell(row=linha, column=col, value=texto)
        cell.fill, cell.font = COR_HEADER, FONTE_HEADER


def tabela(wb: Any, titulo: str, colunas: Sequence[str], linhas: Iterable[Sequence[Any]],
           moedas: Sequence[int] = ()) -> Any:
    """Aba com cabeçalho e uma linha por item; `moedas` são as colunas (base 1) em R$."""
    ws = wb.create_sheet(title=titulo)
    cabecalho(ws, 1, colunas)
    for i, valores in enumerate(linhas, start=2):
        for col, valor in enumerate(valores, start=1):
            cell = ws.cell(row=i, column=col, value=valor)
            cell.font = FONTE_NORMAL
            if col in moedas:
                cell.number_format = MOEDA
    return ws


def pintar(cell: Any, nivel: str) -> None:
    """Fundo e texto da cor do nível ("ok", "alerta" ou "neutro")."""
    fundo, texto = _NIVEIS.get(nivel, _NIVEIS["neutro"])
    cell.fill = PatternFill(start_color=fundo, end_color=fundo, fill_type="solid")
    cell.font = Font(name="Segoe UI", size=10, bold=True, color=texto)


def finalizar(ws: Any, filtro: bool = True) -> None:
    """Acabamento de uma aba: datas reais, texto quebrado, larguras e, nas tabelas, filtro e cabeçalho fixo.

    Args:
        ws: Aba já preenchida.
        filtro: True quando a linha 1 é o cabeçalho de uma tabela única.
    """
    larguras: dict[int, int] = {}
    for linha in ws.iter_rows():
        for cell in linha:
            if cell.value is None:
                continue
            if cell.data_type == "f":
                cell.data_type = "s"  # texto do extrato que começa com "=" não pode virar fórmula
            if isinstance(cell.value, str) and _RE_DATA.fullmatch(cell.value):
                _como_data(cell)
            horizontal = cell.alignment.horizontal
            cell.alignment = Alignment(horizontal=horizontal, vertical="top", wrap_text=True)
            larguras[cell.column] = max(larguras.get(cell.column, 0), _tamanho(cell))
    for col, maior in larguras.items():
        ws.column_dimensions[get_column_letter(col)].width = min(max(maior * _FATOR_FONTE + 3, _LARGURA_MINIMA),
                                                                  _LARGURA_MAXIMA)
    _ajustar_alturas(ws)
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    if filtro:
        ws.freeze_panes = "A2"
        ws.print_title_rows = "1:1"
        # A linha de total (sem a primeira coluna) fica fora do filtro, para não ser ordenada junto
        ultima = ws.max_row if ws.cell(row=ws.max_row, column=1).value is not None else ws.max_row - 1
        if ultima > 1:
            ws.auto_filter.ref = f"A1:{get_column_letter(ws.max_column)}{ultima}"


def _ajustar_alturas(ws: Any) -> None:
    """Altura das linhas com texto quebrado: nem todo programa recalcula ao abrir o arquivo."""
    for linha in ws.iter_rows():
        linhas = 1
        for cell in linha:
            if isinstance(cell.value, str):
                por_linha = ws.column_dimensions[cell.column_letter].width / _FATOR_FONTE
                linhas = max(linhas, ceil(len(cell.value) / por_linha))
        if linhas > 1:
            ws.row_dimensions[linha[0].row].height = linhas * _ALTURA_LINHA


def _como_data(cell: Any) -> None:
    try:
        cell.value = datetime.strptime(cell.value, "%d/%m/%Y")
    except ValueError:
        return
    cell.number_format = "dd/mm/yyyy"


def _tamanho(cell: Any) -> int:
    """Caracteres que a célula mostra (o número em R$ ocupa mais do que o valor bruto)."""
    if isinstance(cell.value, datetime):
        return 10
    if isinstance(cell.value, int | float) and "R$" in cell.number_format:
        return len(f"-R$ {cell.value:,.2f}")
    return len(str(cell.value))
