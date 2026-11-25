# Dashboard IDEB - E.M. David Finlay

Dashboard interativo e modelo preditivo do desempenho educacional da Escola
Municipal David Finlay (Nova Lima, MG), feito com dados abertos do INEP.

Projeto da disciplina Projeto em Ciência de Dados VI (PUC Minas).
Grupo: Anna Luiza Silva, Glória Eleonor Alves e Layla Leitão.

## O que o projeto faz

- Mostra a evolução do IDEB da escola e dos indicadores que o explicam
  (rendimento, distorção idade-série, SAEB, INSE, horas-aula e alunos por turma),
  comparando com Nova Lima e Minas Gerais.
- Estima o IDEB dos próximos ciclos com um modelo de aprendizado de máquina.
- Permite que a própria escola atualize os dados enviando os arquivos do INEP
  pela página de upload, sem precisar preparar planilhas.

## Tecnologias

Python, Pandas, Parquet (pyarrow), pandera, scikit-learn, Streamlit, Plotly,
openpyxl, fpdf2 e Docker.

## Estrutura de pastas

```
dashboard-ideb/
├── .streamlit/config.toml     # configuração e cores do Streamlit
├── data/
│   ├── raw/                   # bases brutas do INEP (fora do Git)
│   │   └── <tipo>/<ano>/      # ex.: data/raw/ideb/2023/
│   └── processed/             # Parquet tratados, lidos pelo painel
│       └── escolas/           # IDEB de todas as escolas de MG (panorama)
├── src/
│   ├── config.py              # código INEP da escola, pastas e tipos de base
│   ├── ingestion/
│   │   └── upload_bases.py    # página "Atualizar dados" (upload das bases)
│   ├── processing/
│   │   ├── etl_ideb.py        # tratamento de cada base
│   │   ├── schemas.py         # validação dos dados tratados (pandera)
│   │   ├── utils.py           # funções comuns do tratamento
│   │   └── dicionario_colunas.csv
│   ├── models/
│   │   └── predictor.py       # modelo preditivo do IDEB
│   └── components/
│       ├── painel.py          # página "Painel da escola"
│       ├── sidebar.py         # filtros da barra lateral
│       ├── dados.py           # séries, indicadores-chave e frases (sem Streamlit)
│       ├── charts.py          # gráficos Plotly
│       ├── estilos.py         # identidade visual: CSS, ícones, cartões e destaque
│       ├── projecao.py        # estimativa do próximo ciclo
│       ├── relatorio.py       # exportação em Excel e PDF
│       └── rotulos.py         # nomes, cores e marcos usados nos gráficos
├── tests/                     # testes (pytest + pandera)
├── app.py                     # ponto de entrada: menu com as duas páginas
├── Dockerfile
├── docker-compose.yml
└── requirements.txt
```

## Como rodar

### Opção 1: com Docker (recomendado)

Precisa ter o [Docker Desktop](https://www.docker.com/products/docker-desktop/) instalado.

```bash
git clone https://github.com/lay127/dashboard-ideb.git
cd dashboard-ideb
docker compose up --build
```

Depois abra http://localhost:8501 no navegador. Para parar, use `Ctrl+C`.

Sem o Docker Compose, os comandos equivalentes são:

```bash
docker build -t dashboard-ideb .
docker run -p 8501:8501 -v "$(pwd)/data:/app/data" dashboard-ideb
```

### Opção 2: pelo navegador (GitHub Codespaces)

No repositório, clique em **Code** > **Codespaces** > **Create codespace on main**.
O ambiente já vem com Python 3.12 e as bibliotecas instaladas, e o dashboard
abre sozinho numa aba nova. Se não abrir, rode `streamlit run app.py` no terminal.

### Opção 3: com Python direto

Precisa do Python 3.12 ou mais novo. O projeto foi testado com **Python 3.14** no Windows
(72 testes automatizados passando); a imagem Docker e o Codespaces usam o Python 3.12.
As versões do `requirements.txt` têm pacote pronto para Python 3.12, 3.13 e 3.14.

```bash
git clone https://github.com/lay127/dashboard-ideb.git
cd dashboard-ideb
python -m venv .venv
# Windows: .venv\Scripts\activate    |    Linux/Mac: source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

### Opção 4: publicar online no GitHub Pages

O GitHub Pages só entrega páginas prontas, não roda Python num servidor. Por isso o
projeto tem um `index.html` que usa o [stlite](https://github.com/whitphx/stlite):
ele roda o Streamlit **dentro do navegador** de quem abre a página. O arquivo
`.nojekyll` faz o Pages entregar os arquivos como estão (sem ele, as pastas e arquivos
que começam com `_`, como `__init__.py`, seriam ignorados).

Para ativar (só uma vez):

1. No GitHub, abra o repositório e vá em **Settings → Pages**.
2. Se o campo **Custom domain** tiver algo (como `ideb`), apague e clique em **Remove**.
3. Em **Build and deployment**, escolha **Source: Deploy from a branch**,
   branch **main** e pasta **/ (root)**. Clique em **Save**.
4. Em alguns minutos o painel fica em `https://lay127.github.io/dashboard-ideb/`.

Bom saber:

- Na primeira visita o navegador baixa o Python e as bibliotecas (cerca de 50 MB),
  então a página demora um pouco para abrir. Nas próximas fica mais rápido, porque o
  navegador guarda os arquivos. Para abrir mais rápido, o modelo do painel é calculado
  com numpy (mesmo resultado do scikit-learn), o Excel e o PDF só são gerados quando
  alguém clica em **Preparar Excel e PDF para baixar**, e o que só o PDF e a página
  **Atualizar dados** usam (fpdf2, pandera e xlrd) é baixado em segundo plano, depois
  que o painel aparece.
- Funciona: o painel completo, os gráficos, a estimativa do próximo ciclo e os
  botões de baixar Excel e PDF.
- A página **Atualizar dados** abre, mas o que for enviado fica só no navegador
  de quem enviou e some ao recarregar a página. Para atualizar de vez, trate a base
  na máquina (Opções 1 a 3) e envie os Parquet de `data/processed/` para o GitHub.
- Se criar um arquivo novo em `src/` ou em `data/processed/`, acrescente o caminho
  dele na lista `files` do `index.html`.

Outra opção, com servidor de verdade (uploads mais rápidos), é o
[Streamlit Community Cloud](https://share.streamlit.io): **Create app**, repositório
`lay127/dashboard-ideb`, branch `main`, arquivo `app.py`, Python 3.12.

### O que abre

Qualquer uma das opções abre o `app.py`, que reúne as duas páginas do projeto
num menu na barra lateral:

- **Painel da escola**: indicadores-chave, evolução do IDEB, fatores associados
  (SAEB, fluxo, tempo e turma, INSE), estimativa experimental do próximo ciclo e
  exportação em Excel e PDF. Os filtros de período, etapa e comparações ficam na barra lateral.
- **Atualizar dados**: página de upload das bases do INEP (ver
  [Como atualizar os dados](#como-atualizar-os-dados)).

O painel lê os Parquet de `data/processed/` (`ideb`, `rendimento`, `tdi`, `had`,
`atu`, `inse`, `censo` e `escolas/ideb`). Se a pasta estiver vazia, ele avisa e
indica a página **Atualizar dados**. Quando um Parquet muda, o painel relê os
dados sozinho, sem precisar reiniciar.

### Rodar os testes

```bash
pytest
```

Os testes não precisam do Streamlit aberto nem dos dados reais.

## Como atualizar os dados

As bases do INEP são publicadas uma vez por ano, então a atualização é feita
pela página **Atualizar dados** do app (menu na barra lateral):

1. Baixe o arquivo da base no portal de
   [Dados Abertos do INEP](https://www.gov.br/inep/pt-br/acesso-a-informacao/dados-abertos).
2. No app, abra **Atualizar dados**, escolha o tipo da base (IDEB, Taxa de
   Rendimento Escolar, TDI, INSE, HAD, ATU, Censo ou SAEB) e o ano, e envie o
   arquivo (`.csv`, `.xlsx` ou `.xls`, um por vez).
3. Clique em **Processar Upload**. O sistema confere se aquela edição já existe.
   Se for nova, salva o arquivo original em `data/raw/<tipo>/<ano>/`, faz o
   tratamento e atualiza o Parquet em `data/processed/`.
4. Volte ao **Painel da escola**: ele relê os dados sozinho, sem reiniciar o app.

Se a edição já existir, o sistema avisa e não sobrescreve. Para substituir,
apague antes o arquivo antigo em `data/raw/<tipo>/<ano>/`.

### Censo Escolar (envio em .zip)

Os microdados do Censo têm centenas de MB e passam do limite de upload do
Streamlit (200 MB). Por isso, para o Censo:

- compacte o `.csv` dos microdados num `.zip` e envie o `.zip` (o `.csv` direto também é aceito);
- o sistema descompacta e guarda só as colunas usadas pelo projeto
  (identificação da escola, infraestrutura, matrículas, docentes e turmas),
  salvando em `data/raw/censo/<ano>/censo_<ano>.csv`;
- se faltar alguma coluna esperada, o envio é recusado e as colunas ausentes são listadas.

### Observações

- O painel usa as notas do SAEB que vêm no arquivo do **IDEB**. A base do SAEB
  enviada à parte é anonimizada e não permite isolar a escola, então ela é
  tratada e guardada, mas não aparece no painel.
- Os arquivos brutos não vão para o GitHub porque são grandes. Cada pessoa do
  grupo guarda os seus em `data/raw/`.

## Como contribuir (para o grupo)

1. Antes de começar: `git pull` para pegar a versão mais nova.
2. Crie uma branch para a sua tarefa: `git checkout -b nome-da-tarefa`.
3. Faça commits pequenos e com mensagens claras.
4. Suba a branch (`git push -u origin nome-da-tarefa`) e abra um Pull Request.
