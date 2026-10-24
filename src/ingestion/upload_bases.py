"""Página de upload das bases do INEP.

Responsável: Anna.

Fluxo esperado:
1. O usuário escolhe o tipo de base e o ano e envia o arquivo do INEP.
2. Se data/raw/<tipo>/<ano>/ já tiver arquivo, avisa e não salva de novo.
3. Se for nova, salva o arquivo bruto nessa pasta, chama o tratamento daquele
   tipo (src/processing) e atualiza o Parquet em data/processed/.
"""
from pathlib import Path

from src.config import pasta_base_bruta


def base_ja_existe(tipo: str, ano: int) -> bool:
    """Diz se já existe algum arquivo salvo para esse tipo e ano."""
    pasta = pasta_base_bruta(tipo, ano)
    return pasta.exists() and any(pasta.iterdir())


def salvar_base_bruta(tipo: str, ano: int, nome_arquivo: str, conteudo: bytes) -> Path:
    """Salva o arquivo enviado em data/raw/<tipo>/<ano>/ sem alterar nada."""
    # TODO (Anna): conferir se o arquivo é do tipo escolhido antes de salvar.
    raise NotImplementedError


def render_pagina_upload() -> None:
    """Desenha a página de upload no Streamlit."""
    # TODO (Anna): st.selectbox com TIPOS_BASE, st.number_input do ano,
    # st.file_uploader e as mensagens de sucesso/erro.
    raise NotImplementedError
