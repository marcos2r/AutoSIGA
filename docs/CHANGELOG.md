# Changelog do AutoSIGA

Histórico das versões, da mais recente para a mais antiga. A versão atual é definida em `version.py`.

## v1.17.3

### Novidades

- **SIGA em Manutenção**: Quando o SIGA recusa o login por manutenção, o robô encerra e mostra a previsão de retorno, no horário de Brasília e no do computador. Antes ficava esperando o login. Outro aviso da tela de login, como o de senha errada, aparece no AutoSIGA e o robô continua esperando.

### Correções

- **Débito de Energia com Valor Diferente**: O relatório dizia "possível multa ou juros" sem conferir o SIGA e podia citar a fatura do mês anterior. Agora mostra o vencimento da fatura e a situação da provisão, e só fala em multa ou juros se ela estiver em aberto. Se já está paga, avisa que o débito deve ser de outra fatura da mesma unidade, ainda não importada. Se há no SIGA uma provisão com o valor do débito, informa o número dela.

## v1.17.2

### Novidades

- **Comprovante Diferente Explicado**: Quando o depósito tem o mesmo valor mas outro comprovante, "O que Fazer" mostra o número do SIGA e o do banco e avisa se parece erro de digitação (um dígito trocado, faltando ou sobrando). Entre depósitos de mesmo valor, o par com esse erro tem preferência.

## v1.17.1

### Novidades

- **Depósito é da Casa de Oração**: Quem lança os depósitos das coletas é o coletor, no módulo Igreja. O relatório não manda mais a Tesouraria lançar: pede para conferir com a casa e avisa que só se lança o valor que ficou em caixa na administração. Depósito do fim do período ainda fora do extrato vira "Aguardar a compensação".
- **Recebimento da Congregação Separado**: O crédito que vem de um CNPJ da Congregação, na conta da DR, deixa de contar como PIX das casas e ganha uma orientação própria.
- **Baixa com a Data Errada**: Quando valor, conta e favorecido são os mesmos e só a data difere, o Excel pede "Corrigir a data no SIGA" e o painel mostra as duas datas numa linha só, fora das listas de itens sem par.
- **Pistas nas Provisões**: O relatório aponta a provisão de valor quase igual à compra do cartão (provável erro de digitação) e as notas do mesmo fornecedor que podem estar juntas num boleto, com o valor que falta.
- **Carta de Reaviso da Energisa**: A matrícula e a referência em atraso aparecem em "O que Fazer".

### Correções

- **PIX Lançado Apontado como Falta**: Um depósito sem comprovante podia ficar com o PIX de mesmo valor e dia, e o relatório mandava lançar o PIX de novo.
- **Comprovante "0000000"**: Os zeros não são mais tratados como um comprovante diferente, e o depósito casa por valor e data.
- **Depósito Creditado em Duas Partes**: Casa com o lançamento único quando o comprovante, o dia e o depositante são os mesmos e a soma é exata.
- **Par com Data Impossível**: O relatório não sugere mais um crédito do banco anterior ao depósito em mais de 3 dias.
- **Compras Iguais no Cartão**: Com uma provisão para cada compra de mesmo valor, a fatura não fica mais pendente por "mais de uma provisão".
- **Textos e Totais do Relatório**: "Tudo conciliado" virou "Nada para o robô lançar"; "Pendentes" virou "Não Gravados pelo Robô"; e o total de entradas e saídas inclui as contas de aplicação.

## v1.17.0

### Novidades

- **Casa de Oração nas Ofertas por PIX**: Com o relatório "Movimentações PIX" do Sicredi selecionado junto dos extratos, o AutoSIGA acha a casa de cada oferta pelo identificador do QR Code (`BR100064` ou `IBQRBR100064`) e grava o código no quarto campo do TXT (`...;300,53;BR 10-0064`), tanto no arquivo gerado quanto na importação no SIGA. O cruzamento é por pagador, valor e dia de crédito, e PIX de fim de semana ou feriado é procurado no dia útil seguinte. A tela mostra quantas ofertas ficaram com a casa e avisa quando há dúvida, código fora do cadastro ou extrato faltando. Sem o relatório, o arquivo sai como antes.
- **Relatório PIX Renomeado na Origem**: Ganha conta SIGA, banco, conta corrente e período, como os extratos.

### Correções

- **Erro do SIGA na Importação de Ofertas**: O texto e a imagem do aviso ficam no log e a mensagem aparece na tela, em vez de esperar 60 segundos sem dizer o motivo. A janela é fechada para a conta seguinte não travar.
- **Casa com Cadastro Administrativo**: O SIGA recusa o arquivo inteiro quando há uma casa assim. O robô tira o código só dessas ofertas, reenvia e informa no resumo.
- **Conta Curta no Nome dos OFX**: O extrato OFX do Sicredi é renomeado com a conta como no banco (`12345-6`), e não com os 16 dígitos do arquivo.

## v1.16.0

### Novidades

- **Aba "O que Fazer" no Excel**: Lista única e em ordem do que ficou para a tesouraria: excluir lançamento repetido, conferir valor ou par provável, corrigir a conta, provisionar e baixar, lançar no SIGA. Cada linha traz conta, data, valor e motivo. Movimentos do mesmo tipo são agrupados, e os PIX das casas de oração aparecem como "aguardar o fechamento".
- **Abas "Itens sem Par" e "Pares Prováveis"**: Mostram item por item o que explica a diferença de cada conta e os lançamentos que parecem ser o mesmo movimento do banco, com data, comprovante, valor ou conta diferente.
- **Origem e Destino das Transferências Repetidas**: O pedido de exclusão mostra o caminho de cada lançamento (`10123 → 10124`), no painel e no Excel. Entre duas transferências iguais, a apontada para exclusão é a que sobra também na outra conta, e não a que bate com o banco.
- **Espera do Usuário Separada nos Tempos**: O tempo parado na janela de revisão ou na de relacionar unidade consumidora vira a etapa `Espera pela sua revisão` e sai das etapas do robô.
- **Relatório Mais Legível**: Datas como datas, filtros, larguras e alturas ajustadas, e nome do arquivo com o mês do lote e a hora em que foi gerado. "Movimentos com par no SIGA" substitui a taxa de assertividade.

### Correções

- **Nota Lançada Depois do Pagamento**: O SIGA recusa a baixa quando a Data de Lançamento da nota é posterior ao pagamento. O robô confere antes e deixa a baixa como pendência, com as notas a corrigir, sem aprovar nem tentar.
- **Aviso do SIGA ao Gravar**: A recusa que vem numa janela com "Ok" passa a ser registrada no log com captura da tela, e o motivo aparece na mensagem.
- **Contas a Pagar Lida Vazia**: A leitura espera a grade carregar e consulta de novo se vier vazia ou suspeita, em vez de concluir que não há provisão.
- **Fornecedor com Sigla na Frente**: `XYZ - MODELO TECNOLOGIA...` casa com a provisão em nome da empresa.
- **Pagamento Já Lançado no SIGA**: Não aparece mais como pendente quando a prova real encontrou o lançamento.
- **Conciliação FOR.TES.02**: "Conciliado" só aparece quando não sobra nenhum item sem par.

## v1.15.0

### Novidades

- **Fatura do Cartão Empresarial Baixada pelo Extrato**: O lote aceita o XLS da fatura do cartão empresarial Sicredi junto dos extratos. O débito `DEB.CTA.FATURA` é casado com a fatura e cada compra com uma provisão da Contas a Pagar (valor, janela de datas e fornecedor parecido); só quando todas acham provisão a fatura é baixada em lote agrupado, com débito automático, forma `8 - Pgto. Eletrônico`, histórico `PGTO FAT. CARTÃO` e o XLS anexado. Compra até 10% abaixo da provisão é reconhecida como paga com desconto, e provisões iguais são desempatadas pela que já está paga. Fatura não baixada vira alerta próprio no painel, com cada compra sem provisão (data, estabelecimento e valor), também no Excel e no log.
- **Extratos em PDF do Sicredi**: Extratos de conta corrente e de aplicação/poupança em PDF do Internet Banking do Sicredi entram no lote como os `.ofx` e `.xls`, com a mesma conferência de saldo.
- **Arquivos Renomeados na Origem**: Antes das verificações no SIGA, cada extrato e fatura do cartão é renomeado na própria pasta com conta SIGA, banco, conta corrente e período (ou cartão e vencimento). Se o arquivo estiver aberto no Excel, o anexo da baixa sai de uma cópia temporária já com o nome novo.
- **Provisões Vencidas sem Baixa por Localidade**: Ao sair de cada localidade, já com as baixas feitas, o robô lê a Contas a Pagar dos últimos 4 meses e lista o que venceu e não está pago (Lançado, Aprovado e o restante do Pago Parcialmente). Resumo no painel final e aba `Provisões Vencidas` no Excel. Só leitura: falha vira alerta e o lote segue.
- **Faturas de Energia Baixadas do Site da Energisa**: Na aba Energia, o botão `Importar PDFs do site` lê as faturas que não chegam por e-mail, guarda a cópia em `faturas_energisa/` e renomeia o original para `UC_REFERENCIA.pdf`. Elas entram nas pendentes e são provisionadas pelo `Buscar e lançar` ou pelo lote de extratos do período.
- **Energia Paga e Não Lançada no SIGA**: O painel do extrato mostra cada débito de energia sem provisão no SIGA (data, valor, descrição do extrato e fatura/UC quando conhecida), e o Excel traz a descrição do extrato na aba `Baixas de Energia`. O débito pago pelo convênio 71, que vem sem o código da UC, é baixado pelo valor quando uma única fatura vence perto dele.
- **PIX das Casas de Oração à Parte na DR**: Na conta da DR, os PIX de Bíblias e hinários (lançados pelas casas no próprio módulo e só levados à Tesouraria no fechamento) aparecem à parte na prova real, fora da diferença real. Se só eles explicam a diferença, o extrato fica neutro em vez de alerta.
- **Prova Real Mais Inteligente**: Casa pela soma do dia quando um lado agrupa e o outro detalha (resgates do dia numa linha só no extrato da aplicação), concilia pagamentos fracionados em dias próximos pelo favorecido e pareia depósitos compensados depois de feriado ou fim de semana pelo número do comprovante (até 7 dias).
- **Prováveis Duplicidades com Pedido de Exclusão**: Lançamento do SIGA sem par no banco que repete outro já pareado (mesmo valor, data até 3 dias e histórico igual) aparece como "Excluir no SIGA" no cartão da conta, com o número do lançamento (`Lançto`) a excluir e o que fica, e na aba `Excluir no SIGA` do Excel. Valores que também se repetem no banco não são apontados. O robô só aponta: a exclusão fica com o usuário.
- **Baixas de Pagamento no Painel Final**: O painel e o Excel mostram quantas baixas de pagamento foram efetuadas (energia, boletos, PIX e cartão), e elas entram no cálculo do tempo poupado.
- **Tempo por Etapa e Durações Legíveis**: O lote mede o tempo de cada etapa (consulta da TES01701, lançamentos, baixas, troca de localidade, tarifas...) e grava total e média no log e na aba `Tempos por Etapa` do Excel. Os tempos aparecem como `6m 28s`, `6h 52min` ou `1d 2h 5min`.

### Desempenho

- **Extrato do SIGA Lido Uma Vez por Conta**: A grade da `TES01701` vira uma matriz em memória no começo de cada extrato; cada gravação entra nela e as etapas seguintes decidem por ela. Uma única releitura no fim faz a prova real e decide nova tentativa, com a mesma trava contra lançamento em dobro. Eram de 2 a 7 consultas por extrato de conta corrente; agora são no máximo 2.
- **Menos Espera Fixa**: A abertura da `TES01701` e do filtro espera a tela de fato em vez de pausas fixas (de 10 s para 0,4 s por conta), e saíram as pausas entre extratos e antes da conferência. A Contas a Pagar é lida página por página.

### Correções

- **Contas a Pagar**: pagamento que quita um subconjunto único das parcelas de um vencimento; adiantamento já pago e empates já baixados reconhecidos; fornecedor com sigla separada (`E C O LIMPA`) ou nome cortado pelo banco casa com a provisão; diferença de até R$ 0,01 na baixa em lote lançada como desconto.
- **Energia**: provisão gravada com `Salvar` (o `Salvar e Novo` nascia com a data de hoje e bloqueava a fatura seguinte fora da competência); observação com o consumo em kWh correto; a fatura que chega também no "Alerta de Vencimento" não é mais provisionada em dobro.
- **Ofertas**: a checagem de ofertas já importadas usa valor e competência (a antiga nunca casava e permitia duplicidade); mês em curso vai com a data da última oferta; a `TES05601` já aberta é reaproveitada e recarregada quando o front novo vem em branco.
- **SIGA**: a notificação "Calendário de Obrigações Fiscais" não bloqueia mais a abertura das rotinas; select2 aberto é fechado; aviso de erro inesperado do SIGA é fechado e registrado; a grade da `TES01701` é lida só depois de desenhada.
- **Localidades**: cartões com `DOURADOS` e `DOURADOS - MS` são tratados como a mesma ADM, sem troca de localidade nem provisões vencidas repetidas.
- **Extratos**: OFX do Sicredi com acentos quebrados (`AndrÃ©` → `André`); fim do período no dia 1º sem transação volta para o mês anterior (evitava baixas "fora da Competência"); saldos 0,00 e 1,00 do OFX voltam a ser conferidos como saldo real.
- **Outros**: tarifa da DR rateada no centro de custo DR; transferência sem par já lançada no SIGA não vira mais aviso; o total de lançamentos gravados é contado a cada gravação confirmada.

## v1.14.0

- **Tarifas Bancárias Lançadas pelo Robô**: Cada tarifa do extrato sem lançamento no SIGA (ex.: `CESTA DE RELACIONAMENTO`) vira uma despesa na `TES01702` com despesa `3030 - DESPESAS BANCARIAS`, histórico `012 - DESP.BANCÁRIAS`, aviso de débito, débito automático e centro de custo ADM. O fornecedor é pesquisado pelo banco da conta (código do extrato) e, entre os resultados, fica o da cidade da administração; banco sem fornecedor fica pendente. Depois o robô relê o extrato do SIGA e refaz a prova real.
- **Transferências entre Contas como Movimentação Interna**: As duas pontas de cada `TRANSF ENTRE CONTAS` do lote são juntadas pelo código da operação (`SI…`), pela data e pelo valor, e a transferência é gravada uma vez só, pela conta de origem, na `TES01704` (histórico `032 - TRANSF.VLR`). Ponta sem par no lote ou de outra localidade vira aviso no painel com o motivo.
- **Recebimentos de Outras Administrações Confirmados**: Crédito de outra administração no extrato é casado com o `Pendente Recebimento` da `TES01301` (mesmo valor, data perto da emissão), e o robô confirma na `TES01313` com a data do extrato, o código da operação e a conta onde o dinheiro entrou. Remessas enviadas continuam com a tesouraria.
- **Conciliação no Modelo do FOR.TES.02**: Nova aba `Conciliação FOR.TES.02` no Excel do painel final, com as 10 linhas do formulário por conta (saldo do extrato, depósitos e débitos não contabilizados, saldo do SIGA e o que ficou sem explicação).
- **Avisos no Painel Final**: Aplicação com saldo e sem rendimento no mês, e tarifa do banco sem lançamento no SIGA, aparecem como aviso no cartão da conta. O cabeçalho de cada conta passa a mostrar o nome dela no SIGA e banco, agência e conta (`10123 · MANUTENCAO · SICREDI ag. 0903 c/c 44444-4`).
- **Classificador Único das Linhas do Extrato**: Um só módulo decide o que cada linha é (oferta, aplicação, tarifa, boleto, guia, cota capital, transferência…), com as regras em `regras_extrato.json`. Comparado em 1.318 linhas de extratos reais, o TXT de ofertas saiu idêntico ao anterior.
- **Interface Mais Simples e Acessível**: Um único botão principal (`Conciliar no SIGA`), confirmação antes de apagar (tecla Esc e `Limpar`), contraste WCAG AA em todas as cores (com teste automático), avisos de sucesso na barra de status em vez de janelas com OK, cards confirmados recolhidos numa linha, etapas 1-2-3 numa linha só e atalhos visíveis nos botões. Tudo cabe na janela mínima de 880x520.
- **Correções**: O Select2 espera a tela de "Aguarde" do SIGA sumir antes de cada tentativa (uma fatura de energia da ADM falhava por isso), e a gravação recusada pelo SIGA ("Formulário Incompleto") passa a parar com print e mensagem, em vez de contar como gravada.

## v1.13.1

- **Provisão e Auditoria de Energia Sempre na ADM**: Quando a etapa de provisão de energia roda ao final de um lote que terminou em outra localidade (como `DR` ou `PIA`), o robô agora abre o modal **Outros Meses** para trocar efetivamente a localidade de volta para a `ADM` antes de consultar a Contas a Pagar (`TES01501`) ou lançar faturas (`TES01502`). Se o cabeçalho do SIGA não confirmar a `ADM`, nenhuma fatura é consultada ou lançada na localidade errada.
- **Parada Imediata se o Navegador for Fechado nas Faturas de Energia**: Se o usuário fechar a janela do Edge durante a conferência ou o lançamento de faturas de energia, o laço é interrompido na hora em vez de tentar processar as faturas seguintes numa aba fechada.
- **Painel Final Livre para Minimizar e Exportar Excel**: A janela **Métricas de Produtividade AutoSIGA** não fica mais travada no topo (`-topmost` permanente e `grab_set`), permitindo minimizá-la e alternar livremente para o navegador do SIGA, e o diálogo de salvar ao clicar em **Exportar Excel (.xlsx)** agora abre sempre à frente do painel (`parent=janela`).
- **Preferência ao OFX sobre Planilhas da Mesma Conta (Sicredi e Sicoob)**: Quando um arquivo `.ofx` e uma planilha `.xls`/`.xlsx` da mesma conta e período são selecionados juntos no lote (inclusive quando a planilha `.xlsx` do Sicoob não traz o número da conta nas células ou quando vem acompanhada do Relatório PIX), o AutoSIGA mantém sempre o `.ofx` (ou o extrato completo sobre o relatório parcial de PIX, aproveitando o número da conta do relatório quando necessário) e descarta os arquivos repetidos.
- **Interface Adaptada para Telas Menores e Notebooks**: Os botões de ação (`Conectar ao SIGA`, `Gerar .TXT Ofertas`, `Importar Ofertas no SIGA`, `Buscar e Lançar Contas de Energia`), as caixas de seleção, a barra de progresso, a barra de status e o rodapé passaram a ficar ancorados na base da janela (`side="bottom"`) antes das listas roláveis, e os campos dos cards de extrato agora se ajustam dinamicamente à largura disponível. Com isso, nenhum botão ou controle some em telas de `1366x768` ou `1920x1080` com escala de `125%`/`150%` do Windows.
- **Cartas de Reaviso da Energisa Ignoradas sem Alerta Vermelho**: Anexos `reaviso*.pdf` enviados pela cobrança da Energisa (cartas de aviso de atraso, sem Nota Fiscal) passam a ser descartados silenciosamente no log, sem deixar aviso de erro congelado na barra de status durante a leitura das demais faturas.

## v1.13.0

- **Extrato de Conta Corrente do Sicoob em Excel (`.xlsx` e `.xls`)**: O AutoSIGA passa a reconhecer o modelo de extrato de conta corrente do Sicoob (aba `LANÇAMENTOS`, colunas `DATA | DOCUMENTO | HISTÓRICO | INFORMAÇÕES COMPLEMENTARES | VALOR`). Como o Sicoob exporta os dias em ordem decrescente (do fim para o começo do mês), o leitor reorganiza os lançamentos em ordem cronológica crescente, ignora `SALDO BLOQUEADO ANTERIOR` e confere matematicamente se `SALDO ANTERIOR + soma dos movimentos == último SALDO DO DIA` antes de liberar o extrato. Quando a planilha não traz o número da conta nas células, ele tenta ler do nome do arquivo (ex: `extrato_601.134-9.xlsx`) ou identifica como `"SICOOB"` para vínculo no card guiado.
- **Relatório de Recebimentos PIX do Sicoob (`.xlsx` e `.xls`)**: Reconhece os relatórios detalhado (`.xlsx`) e sintético (`.xls`) da aba `Extrato Pix` do Sicoob, lendo o número da conta corrente (`CC:`), o período consultado, o pagador, o valor e o `TxId`, além de validar a quantidade e a soma total contra o quadro `Resumo` do próprio relatório. Mesmo arquivos `.xls` exportados pelo Sicoob com falha de alocação interna de blocos (erro de `CompDocError`) são abertos com segurança.
- **Relatório PIX Protegido na Prova Real e na Deduplicação**: Por conter apenas entradas de PIX (sem tarifas, transferências ou saídas e sem saldo bancário), o Relatório PIX é marcado com `movimentos_completos=False`. Assim, a prova real não aponta as saídas da conta no SIGA como "lançamentos sem par no banco", e a deduplicação do lote nunca descarta o extrato completo de conta corrente caso os dois arquivos da mesma conta sejam selecionados juntos.
- **PIX e Transferências da Própria Congregação Fora das Ofertas**: Na geração e importação do TXT de ofertas, recebimentos de PIX ou TED cujo pagador seja a própria Congregação (`CONGREGACAO CRISTA NO BRASIL` / `Congregação Cristã no Brasil`, com ou sem acento) passam a ser ignorados automaticamente mesmo quando o nome do pagador vem separado do `MEMO` (no `NAME` do OFX, em `INFORMAÇÕES COMPLEMENTARES` do extrato Sicoob ou na coluna `Pagador` do Relatório PIX), evitando que repasses e transferências administrativas entre administrações entrem como coleta. A abreviação `TRANSF.` (`DÉB.TRANSF.` / `CRÉD.TRANSF.`) usada pelo Sicoob também entrou na lista de bloqueio, e quebras de linha ou `;` nas informações complementares são higienizados para não quebrar o layout do TXT da `TES05602`.

## v1.12.0

- **Contas Correntes Antes das Aplicações**: O lote processa primeiro todas as contas correntes e só depois as aplicações. A aplicação e o resgate entram no SIGA pela transferência lançada na conta corrente (às vezes de outra localidade); antes, a prova real da aplicação rodava antes dessa transferência e apontava como faltando movimentos que o robô lançava minutos depois.
- **E-mail em Paralelo**: As faturas de energia são baixadas do Gmail numa thread desde o início do lote, enquanto o navegador abre, o login é feito e os primeiros extratos são conciliados. As provisões esperam o download só no primeiro extrato com débito de energia, ou no fim do lote se nenhum tiver.
- **Boletos e PIX Baixados pelo Extrato**: Além da energia, o robô baixa na Contas a Pagar as provisões pagas por boleto ou PIX, antes de conciliar o extrato. Ele casa o valor, o nome do fornecedor e o vencimento mais próximo, olhando também as provisões já pagas para não baixar a parcela do mês seguinte de mesmo valor. Aprova o que estiver Lançado e baixa pela Baixa em Lote Agrupada (TES01519), com a data do pagamento, Pgto. Eletrônico para boleto ou PIX, a conta do extrato e o histórico 021 - NF. Um pagamento que quita várias provisões do mesmo fornecedor e vencimento vai numa baixa só. Empate, beneficiário intermediário (cartão de compra, fundo de recebíveis), juros e pagamento sem provisão viram pendência no painel, e a nova aba "Baixas de Boletos e PIX" do Excel mostra cada um. A opção passou a se chamar **Baixar as provisões pagas no extrato (energia, boletos e PIX)**.
- **Saldo de Enfeite no OFX**: Quando o OFX traz saldo 0,00 ou 1,00 (há banco que preenche assim em vez do saldo real), a prova real fica "Não conferido: o extrato não traz o saldo", em vez de acusar uma diferença que não existe.

## v1.11.0

- **Lote Autônomo**: O robô roda o lote de extratos do começo ao fim sem parar para perguntar. Ele grava sozinho os lançamentos, rendimentos, provisões e baixas de energia que passaram nas conferências do SIGA, e tudo o que for duvidoso vira pendência no painel final, como antes. Ninguém precisa acompanhar a tela.
- **Uma Caixa para Revisar**: A caixa **Revisar antes de gravar no SIGA** (desligada por padrão) substitui a prévia fixa dos lançamentos e a caixa **Revisar as provisões e baixas de energia antes de gravar**. Ligada, o robô volta a mostrar a prévia de cada extrato, das provisões e das baixas e só grava com autorização. Útil na primeira execução numa máquina nova.
- **Conferência no SIGA Continua Obrigatória**: Sem a prévia, o que evita lançamento em duplicidade continua sendo a conferência no próprio SIGA antes de cada gravação, que não tem opção na tela.
- **UC sem Localidade vira Pendência**: Com a revisão desligada, a fatura de uma UC sem localidade não interrompe o lote: fica pendente para relacionar depois na aba Energia. Com a revisão ligada, a janela de relacionar a UC aparece no começo do lote, como na v1.10.
- **Sem Aviso com OK no Meio do Lote**: O aviso "Todos os rendimentos foram importados com sucesso!" deixa de abrir uma janela que esperava o clique em OK; o fim dos rendimentos aparece só na barra de status.

## v1.10.1

- **Importação de Ofertas no Front Novo**: A importação do TXT de ofertas (Importação Extrato, TES05601/05602) voltou a funcionar no front novo do SIGA. A data vai com as barras, o Banco é escolhido na lista do modal e o **Salvar e Fechar** é acionado mesmo com a prévia mais alta que a tela.
- **Ofertas só na ADM e nas Contas Aceitas**: Só as contas da ADM entram na importação; a DR fica de fora. O robô lê uma vez por localidade as contas que o Banco aceita e pula as demais sem abrir a tela, contadas como "Conta sem importação", e não como falha.
- **Sem Ofertas Importadas Duas Vezes**: A conferência de duplicidade passa a ler todas as páginas da grade de importações, onde as mais novas ficam no fim. Se a leitura falhar, a conta não é importada.
- **Caixas e Bancos sem Travar o Lote**: Logo depois da troca de localidade, o robô espera o SIGA terminar de carregar antes de abrir a TES01701. Antes, o clique caía na tela de carregamento e o lote parava no primeiro extrato.
- **Queda de Internet não Desconecta o E-mail**: Uma falha de rede ao renovar o acesso ao Gmail é repetida até 3 vezes e avisa para conferir a internet. Só a recusa do Google pede para conectar o e-mail de novo na aba Energia; antes, qualquer falha pulava as provisões de energia.

## v1.10.0

- **Faturas de Energia Baixadas pelo Extrato**: Em cada extrato de conta corrente, o robô reconhece os débitos automáticos da Energisa e, antes de conciliar, aprova e baixa a fatura certa na Contas a Pagar: data do débito, forma Débito Automático, conta do extrato e histórico 021. Com isso, a conciliação e a prova real passam a encontrar a saída no SIGA. A opção **Baixar as faturas de energia debitadas no extrato** vem ligada.
- **Três Chaves antes de Baixar**: O débito traz o código de débito automático da UC, o mesmo impresso no PDF da fatura. O robô só baixa quando o código, o valor e o número da fatura apontam para uma única fatura em aberto no SIGA. Empate, valor diferente (possível multa ou juros), débito estornado, fatura sem PDF ou não lançada viram pendência explicada, sem gravar nada. Fatura já paga não é baixada de novo.
- **Prévia das Baixas**: Com **Revisar as provisões e baixas de energia antes de gravar** (ligada por padrão), o robô mostra as faturas que vai aprovar e baixar e só grava com **Aprovar e baixar N fatura(s)**.
- **Cada Passo Conferido**: Antes de gravar, o robô confere na tela o número da fatura, o valor, a grade de pagamentos e o saldo restante. Depois de gravar, relê a Contas a Pagar para confirmar que a fatura ficou "Pago".
- **Data da Baixa Conferida no SIGA**: A data do débito é digitada no campo Data Pagamento da baixa, como faria a tesoureira, porque a data posta direto no campo não era a que o SIGA gravava. Depois de gravar, o robô reabre a fatura e confere em Pagamentos Parciais a data e o valor da parcela. Se o SIGA gravou outra data, o lote avisa para estornar a baixa. Na baixa por débito automático, o Nº Documento leva o número da fatura, e uma baixa recusada não interrompe o resto do lote.
- **Rastro no SIGA**: A aprovação grava no Motivo quem aprovou e a prova (valor, data, conta e código de débito do extrato), e a baixa leva o complemento "Débito automático".
- **Painel e Excel**: O painel mostra, por extrato, quantas faturas foram baixadas e cada pendência com o motivo. O Excel ganha a aba **Baixas de Energia**.
- **Prova Real com Tolerância de Data**: Um lançamento manual com até 3 dias de diferença do banco (fim de semana, feriado) deixa de aparecer como "sem par no banco".
- **Extrato de Conta Corrente em XLS**: O XLS de conta corrente do Sicredi passa a ser lido como o OFX, com os mesmos movimentos, saldo e período. Se o OFX e o XLS da mesma conta e mês vierem juntos, o lote fica só com o OFX. O XLS corta a descrição do banco e, com ela, o código de débito automático da energia: nesse caso a fatura não é baixada e aparece como pendência pedindo o OFX.
- **Provisões de Energia pelo E-mail**: Com o e-mail conectado, o robô começa o lote de extratos buscando no Gmail todas as faturas de energia emitidas nos meses dos extratos (e no mês anterior), lidas ou não. As que ainda não estão na Contas a Pagar são provisionadas na competência da emissão, debitadas ou não. Pelo regime de competência, a provisão nasce no mês da fatura e a baixa vem com o débito. Sem e-mail conectado, a etapa é pulada com aviso.
- **Nunca Provisionar Duas Vezes**: O AutoSIGA roda em várias máquinas da mesma administração, então o SIGA é a única referência. Antes de gravar cada fatura, o robô confere a Contas a Pagar e reconhece tanto a provisão lançada por ele (mesmo número da fatura) quanto a lançada à mão (código de débito da UC no Nº Doc. e mesmo valor). Se não conseguir conferir, não lança. A grade da Contas a Pagar passa a ser lida inteira, e não só as 100 primeiras linhas.
- **Prévia e Painel das Provisões**: A caixa **Revisar as provisões e baixas de energia antes de gravar** também mostra as faturas a provisionar antes de gravar. O painel final ganha a seção **Provisões de energia**, com o número de faturas lançadas e das que já estavam no SIGA, e cada pendência com o motivo (UC sem localidade, competência fechada, fatura lançada duas vezes no SIGA).
- **De Onde Vem a Diferença**: Na prova real, cada extrato mostra conta, localidade, tipo e período. Quando o saldo não fecha, o painel separa a diferença pela origem: lançamentos do SIGA sem par no banco (um a um), débitos de energia ainda sem baixa, outros movimentos do banco sem lançamento no SIGA e o que os movimentos do período não explicam (saldo inicial diferente ou lançamento fora do período). A aba **Prova Real** do Excel ganha as colunas Tipo e Período e lista cada item com a origem e o efeito na diferença. O painel final abre maximizado, com as métricas à esquerda e as provisões e a prova real à direita, um cartão por extrato e borda vermelha no que pede atenção.
- **Tela mais Limpa**: Saem os campos **Período Opcional** da aba de extratos e **Mês de Corte** da aba Energia. O período vem do próprio extrato, e o robô já não relança o que está no SIGA. A importação da aba Energia passa a buscar sozinha as faturas emitidas a partir do mês anterior.
- **Prévia dos Lançamentos Sempre Ligada**: A caixa **Revisar os lançamentos antes de gravar no SIGA** sai da tela. O robô sempre mostra o que vai lançar em cada extrato e só grava com **Lançar N itens**, para ninguém gravar em duplicidade sem ver.
- **SIGA Continua Aberto Depois do Robô**: O Edge do AutoSIGA passa a ser um programa à parte. Ao terminar o lote, ou ao fechar o AutoSIGA, ele continua aberto e logado para consultar os lançamentos ou seguir trabalhando no SIGA. Na execução seguinte, o robô reaproveita essa mesma janela, sem novo login. O botão do lote volta a ficar disponível assim que o robô termina, sem precisar fechar o navegador.
- **Faturas do "Alerta de Vencimento"**: O PDF EnerCB, anexo do e-mail "Alerta de Vencimento de Fatura" da Energisa, passa a ser lido: vencimento, nota fiscal, emissão, referência e o código de débito automático, que vem sem o traço. Antes, era descartado como "fatura inválida ou ilegível", e o débito dessas UCs ficava sem fatura para provisionar e baixar. Essas faturas são guardadas em `faturas_energisa` com o sufixo `_alerta` (ex: `209850405127_08_2026_alerta.pdf`) e aparecem marcadas como "alerta de vencimento" na prévia, no painel e na aba Energia. O anexo no SIGA mantém o nome de sempre.
- **Localidades Lidas do SIGA**: Sempre que o robô abre o seletor "Local de Trabalho" do SIGA para trocar de localidade, ele aproveita para ler a lista e cadastra sozinho as localidades que ainda não estão no AutoSIGA, com o nome do SIGA. Só lê, nunca grava no SIGA, e nunca apaga uma localidade do cadastro (pode ser só falta de acesso do usuário). Na janela de UC nova, **+ Nova localidade** cadastra na hora uma casa que ainda não está na lista.
- **UC sem Localidade Perguntada no Começo do Lote**: Quando o lote de extratos baixa do e-mail uma fatura de UC sem localidade, o robô pergunta a localidade na mesma janela da aba Energia, ainda antes de abrir o SIGA. A janela mostra valor, referência, vencimento e origem da fatura, tem o botão para abrir o PDF e começa sem localidade escolhida. Pergunta uma vez por UC. **Relacionar e Seguir** inclui as faturas nas provisões da mesma execução; **Pular por Agora** as deixa pendentes na aba Energia, como antes.
- **Nº Documento em Branco nas Aplicações e Resgates**: O robô deixa de escrever "OFX" no Nº Documento da Movimentação Interna (TES01704). O campo fica em branco, como num lançamento manual; o tipo do movimento continua no complemento.
- **Rodapé com a Autoria**: O rodapé da janela passa a mostrar "Desenvolvido por PAIRUS Soluções Tecnológicas" ao lado da versão, em cinza com contraste legível.
- **Busca Completa no E-mail**: A importação de faturas da aba Energia passa a ler todas as páginas de resultados do Gmail. Antes, ela parava nas primeiras 100 mensagens.

## v1.9.0

- **Prova Real do Saldo**: Ao terminar cada extrato, o robô lê o saldo final da conta na Caixas e Bancos (TES01701) e o compara com o saldo do banco (OFX da conta corrente ou XLS da aplicação). O painel do lote ganha a seção **Prova real**, com uma linha por extrato: "✔ Saldo confere", "⚠ Diferença de R$ X" ou "— Não conferido" com o motivo. A prova real só lê: nada é lançado, apagado ou corrigido no SIGA.
- **Lançamentos do SIGA sem Par no Banco**: Além do que falta no SIGA, o robô passa a apontar o que sobra nele (lançamento duplicado, valor digitado errado, estorno esquecido), comparando data e valor um a um com o extrato. A lista aparece no painel e na nova aba **Prova Real** do Excel do lote.
- **Extratos sem Lançamento Novo também São Conferidos**: Um extrato sem nada a lançar (ex: aplicação sem rendimento no mês) entra no lote só para a prova real do saldo. Com o filtro manual de datas, o saldo não é conferido, porque um período parcial não fecha com o saldo do mês.
- **Nunca Lançar na Conta Errada**: Se a conta do card não aparece na lista da Caixas e Bancos da localidade, o extrato é pulado sem consulta e sem lançamento, e os itens ficam pendentes. Antes, o robô seguia e lançava na conta que já estava selecionada. A conta também passa a ser escolhida pelo código exato (`10130` não casa mais com `110130`), ignorando as inativas.
- **Rendimento do Dia 31 sem Duplicidade**: No extrato XLS de aplicação, a consulta ia só até o dia 30, e o rendimento do dia 31 era lançado de novo; em fevereiro a data nem existia. Agora vale o último dia real do mês.
- **Prévia Opcional dos Lançamentos**: Com a caixa **Revisar os lançamentos antes de gravar no SIGA** marcada (desligada por padrão), o robô mostra o que vai lançar em cada extrato, com a conta e a localidade, e só grava com **Lançar N itens**. **Pular este extrato** não grava nada.
- **Extrato de Capital Social Identificado**: O extrato de Capital Social é recusado com a mensagem "ainda não é suportado", em vez de um erro confuso sobre colunas.

## v1.8.0

- **Contas do SIGA Descobertas Sozinhas**: O botão **Buscar no SIGA** lê as contas bancárias direto do SIGA, só para leitura: pelo Plano de Contas da Contabilidade e, para quem não tem esse acesso, pela Caixas e Bancos de cada localidade (ADM, DR e PIA). No fim o SIGA volta à localidade e ao mês em que o usuário estava, sem alterar a localidade padrão dele. Cada card de extrato já vem com a localidade, a C. Corrente e a C. Aplicação sugeridas.
- **Card Guiado, sem Digitação**: As contas são escolhidas em listas que mostram o código e a finalidade (ex: `10396 · APLICACAO`). A C. Corrente só aceita contas 101 e a C. Aplicação só contas 103, então inverter os campos fica impossível. Um selo com ícone e texto mostra o estado do card (Confirmado, Sugerido pelo SIGA, Escolha necessária, Revisar, Não encontrado), com o motivo da sugestão logo abaixo. Quando há empate (ex: aplicação e poupança da mesma conta), o AutoSIGA não escolhe e pede a escolha ao usuário. O botão **Confirmar sugestões** confirma o lote de uma vez.
- **Conciliação Protegida**: A conciliação só é liberada com todos os cards confirmados. Um mapeamento antigo com conta inativa ou de outra localidade fica como **Revisar** até ser corrigido.
- **Troca de Localidade Corrigida**: O robô passa a usar o formulário do modal "Outros Meses" que contém a localidade e envia os valores ao SIGA como dados, sem montá-los dentro do código JavaScript. Deixa também de marcar "lembrar a escolha": a troca vale só para aquela sessão e não muda a localidade padrão do usuário.
- **Mês Fechado Pulado na Mesma Execução**: Quando o SIGA recusa um lançamento de extrato ou rendimento por competência fechada, o robô para de tentar aquele extrato e pula os outros da mesma localidade e mês, sem as 3 re-tentativas. O fechamento é por localidade: um mês fechado na PIA não impede a DR. A memória vale só para aquela execução; na próxima, o robô tenta de novo, porque o mês pode ter sido reaberto.
- **Janela Maximizada**: O AutoSIGA abre maximizado e lembra se o usuário preferiu a janela normal. Redimensionada, a janela não fica menor que 1000×680, para o card nunca esconder campos e botões. O tamanho passa a ser gravado só ao fechar, não a cada movimento da janela.
- **Tirar Extrato do Lote**: Cada card tem o botão "✕ Tirar do lote", para retirar um extrato (ex: conta que não existe no SIGA) e seguir com a conciliação dos demais, sem apagar mapeamentos.

## v1.7.0

- **Faturas de Energia Nunca Se Perdem**: Uma fatura de UC ainda não mapeada é gravada como pendente assim que chega. Fechar a pergunta de UC nova ou escolher "Deixar Pendente" não a descarta mais: ela aparece na seção **Faturas pendentes** da aba Energia (com atalho para abrir o PDF) e volta a ser perguntada a cada importação. Mapeando a UC (pela pergunta ou em "Mapear UCs"), ela é lançada na próxima importação. O descarte definitivo passa a exigir confirmação.
- **Anexo com Nome do Lançamento**: O PDF da fatura é anexado no SIGA com a conta de despesa e o centro de custo no nome (ex: `3006 - ENERGIA ELETRICA - BR 10-0516 - ADM DOURADOS.pdf`). O arquivo original em `faturas_energisa/` não é alterado.

## v1.6.2

- **Dados Preservados Entre Versões**: No executável, faturas de energia, logs e o `.env` passam a ficar ao lado do `AutoSiga.exe` (como o `config.json`), e não mais dentro da pasta interna `_internal`, que é substituída a cada atualização.

## v1.6.1

- **Suporte a Extratos OFX do Sicoob**: O leitor de OFX passa a aproveitar a tag `NAME`, onde bancos como o Sicoob (756) enviam o nome do pagador enquanto o `MEMO` traz apenas o tipo genérico da operação (ex: `PIX RECEBIDO - OUTRA IF`). O histórico exibido na conferência e exportado no TXT de ofertas agora segue o formato `MEMO - NAME`, enquanto os filtros de palavras-chave continuam avaliando somente o `MEMO`, evitando que nomes de pessoas sejam confundidos com aplicações ou resgates. Extratos sem `NAME` (como os do Sicredi) permanecem inalterados.
- **Proteção do `config.json`**: A gravação passa a ser atômica (arquivo temporário + substituição) e um arquivo ilegível é preservado como `config.json.corrompido-<data>` em vez de ser sobrescrito, evitando a perda dos mapeamentos de contas.
- **Release Corrigida e Dependências Fixadas**: O pipeline empacota a pasta completa do executável (`AutoSiga.exe` + `_internal`) e as versões das dependências foram fixadas no `requirements.txt` para builds reprodutíveis.

## v1.6.0

- **Verificação Preventiva de Credenciais**: O robô agora valida previamente se o usuário possui credenciais (usuário e senha) cadastradas no Windows Keyring ou no arquivo `.env` antes de abrir a janela do SIGA, solicitando o cadastro automático por meio de uma modal caso não estejam presentes.
- **Precisão no Volume Financeiro de Energia**: Correção do cálculo do volume financeiro total processado no lote de faturas de energia, que agora computa dinamicamente a soma dos valores reais apenas das faturas confirmadas e auditadas com sucesso, em vez de realizar um fatiamento sequencial estático do lote.

## v1.5.1

- **Visualização Amigável de Localidades**: Substituição completa dos códigos de banco de dados numéricos internos (como `435` ou `5588`) pelos códigos legíveis e familiares aos usuários (`BR 10-XXXX`) na primeira coluna das listagens.
- **Edição Direta de Registros**: Inclusão de botões **"Editar"** nos modais de Localidades e UCs, permitindo carregar registros de volta aos campos de entrada para alteração rápida.
- **Comboboxes Inteligentes e Ampliados**: Aumento de largura dos modais e dropdowns para exibição completa de descrições longas, além de formatação dinâmica exibindo `[Código] - [Nome]`.
- **Limpeza Automatizada de Configurações**: Script de migração nativo que converteu de forma transparente todos os registros e relacionamentos do cache `config.json` legados para os novos padrões de código.

## v1.5.0

- **Módulo de Lançamento de Faturas de Energia**: Automação ponta a ponta na leitura (via IMAP ou PDFs locais) de faturas de energia elétrica (Energisa/Sanepar), extração inteligente de dados (Código UC, Vencimento, Valor) por leitura do texto do PDF (`pypdf` + expressões regulares) e injeção massiva de contas a pagar (`TES01502`) no SIGA.
- **Auditoria Inteligente Final (Double Check)**: O robô executa uma validação rigorosa de segurança (auditoria) lendo a grade de dados do SIGA via `TES01501` após o encerramento do lote, atestando o sucesso das importações e alertando se alguma fatura falhou mesmo após a tela de sucesso.
- **Fail-fast de Mês Fechado e Duplicidades**: Trava de segurança inteligente em cache de memória que previne falhas consecutivas de faturas pertencentes ao mesmo mês bloqueado, e checagem preventiva cruzada para notas duplicadas.
- **Resiliência e Retries no Select2**: Mecanismo de até 3 tentativas automáticas e validação de estado pós-seleção nos campos Select2 do SIGA, minimizando falhas causadas por atrasos de renderização ou rede lenta.
- **Correção de Busca de Credenciais (Gmail)**: Correção do cálculo do diretório base no modo executável empacotado pelo PyInstaller, permitindo que o `credentials.json` seja localizado corretamente na pasta de execução.
- **Correção de Layout e Alinhamento**: Correção de bug visual que ocultava ou cortava o botão "Excluir" nas telas de gerenciamento de localidades e mapeamento de UCs devido à ordem incorreta de empacotamento (pack order).

## v1.4.0

- **Segurança de Credenciais (Windows Keyring)**: Armazenamento local de credenciais em repouso do SIGA de forma criptografada usando a API nativa do Windows (biblioteca `keyring`).
- **Interface Gráfica de Credenciais**: Nova modal interna no app para cadastrar/alterar usuário e senha do SIGA, removendo a necessidade de manipular arquivos de texto `.env`.

## v1.3.0

- **Suíte de Testes Automatizados**: Cobertura de testes unitários robusta com `pytest` para os módulos de negócio e leitores contábeis (`Conciliador`, `Exportador`, `OfxReader`, `XlsReader`).
- **Resiliência e Auditoria**: Registro de fotos da tela em caso de falha na pasta `logs/screenshots/`, detecção ativa de sessão expirada no SIGA e fail-fast robusto com Select2.

## v1.2.2

- **Bloqueio de Transferências**: Adicionada a palavra-chave `"TRANSFERENCIA"` à blacklist do exportador de ofertas no arquivo `.txt`, impedindo que movimentações identificadas como transferências sejam indevidamente processadas como ofertas puras de igreja no SIGA.

## v1.2.1

- **Refatoração do Mapeamento**: Migração completa do armazenamento de mapeamentos no `config.json` para uma lista de objetos JSON estruturada, eliminando bugs de parse em contas que contêm caracteres especiais como hífens (ex: `33333-3`). Inclui migração automatizada e transparente do banco de dados legado.
- **Otimização de UI Responsiva para Lotes**: Melhoria de layout na interface gráfica que resume a exibição de lotes com mais de 3 arquivos (exibindo `... + X outros` em uma única linha), impedindo a quebra de proporções da janela e o estrangulamento do scroll de cards.
- **Posicionamento e Geometria Persistentes**: O aplicativo agora detecta a resolução do monitor do usuário para se centralizar e dimensionar proporcionalmente no primeiro uso, além de salvar e restaurar automaticamente a última posição e tamanho utilizados ao ser fechado e reaberto.
- **Prevenção de Gravação Prematura**: Correção de bug no ciclo de vida do Tkinter no qual a inicialização de componentes dropdown disparava gravações parciais incorretas com localidade vazia no banco.

## v1.2.0

- **Arquitetura MVC:** Refatoração completa do código-fonte para o padrão Model-View-Controller, separando lógica de negócio, automação e interface.
- **Módulo de Automação Independente:** Robô Playwright agora isolado em `siga_bot.py`.
- **Melhoria na Manutenibilidade:** Código modularizado e documentado para facilitar futuras updates.
- **Suporte a Rendimentos de Aplicação (XLS Sicredi):** Detecção inteligente e processamento automatizado de planilhas XLS de aplicação (Poupança e CDB/RDC), conciliando e injetando rendimentos em lote na rotina de Receitas (`TES01703`) de forma robusta e transparente.
- **Isolamento de Contas por Produto de Investimento:** Segmentação inteligente no armazenamento local para que a mesma conta bancária possa ter mapeamentos de contas do SIGA totalmente independente para diferentes produtos (ex: CDB vs. Poupança).
- **Dashboard de Produtividade Avançado (ROI de Automação):** Apresentação interativa do tempo real economizado em conciliação.

