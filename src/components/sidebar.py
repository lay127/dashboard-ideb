"""Barra lateral: filtros que valem para o painel inteiro."""
from __future__ import annotations

from dataclasses import dataclass

import streamlit as st

from src.components.rotulos import (
    ETAPA_INDICADORES_DO_IDEB,
    ETAPAS_IDEB,
    ESTADO,
    MUNICIPIO,
    ROTULOS_CURTOS,
    ROTULOS_ETAPA,
    ROTULOS_NIVEL,
    SERIE_SAEB,
)


@dataclass(frozen=True)
class Filtros:
    periodo: tuple[int, int]
    etapa: str
    mostrar_nl: bool
    mostrar_mg: bool
    mostrar_meta: bool
    etapa_ideb: str = "anos_iniciais"


def render_sidebar(ano_min: int, ano_max: int, etapas_ideb: list[str] | None = None,
                   etapas_indicadores: list[str] | None = None) -> Filtros:
    """etapas_ideb / etapas_indicadores: só as etapas com dados da escola (as outras não aparecem)."""
    etapas_ideb = etapas_ideb or ["anos_iniciais"]
    etapas_ind = etapas_indicadores or ["anos_iniciais"]
    with st.sidebar:
        st.markdown("### Filtros")
        if ano_min == ano_max:
            periodo = (ano_min, ano_max)
            st.caption(f"Período: {ano_min}")
        else:
            periodo = st.slider("Período", ano_min, ano_max, (ano_min, ano_max), key="f_periodo")
        if len(etapas_ideb) > 1:
            etapa_ideb = st.radio("Etapa do IDEB", etapas_ideb, format_func=ETAPAS_IDEB.get, key="f_etapa_ideb",
                                  help="O INEP calcula um IDEB para cada etapa em que a escola tem alunos avaliados.")
        else:
            etapa_ideb = etapas_ideb[0]
            st.caption(f"IDEB e SAEB: {ETAPAS_IDEB[etapa_ideb].lower()} ({SERIE_SAEB[etapa_ideb]}).")
        # etapa dos outros indicadores: começa na que combina com a etapa do IDEB
        preferida = ETAPA_INDICADORES_DO_IDEB.get(etapa_ideb)
        inicial = etapas_ind.index(preferida) if preferida in etapas_ind else 0
        if st.session_state.get("f_etapa") not in etapas_ind:
            st.session_state.pop("f_etapa", None)
        etapa = st.radio(
            "Etapa de ensino (outros indicadores)", etapas_ind, index=inicial, format_func=ROTULOS_ETAPA.get,
            key="f_etapa", help="Vale para aprovação, distorção idade-série, horas-aula e alunos por turma.",
        )
        st.markdown("**Comparar com**")
        nl = st.checkbox(ROTULOS_NIVEL[MUNICIPIO], value=True, key="f_nl")
        mg = st.checkbox(f"Escolas municipais de {ROTULOS_CURTOS[ESTADO]}", value=True, key="f_mg")
        meta = st.checkbox("Meta do IDEB", value=True, key="f_meta")
        st.divider()
        st.caption("Dados públicos do INEP, agregados por escola. Sem dados de alunos.")
    return Filtros(periodo=periodo, etapa=etapa, mostrar_nl=nl, mostrar_mg=mg, mostrar_meta=meta,
                   etapa_ideb=etapa_ideb)
