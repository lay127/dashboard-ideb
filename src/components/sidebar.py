"""Barra lateral: filtros que valem para o painel inteiro."""
from __future__ import annotations

from dataclasses import dataclass

import streamlit as st

from src.components.rotulos import ROTULOS_ETAPA


@dataclass(frozen=True)
class Filtros:
    periodo: tuple[int, int]
    etapa: str
    mostrar_nl: bool
    mostrar_mg: bool
    mostrar_meta: bool


def render_sidebar(ano_min: int, ano_max: int) -> Filtros:
    with st.sidebar:
        st.markdown("### Filtros")
        periodo = st.slider("Período", ano_min, ano_max, (ano_min, ano_max), key="f_periodo")
        etapa = st.radio(
            "Etapa de ensino", list(ROTULOS_ETAPA), format_func=ROTULOS_ETAPA.get, key="f_etapa",
            help="Vale para aprovação, distorção idade-série, horas-aula e alunos por turma.",
        )
        st.caption("O IDEB e o SAEB são sempre dos anos iniciais (5º ano).")
        st.markdown("**Comparar com**")
        nl = st.checkbox("Rede municipal de Nova Lima", value=True, key="f_nl")
        mg = st.checkbox("Escolas municipais de MG", value=True, key="f_mg")
        meta = st.checkbox("Meta do IDEB", value=True, key="f_meta")
        st.divider()
        st.caption("Dados públicos do INEP, agregados por escola. Sem dados de alunos.")
    return Filtros(periodo=periodo, etapa=etapa, mostrar_nl=nl, mostrar_mg=mg, mostrar_meta=meta)
