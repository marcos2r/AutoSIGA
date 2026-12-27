"""
Controller de Faturas de Energia (Energisa).

Responsável por fazer o download do e-mail, extrair os dados e aplicar os filtros de regras
de negócio (Data de corte, UCs duplicadas, relacionamento de UC -> Localidade).
"""

import logging
import os
import re
import shutil
from collections.abc import Iterable
from datetime import date, datetime
from typing import Any

from caminhos import diretorio_base
from controllers.periodo_energia import competencia_da_fatura, janela_de_busca, mes_de_corte
from models.config_manager import ConfigManager
from models.email_reader import EmailReader
from models.faturas_pendentes import FaturasPendentes
from models.pdf_extractor import SUFIXO_ALERTA, PdfExtractor


def dados_do_reaviso(caminho: str) -> tuple[str, str] | None:
    """(matrícula, "MM/AAAA") da carta de reaviso, pelo nome do anexo; None se não for reaviso.

    Ex. (fictício): "..._reaviso9990011202610.pdf" → ("9990011", "10/2026").
    """
    nome = os.path.splitext(os.path.basename(caminho))[0].lower()
    if "reaviso" not in nome:
        return None
    achado = re.search(r"reaviso(\d+)(20\d{2})(1[0-2]|0?[1-9])$", nome)
    return (achado.group(1), f"{int(achado.group(3)):02d}/{achado.group(2)}") if achado else ("não identificada", "")


class FaturaEnergiaController:
    """
    Coordena o processamento em lote de faturas de energia.
    """

    @staticmethod
    def processar_lote_energia(callback_status=None) -> tuple:
        """
        Executa o fluxo completo de obtenção, processamento e validação de faturas.

        Args:
            callback_status (callable): Função para atualizar status na interface.

        Returns:
            tuple: (lote_valido, lote_pendente_mapeamento)
        """
        def log_msg(msg, cor="#666666"):
            if callback_status:
                callback_status(msg, cor)
            logging.info(msg)

        config_mgr = ConfigManager()
        email_cfg = config_mgr.get_email_config()

        email_user = email_cfg.get("email", "")
        servidor = email_cfg.get("servidor", "imap.gmail.com")
        # Corte automático: só faturas emitidas a partir do mês anterior ao atual
        mes_corte = mes_de_corte(date.today())

        # Define pastas de trabalho
        base_dir = diretorio_base()
        pasta_temp = os.path.join(base_dir, "faturas_temporarias")
        pasta_organizada = os.path.join(base_dir, "faturas_energisa")
        os.makedirs(pasta_organizada, exist_ok=True)

        pdfs_baixados = []
        if email_user:
            log_msg("Conectando à caixa de e-mail e baixando anexos...", "#428BCA")
            pdfs_baixados = EmailReader.baixar_faturas_email(servidor, email_user, None, pasta_temp, mes_corte=mes_corte)
        else:
            log_msg("⚠️ Configuração de e-mail incompleta. Preencha na aba Energia.", "#D9534F")

        if pdfs_baixados:
            log_msg(f"Processando {len(pdfs_baixados)} faturas baixadas...", "#428BCA")
        else:
            log_msg("Nenhuma fatura nova encontrada no e-mail.", "#F89406")

        novas = []
        for pdf_path in pdfs_baixados:
            dados_fat = FaturaEnergiaController._extrair_e_organizar(pdf_path, mes_corte, pasta_organizada, log_msg)
            if dados_fat:
                novas.append(dados_fat)

        # Remove diretório temporário
        try:
            if os.path.exists(pasta_temp):
                shutil.rmtree(pasta_temp)
        except Exception:
            pass

        # 3. Junta as novas com as pendentes de execuções anteriores (a nova prevalece
        # se o mesmo PDF voltar do e-mail) e cruza com as UCs mapeadas
        pendentes = FaturasPendentes(config_mgr)
        candidatas = {FaturasPendentes.chave(fat): fat for fat in pendentes.listar()}
        if candidatas:
            log_msg(f"{len(candidatas)} fatura(s) pendente(s) de execuções anteriores incluída(s).", "#428BCA")
        for fat in novas:
            if pendentes.foi_descartada(fat):
                log_msg(f"Fatura UC {fat['uc']} ({fat['referencia']}) já foi descartada pelo usuário. Ignorada.", "#666666")
                continue
            candidatas[FaturasPendentes.chave(fat)] = fat

        return FaturaEnergiaController._classificar_por_uc(candidatas.values(), pendentes, config_mgr, log_msg)

    @staticmethod
    def buscar_faturas_do_periodo(meses: list[str], callback_status=None, service: Any = None,
                                  reavisos: list[tuple[str, str]] | None = None) -> tuple:
        """Baixa do e-mail todas as faturas emitidas nos meses do lote de extratos, lidas ou não.

        Os PDFs ficam em `faturas_energisa/` (também os de outros meses, que alimentam o
        índice da baixa), mas só as faturas com competência nos meses pedidos voltam no lote.
        Não consulta o SIGA: o que já foi provisionado é conferido lá antes de lançar.

        Args:
            meses: Competências "MM/AAAA" (saída de `periodo_energia.meses_do_lote`).
            callback_status (callable): Função para atualizar status na interface.
            service: Cliente da API do Gmail (None autentica pelo token.json).
            reavisos: Recebe (matrícula, referência) das cartas de fatura em atraso.

        Returns:
            tuple: (lote_valido, lote_pendente_mapeamento, sem_emissao), em que sem_emissao
            lista as faturas sem data de emissão legível (sem competência, não entram no lote).
        """
        def log_msg(msg, cor="#666666"):
            if callback_status:
                callback_status(msg, cor)
            logging.info(msg)

        if not meses:
            return [], [], []
        base_dir = diretorio_base()
        pasta_temp = os.path.join(base_dir, "faturas_temporarias")
        pasta_organizada = os.path.join(base_dir, "faturas_energisa")
        os.makedirs(pasta_organizada, exist_ok=True)

        inicio, fim = janela_de_busca(meses)
        log_msg(f"Buscando no e-mail as faturas de energia de {meses[0]} a {meses[-1]}...", "#428BCA")
        try:
            pdfs = EmailReader.buscar_faturas_periodo(
                inicio, fim, pasta_temp, service=service,
                progresso=lambda n, total: log_msg(f"Baixando as faturas do e-mail: {n} de {total} mensagens...", "#428BCA"))
            if pdfs:
                log_msg(f"Lendo {len(pdfs)} fatura(s) baixada(s) do e-mail...", "#428BCA")
            if reavisos is not None:
                reavisos += dict.fromkeys(r for pdf in pdfs if (r := dados_do_reaviso(pdf)))
            lidas = [d for pdf in pdfs if (d := FaturaEnergiaController._extrair_e_organizar(
                pdf, "", pasta_organizada, log_msg))]
        finally:
            shutil.rmtree(pasta_temp, ignore_errors=True)

        # A mesma fatura pode chegar em dois e-mails (segunda via): fica uma por arquivo.
        # As pendentes (ex: PDFs importados do site, que não chegam por e-mail) entram junto.
        config_mgr = ConfigManager()
        pendentes = FaturasPendentes(config_mgr)
        candidatas: dict[str, dict] = {FaturasPendentes.chave(fat): fat for fat in pendentes.listar()
                                       if competencia_da_fatura(fat) in meses}
        sem_emissao = []
        for fat in lidas:
            competencia = competencia_da_fatura(fat)
            if not competencia:
                sem_emissao.append(fat)
            elif competencia in meses and not pendentes.foi_descartada(fat):
                candidatas[FaturasPendentes.chave(fat)] = fat
        if sem_emissao:
            log_msg(f"⚠️ {len(sem_emissao)} fatura(s) sem data de emissão legível: lance pela aba Energia.", "#F89406")
        log_msg(f"{len(candidatas)} fatura(s) de energia emitida(s) no período.", "#428BCA")
        valido, pendente = FaturaEnergiaController._classificar_por_uc(
            candidatas.values(), pendentes, config_mgr, log_msg)
        return valido, pendente, sem_emissao

    @staticmethod
    def importar_pdfs(caminhos: Iterable[str], callback_status=None) -> tuple[list[dict], list[str]]:
        """Importa faturas baixadas à mão (ex: do site da Energisa), que não chegam por e-mail.

        Cada PDF é lido e guardado em `faturas_energisa/` como os do e-mail (o original fica
        na pasta dele, renomeado para o mesmo UC_REFERENCIA.pdf) e entra nas pendentes: a próxima "Buscar e lançar" da aba Energia, ou o
        lote de extratos do período, provisiona a fatura depois de conferir no SIGA.

        Args:
            caminhos: PDFs escolhidos pelo usuário.
            callback_status (callable): Função para atualizar status na interface.

        Returns:
            tuple: (importadas, ignoradas), com os dados das faturas lidas e o nome dos
            arquivos que não são fatura legível.
        """
        def log_msg(msg, cor="#666666"):
            if callback_status:
                callback_status(msg, cor)
            logging.info(msg)

        base_dir = diretorio_base()
        pasta_temp = os.path.join(base_dir, "faturas_temporarias")
        pasta_organizada = os.path.join(base_dir, "faturas_energisa")
        os.makedirs(pasta_temp, exist_ok=True)
        os.makedirs(pasta_organizada, exist_ok=True)
        pendentes = FaturasPendentes(ConfigManager())
        importadas: list[dict] = []
        ignoradas: list[str] = []
        try:
            for i, caminho in enumerate(caminhos):
                # Lê uma cópia: _extrair_e_organizar apaga o arquivo de entrada
                copia = os.path.join(pasta_temp, f"importada_{i}.pdf")
                shutil.copy2(caminho, copia)
                dados = FaturaEnergiaController._extrair_e_organizar(copia, "", pasta_organizada, log_msg)
                if not dados:
                    ignoradas.append(os.path.basename(caminho))
                    continue
                pendentes.adicionar(dados)
                importadas.append(dados)
                FaturaEnergiaController._renomear_original(caminho, dados["caminho_arquivo"])
        finally:
            shutil.rmtree(pasta_temp, ignore_errors=True)
        log_msg(f"{len(importadas)} fatura(s) de energia importada(s).", "#3C763D")
        return importadas, ignoradas

    @staticmethod
    def _renomear_original(caminho: str, caminho_organizado: str) -> None:
        """Dá ao PDF importado, na pasta onde está, o mesmo nome da cópia organizada (UC_REFERENCIA.pdf).

        Assim o usuário vê na pasta de origem quais faturas já foram importadas. Se já
        existir outro arquivo com esse nome ou o PDF estiver aberto, mantém o nome original.
        """
        destino = os.path.join(os.path.dirname(caminho), os.path.basename(caminho_organizado))
        if os.path.normcase(os.path.abspath(destino)) == os.path.normcase(os.path.abspath(caminho)):
            return
        if os.path.exists(destino):
            logging.info(f"Fatura importada mantida com o nome original ({destino} já existe): {caminho}")
            return
        try:
            os.rename(caminho, destino)
        except OSError as erro:
            logging.warning(f"Não consegui renomear a fatura importada {caminho}: {erro}")

    @staticmethod
    def _classificar_por_uc(candidatas: Iterable[dict], pendentes: FaturasPendentes, config_mgr: ConfigManager,
                            log_msg) -> tuple[list[dict], list[dict]]:
        """Separa as faturas com UC mapeada para uma localidade das que ainda precisam de mapeamento.

        Returns:
            tuple: (lote_valido, lote_pendente_mapeamento). As sem mapeamento ficam gravadas
            como pendentes, para voltarem na próxima importação.
        """
        lote_valido = []
        lote_pendente_mapeamento = []
        mapeamentos_uc = {m["uc"]: m["localidade_codigo"] for m in config_mgr.get_mapeamentos_uc()}
        localidades_dict = {l["codigo"]: l["nome"] for l in config_mgr.get_localidades_energia()}

        for dados_fat in candidatas:
            if not os.path.exists(dados_fat.get("caminho_arquivo", "")):
                log_msg(f"PDF da fatura UC {dados_fat.get('uc', '')} não encontrado. Removida das pendentes.", "#D9534F")
                pendentes.remover(dados_fat)
                continue

            codigo_loc = mapeamentos_uc.get(dados_fat["uc"])
            if codigo_loc:
                dados_fat["localidade_codigo"] = codigo_loc
                dados_fat["localidade_nome"] = localidades_dict.get(codigo_loc, "DESCONHECIDA")
                lote_valido.append(dados_fat)
                pendentes.remover(dados_fat)
            else:
                # Grava já como pendente: se o usuário pular o mapeamento ou o app
                # fechar no meio, a fatura continua disponível na próxima importação
                pendentes.adicionar(dados_fat)
                lote_pendente_mapeamento.append(dados_fat)

        log_msg(f"Processamento concluído. {len(lote_valido)} válidas, {len(lote_pendente_mapeamento)} pendentes de UC.", "#3C763D")
        return lote_valido, lote_pendente_mapeamento

    @staticmethod
    def _extrair_e_organizar(pdf_path: str, mes_corte: str, pasta_organizada: str, log_msg) -> dict | None:
        """
        Extrai os dados de um PDF baixado, aplica os filtros e move o arquivo para a pasta final.

        Args:
            pdf_path (str): PDF temporário baixado do e-mail.
            mes_corte (str): Mês de corte "MM/AAAA" (vazio desativa o filtro).
            pasta_organizada (str): Pasta onde o PDF é guardado como UC_REFERENCIA.pdf.
            log_msg (callable): Função de log/status.

        Returns:
            dict | None: Dados da fatura, ou None se ela foi descartada.
        """
        try:
            nome_base = os.path.basename(pdf_path)
            if "reaviso" in nome_base.lower():
                logging.info(f"Carta de reaviso de vencimento ignorada (não é fatura): {nome_base}")
                os.remove(pdf_path)
                return None

            dados_fat = PdfExtractor.extrair_dados_fatura(pdf_path)

            # Validações estruturais mínimas
            if not dados_fat["uc"] or not dados_fat["vencimento"] or dados_fat["valor"] <= 0.0:
                log_msg(f"Fatura inválida ou ilegível ignorada: {nome_base}", "#D9534F")
                os.remove(pdf_path)
                return None

            # 2. Filtro de Mês/Ano de corte (competência)
            # Usa a data de emissão para determinar o mês real da fatura,
            # pois o campo "referência" indica o período de consumo/leitura
            # e é tipicamente 1-2 meses anterior ao mês da fatura.
            if mes_corte and dados_fat["emissao"]:
                try:
                    dt_emissao = datetime.strptime(dados_fat["emissao"], "%d/%m/%Y")
                    dt_corte = datetime.strptime(mes_corte, "%m/%Y")
                    # Compara o mês/ano da emissão com o mês de corte
                    if dt_emissao.replace(day=1) < dt_corte:
                        log_msg(f"Fatura emitida em {dados_fat['emissao']} anterior ao mês de corte ({mes_corte}). Ignorada.", "#666666")
                        os.remove(pdf_path)
                        return None
                except Exception:
                    pass

            # Move para pasta organizada final nomeando apropriadamente
            # Nome do arquivo: UC_REFERENCIA.pdf (Ex: 89000505136_07_2026.pdf)
            uc_limpa = "".join(c for c in dados_fat["uc"] if c.isdigit())
            ref_limpa = dados_fat["referencia"].replace("/", "_")
            # O sufixo marca a fatura do "Alerta de Vencimento" (modelo EnerCB) na pasta
            sufixo = SUFIXO_ALERTA if dados_fat.get("origem") else ""
            nome_final = f"{uc_limpa}_{ref_limpa}{sufixo}.pdf"
            caminho_final = os.path.join(pasta_organizada, nome_final)

            # Trata colisão
            shutil.copy2(pdf_path, caminho_final)
            os.remove(pdf_path)
            dados_fat["caminho_arquivo"] = caminho_final
            return dados_fat

        except Exception as err:
            log_msg(f"Erro ao processar fatura: {err}", "#D9534F")
            if os.path.exists(pdf_path):
                os.remove(pdf_path)
            return None


def relacionar_localidades(sem_localidade: list[dict], perguntar, config_mgr: ConfigManager) -> tuple[list[dict], list[dict]]:
    """Pergunta a localidade das UCs sem relação e devolve as faturas que passam a ter uma.

    Pergunta uma vez por UC (a resposta vale para todas as faturas dela). Quem responde
    salva o mapeamento; aqui só se aplica a localidade e se tiram as faturas das pendentes.

    Args:
        sem_localidade: Faturas cuja UC não tem localidade (já gravadas como pendentes).
        perguntar: Função (fatura) -> código da localidade escolhida, ou None para pular.
        config_mgr: Configuração com os mapeamentos de UC e as localidades.

    Returns:
        tuple: (relacionadas, puladas). As puladas continuam pendentes na aba Energia.
    """
    pendentes = FaturasPendentes(config_mgr)
    localidades = {l["codigo"]: l["nome"] for l in config_mgr.get_localidades_energia()}
    respostas: dict[str, str | None] = {}
    relacionadas, puladas = [], []
    for fat in sem_localidade:
        uc = fat.get("uc", "")
        if uc not in respostas:
            # A UC pode ter sido relacionada em outra tela enquanto o lote rodava
            mapeados = {m["uc"]: m["localidade_codigo"] for m in config_mgr.get_mapeamentos_uc()}
            respostas[uc] = mapeados.get(uc) or perguntar(fat)
        codigo = respostas[uc]
        if not codigo:
            puladas.append(fat)
            continue
        fat["localidade_codigo"] = codigo
        fat["localidade_nome"] = localidades.get(codigo, "DESCONHECIDA")
        pendentes.remover(fat)
        relacionadas.append(fat)
    return relacionadas, puladas
