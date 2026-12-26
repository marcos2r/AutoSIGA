"""
Leitura da grade da Contas a Pagar (TES01501), página por página.

Uma leitura errada aqui vira decisão errada adiante: a provisão que não aparece é dada como
inexistente. Por isso a leitura espera a grade carregar e, se o resultado for suspeito (vazio,
fora do período pedido ou com linhas repetidas), consulta de novo antes de aceitar.
"""

import logging
import time
from datetime import datetime, timedelta

# Linhas da grade #grid1 da TES01501, inclusive as das outras páginas do DataTable. O SIGA usa o
# DataTables 1.9 (sem `isDataTable`/`DataTable()`): `fnGetNodes` é a API antiga, que vale nas duas versões.
_JS_LER_PROVISOES = '''() => {
    const $ = window.jQuery;
    const grade = document.querySelector('#grid1');
    let linhas = [];
    try {
        if ($ && grade && $.fn.dataTable && $(grade).hasClass('dataTable')) {
            linhas = Array.from($(grade).dataTable().fnGetNodes());
        }
    } catch (e) { linhas = []; }
    if (!linhas.length) linhas = Array.from(document.querySelectorAll('#grid1 tbody tr'));
    return linhas.map(tr => {
        const tds = tr.querySelectorAll('td');
        if (tds.length < 12) return null;
        const ref = tr.querySelector('a[data-codigo]');
        const link = Array.from(tr.querySelectorAll('a')).find(a => /codigo=/i.test(a.getAttribute('href') || ''));
        let guid = ref ? ref.getAttribute('data-codigo') : '';
        if (!guid && link) guid = (link.getAttribute('href').split('codigo=')[1] || '').split('&')[0];
        return {vencimento: tds[2].innerText.trim(), numero: tds[4].innerText.trim(),
                fornecedor: tds[5].innerText.trim(), origem: tds[7].innerText.trim(), valor: tds[8].innerText.trim(),
                pago: tds[9].innerText.trim(), status: tds[11].innerText.trim(), guid: guid};
    }).filter(Boolean);
}'''

# A grade da TES01501 é paginada no servidor (100 por página): lê página por página
# sem aumentar _iDisplayLength (pedir 1000 de vez causa erro DataTableResult2 no SIGA).
_JS_MOSTRAR_TODAS = '''async () => {
    const $ = window.jQuery, grade = document.querySelector('#grid1');
    const ehTabela = () => !!($ && grade && $.fn.dataTable && $(grade).hasClass('dataTable'));
    for (let i = 0; i < 25 && !ehTabela(); i++) await new Promise(r => setTimeout(r, 200));
    if (!ehTabela()) return null;
    const tabela = $(grade).dataTable(), ajustes = tabela.fnSettings();
    // Enquanto a primeira página não chega do servidor, o total é 0: parece "nenhuma provisão"
    const carregando = () => ajustes.bInitialised === false || ajustes.bDrawing;
    for (let i = 0; i < 100 && carregando() && !document.querySelector('.bootbox.modal.in'); i++) {
        await new Promise(r => setTimeout(r, 200));
    }
    if (carregando()) return {lidas: 0, total: 0, carregando: true};
    const total = ajustes.fnRecordsDisplay();
    if (total <= tabela.fnGetNodes().length) return {lidas: tabela.fnGetNodes().length, total};
    const ler = () => Array.from(document.querySelectorAll('#grid1 tbody tr')).map(tr => {
        const t = tr.querySelectorAll('td'), a = tr.querySelector('a[data-codigo], a[href*="codigo="]');
        if (t.length < 12) return null;
        const g = a ? (a.getAttribute('data-codigo') || (a.getAttribute('href').split('codigo=')[1] || '').split('&')[0]) : '';
        return {vencimento: t[2].innerText.trim(), numero: t[4].innerText.trim(), fornecedor: t[5].innerText.trim(), origem: t[7].innerText.trim(),
                valor: t[8].innerText.trim(), pago: t[9].innerText.trim(), status: t[11].innerText.trim(), guid: g};
    }).filter(Boolean);
    const todas = ler(), paginas = Math.ceil(total / Math.max(ajustes._iDisplayLength || 100, 1));
    for (let p = 1; p < paginas && !document.querySelector('.bootbox.modal.in'); p++) {
        const antes = ajustes._iDisplayStart;
        tabela.fnPageChange('next');
        for (let i = 0; i < 75 && (ajustes.bDrawing || ajustes._iDisplayStart === antes); i++) {
            await new Promise(r => setTimeout(r, 200));
            if (document.querySelector('.bootbox.modal.in')) break;
        }
        if (document.querySelector('.bootbox.modal.in')) break;
        todas.push(...ler());
    }
    return {lidas: todas.length, total, linhas: todas};
}'''

# Filtro por data na TES01501 e envio do formulário (o botão pode estar num modal fechado).
# Por lançamento a opção é obrigatória: sem ela a consulta sairia por outra data, sem aviso.
_JS_FILTRAR = '''([inicio, fim, porLancamento]) => {
    const tipo = document.getElementById('f_tipodata');
    if (tipo) {
        const opt = Array.from(tipo.options).find(o => (porLancamento ? /lcto|lan[cç]/i : /vcto|venc/i).test(o.text));
        if (opt) tipo.value = opt.value;
        else if (porLancamento) return false;
    } else if (porLancamento) return false;
    for (const [id, valor] of [['f_data1', inicio], ['f_data2', fim]]) {
        const campo = document.getElementById(id);
        if (campo) { campo.value = valor; if (window.jQuery) window.jQuery(campo).trigger('change'); }
    }
    const botao = document.querySelector('form#f_main button[type="submit"]');
    if (!botao) return false;
    botao.click();
    return true;
}'''

_TENTATIVAS = 2


class GradeIncompletaError(Exception):
    """A Contas a Pagar não mostrou todas as linhas; decidir com ela poderia duplicar um lançamento."""


class GradeContasPagarMixin:
    """Consulta a TES01501 por vencimento e devolve todas as linhas da grade."""

    def _ler_contas_a_pagar(self, page, periodo, por_lancamento=False):
        """Todas as linhas (texto) da grade da TES01501 com vencimento (ou lançamento) no período.

        Resultado suspeito é consultado de novo. Se persistir, vazio e fora do período são aceitos
        (há localidade sem provisão nenhuma), com aviso no log; os demais interrompem a leitura.

        Args:
            page: Página do Playwright.
            periodo: (início, fim), "dd/mm/aaaa".
            por_lancamento: Filtra pela Data de Lançamento em vez do vencimento.

        Returns:
            list[dict]: Linhas da grade.

        Raises:
            GradeIncompletaError: A grade não carregou ou não trouxe todas as linhas.
        """
        linhas, problema, impede = [], "", False
        for tentativa in range(1, _TENTATIVAS + 1):
            linhas, problema, impede = self._consultar_grade(page, periodo, por_lancamento)
            logging.info("Contas a Pagar de %s a %s%s: %d linha(s) lida(s).", *periodo,
                         " (lançamento)" if por_lancamento else "", len(linhas))
            if not problema:
                return linhas
            logging.warning("Contas a Pagar, leitura %d de %d: %s.", tentativa, _TENTATIVAS, problema)
        if impede:
            raise GradeIncompletaError(f"a Contas a Pagar {problema}")
        return linhas

    def _consultar_grade(self, page, periodo, por_lancamento):
        """Abre a TES01501, filtra e lê uma vez.

        Returns:
            tuple: (linhas, problema encontrado ou "", True se o problema impede usar as linhas).
        """
        self._executar_programa(page, "TES01501")
        if not page.evaluate(_JS_FILTRAR, [*periodo, por_lancamento]):
            return [], f"não abriu o filtro por {'lançamento' if por_lancamento else 'vencimento'}", True
        page.wait_for_load_state("domcontentloaded")
        time.sleep(2)
        self.esperar_loading(page)
        if self.fechar_modais_erro_siga(page):
            raise GradeIncompletaError("o SIGA exibiu erro inesperado na Contas a Pagar")
        contagem = page.evaluate(_JS_MOSTRAR_TODAS)
        if self.fechar_modais_erro_siga(page):
            raise GradeIncompletaError("o SIGA exibiu erro inesperado ao paginar a Contas a Pagar")
        contagem = contagem if isinstance(contagem, dict) else {}
        if contagem.get("carregando"):
            return [], "não terminou de carregar", True
        if contagem.get("lidas", 0) < contagem.get("total", 0):
            raise GradeIncompletaError(f"a Contas a Pagar mostrou {contagem['lidas']} de {contagem['total']} linhas")
        linhas = contagem["linhas"] if "linhas" in contagem else page.evaluate(_JS_LER_PROVISOES) or []
        # A grade não tem coluna de lançamento: só o vencimento dá para conferir com o período
        return linhas, *_problema_da_leitura(linhas, None if por_lancamento else periodo)

    def _lancadas_depois_do_pagamento(self, page, pagamentos):
        """Provisões cuja Data de Lançamento é posterior à do pagamento, que o SIGA não deixa baixar.

        A grade não mostra a data de lançamento, mas filtra por ela: consulta o que foi lançado a
        partir do dia seguinte ao pagamento mais antigo. Quase sempre nada bate e basta uma
        consulta; se bater, as datas de pagamento seguintes são consultadas só para esses casos.

        Args:
            page: Página do Playwright.
            pagamentos: Lista de (GUID da provisão, data do pagamento "dd/mm/aaaa").

        Returns:
            set[str]: GUIDs em maiúsculas. Vazio se a consulta falhar: a baixa segue, e o próprio
            SIGA recusa o que estiver errado.
        """
        por_dia = {}
        for guid, texto in pagamentos:
            if dia := _data(texto):
                por_dia.setdefault(dia, set()).add(guid.upper())
        atrasadas, hoje = set(), datetime.now()
        try:
            self.update_status("Conferindo a data de lançamento das provisões...", "#428BCA")
            while por_dia:
                dia = min(por_dia)
                inicio = dia + timedelta(days=1)
                if inicio > hoje:
                    break
                linhas = self._ler_contas_a_pagar(
                    page, (inicio.strftime("%d/%m/%Y"), hoje.strftime("%d/%m/%Y")), por_lancamento=True)
                lancadas = {str(linha.get("guid", "")).upper() for linha in linhas}
                atrasadas |= por_dia.pop(dia) & lancadas
                # Quem não foi lançado depois do dia mais antigo também não foi depois dos seguintes
                por_dia = {d: suspeitas for d, guids in por_dia.items() if (suspeitas := guids & lancadas)}
        except Exception as erro:
            logging.warning(f"Não consegui conferir a data de lançamento das provisões: {erro}", exc_info=True)
        return atrasadas


def _problema_da_leitura(linhas, periodo):
    """O que há de suspeito nas linhas lidas: (problema ou "", True se impede usá-las)."""
    if not linhas:
        return "não trouxe nenhuma linha", False
    guids = [linha["guid"] for linha in linhas if linha.get("guid")]
    if len(set(guids)) < len(guids):
        return "repetiu linhas ao trocar de página", True
    inicio, fim = (_data(periodo[0]), _data(periodo[1])) if periodo else (None, None)
    if inicio and fim:
        fora = sum(1 for linha in linhas if (dia := _data(linha.get("vencimento"))) and not inicio <= dia <= fim)
        if fora:
            return f"trouxe {fora} linha(s) fora do período {periodo[0]} a {periodo[1]}", False
    return "", False


def _data(texto):
    try:
        return datetime.strptime(str(texto or "").strip(), "%d/%m/%Y")
    except ValueError:
        return None
