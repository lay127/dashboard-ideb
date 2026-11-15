"""Configurações gerais do projeto.

Tudo que é específico da escola fica aqui, para que a solução possa ser
reaproveitada por outra escola trocando só estes valores.
"""
from pathlib import Path

# Pastas do projeto
RAIZ = Path(__file__).resolve().parent.parent
DADOS_BRUTOS = RAIZ / "data" / "raw"
DADOS_TRATADOS = RAIZ / "data" / "processed"

# Escola padrão (foco do projeto) e recortes regionais.
# Outra escola pode ser escolhida na página "Atualizar dados" (ver src/escola_alvo.py);
# estes valores são usados quando nenhuma outra foi escolhida.
NOME_ESCOLA = "E.M. David Finlay"
CODIGO_INEP_ESCOLA = 31012769  # código INEP (conferido nas bases do INEP)
CODIGO_MUNICIPIO = 3144805  # Nova Lima (código IBGE, conferido nas bases do INEP)
NOME_MUNICIPIO = "Nova Lima"
SIGLA_UF = "MG"

# Arquivo com a escola escolhida na página "Atualizar dados" (fora do Git)
ARQUIVO_ESCOLA_SELECIONADA = RAIZ / "data" / "escola_selecionada.json"

# Unidades da federação: sigla -> (código IBGE, nome)
UFS = {
    "AC": ("12", "Acre"), "AL": ("27", "Alagoas"), "AP": ("16", "Amapá"), "AM": ("13", "Amazonas"),
    "BA": ("29", "Bahia"), "CE": ("23", "Ceará"), "DF": ("53", "Distrito Federal"),
    "ES": ("32", "Espírito Santo"), "GO": ("52", "Goiás"), "MA": ("21", "Maranhão"),
    "MT": ("51", "Mato Grosso"), "MS": ("50", "Mato Grosso do Sul"), "MG": ("31", "Minas Gerais"),
    "PA": ("15", "Pará"), "PB": ("25", "Paraíba"), "PR": ("41", "Paraná"), "PE": ("26", "Pernambuco"),
    "PI": ("22", "Piauí"), "RJ": ("33", "Rio de Janeiro"), "RN": ("24", "Rio Grande do Norte"),
    "RS": ("43", "Rio Grande do Sul"), "RO": ("11", "Rondônia"), "RR": ("14", "Roraima"),
    "SC": ("42", "Santa Catarina"), "SP": ("35", "São Paulo"), "SE": ("28", "Sergipe"),
    "TO": ("17", "Tocantins"),
}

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
