"""Configurações gerais do projeto.

Tudo que é específico da escola fica aqui, para que a solução possa ser
reaproveitada por outra escola trocando só estes valores.
"""
from pathlib import Path

# Pastas do projeto
RAIZ = Path(__file__).resolve().parent.parent
DADOS_BRUTOS = RAIZ / "data" / "raw"
DADOS_TRATADOS = RAIZ / "data" / "processed"

# Escola e recortes regionais
NOME_ESCOLA = "E.M. David Finlay"
CODIGO_INEP_ESCOLA = 31012769  # código INEP (conferido nas bases do INEP)
CODIGO_MUNICIPIO = 3144805  # Nova Lima (código IBGE, conferido nas bases do INEP)
SIGLA_UF = "MG"

# Tipos de base aceitos na página de upload.
# A chave é o nome da pasta em data/raw/ e o valor é o nome mostrado na tela.
TIPOS_BASE = {
    "ideb": "IDEB (divulgação)",
    "rendimento": "Taxa de Rendimento",
    "tdi": "Distorção Idade-Série (TDI)",
    "inse": "Nível Socioeconômico (INSE)",
    "had": "Horas-Aula Diárias (HAD)",
    "atu": "Alunos por Turma (ATU)",
    "censo": "Censo Escolar",
    "saeb": "SAEB",
}


def pasta_base_bruta(tipo: str, ano: int) -> Path:
    """Pasta onde fica o arquivo bruto de uma base: data/raw/<tipo>/<ano>/."""
    if tipo not in TIPOS_BASE:
        raise ValueError(f"Tipo de base desconhecido: {tipo}")
    return DADOS_BRUTOS / tipo / str(ano)
