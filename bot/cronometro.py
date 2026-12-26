"""
Tempo gasto em cada etapa do lote, para saber onde o robô demora.

O total por etapa vai para o log no fim do lote e para a aba "Tempos por Etapa" do Excel.
Só mede; não muda nenhuma decisão do robô.
"""

import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager

from controllers.duracao import formatar_duracao


class Cronometro:
    """Soma a duração e a quantidade de execuções de cada etapa."""

    def __init__(self) -> None:
        self._etapas: dict[str, list[float]] = {}
        self._espera = 0.0  # total já gasto esperando o usuário

    @contextmanager
    def medir(self, etapa: str, espera: bool = False) -> Iterator[None]:
        """Conta o tempo do bloco `with` na etapa, mesmo se ele terminar com erro.

        Args:
            etapa: Nome no relatório.
            espera: O bloco espera uma resposta do usuário: o tempo dele sai das etapas que o contêm,
                para não parecer demora do robô.
        """
        inicio, espera_antes = time.perf_counter(), self._espera
        try:
            yield
        finally:
            vezes_total = self._etapas.setdefault(etapa, [0, 0.0])
            vezes_total[0] += 1
            duracao = time.perf_counter() - inicio - (self._espera - espera_antes)
            vezes_total[1] += duracao
            if espera:
                self._espera += duracao

    def resumo(self) -> list[tuple[str, int, float]]:
        """(etapa, vezes, segundos no total), da etapa mais demorada para a mais rápida."""
        itens = [(etapa, int(v), round(t, 1)) for etapa, (v, t) in self._etapas.items()]
        return sorted(itens, key=lambda item: item[2], reverse=True)

    def registrar_no_log(self) -> None:
        """Uma linha de log por etapa, com o total e a média."""
        for etapa, vezes, total in self.resumo():
            logging.info(f"[Tempo] {etapa}: {formatar_duracao(total)} em {vezes} vez(es) "
                         f"(média {formatar_duracao(total / vezes)})")


class CronometroMixin:
    """Dá ao bot um cronômetro por lote (`_medir`), criado na primeira medição."""

    def _medir(self, etapa: str, espera: bool = False):
        """Context manager que soma a duração do bloco na etapa (`espera`: é tempo do usuário)."""
        if not isinstance(getattr(self, "_cronometro", None), Cronometro):
            self._cronometro = Cronometro()
        return self._cronometro.medir(etapa, espera)

    def _reiniciar_cronometro(self) -> Cronometro:
        """Zera as medições no começo do lote e devolve o cronômetro novo."""
        self._cronometro = Cronometro()
        return self._cronometro
