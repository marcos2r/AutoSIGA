# SIGA — estrutura das telas usadas pelo AutoSIGA

Leia sob demanda, quando a tarefa mexer na automação do SIGA (`bot/`). Levantado em 19/10/2026, SIGA versão 6.71.0, navegando só em modo leitura. Nenhum dado financeiro ou pessoal foi registrado aqui.

## Visão geral

- **Nome**: Sistema Integrado de Gerenciamento Administrativo (CCB). URL: `https://siga.congregacao.org.br/`.
- **Login**: e-mail/usuário + senha + **reCAPTCHA**. O bot reaproveita a sessão do perfil (`siga_browser_data/`) e, se o Edge do AutoSIGA ainda estiver aberto, a própria janela; um login novo exige interação humana. Login recusado (manutenção, senha errada) recarrega a página com o motivo em `#form_login .alert-danger`; na manutenção vem a previsão, ex.: "11:50 PM (Horário de Brasília)".
- **Duas gerações de tela**:
  - **Legado ASP.NET**: `/<MÓDULO>/<PROGRAMA>.aspx` (ex.: `/TES/TES01701.aspx`), com jQuery, Bootstrap e Select2. É onde o bot trabalha hoje.
  - **Front novo**: `/SIS/Programa.aspx?programa=<COD>` carrega um iframe **cross-origin** de `https://siga-front.congregacao.org.br/login/token/...`. Do contexto da página principal não dá para ler o DOM do iframe; com Playwright é preciso usar `page.frame_locator(...)`. Usam o front novo: Importação Extrato, Cartão de Débito e Transferências, Boletos e Repartição Ofertas.
- **Executar rotina**: o campo `#f_executar_programa` (cabeçalho, placeholder "Executar") + botão `#btn_executar_programa` abre qualquer programa pelo código. Também é possível navegar direto pela URL `.aspx`.
- **Contexto de trabalho (cabeçalho)**: o **Mês de Trabalho** (competência) e a **Localidade/Unidade Fiscal** ativas valem para todos os lançamentos. Trocam pelo modal "Mês de Trabalho" (campos Usuário, Unidade Fiscal, Localidade e Mês de Trabalho; `select#f_competencia_webmaster`, confirmar em `#btn-adicionar-competencia`).
- **Avisos fixos**: um banner vermelho "O(s) mês(es) de MM/AAAA ainda não foram fechados!" e um de LGPD. Um mês **fechado** recusa lançamentos com um aviso bootbox ("Fechamento de competência já realizado", "fora da Competência" ou "Fechamento mensal"). O fechamento é **por localidade** (normalmente, ADM fechada implica as demais fechadas). O bot guarda em memória, só durante a execução, o par localidade + mês recusado e pula os outros lançamentos dele.
- **Carregamento**: overlay "Aguarde..." após cada navegação (`esperar_loading`).
- **Rodapé**: cada tela mostra seu código (ex.: `TES01703 - Versão 6.71.0`), útil para confirmar em que tela se está.
- **Selects**: a maioria é `<select>` nativo envolvido por Select2 (inputs `s2id_autogen*`); alguns são AJAX (fornecedor). As opções seguem o formato `"<código> - <descrição>"`.

## Menu Tesouraria (códigos)

| Item | Programa |
|---|---|
| Caixas e Bancos | TES01701 |
| Contas a Pagar | TES01501 |
| Transf. Numerários | TES01301 |
| Doações | TES03501 |
| Retenções | TES03701 |
| Fech. Administração | TES02301 |
| Importação Extrato | TES05601 (front novo) |
| Cartão de Débito e Transferências, Boletos, Repartição Ofertas | front novo (`Programa.aspx`) |
| Relatórios | Dashboard TES00201, Extrato TES01201, Contas a Pagar TES01801, Adiantamento TES03801, Fluxo de Caixa TES01901, Mapa Coletas TES00501, Despesas TES00901, Depósitos TES00701, Razão Gerencial TES03101, Balancete Financ. TES02901, Receitas/Despesas TES03601 |
| Cadastros | Operadora Estabelecimento Coleta TES04301 |

## TES01701 — Caixas e Bancos (consulta)

- Grade de movimentos: Data, Lançto, Nº Documento, Histórico, Origem, Entrada, Saída, Saldo. Filtro por conta (`select#f_conta`) e período (`#f_data1`, `#f_data2`). É a fonte da conciliação OFX × SIGA.
- **O filtro abre no mês atual** (01/10 a 31/10/2026 em 23/10/2026), inclusive logo depois de gravar uma movimentação. `#f_data1`/`#f_data2` têm máscara e calendário: o bot põe a data por JS (`value` + `datepicker('update')` + `change`), lê de volta antes de Consultar e recusa a grade que trouxer linha fora do período. Sem isso, o extrato de setembro foi comparado com a grade de outubro e os 14 movimentos saíram duplicados.
- **Saldo na grade** (levantado em 23/10/2026, só consulta):
  - A 1ª linha do `tbody` é "Saldo Anterior", feita de `th` (sem `td`), com o saldo antes do período na coluna Saldo. Os leitores que exigem 8 `td` a ignoram.
  - As linhas seguem a ordem de data; a coluna Saldo é acumulada a partir do saldo anterior.
  - O `tfoot` tem uma linha "Total": Entrada e Saída somam só o período, e a coluna Saldo é o **saldo final** (anterior + entradas − saídas). Ele bateu com o `LEDGERBAL` do OFX e com o "Saldo Atual" do XLS de aplicação.
  - Período sem movimento: a grade traz só o "Saldo Anterior", e o `tfoot` continua com o saldo, então ele é sempre legível.
  - Valores no formato brasileiro (`10.977,40`), negativo com `-` na frente (`-27,50`); `-` sozinho significa zero.
- No `select#f_conta`, os grupos aparecem como opções de 3 dígitos (`100 - CAIXA`, `101 - BANCOS CONTA MOVIMENTO`, `103 - APLICAÇÕES FINANCEIRAS`), não como `optgroup`; o único `optgroup` é o INATIVO.
- Blocos de saldo por grupo de conta: **Caixas** (1000 Caixa Geral, 1001 Numerários a Depositar, 1002 Numerários Coletas, 1009 Caixa de Manutenção), **Bancos Conta Movimento** (101xx, um por conta corrente, rótulo `"<cód> - <BANCO> - AG: <ag> CC: <conta> <finalidade>"`) e **Aplicações Financeiras**.
- Botão **Novo**: Receita (TES01703), Despesa (TES01702), Despesa em Lote (TES01705), Movimentação Interna (TES01704). **Imprimir**: PDF/Excel.

## TES01703 — Receita (novo)

| Campo | Elemento | Obs. |
|---|---|---|
| Origem | `#f_pessoa` | opcional |
| Receita * | `select#f_receita` | conta de receita (~42) |
| Histórico * (crédito) | `select#f_historico_credito` | ~112 históricos |
| Centro Custo * | — | bloqueado = localidade ativa |
| Data Recebimento * | `#f_data` | |
| Forma Recebimento | `select#f_formapagamento` | Dinheiro, Cheque, Transf. Bancária, TED, DOC, Crédito em Conta, PIX |
| Nº Documento * | `#f_documento` | |
| Valor * | `#f_valor` | máscara `R$` |
| Conta * | `select#f_conta` | carrega após escolher a receita |
| Histórico * (débito) | `select#f_historico_debito` | |
| Complemento | `#f_complemento` | |
| Anexos | `#f_anexos` (file) | |

Botões: Salvar, Salvar e Novo, Cancelar. O bot usa esta tela para rendimentos de aplicação (XLS Sicredi).

## TES01704 — Movimentação Interna (novo)

Transferência entre contas (aplicações e resgates do extrato).
- Cabeçalho: Data * `#f_data`, Forma Transferência `select#f_formapagamento` (inclui SAQUE), Nº Documento `#f_documento` (opcional; o bot deixa em branco, como no lançamento manual), Valor * `#f_valor`, Favorecido * `#f_nomefavorecido`.
- **Origem**: Conta * `select#f_contaorigem`, Histórico * `select#f_historicoorigem`, Complemento `#f_complementoorigem`.
- **Destino**: Conta * `select#f_conta`, Histórico `select#f_historico` (**bloqueado**, fixo em "032 - TRANSFER..."), Complemento `#f_complemento`.
- **As contas nascem vazias** (só "* Selecione *"). O `change` de `#f_formapagamento` chama `Siga.CTB.Conta.SelecionarFormaPagamentoTesouraria` (origem) e `...DestinoParaTesouraria` (destino) e monta as opções (`"  10313 - SICREDI ..."`, as sintéticas 101/103 vêm `disabled`). Para TRANSF. BANCÁRIA (5) vêm as contas 101 e 103 da localidade. Pesquisar no Select2 antes disso falha (visto em 23/10/2026): o bot espera as opções, dispara a forma de novo se não vierem e escolhe pelo `value` do código exato. `#f_data` tem máscara `__/__/____`; a injeção com `datepicker('update')` funciona.

## TES01702 — Despesa (novo, levantado só em leitura em 23/11/2026)

Despesa paga direto em Caixas e Bancos (sem provisão): é onde entram as tarifas do extrato (IT.TES.05/16).
- Documento: Data Documento * `#f_data`, Tipo Documento * `select#f_tipodocumento` (AVISO DE DÉBITO, CONHECIMENTO DE TRANSPORTE, CONTRATO, DECLARAÇÃO DE TRÂNSITO, GUIA, NOTA FISCAL, NOTA SERVIÇO, PEDIDO DE COMPRA, RECIBO), Nº Documento * `#f_documento`, Valor Documento * `#f_valor`.
- Rateio: `select#f_despesa_rateio` (164 contas; para tarifa, **3030 - DESPESAS BANCARIAS**; existe também 3031 - DESPESA TARIFA CARTÃO COLETA), `select#f_centrocusto_rateio` (46: ADM, DR e as casas `BR 10-XXXX`), `#f_percentualRateio`, `#f_valorRateio`, Histórico * `select#f_historico_debito` (113; **012 - DESP.BANCÁRIAS**), Complemento `#f_complemento2`. **Fornecedor \* `#f_fornecedor`** (input hidden com Select2 por AJAX: digita e tecla Enter; a primeira leitura não o achou e a gravação de 23/11/2026 foi recusada sem ele). Para tarifa do Sicredi: "SICREDI CENTRO-SUL MS/BA" (a cooperativa, CNPJ 26.408.161/0001-02); existe também "BANCO COOPERATIVO SICREDI".
- Pagamento: Data Pagamento * `#f_datapagamento`, Forma Pagamento * `select#f_formapagamento` (DINHEIRO, CHEQUE, TRANSF. BANCÁRIA, TRANSF. TED, TRANSF. DOC, PGTO. ELETRÔNICO, **DÉBITO AUTOMÁTICO**, PIX, VALORES CONSIGNADOS A OUTRAS ADMS, BOLETO), Nº Documento * `#f_documento2`, Nº Cheque `#f_numerocheque`, Favorecido `#f_nomefavorecido`, Conta * `select#f_conta` (nasce vazia, como na TES01704: carrega depois da forma), Histórico * `select#f_historico`, Complemento `#f_complemento`, Multa `#f_multa`, Juros `#f_juros`, Desconto `#f_desconto`, Total `#f_total`, anexo `#f_anexos`.
- Botões: Confirmar, Salvar, Salvar e Novo. Erro de validação abre um bootbox ("Formulário Incompleto") que não pode ser tratado como sucesso.

## TES01301 — Transf. Numerários (consulta, levantada em leitura em 24/11/2026)

- Novo: Entre Departamentos (`TES01302.aspx`) e Entre Administrações (`TES01303.aspx`).
- Aba Remessas: Dt. Emissão, Dt. Baixa, Destinatário, Tipo Transferência, Complemento, Valor, Status Origem, Status Destino.
- Aba Recebimentos: Dt. Emissão, Dt. Recebim., Remetente ("RIO BRILHANTE » ADM - RIO BRILHANTE - MS"), Tipo (OUTRAS REMESSAS), Complemento, Valor, Status ("Pendente Recebimento"). Opções de cada linha: Visualizar, **Confirmar Recebimento** (`TES01313.aspx?codigo=<GUID>`), Recusar (`TES01321.aspx?codigo=<GUID>`), Comprovante, Anexos.

## TES01313 — Confirmar Recebimento (levantada em leitura em 24/11/2026)

- Só leitura: Lote `#f_lote`, Data Emissão `#f_emissao`, Tipo `#f_opcao`, Valor `#f_valor`, Origem `#f_origem`, Finalidade `#f_contadestino` (4203 - TRANSF.RECEBIDAS ADMINISTRATIVAS), Forma `select#f_codigoformapgto` (bloqueada), Histórico `#f_historico` (032 - TRANSF.VLR).
- Editáveis: Data Recebimento `#f_recebimento` (máscara, datepicker), Documento * `#f_documento`, Conta de Recebimento * `select#f_conta` (101 e 103 da localidade; vem sugerida pelo remetente), anexo `#f_anexos`.
- Botão do formulário: `button[type=submit].btn-success` "Confirmar" (o outro "Confirmar" é o do modal de competência, `#btn-adicionar-competencia`).

## TES01502 — Contas a Pagar › Provisão (novo)

Usada para as faturas de energia.
- Data Lançamento * `#f_lancamento`, Data Documento * `#f_emissao`, Tipo Documento * `select#f_tipodocumento` (Aviso de Débito, Conhecimento de Transporte, Contrato, Cupom Fiscal, Declaração de Trânsito, Guia, Nota Fiscal, Nota Serviço, Pedido de Compra, Recibo), Nº Documento * `#f_documento`, Valor * `#f_valor`.
- **Rateio** (linha despesa × centro de custo): `select#f_despesa_rateio` (~163 contas de despesa, ex.: 3006 Energia Elétrica), `select#f_centrocusto_rateio` (ADM + localidades `BR 10-XXXX - <nome>`), `#f_percentual_rateio`, `#f_valor_rateio`.
- **Fornecedor**: Select2 AJAX (`f_fornecedor`), com link "Novo Fornecedor".
- **Parcelas**: `select#f_parcelas` (001–240). Cada parcela N tem `#f_parcela_N` (bloqueado), `#f_datavencimento_N`, `#f_valor_N` e `#f_observacao_N`; o bot usa só a parcela 1.
- **Provisionamento**: Conta de Provisão * `select#f_credito` (200 Fornecedores, 2000 Fornecedores Materiais Diversos...), Histórico * `select#f_historico`.
- Anexos `#f_anexos`; Salvar / Salvar e Novo.

## TES01501 — Contas a Pagar (consulta)

- Grade: Dt. Docto, Dt. Vcto, Parcela, Nº Doc., Fornecedor, Nº Pedido, Origem (Documento/Provisão/Adiantamento), Vlr. Parcela, Vlr. Pago, Vlr. a Pagar, Status (ex.: Pago). Paginação de 10/25/50/100, busca livre, checkbox por linha (`f_lista`).
- Botões: **Novo** (Provisão TES01502, Adiantamento TES01512), **Filtros** (modal `form#f_main`: Tipo Período, Período, Fornecedor, Conta Provisão, Centro Custo, Valor Fatura, Agrupamento, Status da Fatura; botão Consultar), Imprimir, Pagos Rateio, **Manutenções** (Aprovar/Desaprovar em Lote, Baixar em Lote Agrupado/Individual).
- Opções por linha: Visualizar, Estornar (TES01507), Imprimir, Anexos.
- O bot usa esta tela para checar duplicidade e para a auditoria final das faturas.
- **Ciclo da provisão** (levantado em 23/10/2026, só consulta): status **Lançado** → **Aprovado** → **Pago** (ou Pago Parcialmente). As opções por linha mudam com o status:
  - Lançado: Visualizar, Editar (TES01505), Excluir (TES01504), **Aprovar (TES01508)**, Anexos;
  - Aprovado: Desaprovar (TES01509), **Baixar (TES01506)**;
  - Pago: Visualizar, Estornar (TES01507), Anexos.

  Os links levam `?codigo=<GUID da parcela>`. As faturas de energia lançadas pelo AutoSIGA ficam como **Lançado**, então só podem ser baixadas depois de aprovadas.

- Filtros (`form#f_main`): `f_tipodata` (Dt. Vcto, Dt. Emissão, Dt. Lcto, Dt. Pagamento), `f_data1`/`f_data2`, `f_fornecedor`, `f_contaprovisao`, `f_centrocusto`, `f_valorfatura1`/`f_valorfatura2`, `f_agrupamento`, `f_statusfatura` (Aprovado, Lançado, Pago, Pago Parcialmente).
- Visualizar (modal TES01503): rateio (despesa 3006 - ENERGIA ELÉTRICA e centro de custo), pagamentos parciais (data, valor pago, multa, juros, desconto, total) e anexos. Não mostra a forma nem a conta de pagamento.
- **Paginação no servidor** (levantado em 24/10/2026): o DataTables 1.9 da grade é `bServerSide`, então `fnGetNodes()` traz só a página da tela (até 100). Para ler tudo, o bot ajusta `fnSettings()._iDisplayLength = 1000` e chama `fnDraw()`; se ainda vierem menos linhas que `fnRecordsDisplay()`, não decide nada (`GradeIncompletaError`).
- **Provisão de energia lançada pelo AutoSIGA × à mão** (24/10/2026, só consulta):
  - pelo robô: Tipo Documento NOTA FISCAL, Nº Doc. = número da fatura (9 dígitos, ex.: `018666467`), datas de emissão e vencimento da fatura, Observação "PROVISÃO ENERGIA ELÉTRICA - UC … - REF … - CONSUMO …", PDF anexado;
  - à mão pelas tesoureiras: Tipo Documento GUIA, Nº Doc. com **o código de débito automático da UC** (`1012345678` para o débito `00012345678`), data do documento e vencimento no dia do débito, sem observação, comprovante anexado.

  Antes de provisionar, o robô considera a fatura lançada se houver provisão da Energisa com o mesmo número, ou com o código de débito no Nº Doc. e o mesmo valor (`controllers/provisao_energia.py`).

## TES01508 — Aprovar provisão (formulário, testado em 23/10/2026)

- Abrir `TES01508.aspx?codigo=<GUID>` **não aprova**: é um formulário de confirmação.
- Só leitura: `#f_lote`, `#f_documento` (Nº Doc., o número da fatura), `#f_valor`, rateio, `#f_credito` (conta provisão), `#f_historico`, fornecedor, `f_dataVencimento`, observação e anexos. O formulário `form#f_main` (POST para a própria página) leva os hidden `f_codigo=<GUID>` e `gravar=S`.
- Único campo editável: `#f_motivo` (textarea, opcional).
- O botão verde **Aprovar** (submit, sem id) grava. Em seguida aparece o bootbox "Informações armazenadas com sucesso!" (botão Ok, `data-bb-handler="botao"`); o Ok volta para a TES01501, onde a linha passa a **Aprovado**, com Desaprovar e Baixar.
## Como o extrato vira lançamento no SIGA (ADM, levantado em 23/10/2026)

Cruzamento do OFX de maio/2026 de uma conta corrente da ADM com a grade da TES01701 (data e valor, um a um): 328 de 331 movimentos tinham par exato. O que cada movimento do banco vira:

| Movimento no OFX (`MEMO`) | No SIGA (origem · histórico) | Quem lança hoje |
|---|---|---|
| `RECEBIMENTO PIX…` (ofertas) | OFERTA · DEPÓSITO/PIX - OFERTA | AutoSIGA (TXT na TES05602) |
| `APLICACAO FINANCEIRA` / `RESG.APLIC…` | CAIXAS · APLICAÇÃO / RESGATE | AutoSIGA |
| `LIQUIDACAO BOLETO…` (traz CNPJ e nome do beneficiário) | FATURA · NF … (baixa de provisão) | manual |
| `PAGAMENTO PIX…` a fornecedor (traz CNPJ/CPF e nome) | FATURA · NF … (baixa) ou LANÇAM · PGTO.RECIBO | manual |
| `DEB.CTA.FATURA-…` (fatura do cartão, 1 débito) | FATURA · PGTO FAT. CARTÃO, **uma baixa por compra** no mesmo dia, somando o débito | manual |
| `DEBITO CONVENIOS-ENERGI 70 ID <código> ENERGISA…` | até jun/2026: CAIXAS · PGTO.GUIA ENERGISA; desde jul/2026: FATURA · NF (baixa da provisão) | manual |
| `DEBITO ARRECADACAO-DARF…`, guias ISSQN/FGTS | LANÇAM · PGTO.GUIA | manual |
| PIX/TED a pessoas (salário, férias) | LANÇAM · PGTO.RECIBO SALARIO/FERIAS | manual |
| `TRANSF ENTRE CONTAS` / PIX de outra administração | TRANSF · TRANSF.VLR DOC | manual |

- O `<código>` do débito de energia é o **código de débito automático da UC**, impresso na fatura ("DÉBITO AUTOMÁTICO UTILIZANDO O CÓDIGO: 0000000000-0"; sem o traço, é o ID do OFX).
- Energia: as faturas das casas de oração são baixadas na conta corrente de **manutenção**, uma baixa por fatura, no dia do débito (dia 26); a da ADM, na conta regional, no vencimento (dia 22). De jul a set/2026, 80 faturas foram baixadas assim.
- Lançamentos manuais às vezes ficam com data diferente da do banco (1 a 2 dias, fim de semana): a comparação de "sem par" precisa de tolerância de data.

### Quem lança os depósitos

Os depósitos das coletas são lançados pelo coletor de cada casa de oração, no módulo Igreja (livro de coleta), e aparecem sozinhos na Tesouraria. A Tesouraria confere e só lança o depósito do valor que ficou em caixa na administração. Por isso depósito sem lançamento, ou com valor diferente, é "conferir com a casa", nunca "lançar no SIGA" (`controllers/acoes_relatorio.py`).

## TES01506 — Baixar provisão (formulário)

- Cabeçalho só para leitura (lote, datas, documento, valor, conta provisão, fornecedor, parcela, vencimento). Campos da baixa: `#f_datapagamento` (obrigatório), `#f_valorapagar` (obrigatório, vem com o saldo), `#f_multa`, `#f_juros`, `#f_desconto` e `#f_total` calculado.
- **Data Pagamento** `#f_datapagamento` tem máscara (`__/__/____`) e calendário, e a página abre com o foco nela. Data posta por JS aparece na tela mas não é a que o SIGA grava: com `value` + eventos a baixa saiu com a data de hoje (24/10/2026); com `datepicker('update')` saiu com o vencimento (01/10/2026), embora a tela mostrasse 22/10. **Digitada pelo teclado fica** (testado em 24/10/2026, sem gravar): foco + seleção, Backspace, os dígitos (`22102026`), Tab; continua depois de outro foco e saída e vai no `serialize()` do `#f_main`. Não use Escape: a máscara volta ao valor anterior. O bot digita assim, relê antes do Novo Pagamento e antes de Confirmar e, depois de gravar, reabre a parcela e procura em **Pagamentos Parciais** (tabela Data, Valor Pago, Multa, Juros, Desconto, Total; a linha de total vem sem data) um pagamento com a data e o valor do débito; se não achar, a baixa vira pendência pedindo estorno. O botão Novo Pagamento só abre o modal sem a classe `disabled` (valor restante > 0). Data anterior ao lançamento é apagada pelo SIGA; fora do Mês de Trabalho ativo abre o bootbox "Data … está fora da Competência MM/AAAA! Deseja continuar?" e o bot não grava.
- **Novo Pagamento** abre um modal: `#f_codigoFormaPgto` (11 Adiantamento, 2 Cheque, **9 Débito Automático**, 1 Dinheiro, 8 Pgto. Eletrônico, 14 PIX, 5 Transf. Bancária, 7 DOC, 6 TED), `#f_valorpagamento`, `#f_conta` (Conta de Pagamento: as 101 e 103 da localidade, carregadas depois de escolher a forma), `#f_historicobaixa` (ex.: 023 - PGTO.NF., 026 - PGTO.DUPL.), `#f_complementobaixa`; com **Débito Automático** aparece o **Nº Documento \*** `#f_documento_baixa` (até 20 caracteres, obrigatório: sem ele o Inserir recusa com o bootbox "Formulário Incompleto"; o AutoSIGA põe o número da fatura); cheque, banco/agência/conta e nº do documento aparecem conforme a forma. **Inserir** põe o pagamento na grade (Forma, Conta, Valor) e **Confirmar** grava a baixa. Aceita anexo do comprovante (`#f_anexos`).
- Uma provisão aceita vários pagamentos (parciais). Abrir o formulário e sair sem Confirmar não grava nada.
- Seletores (levantados em 23/10/2026): botão `#btn-novo-pagamento`; modal `#modal-formapagamento` (classe `in` quando aberto), com os selects Select2 `#f_codigoFormaPgto`, `#f_conta` (opções com o código no rótulo, como na TES01701, mais os títulos de grupo 101/103) e `#f_historicobaixa` (rótulo "021 - NF"); `#f_valorpagamento` vem com o saldo. O **Inserir** é `#btn-confirmar` e só mexe na página (sem AJAX): põe a linha em `#t_pagamentos` (a linha `#row-vazia` é o aviso de grade vazia) e atualiza `#f_valortotal`, `#f_valorrestante` e o hidden `#f_calculo`. O **Confirmar** é o submit verde de `form#f_main`.

## Manutenções em lote da TES01501 (levantado e gravado pela primeira vez em 02/11/2026)

- Caminho na tela: marcar as caixas `f_lista` das parcelas, abrir **Manutenções** e escolher a rotina. Por baixo, a seleção fica na variável global `listaSelecionados` (GUIDs); o clique em `.b_manutencoes` (ids `aprovar`, `desaprovar`, `baixar_agrupado`, `baixar_individual`) chama `TES01501.asmx/ValidarManutencao` com `{opcao, listaSelecionados}`, que devolve `{Disabled, Mensagem, Programa}`. Com `Disabled` falso, o `#form4` (hidden `listaselecionados`) é enviado ao programa e o modal `<Programa>.aspx?retornar=S` abre.
- Programas: **Aprovar em Lote TES01517**, **Baixar em Lote Agrupado TES01519**, **Baixar em Lote Individual TES01520**.
- A baixa em lote só aceita parcelas **Aprovado**. Com uma Lançado na seleção, a validação recusa ("Existem itens selecionados com Status diferente de Aprovado"). Quem vem de Lançado passa antes pelo Aprovar em Lote.
- **TES01519 (Baixa em Lote Agrupada)**: um pagamento só para todas as parcelas, que é o caso de um boleto ou PIX que quita várias provisões. Grade "Itens Selecionados" (Dt. Lcto, Dt. Docto, Dt. Vcto, Parcela, Documento, Fornecedor, Origem, Valor, Multas, Juros, Descontos, Total) com campos por parcela `f_multa_<GUID>`, `f_juros_<GUID>`, `f_desconto_<GUID>` e o total em `f_totalhidden_<GUID>`; o rodapé soma tudo (teste com 7 parcelas da Luz Nova: 1.279,31, igual ao PIX).
- Pagamento: `#f_datapagamento` (datepicker com máscara, padrão 01 do Mês de Trabalho), `#f_formapagamento` (1 Dinheiro, 2 Cheque, 5 Transf. Bancária, 6 TED, 7 DOC, **8 Pgto. Eletrônico**, 9 Débito Automático, **14 PIX**), `#f_conta` (carrega depois da forma), `#f_historico` (ex.: **23 = 023 - PGTO.NF.**, **26 = 026 - PGTO.DUPL.**, 24 = 024 - PGTO.RECIBO), `#f_complemento`, `f_multa`/`f_juros`/`f_desconto`/`f_total` gerais, anexos, e campos que aparecem conforme a forma (`#f_documento`, `#f_numerocheque`, `#f_nomefavorecido` já preenchido com o fornecedor, banco/agência/conta). Select2 em todos os selects.
- **Confirmar** (submit verde) grava por AJAX e mostra "Informações armazenadas com sucesso!", que volta para a TES01501. Testado em 02/11/2026 com um PIX de 7 parcelas: todas ficaram Pago, com a data do extrato em Pagamentos Parciais.
- **Data de pagamento da TES01519**: digitada em campo vazio, algumas datas somem sem aviso (05/10 e 20/10 ficaram em branco, 26/10 ficou). `val(data).trigger("change")` no `#f_datapagamento` roda a mesma validação (`Siga.UTIL.ValidaData`) e a data fica; o AutoSIGA digita primeiro e usa isso só quando o campo fica vazio.
- **Anexo da fatura do cartão**: na baixa das compras do cartão o AutoSIGA anexa o XLS da fatura no `#f_anexos` do modal, com o nome `<conta SIGA> - <BANCO> CC <conta corrente> - CARTAO <final> - FATURA <vencimento>.xls` (o arquivo já foi renomeado na origem ao iniciar o lote, `controllers/nome_extrato.py`, como todos os extratos do lote). Falha no anexo só vai para o log; a baixa segue.
- **Data de lançamento posterior ao pagamento** (visto em 26/12/2026: notas lançadas em 22/12 e fatura do cartão debitada em 14/12): a TES01519 recusa com "A Data do Pagamento informada tem que ser posterior a Data de Lançamento". O aviso só tem o botão "Ok", como o de sucesso, mas o modal da baixa continua aberto e nada é gravado. Antes de aprovar, o AutoSIGA consulta a TES01501 pelo filtro "Dt. Lcto" (a grade não tem essa coluna) e deixa essas notas como pendência. Não foi verificado se o SIGA aceita lançamento no mesmo dia do pagamento.
- **Grade da TES01501 carregando**: até a primeira página chegar do servidor, o DataTable informa total 0, igual a "nenhuma provisão". A leitura espera `bDrawing` ficar falso e consulta de novo se vier vazia (`bot/grade_contas_pagar.py`).
- **Select2 abre no foco**: o Tab depois da data cai na forma de pagamento e abre a lista; a `#select2-drop-mask` cobre o Confirmar. Feche as listas (`select2("close")`) antes de clicar.

## TES05601 / TES05602 — Importação Extrato (front novo)

- Consulta: Número, Data, Nome Arquivo (`AAAA/M - AAAAMMDD_HHMMSS`, montado pelo próprio SIGA: o mês é o da Data **menos 1** e o carimbo é o momento da importação; Data 31/10/2026 vira `2026/9 - ...`, e é assim em todo o histórico desde 2023), Valor; botões Novo, Filtros e Exportar.
- **Novo** abre o modal "Importar Extrato" (TES05602): Data, Banco (select) e Histórico **fixo em "156 - DEPÓSITO/PIX - OFERTA PIEDADE/DIVERSOS"**, além do anexo do arquivo. Botões: Salvar e Novo, Salvar e Fechar, Fechar.
- O bot (`bot/ofertas.py`, botão "Importar Ofertas no SIGA") importa aqui um TXT por conta corrente: Data = último dia do mês do extrato (no mês em curso, a data da última oferta), Banco = opção que contém o código mapeado no card (ex.: `10130`). Pula quando a grade já tem o mesmo valor numa linha datada a partir do 1º dia da competência (o SIGA não aceita data futura: digitado 30/11/2026 em 25/11/2026, gravou 25/11/2026; por isso, com o mês em curso, a Data vai com a data da última oferta; mês fechado segue com o último dia), e audita se surgiu uma linha nova com o valor total.
- Formato do TXT (IT.TES.05, itens 5 e 6): `DATA;HISTÓRICO;VALOR` e, quando a casa é conhecida, um quarto campo com o código (`...;300,53;BR 10-0064`). O AutoSIGA só o preenche com o relatório "Movimentações PIX" do Sicredi carregado junto do extrato (`controllers/casas_pix.py`); sem o relatório, todas as linhas têm três campos. O mesmo arquivo pode misturar linhas com e sem casa (importado em 27/12/2026). Casa com cadastro administrativo faz o SIGA recusar o arquivo inteiro ("Não é permitido lançar receitas em cadastro administrativo. Código(s)...", num aviso, com o modal aberto): o robô tira a casa dessas ofertas e reenvia.
- O Banco lista só as contas que recebem ofertas da localidade ativa (hoje 10129, 10130 e 10315).
- A importação de ofertas **só é feita na ADM**: o bot pula as contas correntes da DR e das demais localidades e as conta como "Fora da ADM" no resumo.
- **Não abra pelo campo Executar**: ele carrega `/TES/TES05601.aspx`, que dá 404 e deixa a Área de Trabalho na tela (visto em 02/11/2026). O bot abre pelo link do menu, `/SIS/Programa.aspx?programa=TES05601&f_inicio=S`, depois de esperar o blockUI da troca de competência.
- A grade é ngx-datatable (sem `<table>`): cada linha é um `datatable-body-row`, com Número, Data, Nome Arquivo e Valor separados por quebra de linha. Mostra até 100 por página (100 registros na ADM em 02/11/2026) e as importações novas ficam no fim: a leitura volta à 1ª página e percorre todas pelo paginador (`datatable-pager`, botões `aria-label="go to first page"`/`"go to next page"`, desabilitados com `li.disabled`). Falha na leitura interrompe a conta, para não importar em duplicidade.
- Modal TES05602 (`ngb-modal-window`): Data é `#dataImportacao` (ngbDatepicker **sem máscara**: digitar só os números deixa "31102026" inválido; vai com as barras). Banco é `ng-select[name="codigoContaBanco"]`: digite o código no input dele e clique na `.ng-option` (ex: "10129 - SICREDI - AG: 0000 CC: 00000-0 REGIONAL"). Na ADM o Banco lista só 10129 (Regional), 10130 (Captação) e 10315 (Poupança); conta fora da lista (ex: 10123, manutenção) é pulada como "Conta sem importação", sem contar falha. O robô lê essa lista uma vez por localidade (abre o modal, lê as `.ng-option` e fecha sem salvar) e pula as contas fora dela sem abrir a tela; se a leitura falhar, cada conta tenta no modal como antes. Com a lista do Banco aberta, o primeiro clique só fecha a lista: clique no título antes do Fechar. Depois do anexo o modal mostra a prévia das ofertas e fica mais alto que a tela; o clique normal em "Salvar e Fechar" falha ("outside of the viewport"), então ele é feito pelo DOM (`b.click()`). Não use Esc no modal (fecha tudo), e o botão Fechar só com nome exato: "Fechar" sem `exact` casa com "Salvar e Fechar".
- Não confundir com a **TES05301** (Cartão de Débito e Transferências › Ofertas Obra da Piedade e Diversos, front novo): Novo › Depósito/Cartão abre um lançamento manual (Data, Valor, Banco, Casa de Oração opcional, Anexos), sem arquivo.

## CTB00301 — Plano de Contas (consulta)

Menu Contabilidade › Cadastros › Plano de Contas. Nem todo usuário tem acesso; quem tem vê o plano inteiro, de qualquer localidade ativa.
- Grade `#grid1` (DataTables **server-side**, ~491 registros, paginada): Cód. Reduzido (`"101 30"` = grupo + sufixo, equivale ao código `10130` da Tesouraria), Cód. Contábil (`1.1.1.02.55`), Nome, **Localidade** (`ADM - DOURADOS - MS`, `DR - DOURADOS`, `PIA - DOURADOS` ou lista de tipos `ADM, SET, PIA...` nas contas genéricas), Cust, TES, CTB, Status.
- A busca livre `CC:` (`jQuery('#grid1').dataTable().fnFilter('CC:')`) traz numa página só todas as contas bancárias ativas (101 corrente e 103 aplicação) **com a localidade dona**, inclusive as das localidades que o usuário não abriu. É a melhor fonte para descobrir conta → localidade.

## Contas por localidade (TES01701)

Levantado em 23/10/2026.
- O `select#f_conta` lista só as contas da **localidade ativa**: na DR aparecem só as contas da DR; na PIA, só as da PIA. Exceção: a ADM também lista a conta corrente da DR (10127), mas não a aplicação dela.
- Contas desativadas ficam num `<optgroup label="INATIVO">`; a Contabilidade não as mostra.
- Os rótulos são texto livre e variam (`AG:0101` / `AG: 0101`, CC com e sem hífen, `CC: CONTA CAPITAL`): compare só os dígitos.
- Uma conta corrente pode ter várias contas 103 (ex.: aplicação e poupança da mesma CC).
- **Troca de localidade**: no modal "Outros Meses" há dois `form.modal-form`; o certo é o que contém `select[name="f_estabelecimento"]` (o outro recusa com "Formulário incompleto"). Depois de Confirmar, o SIGA redireciona para `/SIS/SIS99908.aspx`; é preciso abrir a rotina de novo. O AutoSIGA sempre desmarca `#f-mudarpadrao` ("lembrar a escolha"): a troca vale só para a sessão e não altera a localidade padrão do usuário.
- O modal lista ADM, DR, PIA, SEC, setores e casas de oração (`BR 10-0054 - VILA PLANALTO`). O AutoSIGA lê essas opções (só leitura) para cadastrar as localidades de energia novas. Ainda não foi visto o comportamento de um usuário sem acesso a uma localidade (o levantamento teve acesso a todas).

## Ainda não levantado

Despesa (TES01702), Despesa em Lote (TES01705), Repartição Ofertas, Boletos, Cartão de Débito e Transferências, Fech. Administração (TES02301) e os relatórios.
