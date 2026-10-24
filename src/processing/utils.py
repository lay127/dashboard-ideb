"""Funções comuns do tratamento dos dados.

Responsável: Glória.
"""
from pathlib import Path

import pandas as pd


def salvar_parquet(df: pd.DataFrame, caminho: Path) -> None:
    """Salva um DataFrame em Parquet, criando a pasta se precisar."""
    caminho.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(caminho, index=False)


# TODO (Glória): ler arquivo bruto, renomear colunas pelo dicionario_colunas.csv,
# filtrar escola / município / UF.
