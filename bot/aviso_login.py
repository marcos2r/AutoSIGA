"""
Aviso que o SIGA mostra na tela de login: manutenção, senha inválida, usuário bloqueado.

Depois do Entrar recusado, o SIGA recarrega o login com o motivo em
`#form_login .alert-danger`. Sem ler esse texto, o robô esperaria o login para sempre.
"""

import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Any

_SELETOR_AVISO = "#form_login .alert-danger"
_BRASILIA = timezone(timedelta(hours=-3))  # sem horário de verão desde 2019
_RE_HORA = re.compile(r"\b(\d{1,2}):(\d{2})\s*([AP]M)?\b", re.IGNORECASE)


class SigaEmManutencao(Exception):
    """O SIGA recusou o login porque está em manutenção; a mensagem já vem pronta para o usuário."""


def ler_aviso(page: Any) -> str:
    """Texto do aviso da tela de login numa linha só; vazio se não há aviso ou a página está recarregando."""
    try:
        aviso = page.locator(_SELETOR_AVISO)
        if aviso.count() == 0:
            return ""
        return " ".join(aviso.first.inner_text(timeout=1000).split())
    except Exception as e:
        logging.debug(f"Aviso do login não lido: {e}")
        return ""


def eh_manutencao(aviso: str) -> bool:
    """Diz se o aviso é de manutenção (e não de senha errada, por exemplo)."""
    return "manuten" in aviso.lower()


def mensagem_manutencao(aviso: str, agora: datetime | None = None) -> str:
    """Mensagem para o usuário, com a previsão de retorno em 24 horas.

    O SIGA informa a hora de Brasília como "11:50 PM"; se o computador está em outro fuso
    (ex.: Mato Grosso do Sul), a hora local vai junto.

    Args:
        aviso: Texto lido da tela de login.
        agora: Momento atual com fuso (padrão: o do computador; trocado nos testes).
    """
    base = "O SIGA está em manutenção e não aceita login agora."
    m = _RE_HORA.search(aviso)
    if not m:
        return base
    hora, minuto, periodo = int(m.group(1)), int(m.group(2)), (m.group(3) or "").upper()
    if periodo and hora <= 12:
        hora = hora % 12 + (12 if periodo == "PM" else 0)
    if hora > 23 or minuto > 59:
        return base
    agora = agora or datetime.now().astimezone()
    retorno = agora.astimezone(_BRASILIA).replace(hour=hora, minute=minuto)
    local = retorno.astimezone(agora.tzinfo)
    aqui = f", {local:%H:%M} no horário deste computador" if local.utcoffset() != retorno.utcoffset() else ""
    return f"{base} Retorno previsto: {retorno:%H:%M} de Brasília{aqui}."
