"""
Nomes que identificam os arquivos do lote (extratos e faturas do cartão).

O banco baixa os extratos com nomes genéricos ("extrato.ofx", "Extrato (3).xls"). Antes de ir
ao SIGA, o AutoSIGA renomeia cada arquivo na própria pasta com a conta contábil do SIGA, o banco,
a conta corrente e o período (ou o cartão e o vencimento, na fatura), e é com esse nome que a
fatura do cartão vai anexada à baixa das compras. Ex.:
    "10126 - SICREDI CC 11111-1 - EXTRATO 01-10-2026 A 31-10-2026.ofx"
    "10127 - SICREDI CC 11111-1 - APLICACAO POUPANCA 01-10-2026 A 31-10-2026.xls"
    "10126 - SICREDI CC 11111-1 - CARTAO 0119 - FATURA 13-10-2026.xls"
    "10126 - SICREDI CC 11111-1 - MOVIMENTACOES PIX 01-10-2026 A 31-10-2026.xlsx"
"""

from __future__ import annotations

import logging
import os
import shutil
import tempfile
from typing import Any

from controllers.anexo_fatura import _limpar
from controllers.catalogo_contas import cc_bate, so_digitos

BANCOS = {"748": "SICREDI", "756": "SICOOB"}


def _data(texto: Any) -> str:
    return _limpar(str(texto or "").replace("/", "-"))


def _cc_curta(conta_id: Any) -> str:
    """A CC do Sicredi como no banco: o OFX traz agência + zeros + CC ("9030000000123456" vira "12345-6")."""
    digitos = "".join(ch for ch in str(conta_id or "") if ch.isdigit())
    if len(digitos) != 16:
        return str(conta_id or "")
    cc = digitos[4:].lstrip("0")
    return f"{cc[:-1]}-{cc[-1:]}"


def _conta(dados: dict[str, Any], conta_siga: str) -> list[str]:
    """As partes que identificam a conta: código no SIGA e banco + conta corrente."""
    banco = BANCOS.get(so_digitos(dados.get("banco")), "")
    conta_id = dados.get("conta_id", "")
    conta_banco = _limpar(_cc_curta(conta_id) if banco == "SICREDI" else conta_id)
    cc = " ".join(p for p in (banco, f"CC {conta_banco}" if conta_banco else "") if p)
    return [p for p in (_limpar(conta_siga), cc) if p]


def _extensao(dados: dict[str, Any], padrao: str) -> str:
    return os.path.splitext(str(dados.get("caminho_arquivo", "")))[1].lower() or padrao


def _com_periodo(tipo: str, dados: dict[str, Any]) -> str:
    """O tipo do arquivo seguido do período ("EXTRATO 01-10-2026 A 31-10-2026")."""
    ini, fim = _data(dados.get("data_inicial")), _data(dados.get("data_final"))
    periodo = f"{ini} A {fim}" if ini and fim and ini != fim else ini or fim
    return " ".join(p for p in (tipo, periodo) if p)


def nome_extrato(dados: dict[str, Any], conta_siga: str) -> str:
    """Nome do extrato de conta corrente ou aplicação, com a extensão do arquivo original.

    Args:
        dados: Extrato lido (conta_id, banco, tipo_extrato, produto, data_inicial, data_final).
        conta_siga: Código da conta contábil do SIGA mapeada no card (ex: "10126").
    """
    tipo = "APLICACAO" if dados.get("tipo_extrato") == "APLICACAO" else "EXTRATO"
    if tipo == "APLICACAO" and dados.get("produto"):
        tipo = f"{tipo} {_limpar(dados['produto'])}"
    return " - ".join([*_conta(dados, conta_siga), _com_periodo(tipo, dados)]) + _extensao(dados, ".ofx")


def nome_relatorio_pix(relatorio: dict[str, Any], extrato: dict[str, Any]) -> str:
    """Nome do relatório PIX: a conta sai do extrato, porque o relatório só traz o final dela.

    Args:
        relatorio: Relatório lido (data_inicial, data_final, caminho_arquivo).
        extrato: Extrato da mesma conta, com `conta_siga_corrente` mapeada no card.
    """
    conta = _conta(extrato, str(extrato.get("conta_siga_corrente") or ""))
    return " - ".join([*conta, _com_periodo("MOVIMENTACOES PIX", relatorio)]) + _extensao(relatorio, ".xlsx")


def nome_fatura_cartao(fatura: dict[str, Any], conta_siga: str) -> str:
    """Nome da fatura do cartão: conta do SIGA, banco e CC, finais dos cartões e vencimento."""
    cartoes = " E ".join(fatura.get("cartoes") or [])
    partes = [*_conta(fatura, conta_siga), f"CARTAO {cartoes}" if cartoes else "",
              f"FATURA {_data(fatura.get('vencimento'))}"]
    return " - ".join(p for p in partes if p) + _extensao(fatura, ".xls")


def conta_siga_da_fatura(fatura: dict[str, Any], lote: list[dict[str, Any]]) -> str:
    """A conta do SIGA da fatura: a conta corrente do lote no mesmo banco e com a mesma CC."""
    for dados in lote:
        if (dados.get("tipo_extrato") != "APLICACAO" and so_digitos(dados.get("banco")) == so_digitos(fatura.get("banco"))
                and cc_bate(fatura.get("conta_id", ""), dados.get("conta_id", ""))):
            return str(dados.get("conta_siga_corrente") or "")
    return ""


def renomear(caminho: str, novo_nome: str, copiar_se_falhar: bool = False) -> str:
    """Renomeia o arquivo na mesma pasta; devolve o caminho final (o antigo se não deu).

    Nome já ocupado por outro arquivo ganha " (2)", " (3)"... Arquivo aberto em outro programa
    (o Excel trava o XLS aberto) ou sem permissão fica com o nome antigo e vai para o log, sem
    parar o lote.

    Args:
        copiar_se_falhar: Se não der para renomear, devolve uma cópia com o nome novo numa pasta
            temporária. É o que vai anexado ao SIGA: o anexo sai com o nome certo mesmo assim.
    """
    if not caminho or not os.path.exists(caminho):
        return caminho
    pasta = os.path.dirname(caminho)
    base, ext = os.path.splitext(novo_nome)
    destino, n = os.path.join(pasta, novo_nome), 2
    while os.path.exists(destino) and os.path.normcase(os.path.abspath(destino)) != os.path.normcase(
            os.path.abspath(caminho)):
        destino, n = os.path.join(pasta, f"{base} ({n}){ext}"), n + 1
    if os.path.normcase(os.path.abspath(destino)) == os.path.normcase(os.path.abspath(caminho)):
        return caminho
    try:
        os.rename(caminho, destino)
    except OSError as e:
        logging.warning("Não consegui renomear %s para %s: %s", os.path.basename(caminho), novo_nome, e)
        return _copia_temporaria(caminho, novo_nome) if copiar_se_falhar else caminho
    logging.info("Arquivo renomeado: %s -> %s", os.path.basename(caminho), os.path.basename(destino))
    return destino


def _copia_temporaria(caminho: str, novo_nome: str) -> str:
    """Copia o arquivo para %TEMP%/AutoSIGA_anexos com o nome novo; o original se a cópia falhar."""
    try:
        pasta = os.path.join(tempfile.gettempdir(), "AutoSIGA_anexos")
        os.makedirs(pasta, exist_ok=True)
        destino = shutil.copy2(caminho, os.path.join(pasta, novo_nome))
    except OSError as e:
        logging.warning("Também não consegui copiar %s com o nome novo: %s", os.path.basename(caminho), e)
        return caminho
    logging.info("Anexo sai pela cópia com o nome novo: %s", novo_nome)
    return str(destino)
