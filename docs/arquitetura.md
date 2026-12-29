# Arquitetura do AutoSIGA

Bem-vindo ao guia arquitetural do **AutoSIGA**. Este documento foi desenhado para ajudar novos programadores a entender como o código-fonte está organizado após a grande refatoração de maio de 2026.

## 🏗️ Padrão Adotado: MVC (Model-View-Controller) Adaptado

O projeto originalmente era um arquivo monolítico de mais de 1.400 linhas. Agora, ele adota o padrão **MVC**, separando responsabilidades lógicas, de interface e de automação web.

```mermaid
graph TD
    A[main.py] --> B[ui/main_window.py]
    B -- "Ações e Cliques" --> C(Controllers)
    B -- "Interação Web" --> D(bot/siga_bot.py)
    C -- "Lê/Grava" --> E[(Models)]
    D -- "Notificações / Status" --> B
```

### 1. Models (Acesso a Dados e Persistência)
Localizado na pasta `/models`, abriga classes que lidam exclusivamente com I/O (Input/Output). Nenhum Model sabe o que é uma janela ou um clique.
- **`config_manager.py`**: Acessa e edita o `config.json`. As chaves de energia (e-mail, localidades, UCs, faturas processadas) ficam no mixin `config_energia.py`; o catálogo de contas lido do SIGA (`catalogo_contas`), no mixin `config_catalogo.py`.
- **`faturas_pendentes.py`**: Guarda no `config.json` as faturas de energia cuja UC ainda não foi mapeada (e as descartadas pelo usuário), para que nenhuma se perca entre importações.
- **`ofx_reader.py`**: Traduz arquivos físicos `.ofx` para dicionários nativos do Python usando a biblioteca `ofxparse`.
- **`xls_reader.py`**, **`xls_conta_corrente.py`** e **`xls_sicoob.py`**: Traduzem planilhas `.xls` (via `xlrd`) e `.xlsx` (via `openpyxl`) de extratos do Sicredi e do Sicoob (conta corrente, aplicação e relatório PIX) para o formato padronizado do sistema.

### 2. Controllers (Lógica de Negócios)
Localizado em `/controllers`, contém a inteligência de processamento matemático e expurgo.
- **`conciliador.py`**: Pega a lista do banco (Model) e a lista do HTML (SigaBot) e compara uma com a outra com tolerância de até 1 centavo, identificando o que precisa ser lançado.
- **`prova_real.py`**: Depois de conciliar, compara o saldo final do banco com o do rodapé da TES01701 e aponta os lançamentos do SIGA sem par no extrato (pareamento um a um por data e valor). Só lê e informa; o resultado de cada extrato (`ResultadoExtrato`) vai para o painel e para a aba "Prova Real" do Excel.
- **`baixa_energia.py`**: Lê os débitos de energia do OFX (`DEBITO CONVENIOS-ENERGI … ID <código>`) e decide, para cada um, qual provisão da Contas a Pagar ele quita, casando o código de débito automático (índice `models/indice_faturas_energia.py`, montado dos PDFs em `faturas_energisa/`), o valor e o número da fatura. Só decide BAIXAR com uma única provisão em aberto; o resto vira pendência com motivo. Sem fatura do mesmo valor, o motivo diz a situação da provisão no SIGA, e só fala em multa ou juros se ela estiver em aberto. Também monta o motivo da aprovação e os textos do painel e do Excel.
- **`baixa_contas_pagar.py`**: O mesmo para os boletos (`LIQUIDACAO BOLETO…`) e PIX (`PAGAMENTO PIX…`) do extrato, que não trazem código: casa o valor, o nome do beneficiário (por palavras, porque a grade da TES01501 não mostra CNPJ) e o vencimento a até 10 dias. O vencimento mais próximo decide, olhando também as provisões já pagas, para não baixar a parcela do mês seguinte de mesmo valor. Um pagamento que soma as parcelas do fornecedor num vencimento (todas, ou todas menos uma) vai em lote. Empate, intermediário (Supplier, FIDC), juros e falta de provisão viram pendência.
- **`catalogo_contas.py`**: Lê os rótulos das contas bancárias do SIGA (TES01701 e grade da CTB00301) em `ContaSiga`, comparando contas só pelos dígitos.
- **`localidades_siga.py`**: Converte as opções do seletor "Local de Trabalho" (lidas pelo bot ao trocar de localidade, callback `on_localidades_siga`) em localidades de energia: acrescenta as novas e corrige o nome, sem nunca remover; código repetido com nomes diferentes (ex.: setores) é ignorado.
- **`sugestao_contas.py`**: Cruza o extrato com o catálogo (correspondência pela CC, pontuação por grupo, produto e localidade já usada) e sugere as contas; no empate, não escolhe.
- **`estado_card.py`**: Valida os códigos (grupo 101/103, existência e localidade no catálogo) e decide o selo do card e se ele libera a conciliação.
- **`classificador_extrato.py`**: Fonte única do que cada linha do extrato é (oferta, aplicação, tarifa, boleto...), com as regras em `regras_extrato.json` (empacotado pelo spec).
- **`diferenca_extrato.py`** e **`conciliacao_bancaria.py`**: De onde vem a diferença da prova real, para o painel e o Excel; a mesma diferença nas 10 linhas do formulário FOR.TES.02, em aba própria no Excel do lote.
- **`periodo_energia.py`** e **`provisao_energia.py`**: Quais faturas do período provisionar e se já estão no SIGA.
- **`fatura_energia_controller.py`** e **`anexo_fatura.py`**: Baixam, extraem e organizam as faturas em `faturas_energisa/`; nome do PDF anexado no SIGA.
- **`transferencias_internas.py`**: Pareia as pontas de TRANSF ENTRE CONTAS do lote pelo código SI.
- **`matriz_extrato.py`**: A grade da TES01701 em memória durante um extrato: cada gravação do robô entra como linha projetada, no formato da grade, para as etapas seguintes decidirem sem reconsultar o SIGA. A releitura final substitui a matriz.
- **`prova_real.duplicidades`**: Das sobras do SIGA, as que repetem um lançamento já pareado com o banco (mesmo valor, até 3 dias, histórico igual): viram o pedido "Excluir no SIGA" no painel e no Excel. Só aponta; nunca exclui.
- **`relatorio_lote.py`**, **`acoes_relatorio.py`** e **`excel_estilo.py`**: O Excel do fim do lote. `acoes_relatorio` distribui cada item sem par em uma ação só (excluir repetido, par provável, provisionar, lançar, conferir), sem decidir nada no SIGA; `relatorio_lote` escreve as abas; `excel_estilo` cuida de datas, filtro, larguras e cores.
- **`casas_pix.py`**: Com o relatório "Movimentações PIX" do Sicredi (`models/xls_relatorio_pix.py`) no lote, acha a casa de oração de cada oferta por PIX pelo pagador, valor e dia de crédito (fim de semana e feriado caem no dia útil seguinte). Sem o relatório, não faz nada.
- **`exportador.py`**: Expurga palavras-chave (ex: "RESG.") e converte uma lista de transações em um arquivo `.txt` formatado em padrão ASP Brasileiro (separador por ponto e vírgula).

### 3. Bot (Automação / Headless)
Localizado em `/bot`. Devido à natureza robusta e assíncrona do Playwright, a automação ganhou um módulo exclusivo.
- **`siga_bot.py`**: Um esqueleto autônomo. Ele faz o bypass de campos complicados (Select2) e injeta dados. A classe `SigaBot` é composta por mixins: `siga_helpers.py` (Select2, loading, notificações, screenshot), `sessao.py` (conexão ao Edge à parte, aberto por `navegador.py`, e login; `aviso_login.py` lê o aviso da tela de login e encerra o robô se o SIGA está em manutenção), `fluxo_extratos.py` (laço do lote de extratos, contas correntes antes das aplicações, porque a aplicação e o resgate entram no SIGA pela transferência da conta corrente: consulta da TES01701 com a conta escolhida pelo código exato, conciliação, prévia só com "Revisar antes de gravar no SIGA" (desligada por padrão), depois as gravações decididas pela matriz em memória e uma conferência só, no final, em `conferencia_extrato.py`, com a prova real), `cronometro.py` (tempo por etapa no log e na aba "Tempos por Etapa" do Excel), `extratos.py` (lançamento nas TES01703/01704), `energia_auditoria.py` (TES01501), `energia.py` (TES01502), `provisoes_energia.py` (baixa as faturas do e-mail numa thread desde o início do lote e provisiona antes do primeiro débito de energia, ou no fim do lote), `baixa_provisoes.py` (antes da conciliação de um extrato de conta corrente: lê as provisões da Energisa na TES01501, mostra a prévia (se a revisão estiver ligada), aprova na TES01508, baixa na TES01506 e relê o status), `baixa_contas_pagar.py` (logo depois, os boletos e PIX: aprova o que está Lançado na TES01508 e baixa as parcelas de cada pagamento juntas pela Baixa em Lote Agrupada TES01519, conferindo parcelas, total e data antes de Confirmar e a data gravada depois), `provisoes_vencidas.py` (ao sair de cada localidade, já com as baixas feitas, lê a TES01501 dos últimos 4 meses (o mês da data final do extrato e os 3 anteriores) até a data final do extrato e lista o que venceu e não está Pago, para a conciliação da conta 2000 de fornecedores: seção no painel e aba "Provisões Vencidas" no Excel; regra em `controllers/provisoes_vencidas.py`), `transferencias_internas.py` (grava pela conta de origem na TES01704, histórico 032; outra localidade ou outro CNPJ vira pendência com motivo), `tarifas.py` (tarifas do extrato sem par no SIGA viram despesa na TES01702: 3030 DESPESAS BANCARIAS, histórico 012, débito automático; a tarifa gravada entra na matriz do extrato e a conferência final confere), `ofertas.py` (TES05602, front novo em iframe via `frame_locator`) e `descoberta_contas.py` (catálogo de contas pela CTB00301 ou, sem acesso, pela TES01701 em cada localidade, restaurando o contexto no fim; `tipo_lote="descoberta"`, só leitura, devolvido pelo callback `on_catalogo`).
  > **🚨 IMPORTANTE**: O Bot roda numa *Thread Paralela*. Ele se comunica com a Interface Gráfica através de **Callbacks** para não congelar o sistema operacional do usuário.

### 4. View (Interface Gráfica)
Localizado em `/ui`.
- **`main_window.py`**: É o antigo arquivo gigante, agora purgado de regras de negócio. Usa o `CustomTkinter` para renderizar uma interface limpa. Mantém só janela e layout; o resto vem de mixins: `credenciais.py` (Keyring e `ModalCredenciais`), `lote_extratos.py` (arquivos e validação do lote), `acoes_siga.py` (thread do bot e callbacks via `self.after(0, ...)`), `dashboard.py` (prévia dos lançamentos, quando a revisão está ligada, produtividade e prova real), `catalogo_siga.py` (faixa "Buscar no SIGA" e "Confirmar sugestões"). O card de conta fica em `card_conta_extrato.py` e as cores, tiradas do tema do SIGA, em `tema.py`.
- **`panel_energia.py`** e **`modais_energia.py`**: Aba Energia (configuração do e-mail, "Importar PDFs do site" para as faturas que não chegam por e-mail e lista de faturas pendentes) e seus modais (localidades, mapeamento de UCs e a pergunta de UC nova).
- **Thread-Safety**: Todo acesso à UI vindo do Bot passa pelo método `self.after(0, ...)`, garantindo que apenas a *Main Thread* pinte os pixels na tela.

## 🚀 Como Iniciar

O ponto de entrada absoluto do projeto é o `main.py` na raiz. 
Para rodar, basta ativar sua `venv` e executar:
```bash
python main.py
```

## 🛠️ Build do Executável

Sempre que criar uma versão nova para os usuários finais rodarem no Windows sem instalarem Python, utilize o PyInstaller apontando para o `main.py`:
```bash
pyinstaller --noconfirm AutoSIGA.spec
```
