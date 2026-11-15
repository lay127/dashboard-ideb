"""Gráficos do painel (Plotly).

Princípios (ver slides da Sprint 7):
- cada gráfico responde a uma pergunta; o título dito em frase fica no painel, não no gráfico;
- a escola é sempre o azul mais grosso; Nova Lima (laranja) e MG (cinza) são o contexto;
- linhas finas, grade clara, sem eixo duplo, número só no último ponto da escola;
- tudo com vírgula decimal (separators=",.").
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from src.components.dados import fmt, fmt_delta
from src.components.rotulos import COR, ESCOLA, ESTADO, MUNICIPIO, ROTULOS_CURTOS

FONTE = "Nunito, system-ui, -apple-system, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif"

# Configuração enviada ao st.plotly_chart (menos botões, sem logotipo)
CONFIG_PLOTLY = {
    "displaylogo": False,
    "modeBarButtonsToRemove": ["lasso2d", "select2d", "autoScale2d", "toggleSpikelines"],
}


# --------------------------------------------------------------------------------------
# Peças comuns
# --------------------------------------------------------------------------------------
def _estilo(fig: go.Figure, altura: int, hover: str = "x unified") -> go.Figure:
    fig.update_layout(
        height=altura,
        margin=dict(l=8, r=30, t=50, b=8),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family=FONTE, size=13, color=COR["texto"]),
        separators=",.",
        hovermode=hover,
        # caixa do "passar o mouse" com fundo branco (sem isso ela herda o fundo transparente do gráfico)
        hoverlabel=dict(bgcolor="white", bordercolor="#c9c8c2", font=dict(family=FONTE, size=13, color=COR["texto"])),
        legend=dict(orientation="h", yanchor="bottom", y=1.01, xanchor="left", x=0,
                    font=dict(size=12), traceorder="reversed"),
    )
    fig.update_xaxes(showgrid=False, linecolor=COR["grade"], ticks="outside", tickcolor=COR["grade"], automargin=True)
    fig.update_yaxes(gridcolor=COR["grade"], gridwidth=1, zeroline=False, showline=False, automargin=True)
    return fig


def _eixo_anos(fig: go.Figure, anos, **kw) -> None:
    """Ticks de 2 em 2 anos começando no primeiro ano com dado; folga nas pontas."""
    if len(anos) == 0:
        return
    a0, a1 = int(min(anos)), int(max(anos))
    fig.update_xaxes(tickmode="linear", tick0=a0, dtick=2, tickformat="d",
                     range=[a0 - 0.6, a1 + 0.6], **kw)


def _faixa_y(valores, incluir_zero: bool = False, folga: float = 0.14, minimo_folga: float = 0.4):
    v = np.asarray([x for x in valores if pd.notna(x)], dtype=float)
    if v.size == 0:
        return None
    lo, hi = float(v.min()), float(v.max())
    if incluir_zero:
        lo = min(lo, 0.0)
    pad = max((hi - lo) * folga, minimo_folga)
    return [0.0 if incluir_zero else lo - pad, hi + pad]


def _tracos(w: pd.DataFrame, nl: bool, mg: bool, casas: int, sufixo: str,
            legenda: bool = True, rotulo_fim: bool = True) -> list:
    """Linhas escola / Nova Lima / MG. A ordem de inclusão põe a escola por cima (legenda invertida)."""
    saida = []
    def modelo(nome: str) -> str:
        return nome + ": %{y:." + str(casas) + "f}" + sufixo + "<extra></extra>"
    if mg and ESTADO in w.columns and w[ESTADO].notna().any():
        nome = ROTULOS_CURTOS[ESTADO]
        saida.append(go.Scatter(
            x=w.index, y=w[ESTADO], mode="lines", name=nome, legendgroup=ESTADO, showlegend=legenda,
            line=dict(color=COR[ESTADO], width=1.6), opacity=0.9, hovertemplate=modelo(nome)))
    if nl and MUNICIPIO in w.columns and w[MUNICIPIO].notna().any():
        nome = ROTULOS_CURTOS[MUNICIPIO]
        saida.append(go.Scatter(
            x=w.index, y=w[MUNICIPIO], mode="lines", name=nome, legendgroup=MUNICIPIO, showlegend=legenda,
            line=dict(color=COR[MUNICIPIO], width=1.6), opacity=0.9, hovertemplate=modelo(nome)))
    if ESCOLA in w.columns and w[ESCOLA].notna().any():
        nome = ROTULOS_CURTOS[ESCOLA]
        saida.append(go.Scatter(
            x=w.index, y=w[ESCOLA], mode="lines+markers", name=nome, legendgroup=ESCOLA, showlegend=legenda,
            line=dict(color=COR[ESCOLA], width=4),
            marker=dict(size=10, color=COR[ESCOLA], line=dict(color="white", width=2)),
            hovertemplate=modelo(nome)))
        if rotulo_fim:
            s = w[ESCOLA].dropna()
            saida.append(go.Scatter(
                x=[s.index[-1]], y=[s.iloc[-1]], mode="text", text=[f"<b>{fmt(s.iloc[-1], casas, sufixo)}</b>"],
                textposition="top center", textfont=dict(size=14, color=COR[ESCOLA]),
                showlegend=False, hoverinfo="skip", cliponaxis=False, legendgroup=ESCOLA))
    return saida


def _marcos(fig: go.Figure, marcos, anos) -> None:
    """Linhas verticais finas com rótulo discreto (pandemia, início do tempo integral).

    O rótulo fica à direita da linha quando há espaço até o fim do gráfico; senão, à esquerda.
    Dois rótulos do mesmo lado ficam em alturas diferentes para não se sobrepor.
    """
    if len(anos) == 0:
        return
    a0, a1 = min(anos), max(anos)
    usadas = {"left": 0, "right": 0}
    for x, texto in marcos:
        if not (a0 <= x <= a1):
            continue
        fig.add_shape(type="line", xref="x", yref="paper", x0=x, x1=x, y0=0, y1=1,
                      line=dict(color="#c9c8c2", width=1))
        # xanchor "left" = texto à direita da linha. Vai para a esquerda se há outro marco logo adiante ou falta espaço.
        outro_adiante = any(x < x2 < x + 2.6 for x2, _ in marcos)
        lado = "right" if (outro_adiante or (a1 + 0.6 - x) < 2.8) else "left"
        fig.add_annotation(x=x, xref="x", y=0.0 + 0.07 * usadas[lado], yref="paper", text=texto, showarrow=False,
                           xanchor=lado, yanchor="bottom", xshift=4 if lado == "left" else -4,
                           font=dict(size=11, color=COR["texto_suave"]))
        usadas[lado] += 1


# --------------------------------------------------------------------------------------
# Gráficos
# --------------------------------------------------------------------------------------
def grafico_comparativo(w: pd.DataFrame, *, nl: bool = True, mg: bool = True, casas: int = 1,
                        sufixo: str = "", altura: int = 340, marcos=(), incluir_zero: bool = False,
                        ticksuffix: str = "") -> go.Figure | None:
    """Linha da escola contra Nova Lima e MG ao longo dos anos (serve para quase todos os indicadores)."""
    w = w.dropna(how="all")
    if w.empty:
        return None
    fig = go.Figure()
    visiveis = [ESCOLA] + ([MUNICIPIO] if nl else []) + ([ESTADO] if mg else [])
    for tr in _tracos(w, nl, mg, casas, sufixo):
        fig.add_trace(tr)
    _estilo(fig, altura)
    _eixo_anos(fig, w.index)
    fig.update_yaxes(range=_faixa_y(w[[c for c in visiveis if c in w.columns]].to_numpy().ravel(), incluir_zero),
                     ticksuffix=ticksuffix)
    _marcos(fig, marcos, w.index)
    return fig


def grafico_ideb(w: pd.DataFrame, meta: pd.DataFrame | None, *, nl: bool, mg: bool, mostrar_meta: bool,
                 altura: int = 400, marcos=()) -> go.Figure | None:
    """IDEB da escola, comparações e a meta do INEP (losangos vazados ligados por linha pontilhada)."""
    w = w.dropna(how="all")
    if w.empty:
        return None
    fig = go.Figure()
    valores = list(w[[c for c in (ESCOLA, MUNICIPIO if nl else None, ESTADO if mg else None) if c]].to_numpy().ravel())
    if mostrar_meta and meta is not None and ESCOLA in meta.columns and meta[ESCOLA].notna().any():
        m = meta[ESCOLA].dropna()
        valores += m.tolist()
        fig.add_trace(go.Scatter(
            x=m.index, y=m.values, mode="lines+markers", name="Meta do IDEB",
            line=dict(color="#d9b64a", width=1.5, dash="dot"),
            marker=dict(symbol="diamond", size=11, color=COR["amarelo"], line=dict(color=COR["amarelo_borda"], width=1.5)),
            hovertemplate="Meta do IDEB: %{y:.1f}<extra></extra>"))
    for tr in _tracos(w, nl, mg, 1, ""):
        fig.add_trace(tr)
    _estilo(fig, altura)
    _eixo_anos(fig, w.index)
    fig.update_yaxes(range=_faixa_y(valores, folga=0.12, minimo_folga=0.5))
    _marcos(fig, marcos, w.index)
    return fig


def grafico_diferenca_meta(t: pd.DataFrame, altura: int = 400) -> go.Figure | None:
    """Barras divergentes: quanto o IDEB ficou acima (azul) ou abaixo (vermelho) da meta em cada ciclo."""
    if t is None or t.empty:
        return None
    cores = [COR["acima"] if d >= 0 else COR["abaixo"] for d in t["diferenca"]]
    fig = go.Figure(go.Bar(
        x=[str(a) for a in t.index], y=t["diferenca"], marker=dict(color=cores, line=dict(width=0)),
        text=[f"<b>{fmt_delta(d)}</b>" for d in t["diferenca"]], textposition="outside", cliponaxis=False,
        textfont=dict(size=13, color=cores),
        customdata=np.column_stack([t["ideb"].to_numpy(), t["meta"].to_numpy()]),
        hovertemplate="%{x}<br>Resultado: %{customdata[0]:.1f} · Meta: %{customdata[1]:.1f}"
                      "<br>Diferença: %{y:+.1f}<extra></extra>"))
    _estilo(fig, altura, hover="closest")
    lim = max(float(abs(t["diferenca"]).max()), 0.5) * 1.4
    # duas faixas de fundo deixam claro o que está acima e o que está abaixo da meta
    fig.add_shape(type="rect", xref="paper", yref="y", x0=0, x1=1, y0=0, y1=lim, layer="below",
                  fillcolor="rgba(42,120,214,0.07)", line=dict(width=0))
    fig.add_shape(type="rect", xref="paper", yref="y", x0=0, x1=1, y0=-lim, y1=0, layer="below",
                  fillcolor="rgba(227,73,72,0.07)", line=dict(width=0))
    fig.add_annotation(xref="paper", yref="y", x=0.01, y=lim, text="Acima da meta", showarrow=False,
                       xanchor="left", yanchor="top", font=dict(size=11, color=COR["acima"]))
    fig.add_annotation(xref="paper", yref="y", x=0.01, y=-lim, text="Abaixo da meta", showarrow=False,
                       xanchor="left", yanchor="bottom", font=dict(size=11, color=COR["abaixo"]))
    fig.update_layout(showlegend=False, bargap=0.4)
    fig.update_xaxes(type="category")
    fig.update_yaxes(range=[-lim, lim], zeroline=True, zerolinecolor="#9b9a95", zerolinewidth=1.5, showgrid=False)
    return fig


def faixa_saeb(notas: dict[str, pd.DataFrame], nl: bool, mg: bool) -> list[float] | None:
    """Mesmo intervalo do eixo vertical para Português e Matemática, para que os dois gráficos sejam comparáveis."""
    valores = []
    for w in notas.values():
        cols = [c for c in (ESCOLA, MUNICIPIO if nl else None, ESTADO if mg else None) if c and c in w.columns]
        valores += list(w[cols].to_numpy().ravel())
    return _faixa_y(valores, folga=0.1, minimo_folga=8)


def grafico_saeb(w: pd.DataFrame, faixa, *, nl: bool, mg: bool, legenda: bool = True, altura: int = 320) -> go.Figure | None:
    """Nota de uma disciplina. Português e Matemática usam a mesma escala, a mesma altura e o mesmo rótulo final."""
    w = w.dropna(how="all")
    if w.empty:
        return None
    fig = go.Figure()
    for tr in _tracos(w, nl, mg, 0, "", legenda=legenda):
        fig.add_trace(tr)
    _estilo(fig, altura, hover="x unified")
    _eixo_anos(fig, w.index)
    fig.update_yaxes(range=faixa, dtick=20)
    return fig


def grafico_inse(series: dict[str, pd.DataFrame], escalas=(100, 10), altura: int = 340) -> go.Figure | None:
    """Barras agrupadas por edição, em duas janelas separadas (as escalas do INSE não são comparáveis)."""
    itens = [(t, w.dropna(how="all"), e) for (t, w), e in zip(series.items(), escalas)]
    itens = [(t, w, e) for t, w, e in itens if not w.empty]
    if not itens:
        return None
    fig = make_subplots(rows=1, cols=len(itens), subplot_titles=[t for t, _, _ in itens],
                        horizontal_spacing=0.12, column_widths=[max(len(w), 1) + 1 for _, w, _ in itens])
    ja = set()
    for c, (_, w, escala) in enumerate(itens, start=1):
        for nivel in (ESCOLA, MUNICIPIO, ESTADO):
            if nivel not in w.columns or w[nivel].isna().all():
                continue
            nome = ROTULOS_CURTOS[nivel]
            fig.add_trace(go.Bar(
                x=[str(a) for a in w.index], y=w[nivel], name=nome, legendgroup=nivel,
                showlegend=nivel not in ja, marker=dict(color=COR[nivel], line=dict(width=0)),
                text=[fmt(v, 1) for v in w[nivel]], textposition="outside", cliponaxis=False,
                textfont=dict(size=11, color=COR["texto"]),
                hovertemplate=f"{nome}<br>Edição %{{x}}: %{{y:.1f}}<extra></extra>"), row=1, col=c)
            ja.add(nivel)
        fig.update_yaxes(range=[0, escala * 1.12], row=1, col=c)
        fig.update_xaxes(type="category", row=1, col=c)
    _estilo(fig, altura, hover="closest")
    # a legenda fica acima dos títulos das duas janelas (antes ficava na mesma altura e se sobrepunha)
    fig.update_layout(barmode="group", bargap=0.3, bargroupgap=0.06, margin=dict(l=8, r=30, t=84, b=8),
                      legend=dict(y=1.16, traceorder="normal"))
    fig.update_annotations(font=dict(size=13, color=COR["texto"]), yshift=4)
    return fig


def grafico_niveis_inse(dist: pd.DataFrame, altura: int = 320) -> go.Figure | None:
    """% de alunos em cada nível do INSE (I a VIII), escola contra as redes."""
    if dist is None or dist.dropna(how="all").empty:
        return None
    fig = go.Figure()
    for nivel in (ESCOLA, MUNICIPIO, ESTADO):
        if nivel not in dist.columns:
            continue
        nome = ROTULOS_CURTOS[nivel]
        fig.add_trace(go.Bar(
            x=list(dist.index), y=dist[nivel], name=nome, marker=dict(color=COR[nivel], line=dict(width=0)),
            hovertemplate=f"{nome}<br>%{{x}}: %{{y:.1f}}% dos alunos<extra></extra>"))
    _estilo(fig, altura, hover="closest")
    fig.update_xaxes(title_text="Nível socioeconômico (I = mais vulnerável · VIII = mais alto)",
                     title_font=dict(size=12, color=COR["texto_suave"]))
    fig.update_layout(barmode="group", bargap=0.25, bargroupgap=0.06, legend=dict(traceorder="normal"))
    fig.update_yaxes(ticksuffix="%", rangemode="tozero")
    return fig


def grafico_panorama(p: dict, altura: int = 320) -> go.Figure:
    """Histograma do IDEB das escolas municipais de MG com a escola marcada (sem nomes de outras escolas)."""
    fig = go.Figure(go.Histogram(
        x=p["valores"], xbins=dict(start=0, end=10, size=0.5), marker=dict(color="#c9c8c2", line=dict(width=0)),
        hovertemplate="IDEB de %{x}<br>%{y} escolas<extra></extra>"))
    fig.add_shape(type="line", xref="x", yref="paper", x0=p["escola"], x1=p["escola"], y0=0, y1=1,
                  line=dict(color=COR[ESCOLA], width=3))
    fig.add_annotation(x=p["escola"], xref="x", y=1, yref="paper", yanchor="bottom", showarrow=False,
                       text=f"<b>Escola: {fmt(p['escola'])}</b>", font=dict(size=13, color=COR["texto"]))
    _estilo(fig, altura, hover="closest")
    fig.update_layout(showlegend=False, bargap=0.05, margin=dict(l=8, r=30, t=44, b=8))
    fig.update_xaxes(range=[0, 10], dtick=1, title_text="IDEB")
    fig.update_yaxes(title_text="Número de escolas")
    return fig


def grafico_projecao(ideb: pd.Series, proj: dict, altura: int = 360) -> go.Figure:
    """Histórico do IDEB + estimativa do próximo ciclo com a faixa de erro típico do modelo."""
    s = ideb.dropna()
    azul = COR[ESCOLA]
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=s.index, y=s.values, mode="lines+markers", name="IDEB observado",
        line=dict(color=azul, width=3), marker=dict(size=8, color=azul, line=dict(color="white", width=2)),
        hovertemplate="IDEB %{x}: %{y:.1f}<extra></extra>"))
    fig.add_trace(go.Scatter(
        x=[s.index[-1], proj["ano"]], y=[s.iloc[-1], proj["estimado"]], mode="lines",
        line=dict(color=azul, width=2, dash="dot"), showlegend=False, hoverinfo="skip"))
    fig.add_trace(go.Scatter(
        x=[proj["ano"]], y=[proj["estimado"]], mode="markers+text", name="Estimativa do modelo",
        marker=dict(symbol="diamond", size=12, color="white", line=dict(color=azul, width=3)),
        error_y=dict(type="data", symmetric=False, array=[proj["alto"] - proj["estimado"]],
                     arrayminus=[proj["estimado"] - proj["baixo"]], thickness=2, width=8, color=azul),
        text=[f"<b>{fmt(proj['estimado'])}</b>"], textposition="middle right",
        textfont=dict(size=13, color=COR["texto"]), cliponaxis=False,
        hovertemplate=(f"Estimativa {proj['ano']}: {fmt(proj['estimado'])}"
                       f"<br>Faixa de erro típico: {fmt(proj['baixo'])} a {fmt(proj['alto'])}<extra></extra>")))
    _estilo(fig, altura, hover="closest")
    fig.update_layout(legend=dict(traceorder="normal"))
    a0 = int(s.index.min())
    fig.update_xaxes(tickmode="linear", tick0=a0, dtick=2, tickformat="d", range=[a0 - 0.6, proj["ano"] + 1.2])
    fig.update_yaxes(range=[max(0.0, min(proj["baixo"], s.min()) - 0.4), min(10.0, max(proj["alto"], s.max()) + 0.4)])
    return fig


def grafico_contribuicoes(proj: dict, altura: int | None = None) -> go.Figure | None:
    """Barras horizontais: quanto cada indicador puxou a estimativa para cima (verde) ou para baixo (vermelho),
    a partir do ponto de partida (média das escolas). É o SHAP de um modelo linear."""
    t = proj.get("contribuicoes")
    if t is None or t.empty:
        return None
    t = t.iloc[::-1]  # maior efeito no topo
    cores = [COR["bom"] if c > 0 else COR["ruim"] if c < 0 else COR["vazio"] for c in t["contribuicao"]]
    textos = [f"<b>{fmt_delta(c)}</b>" if abs(c) >= 0.005 else "0,0" for c in t["contribuicao"]]
    fig = go.Figure(go.Bar(
        x=t["contribuicao"], y=t["rotulo"], orientation="h", marker=dict(color=cores, line=dict(width=0)),
        text=textos, textposition="outside", cliponaxis=False, textfont=dict(size=13, color=COR["texto"]),
        customdata=np.column_stack([t["valor"].to_numpy(), t["media"].to_numpy()]),
        hovertemplate="%{y}<br>Escola: %{customdata[0]:.1f} · média das escolas: %{customdata[1]:.1f}"
                      "<br>Efeito na estimativa: %{x:+.2f}<extra></extra>"))
    _estilo(fig, altura or 70 + 42 * len(t), hover="closest")
    lim = max(float(t["contribuicao"].abs().max()), 0.1) * 1.35
    fig.update_layout(showlegend=False, bargap=0.35, margin=dict(l=8, r=40, t=10, b=8))
    fig.update_xaxes(range=[-lim, lim], zeroline=True, zerolinecolor="#9b9a95", zerolinewidth=1.5, showgrid=True,
                     gridcolor=COR["grade"], title_text="Efeito na estimativa (pontos de IDEB)",
                     title_font=dict(size=12, color=COR["texto_suave"]))
    fig.update_yaxes(showgrid=False)
    return fig


def grafico_infra(m: pd.DataFrame) -> go.Figure | None:
    """Mapa de 'tem / não tem' de cada item de infraestrutura declarado ao Censo, por ano."""
    if m is None or m.empty:
        return None
    anos = [c for c in m.columns if c != "grupo"]
    z = m[anos].to_numpy(dtype=float)
    texto = np.where(np.isnan(z), "Sem informação", np.where(z >= 1, "Tem", "Não tem"))
    fig = go.Figure(go.Heatmap(
        z=z, x=[str(a) for a in anos], y=list(m.index), customdata=texto, zmin=0, zmax=1, showscale=False,
        colorscale=[[0.0, COR["vazio"]], [1.0, COR[ESCOLA]]], xgap=2, ygap=2,
        hovertemplate="%{y} · %{x}<br>%{customdata}<extra></extra>"))
    _estilo(fig, 26 * len(m) + 70, hover="closest")
    fig.update_layout(margin=dict(l=8, r=30, t=30, b=8))
    fig.update_yaxes(autorange="reversed", showgrid=False, automargin=True)
    fig.update_xaxes(type="category", side="top", showgrid=False)
    return fig
