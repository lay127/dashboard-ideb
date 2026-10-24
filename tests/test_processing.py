"""Testes do tratamento dos dados. Responsável: Glória."""
import pandas as pd

from src.processing.utils import salvar_parquet


def test_salvar_parquet_cria_arquivo(tmp_path):
    df = pd.DataFrame({"ano": [2021, 2023], "valor": [1.0, 2.0]})
    destino = tmp_path / "sub" / "teste.parquet"
    salvar_parquet(df, destino)
    assert pd.read_parquet(destino).equals(df)


# TODO (Glória): esquemas pandera (taxas entre 0 e 100, IDEB entre 0 e 10, anos válidos).
