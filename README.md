# AutoSIGA v1.15.0 🚀

**AutoSIGA** é um motor avançado de RPA (Robotic Process Automation) construído em Python, voltado para a automatização e conciliação de tesourarias baseadas nas regras IT.TES.05. Ele cruza digitalmente extratos bancários brutos (`.OFX`) com o painel contábil administrativo SIGA (Sistema de Informação e Gestão), injetando dados, poupando centenas de horas humanas e reduzindo a taxa de erros a zero.

## 🎯 Por que o AutoSIGA existe?
A conciliação bancária entre múltiplas jurisdições (como a de Administração/Conta Corrente e de Ponto de Pregação/Fundo de Aplicação) no SIGA era uma tarefa manual, exaustiva e suscetível à desorganização humana. O AutoSIGA atua como um robô que enxerga o sistema exatamente como você.

## ✨ Destaques da Versão v1.15.0

- **Fatura do Cartão Empresarial Baixada pelo Extrato**: O XLS da fatura do cartão Sicredi entra no lote; cada compra é casada com uma provisão da Contas a Pagar e a fatura é baixada em lote agrupado, com o XLS anexado. Compra paga com desconto é reconhecida, e a fatura não baixada vira alerta com cada compra sem provisão.
- **Extratos em PDF do Sicredi**: Conta corrente e aplicação/poupança em PDF entram no lote como os `.ofx` e `.xls`.
- **Arquivos Renomeados na Origem**: Extratos e faturas do cartão ganham nome com conta SIGA, banco, conta e período.
- **Provisões Vencidas sem Baixa**: Relatório por localidade dos últimos 4 meses no painel e na aba `Provisões Vencidas` do Excel.
- **Faturas do Site da Energisa**: O botão `Importar PDFs do site`, na aba Energia, traz as faturas que não chegam por e-mail; débitos de energia sem provisão no SIGA aparecem no painel do extrato.
- **Prova Real Mais Inteligente**: Casa pela soma do dia, pagamentos fracionados pelo favorecido e depósitos compensados após feriado pelo comprovante; PIX das casas de oração ficam à parte na DR; prováveis duplicidades aparecem como "Excluir no SIGA".
- **Mais Rápido**: O extrato do SIGA é lido no máximo 2 vezes por conta (eram até 7), sem pausas fixas; o tempo de cada etapa vai para o log e a aba `Tempos por Etapa`.
- **Correções**: Contas a Pagar (adiantamentos, siglas e nomes cortados), provisão de energia sem duplicidade e com a data certa, checagem de ofertas já importadas, notificações do SIGA que bloqueavam rotinas, localidades com nomes diferentes e acentos do OFX.

O detalhe completo está em [`docs/CHANGELOG.md`](docs/CHANGELOG.md).

Histórico das versões anteriores em [`docs/CHANGELOG.md`](docs/CHANGELOG.md).

## 🛠️ Tecnologias Principais
* **`customtkinter` & `tkinter`**: Para proporcionar a face amigável (User Interface - Ui) do seu cockpit.
* **`playwright` (`sync_api`)**: Os olhos, pernas e braços que disparam gatilhos simulados do browser (No nosso caso `msedge`, via persistent context!).
* **`ofxparse`**: Canivete suíço de conversão estruturada de movimentações bancárias puras direto da agência.
* **`xlrd`**: Módulo especialista em decodificar arquivos binários antigos (BIFF8) de planilhas do Excel.
* **`pyinstaller`**: Motor que compacta, emoldura e transforma o algoritmo python numa execução standalone executável pra levar em qualquer Windows.

## 🚀 Como gerar um novo executável (PyInstaller)?
Se você realizar edições, gerar a compilação local (.exe) exige certificar-se que os módulos de interface rodem lisos:
```powershell
# Usar o ambiente virtual ativo (venv)
pyinstaller --noconfirm AutoSIGA.spec
```
> O executável será salvo dentro de `dist/AutoSiga/AutoSiga.exe`.

## 🧪 Como rodar os testes automatizados (Pytest)?
Para rodar a suíte de testes unitários locais, utilize o pytest sob o ambiente virtual:
```powershell
# Instalar dependências do app + pytest, ruff e mypy
venv\Scripts\pip install -r requirements-dev.txt

# Executar a suíte de testes
venv\Scripts\python -m pytest tests/
```

## 📜 Licença e Origem
Desenvolvido incansavelmente pela equipe técnica autônoma da **CCB Dourados/MS**, garantindo o sigilo, fidelidade de roteamento IP interno e segurança máxima.
Uso interno estabelecido sob licença GNU GPL v3.0 mod.
