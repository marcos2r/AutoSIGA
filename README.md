# AutoSIGA v1.17.3 🚀

**AutoSIGA** é um motor avançado de RPA (Robotic Process Automation) construído em Python, voltado para a automatização e conciliação de tesourarias baseadas nas regras IT.TES.05. Ele cruza digitalmente extratos bancários brutos (`.OFX`) com o painel contábil administrativo SIGA (Sistema de Informação e Gestão), injetando dados, poupando centenas de horas humanas e reduzindo a taxa de erros a zero.

## 🎯 Por que o AutoSIGA existe?
A conciliação bancária entre múltiplas jurisdições (como a de Administração/Conta Corrente e de Ponto de Pregação/Fundo de Aplicação) no SIGA era uma tarefa manual, exaustiva e suscetível à desorganização humana. O AutoSIGA atua como um robô que enxerga o sistema exatamente como você.

## ✨ Destaques da Versão v1.17.3

- **SIGA em Manutenção**: O robô reconhece o aviso na tela de login, mostra a previsão de retorno e encerra sem erro.
- **Energia Conferida no SIGA**: Quando o valor do débito não bate com a fatura, o relatório mostra o vencimento e se a provisão está paga ou em aberto.
- **Comprovante Digitado Errado**: O relatório mostra o número do comprovante no SIGA e no banco e avisa quando parece erro de digitação.
- **Depósitos Conferidos com a Casa**: O relatório não manda mais a Tesouraria lançar os depósitos das coletas, que são lançados pela casa de oração no módulo Igreja.
- **Menos Risco de Lançar em Dobro**: PIX e depósito de mesmo valor não se confundem mais, e o depósito creditado em duas partes é reconhecido.
- **Pistas para Regularizar**: Provisão com provável erro de digitação, boleto que junta várias notas e carta de reaviso da Energisa aparecem em "O que Fazer".
- **Casa de Oração nas Ofertas por PIX** (v1.17.0): Selecione o relatório "Movimentações PIX" do Sicredi junto dos extratos e o arquivo de ofertas leva o código da casa.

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
