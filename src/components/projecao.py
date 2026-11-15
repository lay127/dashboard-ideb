"""Estimativa experimental do IDEB do próximo ciclo (sem Streamlit; testável com pytest).

Usa o modelo do grupo (src/models/predictor.py: Ridge + validação Leave-One-Out) e compara com uma
referência simples: a média dos últimos 3 ciclos. A faixa mostrada é o erro típico do modelo
(RMSE da validação), e o resultado vem sempre acompanhado de um aviso quando o modelo não é melhor
do que a referência.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from src.components.dados import ESCOLA, serie


def _rmse_media_simples(ideb: pd.Series) -> float:
    """RMSE (Leave-One-Out) de 'prever cada ciclo com a média dos demais': a régua mínima que o modelo precisa superar."""
    s = ideb.dropna().to_numpy(dtype=float)
    if len(s) < 3:
        return float("nan")
    erros = [s[i] - np.delete(s, i).mean() for i in range(len(s))]
    return float(np.sqrt(np.mean(np.square(erros))))


def estimar_proximo_ciclo(bases: dict, pasta_parquet: str | Path, caminho_dicionario: str | Path,
                          etapa_ideb: str = "anos_iniciais") -> dict | None:
    """Devolve a estimativa do IDEB do próximo ciclo ou None se não houver dados suficientes.

    Chaves: ano, estimado, baixo, alto, rmse, desvio, referencia, rmse_media_simples, confiavel, n_ciclos.
    """
    ideb = serie(bases.get("ideb"), "ideb", etapa_ideb)[ESCOLA].dropna()
    if len(ideb) < 5:
        return None

    from src.models.predictor import carregar_base_escolar, prever_ideb_novo_cenario, treinar_modelo_ideb

    try:
        resultado = treinar_modelo_ideb(
            pasta_parquet=pasta_parquet, caminho_dicionario=caminho_dicionario, usar_regularizacao_ridge=True,
            etapa=etapa_ideb,
        )
        X, _ = carregar_base_escolar(pasta_parquet=pasta_parquet, caminho_dicionario=caminho_dicionario,
                                     etapa=etapa_ideb)
    except Exception:  # base incompleta, dicionário ausente, etc.
        return None

    ultimo = X.iloc[-1].drop("ano")
    estimado = float(np.clip(prever_ideb_novo_cenario(resultado["pipeline"], ultimo.to_dict()), 0, 10))
    rmse = float(resultado["metricas"]["rmse_validacao_loo"])
    desvio = float(ideb.std(ddof=1))
    referencia = float(ideb.tail(3).mean())
    return {
        "ano": int(ideb.index[-1]) + 2,
        "estimado": estimado,
        "baixo": max(0.0, estimado - rmse),
        "alto": min(10.0, estimado + rmse),
        "rmse": rmse,
        "desvio": desvio,
        "referencia": referencia,
        "rmse_media_simples": _rmse_media_simples(ideb),
        # critério do plano do projeto: RMSE <= 0,5 x desvio padrão do IDEB
        "confiavel": rmse <= 0.5 * desvio,
        "n_ciclos": int(resultado["metricas"]["n_ciclos_avaliados"]),
    }
