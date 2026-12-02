"""
Relatório das provisões vencidas sem baixa, lido da Contas a Pagar (TES01501) ao fim de cada localidade.

Só leitura: não grava nada no SIGA. Roda depois das baixas de todos os extratos da localidade,
para o relatório já sair sem o que o próprio lote baixou. Falha na leitura vira alerta no painel.
"""

import logging

from controllers.provisoes_vencidas import linhas_do_painel, periodo_de_leitura, provisoes_vencidas


class ProvisoesVencidasMixin:
    """Lista, por localidade, as provisões vencidas até o fim do extrato que não estão Pagas."""

    def _relatorio_provisoes_vencidas(self, page, telemetria_lote, localidade, ate):
        """Lê a TES01501 da localidade aberta no SIGA e guarda as vencidas na telemetria.

        Args:
            page: Página do Playwright, já na localidade.
            telemetria_lote: Recebe "provisoes_vencidas" (itens), "provisoes_vencidas_locais" e o resumo
                do painel em "provisoes_vencidas_painel".
            localidade: Nome da localidade, como no card ("ADM - NOME").
            ate: Maior data final ("dd/mm/aaaa") dos extratos dessa localidade.
        """
        itens = telemetria_lote.setdefault("provisoes_vencidas", [])
        locais = telemetria_lote.setdefault("provisoes_vencidas_locais", [])
        falhas = telemetria_lote.setdefault("provisoes_vencidas_falhas", {})
        lidas = telemetria_lote.setdefault("provisoes_vencidas_lidas", set())
        if localidade in locais:
            return
        periodo = periodo_de_leitura(ate)
        if periodo is None or not self.browser_aberto:
            return
        # Cartões com nomes diferentes ("DOURADOS - MS" e "DOURADOS") abrem a mesma localidade no SIGA,
        # que casa o nome por "contém": a chave é a localidade que o cabeçalho do SIGA mostra.
        contexto = self._ler_contexto(page) if hasattr(self, "_ler_contexto") else None
        chave = contexto[0] if contexto else localidade.upper()
        if chave in lidas:
            logging.info("Provisões vencidas de %s já lidas como %s; não repete.", localidade, chave)
            return
        lidas.add(chave)
        locais.append(localidade)
        self.update_status(f"📌 Lendo as provisões vencidas sem baixa de {localidade}...", "#428BCA")
        try:
            with self._medir("Provisões vencidas"):
                linhas = self._ler_contas_a_pagar(page, periodo)
        except Exception as erro:  # só leitura: o lote segue, o painel avisa
            logging.exception("Falha ao ler as provisões vencidas de %s.", localidade)
            self._capturar_tela_e_log(page, "erro_provisoes_vencidas")
            self._fechar_modais(page)
            falhas[localidade] = str(erro)
        else:
            novas = provisoes_vencidas(linhas, localidade, ate)
            itens.extend(novas)
            logging.info("Provisões vencidas sem baixa em %s até %s: %d", localidade, ate, len(novas))
        telemetria_lote["provisoes_vencidas_painel"] = linhas_do_painel(itens, locais, falhas)
