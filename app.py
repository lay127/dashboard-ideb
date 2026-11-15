"""Ponto de entrada: `streamlit run app.py`."""
import streamlit as st

from src import escola_alvo

_alvo = escola_alvo.atual()
_nome_aba = _alvo.nome_escola if _alvo.eh_padrao else _alvo.titulo
st.set_page_config(page_title=f"Painel IDEB · {_nome_aba}", page_icon="📊", layout="wide")

from src.components.estilos import injetar_css  # noqa: E402  (depois do set_page_config)

injetar_css()


def _painel():
    from src.components.painel import render_painel
    render_painel()


def _upload():
    from src.ingestion.upload_bases import render_pagina_upload
    render_pagina_upload()


pagina = st.navigation(
    [
        st.Page(_painel, title="Painel da escola", icon="📊", url_path="painel", default=True),
        st.Page(_upload, title="Atualizar dados", icon="⬆️", url_path="atualizar"),
    ]
)
pagina.run()
