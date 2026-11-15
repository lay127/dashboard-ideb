"""Estimativa do IDEB do próximo ciclo e explicação dela (sem Streamlit; testável com pytest).

Usa o modelo treinado com todas as escolas da mesma rede e estado (src/models/predictor.py,
treinar_modelo_escolas). O desempenho é medido nos dois últimos ciclos, sem embaralhar anos, e comparado
com a referência mais simples possível: repetir o último IDEB da escola. O requisito de desempenho do
projeto é o modelo errar menos, em média, do que essa referência.

A explicação (contribuição de cada indicador) é o SHAP de um modelo linear:
peso x (valor da escola - média das escolas). Ponto de partida + soma das contribuições = estimativa.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from src import escola_alvo


def _rede_da_escola(pasta: Path, cod_escola: str, etapa: str) -> str:
    """Rede (Municipal, Estadual...) da escola no arquivo do IDEB; o modelo é treinado com a mesma rede."""
    arq = pasta / "escolas" / "ideb.parquet"
    if not arq.exists():
        return "Municipal"
    d = pd.read_parquet(arq, columns=["cod_escola", "dependencia", "ano"])
    d = d[d["cod_escola"].astype(str) == str(cod_escola)].dropna(subset=["dependencia"]).sort_values("ano")
    return str(d["dependencia"].iloc[-1]) if len(d) else "Municipal"


def estimar_proximo_ciclo(bases: dict, pasta_parquet: str | Path, caminho_dicionario: str | Path | None = None,
                          etapa_ideb: str = "anos_iniciais",
                          alvo: escola_alvo.EscolaAlvo | None = None) -> dict | None:
    """Estimativa do IDEB do próximo ciclo para a escola analisada, ou None se não der para estimar.

    Chaves: ano, estimado, baixo, alto, ultimo_ano, ultimo_ideb, erro_medio, erro_medio_referencia,
    melhor_que_referencia, confiavel, anos_teste, por_ano, n_escolas, rede, uf, base, contribuicoes (DataFrame).
    (caminho_dicionario é mantido por compatibilidade; o modelo novo não usa.)
    """
    from src.models.predictor import contribuicoes, entradas_da_escola, treinar_modelo_escolas

    alvo = alvo or escola_alvo.atual()
    pasta = Path(pasta_parquet)
    rede = _rede_da_escola(pasta, alvo.cod_escola, etapa_ideb)
    try:
        modelo = treinar_modelo_escolas(pasta, etapa_ideb, alvo.cod_uf, rede)
    except (ValueError, KeyError):  # poucas escolas/ciclos, base ausente
        return None
    escola = entradas_da_escola(modelo["dados"], alvo.cod_escola)
    if escola is None:
        return None
    ultimo_ano, entradas = escola
    base, tabela = contribuicoes(modelo["pipeline"], entradas)
    estimado = float(np.clip(base + tabela["contribuicao"].sum(), 0, 10))
    m = modelo["metricas"]
    erro = m["erro_medio"]
    return {
        "ano": ultimo_ano + 2,
        "estimado": estimado,
        "baixo": max(0.0, estimado - erro),
        "alto": min(10.0, estimado + erro),
        "ultimo_ano": ultimo_ano,
        "ultimo_ideb": float(entradas["ideb_anterior"]),
        "erro_medio": erro,
        "erro_medio_referencia": m["erro_medio_referencia"],
        "melhor_que_referencia": m["melhor_que_referencia"],
        "confiavel": m["melhor_que_referencia"],  # requisito de desempenho do projeto
        "anos_teste": m["anos_teste"],
        "por_ano": m["por_ano"],
        "n_escolas": m["n_escolas"],
        "rede": rede,
        "uf": alvo.uf,
        "base": base,
        "contribuicoes": tabela,
    }


def _fmt(v: float, casas: int = 1) -> str:
    return f"{v:.{casas}f}".replace(".", ",")


def frases_contribuicoes(proj: dict, limite: float = 0.05) -> list[str]:
    """'A taxa de aprovação (99,6%) elevou a estimativa em 0,2 ponto.' Só os efeitos que importam."""
    unidades = {"taxa_aprovacao": "%", "tdi": "%", "had": " h", "atu": " alunos", "ideb_anterior": ""}
    frases = []
    for r in proj["contribuicoes"].itertuples():
        if abs(r.contribuicao) < limite or r.sem_dado:
            continue
        valor = f"{_fmt(r.valor)}{unidades.get(r.indicador, '')}"
        verbo = "elevou" if r.contribuicao > 0 else "reduziu"
        ponto = "ponto" if round(abs(r.contribuicao), 1) <= 1 else "pontos"
        frases.append(f"{r.rotulo} ({valor}, contra {_fmt(r.media)}{unidades.get(r.indicador, '')} na média das "
                      f"escolas) {verbo} a estimativa em {_fmt(abs(r.contribuicao))} {ponto}.")
    return frases


def texto_desempenho(proj: dict) -> str:
    """Métrica do modelo em linguagem simples (sem 'RMSE' nem 'validação cruzada')."""
    anos = " e ".join(map(str, proj["anos_teste"]))
    rede = proj["rede"].lower()
    n_escolas = f"{proj['n_escolas']:,}".replace(",", ".")
    base = (f"Testado em {anos} com {n_escolas} escolas da rede {rede} de {proj['uf']}, o modelo errou em média "
            f"{_fmt(proj['erro_medio'], 2)} ponto. Simplesmente repetir o último IDEB erraria "
            f"{_fmt(proj['erro_medio_referencia'], 2)}.")
    if proj["melhor_que_referencia"]:
        return base + " Ou seja, o modelo acerta mais do que repetir o último resultado."
    return base + " O modelo não acerta mais do que repetir o último resultado: use só como referência."
