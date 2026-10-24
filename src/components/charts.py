"""Gráficos do dashboard (Plotly)."""
import pandas as pd
import plotly.express as px


def grafico_serie(df: pd.DataFrame, x: str = "ano", y: str = "valor", cor: str | None = None):
    """Gráfico de linha simples de um indicador ao longo dos anos."""
    return px.line(df, x=x, y=y, color=cor, markers=True)
