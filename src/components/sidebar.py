"""Barra lateral do dashboard."""
import streamlit as st

from src.config import NOME_ESCOLA


def render_sidebar() -> None:
    with st.sidebar:
        st.header("Dashboard IDEB")
        st.caption(NOME_ESCOLA)
        # TODO (Sprint 7): filtros de período, etapa e indicador.
