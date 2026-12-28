"""
Leitura do relatório "Movimentações PIX" do Sicredi (Model).

Não é extrato: não tem saldo nem outros movimentos, e a conta vem mascarada ("****4-6").
Serve para completar o extrato com o que ele não traz, o "ID Conciliador" do QR Code, que
identifica a casa de oração.
"""

from __future__ import annotations

from typing import Any

from controllers.classificador_extrato import normalizar

TIPO_RELATORIO_PIX = "RELATORIO_PIX"
_COLUNAS = {"NATUREZA DA TRANSACAO": "natureza", "NOME": "nome", "DATA": "data", "HORA": "hora",
            "VALOR": "valor", "ID CONCILIADOR": "id_conciliador"}


def _linha(sheet: Any, r: int) -> list[str]:
    return [str(sheet.cell_value(r, c) or "").strip() for c in range(sheet.ncols)]


def _localizar_cabecalho(sheet: Any) -> int | None:
    """Índice da linha de títulos do detalhamento, ou None se a planilha não for o relatório."""
    for r in range(min(40, sheet.nrows)):
        if set(_COLUNAS) <= {normalizar(t) for t in _linha(sheet, r)}:
            return r
    return None


def eh_relatorio_pix(sheet: Any) -> bool:
    """Diz se a planilha é o relatório de movimentações PIX do Sicredi (pelos títulos das colunas)."""
    return _localizar_cabecalho(sheet) is not None


def ler_relatorio_pix(sheet: Any) -> dict[str, Any]:
    """
    Lê os PIX recebidos do relatório.

    Args:
        sheet: Primeira aba da planilha (xlrd ou `abrir_workbook`).

    Returns:
        dict: {"tipo_extrato": "RELATORIO_PIX", "banco": "748", "conta_id" (mascarada),
        "data_inicial", "data_final" (DD/MM/AAAA ou None),
        "recebimentos": [{"nome", "data" (DD/MM/AAAA), "hora", "valor", "id_conciliador"}]}.

    Raises:
        ValueError: Se a planilha não tiver o detalhamento ou uma linha vier com valor ilegível.
    """
    cabecalho = _localizar_cabecalho(sheet)
    if cabecalho is None:
        raise ValueError("A planilha não é o relatório de Movimentações PIX do Sicredi.")

    # Rótulo na primeira coluna e valor ao lado ("Conta Corrente:", "Data Inicio", "Data Fim")
    metadados = {normalizar(t[0]).rstrip(":"): t[1] for r in range(cabecalho) if len(t := _linha(sheet, r)) > 1}

    colunas = {campo: c for c, titulo in enumerate(_linha(sheet, cabecalho))
               if (campo := _COLUNAS.get(normalizar(titulo)))}
    recebimentos: list[dict[str, Any]] = []
    for r in range(cabecalho + 1, sheet.nrows):
        textos = _linha(sheet, r)
        dados: dict[str, Any] = {campo: textos[c] for campo, c in colunas.items()}
        if normalizar(dados.pop("natureza")) != "CREDITO":
            continue
        texto_valor = dados["valor"].replace("R$", "").strip()
        try:
            dados["valor"] = float(texto_valor.replace(".", "").replace(",", "."))
        except ValueError as e:
            raise ValueError(f"Valor ilegível na linha {r + 1} do relatório PIX: '{texto_valor}'.") from e
        recebimentos.append(dados)
    return {"tipo_extrato": TIPO_RELATORIO_PIX, "banco": "748", "conta_id": metadados.get("CONTA CORRENTE", ""),
            "data_inicial": metadados.get("DATA INICIO") or None, "data_final": metadados.get("DATA FIM") or None,
            "recebimentos": recebimentos}
