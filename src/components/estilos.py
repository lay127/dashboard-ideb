"""Identidade visual do painel: CSS, ícones e blocos em HTML (cartões, destaque, títulos de seção).

Os blocos HTML são montados em uma linha só, sem quebras nem recuo: o Markdown do Streamlit
trata linhas recuadas como código e linhas em branco como fim do bloco HTML.
"""
from __future__ import annotations

import html
import re

from src.components.dados import Kpi
from src.components.rotulos import COR

# Ícones de traço (24x24), sutis, sempre na cor do texto que os envolve.
_ICONES = {
    "ideb": '<path d="M5 20V11M12 20V4M19 20v-6"/>',
    "aprovacao": '<circle cx="12" cy="12" r="9"/><path d="M8 12.5l3 3 5-6"/>',
    "distorcao": '<circle cx="9" cy="8" r="3"/><path d="M3 20c0-3.3 2.7-6 6-6s6 2.7 6 6"/>'
                 '<circle cx="17" cy="9" r="2.5"/><path d="M17 14.5c2.5 0 4.5 2 4.5 4.5"/>',
    "horas": '<path d="M6 3h12M6 21h12M7 3v3.5L12 12l-5 5.5V21M17 3v3.5L12 12l5 5.5V21"/>',
    "turma": '<path d="M2 9l10-5 10 5-10 5-10-5z"/><path d="M6 11v5c0 1.5 3 3 6 3s6-1.5 6-3v-5"/>',
    "evolucao": '<path d="M3 17l6-6 4 4 8-8"/><path d="M15 7h6v6"/>',
    "fatores": '<path d="M4 20h16"/><path d="M7 20v-7M12 20V6M17 20v-10"/>',
    "futuro": '<circle cx="12" cy="12" r="9"/><path d="M15.5 8.5l-2 5-5 2 2-5z"/>',
    "dados": '<ellipse cx="12" cy="6" rx="8" ry="3"/><path d="M4 6v12c0 1.7 3.6 3 8 3s8-1.3 8-3V6"/>'
             '<path d="M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"/>',
    "destaque": '<path d="M9 18h6M10 21h4"/><path d="M12 3a6 6 0 0 0-3.5 10.9c.6.5 1 1.2 1 2.1h5c0-.9.4-1.6 1-2.1A6 6 0 0 0 12 3z"/>',
}
_ICONES_KPI = ("ideb", "aprovacao", "distorcao", "horas", "turma")


def icone(nome: str, tamanho: int = 20) -> str:
    return (f'<svg viewBox="0 0 24 24" width="{tamanho}" height="{tamanho}" fill="none" stroke="currentColor" '
            f'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{_ICONES[nome]}</svg>')


def negrito(texto: str) -> str:
    """Escapa o texto e troca **trecho** por <strong>trecho</strong>."""
    return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", html.escape(texto))


# --------------------------------------------------------------------------------------
# Blocos
# --------------------------------------------------------------------------------------
def classe_variacao(delta: str | None, delta_cor: str) -> str:
    """'bom' (verde), 'ruim' (vermelho) ou 'neutro' (cinza), igual em todos os cartões.

    delta_cor: 'normal' = subir é bom; 'inverse' = subir é ruim; 'off' = sem juízo de valor.
    """
    if not delta or delta_cor == "off" or delta.startswith("0,0"):
        return "neutro"
    subiu = delta.startswith("+")
    if delta_cor == "inverse":
        subiu = not subiu
    return "bom" if subiu else "ruim"


def cartoes_kpi(kpis: list[Kpi]) -> str:
    cartoes = []
    for k, nome_icone in zip(kpis, _ICONES_KPI):
        nome, _, ano = k.rotulo.partition(" · ")
        seta = ""
        if k.delta:
            seta = "▲ " if k.delta.startswith("+") else "▼ " if k.delta.startswith("-") else ""
        classe = classe_variacao(k.delta, k.delta_cor)
        delta = f'<div class="kpi-delta {classe}">{seta}{html.escape(k.delta)}</div>' if k.delta else ""
        cartoes.append(
            f'<div class="kpi" title="{html.escape(k.ajuda, quote=True)}">'
            f'<div class="kpi-topo"><div class="kpi-rotulo">{html.escape(nome)}'
            f'{f"<span>{html.escape(ano)}</span>" if ano else ""}</div>'
            f'<div class="kpi-icone">{icone(nome_icone, 20)}</div></div>'
            f'<div class="kpi-valor">{html.escape(k.valor)}</div>{delta}'
            f'<div class="kpi-comp">{html.escape(k.comparacao)}</div></div>'
        )
    return f'<div class="kpis">{"".join(cartoes)}</div>'


def destaque(frases: list[str]) -> str:
    """Área de destaque: a primeira frase vira manchete; as demais, tópicos."""
    if not frases:
        return ""
    manchete, resto = frases[0], frases[1:]
    topicos = "".join(f"<li>{negrito(f)}</li>" for f in resto)
    return (
        f'<div class="destaque"><div class="destaque-topo">{icone("destaque", 22)}<span>Em destaque</span></div>'
        f'<div class="destaque-manchete">{negrito(manchete)}</div>'
        f'{f"<ul>{topicos}</ul>" if topicos else ""}</div>'
    )


def pontos_atencao(frases: list[str]) -> str:
    """Bloco 'Pontos de atenção': sugestões de ação calculadas dos dados (logo abaixo do destaque)."""
    if not frases:
        return ""
    itens = "".join(f"<li>{negrito(f)}</li>" for f in frases)
    return (f'<div class="atencao"><div class="destaque-topo">{icone("fatores", 22)}<span>Pontos de atenção</span>'
            f'<span class="atencao-sub">sugestões para conversar com a equipe</span></div><ul>{itens}</ul></div>')


def secao(titulo: str, subtitulo: str, nome_icone: str) -> str:
    return (f'<div class="secao"><span class="secao-pilula">{icone(nome_icone, 20)}{html.escape(titulo)}</span>'
            f'<span class="secao-sub">{html.escape(subtitulo)}</span></div>')


def pergunta(texto: str, resposta: str = "") -> str:
    """Cabeçalho de um gráfico: a pergunta de gestão e, abaixo, a resposta calculada."""
    resp = f'<div class="pergunta-resp">{negrito(resposta)}</div>' if resposta else ""
    return f'<div class="pergunta"><div class="pergunta-txt">{html.escape(texto)}</div>{resp}</div>'


# --------------------------------------------------------------------------------------
# CSS
# --------------------------------------------------------------------------------------
_CSS = r"""
@import url('https://fonts.googleapis.com/css2?family=Nunito:wght@400;600;700;800&display=swap');

.stApp {font-family: 'Nunito', system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif; background: @fundo@;}
.stApp p, .stApp label, .stApp li, .stApp h1, .stApp h2, .stApp h3, .stApp button {font-family: inherit;}
.block-container {padding-top: 1.8rem; max-width: 1320px;}
h1 {color: @verde@; font-weight: 800; letter-spacing: -0.02em; font-size: 2.4rem; padding-bottom: .1rem;}

/* ---------- barra lateral ---------- */
[data-testid="stSidebar"] {background: @verde@;}
[data-testid="stSidebar"] * {color: #eef3ee;}
[data-testid="stSidebar"] hr {border-color: rgba(255,255,255,.18);}
[data-testid="stSidebar"] [data-testid="stCaptionContainer"] * {color: rgba(238,243,238,.72);}
[data-testid="stSidebarNav"]::before {
  content: "@nome_escola@"; white-space: pre; display: block; text-align: center;
  color: #ffffff; font-weight: 800; font-size: 1.2rem; line-height: 1.3; padding: 4.6rem 1rem 1.2rem;
  margin-bottom: .6rem; border-bottom: 1px solid rgba(255,255,255,.18);
  background: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23f2c14e' stroke-width='1.5' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M12 6c-2-1.5-5-2-8-1.5v13c3-.5 6 0 8 1.5 2-1.5 5-2 8-1.5v-13c-3-.5-6 0-8 1.5zM12 6v13'/%3E%3C/svg%3E") no-repeat center 1.1rem / 3rem;
}
[data-testid="stSidebarNavLink"] {border-radius: 12px; padding: .5rem .8rem;}
[data-testid="stSidebarNavLink"][aria-current="page"] {background: @amarelo_suave@;}
[data-testid="stSidebarNavLink"][aria-current="page"] * {color: @verde@; font-weight: 800;}

/* ---------- cartões ----------
   O Streamlit envolve TODO bloco em um "wrapper"; por isso o cartão só é aplicado ao wrapper mais interno
   que contém o marcador .cartao-marca (o primeiro item de cada st.container de cartão). */
[data-testid="stVerticalBlockBorderWrapper"]:has(.cartao-marca):not(:has([data-testid="stVerticalBlockBorderWrapper"] .cartao-marca)) {
  background: #ffffff; border: 1px solid #ecebe1 !important; border-radius: 18px; padding: 6px 10px 10px;
  box-shadow: 0 1px 2px rgba(23,63,51,.04), 0 8px 20px rgba(23,63,51,.05); overflow: hidden;
}
.element-container:has(.cartao-marca), [data-testid="element-container"]:has(.cartao-marca),
[data-testid="stElementContainer"]:has(.cartao-marca) {display: none;}

/* ---------- cartões de indicadores ---------- */
.kpis {display: grid; grid-template-columns: repeat(5, 1fr); gap: 14px; margin: .4rem 0 1.1rem;}
@media (max-width: 1100px) {.kpis {grid-template-columns: repeat(3, 1fr);}}
@media (max-width: 700px) {.kpis {grid-template-columns: repeat(2, 1fr);}}
.kpi {background: #ffffff; border: 1px solid #ecebe1; border-radius: 16px; padding: 14px 16px 12px;
      box-shadow: 0 1px 2px rgba(23,63,51,.04), 0 8px 20px rgba(23,63,51,.05);}
.kpi-topo {display: flex; justify-content: space-between; align-items: flex-start; gap: 8px;}
.kpi-rotulo {font-size: .86rem; font-weight: 700; color: @verde@; line-height: 1.25;}
.kpi-rotulo span {display: block; font-weight: 600; font-size: .78rem; color: @neutro@;}
.kpi-icone {flex: none; width: 36px; height: 36px; border-radius: 50%; background: @verde_claro@; color: @verde@;
            display: flex; align-items: center; justify-content: center;}
.kpi-valor {font-size: 2.15rem; font-weight: 800; color: @verde@; line-height: 1.1; margin: .25rem 0 .1rem;
            letter-spacing: -0.02em;}
.kpi-delta {font-size: .86rem; font-weight: 700;}
.kpi-delta.bom {color: @bom@;}
.kpi-delta.ruim {color: @ruim@;}
.kpi-delta.neutro {color: @neutro@;}
.kpi-comp {font-size: .78rem; color: @neutro@; margin-top: .45rem; padding-top: .45rem; border-top: 1px solid #f0efe7;}

/* ---------- área de destaque ---------- */
.destaque {background: @verde_claro@; border-radius: 18px; padding: 1.1rem 1.4rem 1.2rem; border-left: 6px solid @amarelo@;
           margin: 0 0 1.2rem;}
.destaque-topo {display: flex; align-items: center; gap: 8px; color: @verde@; font-weight: 800; font-size: 1rem;
                text-transform: uppercase; letter-spacing: .06em;}
.destaque-manchete {color: @verde@; font-size: 1.35rem; font-weight: 800; line-height: 1.3; margin: .45rem 0 .5rem;}
.destaque ul {margin: 0; padding-left: 1.1rem; columns: 2; column-gap: 2.2rem;}
@media (max-width: 900px) {.destaque ul {columns: 1;}}
.destaque li {color: #26362e; font-size: .98rem; line-height: 1.45; margin-bottom: .35rem; break-inside: avoid;}
.destaque li::marker {color: @amarelo_borda@;}
.atencao {background: @amarelo_suave@; border-radius: 18px; padding: 1rem 1.4rem 1.05rem; border-left: 6px solid @amarelo_borda@;
  margin: .9rem 0 .4rem;}
.atencao .destaque-topo {color: #5c4508;}
.atencao-sub {font-weight: 600; font-size: .85rem; color: #7a6320; margin-left: .4rem;}
.atencao ul {margin: .5rem 0 0; padding-left: 1.1rem;}
.atencao li {color: #3d3210; font-size: .98rem; line-height: 1.45; margin-bottom: .35rem;}
.atencao li::marker {color: @amarelo_borda@;}

/* ---------- títulos de seção e de gráfico ---------- */
.secao {margin: 1.8rem 0 .6rem;}
.secao-pilula {display: inline-flex; align-items: center; gap: 9px; background: @verde@; color: #ffffff; font-weight: 800;
               font-size: 1.15rem; padding: .5rem 1.1rem; border-radius: 999px;}
.secao-pilula svg {color: @amarelo@;}
.secao-sub {display: block; color: @neutro@; font-size: .9rem; margin: .45rem 0 0 .3rem;}
.pergunta {margin: .1rem 0 .3rem;}
.pergunta-txt {font-weight: 800; color: @verde@; font-size: 1.02rem;}
.pergunta-resp {color: #3d4a43; font-size: .9rem; line-height: 1.4; margin-top: .15rem;}

/* ---------- abas ---------- */
button[data-baseweb="tab"] {font-weight: 700;}
button[data-baseweb="tab"][aria-selected="true"] {color: @verde@;}
[data-baseweb="tab-highlight"] {background-color: @amarelo@;}
"""


def _nome_barra_lateral() -> str:
    """Nome da escola no topo da barra lateral, em duas linhas ('Escola Municipal' / 'David Finlay')."""
    from src import escola_alvo

    nome = re.sub(r'["\\<>{};]', "", escola_alvo.atual().titulo)
    for prefixo in ("Escola Municipal ", "Escola Estadual ", "Escola "):
        if nome.startswith(prefixo) and len(nome) > len(prefixo):
            return prefixo.strip() + r"\A " + nome[len(prefixo):]
    return nome


def css() -> str:
    texto = _CSS
    for chave in ("fundo", "verde", "verde_claro", "amarelo", "amarelo_borda", "amarelo_suave", "bom", "ruim", "neutro"):
        texto = texto.replace(f"@{chave}@", COR[chave])
    return texto.replace("@nome_escola@", _nome_barra_lateral())


def injetar_css() -> None:
    import streamlit as st

    st.markdown(f"<style>{css()}</style>", unsafe_allow_html=True)
