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
├── .streamlit/config.toml     # configuração do Streamlit
├── data/
│   ├── raw/                   # bases brutas do INEP (fora do Git)
│   │   └── <tipo>/<ano>/      # ex.: data/raw/ideb/2023/
│   └── processed/             # Parquet tratados, lidos pelo dashboard
├── src/
│   ├── config.py              # código INEP da escola, pastas e tipos de base
│   ├── ingestion/
│   │   └── upload_bases.py    # página de upload das bases
│   ├── processing/
│   │   ├── etl_ideb.py        # tratamento de cada base
│   │   └── utils.py           # funções comuns do tratamento
│   ├── models/
│   │   └── predictor.py       # modelo preditivo
│   └── components/
│       ├── sidebar.py         # barra lateral
│       └── charts.py          # gráficos Plotly
├── tests/                     # testes (pytest + pandera)
├── app.py                     # ponto de entrada do dashboard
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
O ambiente já vem com Python 3.11 e as bibliotecas instaladas, e o dashboard
abre sozinho numa aba nova. Se não abrir, rode `streamlit run app.py` no terminal.

### Opção 3: com Python direto

Precisa do Python 3.11 ou 3.12 (versões mais novas ainda não têm todas as bibliotecas prontas).

```bash
git clone https://github.com/lay127/dashboard-ideb.git
cd dashboard-ideb
python -m venv .venv
# Windows: .venv\Scripts\activate    |    Linux/Mac: source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

### Rodar os testes

```bash
pytest
```

## Como atualizar os dados

As bases do INEP são publicadas uma vez por ano, então a atualização é feita
pela página de upload do dashboard:

1. Baixe o arquivo da base no portal de
   [Dados Abertos do INEP](https://www.gov.br/inep/pt-br/acesso-a-informacao/dados-abertos).
2. No dashboard, abra a página de upload, escolha o tipo de base e o ano e envie o arquivo.
3. O sistema confere se aquela edição já existe. Se for nova, salva o arquivo
   original em `data/raw/<tipo>/<ano>/`, faz o tratamento e atualiza o Parquet
   em `data/processed/`.

Os arquivos brutos não vão para o GitHub porque são grandes (os microdados do
Censo têm centenas de MB). Cada pessoa do grupo guarda os seus em `data/raw/`.

## Como contribuir (para o grupo)

1. Antes de começar: `git pull` para pegar a versão mais nova.
2. Crie uma branch para a sua tarefa: `git checkout -b nome-da-tarefa`.
3. Faça commits pequenos e com mensagens claras.
4. Suba a branch (`git push -u origin nome-da-tarefa`) e abra um Pull Request.
