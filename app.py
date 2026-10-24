"""Ponto de entrada do dashboard.

Rodar com:  streamlit run app.py
"""
from pathlib import Path

import pandas as pd
import streamlit as st

from src.components.charts import grafico_serie
from src.components.sidebar import render_sidebar
from src.config import DADOS_TRATADOS, NOME_ESCOLA

st.set_page_config(page_title="Dashboard IDEB", layout="wide")


@st.cache_data
def carregar_parquet(caminho: str) -> pd.DataFrame:
    return pd.read_parquet(caminho)


def main() -> None:
    render_sidebar()
    st.title(f"Desempenho educacional - {NOME_ESCOLA}")

    arquivos = sorted(Path(DADOS_TRATADOS).glob("*.parquet"))
    if not arquivos:
        st.info(
            "Ainda não há dados tratados em data/processed/. "
            "Assim que o primeiro Parquet for gerado, ele aparece aqui."
        )
        return

    escolhido = st.selectbox("Base tratada", arquivos, format_func=lambda p: p.stem)
    df = carregar_parquet(str(escolhido))
    st.write(f"{len(df)} linhas")
    st.dataframe(
        df,
        use_container_width=True,
        column_config={"ano": st.column_config.NumberColumn(format="%d")},
    )

    if {"ano", "valor"}.issubset(df.columns):
        cor = "indicador" if "indicador" in df.columns else None
        st.plotly_chart(grafico_serie(df, cor=cor), use_container_width=True)


main()
