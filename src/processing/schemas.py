"""Esquemas pandera: garantem faixas válidas (taxas 0-100, IDEB 0-10, anos válidos...)."""
from __future__ import annotations

from datetime import date

try:  # pandera >= 0.24 recomenda 'pandera.pandas'
    import pandera.pandas as pa
except ImportError:  # versões antigas
    import pandera as pa

ANO_MIN = 2005
ANO_MAX = date.today().year

_ID = {
    "ano": pa.Column(int, pa.Check.in_range(ANO_MIN, ANO_MAX), coerce=True),
    "cod_escola": pa.Column(str, pa.Check.str_matches(r"^\d{8}$")),
    "cod_municipio": pa.Column(str, pa.Check.str_matches(r"^\d{7}$"), nullable=True),  # IBGE (o SAEB pode vir anonimizado)
    "is_escola": pa.Column(bool, coerce=True),
    "is_municipio": pa.Column(bool, coerce=True),
}


def _faixa(minimo, maximo, regex: str) -> dict:
    return {regex: pa.Column(float, pa.Check.in_range(minimo, maximo), nullable=True, coerce=True, regex=True, required=False)}


def _soma_aprov_reprov_aband(df) -> bool:
    """Aprovação + reprovação + abandono ≈ 100 (tolerância de 1,5 ponto por arredondamento)."""
    for nivel in ("total", "anos_iniciais", "anos_finais", "5ano", "ensino_medio"):
        cols = [f"taxa_{m}_{nivel}" for m in ("aprovacao", "reprovacao", "abandono")]
        if all(c in df.columns for c in cols):
            sub = df[cols].dropna()
            if ((sub.sum(axis=1) - 100).abs() > 1.5).any():
                return False
    return True


def esquema(tipo: str) -> "pa.DataFrameSchema":
    colunas = dict(_ID)
    checks = []
    if tipo == "rendimento":
        colunas |= _faixa(0, 100, r"^taxa_.*")
        checks.append(pa.Check(_soma_aprov_reprov_aband, error="aprovação + reprovação + abandono difere de 100"))
    elif tipo == "tdi":
        colunas |= _faixa(0, 100, r"^tdi_.*")
    elif tipo == "atu":
        colunas |= _faixa(0, 100, r"^atu_.*")
    elif tipo == "had":
        colunas |= _faixa(0, 24, r"^had_.*")
    elif tipo == "inse":
        colunas |= _faixa(0, 1000, r"^inse_valor$")
        colunas |= _faixa(0, 100, r"^pc_nivel_\d$")
    elif tipo == "ideb":
        colunas["etapa_ideb"] = pa.Column(str, pa.Check.isin(["anos_iniciais", "anos_finais", "ensino_medio"]),
                                          required=False)
        colunas |= _faixa(0, 10, r"^(ideb|meta_ideb|saeb_nota_padronizada)$")
        colunas |= _faixa(0, 100, r"^taxa_aprovacao_anos_iniciais$")
        colunas |= _faixa(0, 1.0001, r"^indicador_rendimento_p$")
        colunas |= _faixa(0, 500, r"^saeb_nota_(mt|lp)$")
    elif tipo == "censo":
        colunas |= _faixa(0, 1, r"^in_.*")
        colunas |= _faixa(0, 500000, r"^qt_.*")
    elif tipo == "saeb":
        colunas |= _faixa(0, 500, r"^saeb_nota_.*")
        colunas |= _faixa(0, 200, r"^saeb_taxa_.*")
    else:
        raise ValueError(f"Tipo de base desconhecido: {tipo}")
    # o IDEB tem uma linha por escola, ano e etapa (anos iniciais, anos finais, ensino médio)
    unico = ["ano", "cod_escola", "etapa_ideb"] if tipo == "ideb" else ["ano", "cod_escola"]
    return pa.DataFrameSchema(colunas, checks=checks, unique=unico, strict=False)


def validar(tipo: str, df):
    """Valida o DataFrame tratado; levanta pandera.errors.SchemaErrors com todos os problemas."""
    return esquema(tipo).validate(df, lazy=True)


def esquema_longo() -> "pa.DataFrameSchema":
    """Formato longo do grupo: ano | nivel | etapa | indicador | valor | fonte (uma linha por combinação)."""
    texto = pa.Check.str_length(min_value=1)
    return pa.DataFrameSchema(
        {
            "ano": pa.Column(int, pa.Check.in_range(ANO_MIN, ANO_MAX), coerce=True),
            "nivel": pa.Column(str, pa.Check.isin(["escola", "municipio", "estado"])),
            "etapa": pa.Column(str, pa.Check.isin(["fundamental", "anos_iniciais", "anos_finais", "5_ano",
                                                         "ensino_medio", "todas"])),
            "indicador": pa.Column(str, texto),
            "valor": pa.Column(float, coerce=True),
            "fonte": pa.Column(str, texto),
        },
        unique=["ano", "nivel", "etapa", "indicador"],
        strict=True,
    )


def validar_longo(df):
    return esquema_longo().validate(df, lazy=True)
