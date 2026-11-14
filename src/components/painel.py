"""Página principal do painel: cada gráfico responde a uma pergunta de gestão.

1. Como o IDEB evoluiu?             2. O que acompanha esse resultado?
3. O que esperar do próximo ciclo?  4. Dados e exportação

Sob cada pergunta aparece a resposta, calculada dos dados (nenhum número é escrito à mão).
"""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path

import streamlit as st

from src.components import charts, dados, estilos, relatorio
from src.components.projecao import estimar_proximo_ciclo
from src.components.rotulos import ESCOLA, MARCO_INTEGRAL, MARCO_PANDEMIA, ROTULOS_ETAPA
from src.components.sidebar import Filtros, render_sidebar
from src.config import DADOS_TRATADOS

CAMINHO_DICIONARIO = str(Path(__file__).resolve().parents[1] / "processing" / "dicionario_colunas.csv")
MARCOS = (MARCO_PANDEMIA, MARCO_INTEGRAL)


def _html(bloco: str) -> None:
    st.markdown(bloco, unsafe_allow_html=True)


@contextmanager
def _cartao():
    """Cartão branco arredondado. O marcador (primeiro item) é o que o CSS usa para achar este contêiner."""
    with st.container(border=True):
        _html('<span class="cartao-marca"></span>')
        yield


def _grafico(fig, chave: str) -> None:
    if fig is None:
        st.info("Sem dados para este gráfico no período escolhido.")
        return
    st.plotly_chart(fig, use_container_width=True, theme=None, config=charts.CONFIG_PLOTLY, key=chave)


@st.cache_data(show_spinner="Lendo os dados...")
def _ler(pasta: str, assinatura: tuple):
    return dados.carregar_bases(pasta), dados.carregar_panorama_ideb(pasta)


@st.cache_data(show_spinner="Calculando a estimativa...")
def _projetar(pasta: str, assinatura: tuple):
    bases, _ = _ler(pasta, assinatura)
    return estimar_proximo_ciclo(bases, pasta, CAMINHO_DICIONARIO)


def _texto_projecao(p: dict) -> str:
    base = (f"Estimativa do modelo para {p['ano']}: {dados.fmt(p['estimado'])} "
            f"(erro típico de ±{dados.fmt(p['rmse'], 1)}). Média dos três últimos ciclos: {dados.fmt(p['referencia'])}.")
    return base if p["confiavel"] else base + " O erro do modelo é alto em relação à variação do IDEB: use só como referência."


def render_painel() -> None:
    pasta = str(DADOS_TRATADOS)
    assinatura = dados.assinatura_pasta(pasta)
    bases, escolas = _ler(pasta, assinatura)

    if all(df.empty for df in bases.values()):
        st.title("Painel da escola")
        st.warning("Ainda não há dados tratados. Use a página **Atualizar dados** para enviar as bases do INEP.")
        return

    ano_min, ano_max = dados.anos_disponiveis(bases)
    f: Filtros = render_sidebar(ano_min, ano_max)
    periodo, etapa = f.periodo, f.etapa
    descricao = f"{ROTULOS_ETAPA[etapa]} | {periodo[0]} a {periodo[1]}"
    nl, mg = f.mostrar_nl, f.mostrar_mg

    # ---------- Cabeçalho, indicadores-chave e destaque ----------
    st.title("Escola Municipal David Finlay")
    st.caption(f"Nova Lima (MG) · código INEP 31012769 · {descricao}")

    kpis = dados.montar_kpis(bases, etapa, periodo[1])
    _html(estilos.cartoes_kpi(kpis))

    frases = dados.leituras(bases, etapa, periodo)
    _html(estilos.destaque(frases))

    # ---------- 1. IDEB ----------
    _html(estilos.secao("Como o IDEB evoluiu?",
                        "IDEB dos anos iniciais, divulgado a cada dois anos, comparado às redes e à meta do INEP.", "evolucao"))
    with _cartao():
        esq, dir_ = st.columns([3, 2], gap="large")
        w_ideb = dados.serie(bases["ideb"], "ideb", "anos_iniciais", periodo)
        with esq:
            _html(estilos.pergunta("O IDEB da escola está acima das redes?",
                                   dados.frase_comparacao(w_ideb, "o IDEB da escola foi")))
            meta = dados.serie(bases["ideb"], "meta_ideb", "anos_iniciais", periodo)
            _grafico(charts.grafico_ideb(w_ideb, meta, nl=nl, mg=mg, mostrar_meta=f.mostrar_meta, marcos=MARCOS), "g_ideb")
        with dir_:
            _html(estilos.pergunta("Em quais ciclos a escola atingiu a meta?", dados.resposta_meta(bases, periodo)))
            _grafico(charts.grafico_diferenca_meta(dados.diferenca_meta(bases, periodo)), "g_meta")
    with st.expander("Como o IDEB é calculado"):
        st.markdown("**IDEB = N × P**, em que **N** é a nota padronizada do SAEB (Português e Matemática, de 0 a 10) "
                    "e **P** é o indicador de rendimento (aprovação). Quando P chega perto de 1, "
                    "o IDEB passa a depender quase só da nota no SAEB.")
        comp = dados.composicao_ideb(bases, periodo)
        if len(comp):
            st.dataframe(comp.style.format({"IDEB": "{:.1f}", "Nota padronizada do SAEB (N)": "{:.2f}",
                                            "Rendimento (P)": "{:.3f}"}, decimal=",", na_rep="–"),
                         use_container_width=True)

    # ---------- 2. O que acompanha ----------
    _html(estilos.secao("O que acompanha esse resultado?",
                        f"Indicadores que ajudam a entender o IDEB. Etapa: {ROTULOS_ETAPA[etapa]}.", "fatores"))
    with _cartao():
        ta, tb, tc, td = st.tabs(["Notas no SAEB", "Fluxo dos alunos", "Tempo e turma", "Perfil socioeconômico"])

        with ta:
            notas = dados.notas_saeb(bases, periodo)
            _html(estilos.pergunta("Como estão as notas de Português e Matemática?", dados.mensagem_saeb(notas) + "."))
            faixa = charts.faixa_saeb(notas, nl, mg)
            for i, (col, (nome, w)) in enumerate(zip(st.columns(2, gap="large"), notas.items())):
                with col:
                    st.markdown(f"**{nome}**")
                    _grafico(charts.grafico_saeb(w, faixa, nl=nl, mg=mg, legenda=(i == 0)), f"g_saeb_{i}")
            st.caption("O SAEB só é identificado por escola no arquivo do IDEB. As bases brutas do SAEB não permitem "
                       "isolar a escola (dados anonimizados), por isso o painel usa as notas que acompanham o IDEB.")

        with tb:
            c1, c2 = st.columns(2, gap="large")
            with c1:
                w = dados.serie(bases["rendimento"], "taxa_aprovacao", etapa, periodo)
                _html(estilos.pergunta("Os alunos estão sendo aprovados?",
                                       dados.frase_comparacao(w, "a taxa de aprovação foi de", 1, "%")))
                _grafico(charts.grafico_comparativo(w, nl=nl, mg=mg, casas=1, sufixo="%", marcos=MARCOS), "g_aprov")
            with c2:
                w = dados.serie(bases["tdi"], "tdi", etapa, periodo)
                _html(estilos.pergunta("Há alunos atrasados em relação à idade da série?",
                                       dados.frase_comparacao(w, "a distorção idade-série foi de", 1, "%")))
                _grafico(charts.grafico_comparativo(w, nl=nl, mg=mg, casas=1, sufixo="%", incluir_zero=True,
                                                    marcos=MARCOS), "g_tdi")
            st.caption("Distorção idade-série: alunos com 2 anos ou mais de atraso. Quanto menor, melhor.")

        with tc:
            c1, c2 = st.columns(2, gap="large")
            with c1:
                w = dados.serie(bases["had"], "had", etapa, periodo)
                _html(estilos.pergunta("Quanto tempo os alunos passam na escola por dia?",
                                       dados.frase_comparacao(w, "a jornada média foi de", 1, " h")))
                _grafico(charts.grafico_comparativo(w, nl=nl, mg=mg, casas=1, sufixo=" h", incluir_zero=True,
                                                    marcos=MARCOS), "g_had")
            with c2:
                w = dados.serie(bases["atu"], "atu", etapa, periodo)
                _html(estilos.pergunta("Quantos alunos há em cada turma?",
                                       dados.frase_comparacao(w, "as turmas tinham em média", 1, " alunos")))
                _grafico(charts.grafico_comparativo(w, nl=nl, mg=mg, casas=1, incluir_zero=True, marcos=MARCOS), "g_atu")

        with td:
            series = dados.series_inse(bases, periodo)
            _html(estilos.pergunta("Qual é o perfil socioeconômico das famílias?", dados.mensagem_inse(series) + "."))
            st.warning("O INSE mudou de metodologia em 2019: a escala até 2015 vai de 0 a 100 e a de 2019 em diante vai "
                       "de 0 a 10. **Os dois grupos de barras não podem ser comparados entre si.**")
            _grafico(charts.grafico_inse(series), "g_inse")
            edicoes = dados.edicoes_inse_com_niveis(bases)
            if edicoes:
                ed = st.selectbox("Distribuição dos alunos por nível (edição)", edicoes, index=len(edicoes) - 1,
                                  key="f_inse_ed")
                n_alunos = dados.alunos_inse(bases, ed)
                _grafico(charts.grafico_niveis_inse(dados.distribuicao_inse(bases, ed)), "g_niveis")
                st.caption(f"Alunos avaliados na escola em {ed}: {dados.fmt(n_alunos, 0)}. "
                           "Com poucos alunos, pequenas mudanças alteram a leitura.")

    # ---------- 3. Próximo ciclo ----------
    _html(estilos.secao("O que esperar do próximo ciclo?",
                        "Estimativa experimental, para conversar sobre cenários, não para prometer resultado.", "futuro"))
    proj = _projetar(pasta, assinatura)
    aviso = None
    with _cartao():
        if proj is None:
            st.info("Ainda não há ciclos suficientes para estimar o próximo IDEB.")
        else:
            ideb_serie = dados.serie(bases["ideb"], "ideb", "anos_iniciais")[ESCOLA]
            aviso = _texto_projecao(proj)
            c1, c2 = st.columns([3, 2], gap="large")
            with c1:
                _html(estilos.pergunta("Para onde o IDEB pode ir no próximo ciclo?", aviso))
                _grafico(charts.grafico_projecao(ideb_serie, proj), "g_proj")
            with c2:
                st.metric(f"Estimativa para {proj['ano']}", dados.fmt(proj["estimado"]),
                          help="Resultado do modelo do grupo (regressão Ridge) com os indicadores do último ciclo.")
                if not proj["confiavel"]:
                    msg = (f"O erro típico do modelo (±{dados.fmt(proj['rmse'], 2)}) é grande diante da variação do IDEB "
                           f"entre ciclos (desvio-padrão de {dados.fmt(proj['desvio'], 2)}).")
                    if proj["rmse"] > proj["rmse_media_simples"]:
                        msg += (f" Ele erra mais do que simplesmente prever a média dos demais ciclos "
                                f"(±{dados.fmt(proj['rmse_media_simples'], 2)}).")
                    st.warning(msg + " Use como referência para conversar, não como meta.")
                st.caption(f"Faixa mostrada: erro típico em {proj['n_ciclos']} ciclos testados (validação Leave-One-Out).")

    # ---------- Panorama MG ----------
    with st.expander("Onde a escola está entre as escolas municipais de MG"):
        anos_pan = dados.anos_panorama(escolas)
        if anos_pan:
            ano_p = st.selectbox("Ciclo", anos_pan, index=len(anos_pan) - 1, key="f_pan")
            pan = dados.panorama_mg(escolas, ano_p)
            if pan:
                _html(estilos.pergunta(
                    "Como o IDEB da escola se compara ao das escolas municipais de MG?",
                    f"Em {pan['ano']}, o IDEB da escola foi maior do que o de {dados.fmt(pan['pct_abaixo'], 0, '%')} "
                    f"das {dados.fmt(pan['n'], 0)} escolas municipais com resultado."))
                _grafico(charts.grafico_panorama(pan), "g_pan")
                st.caption("O gráfico mostra só a distribuição: não identifica outras escolas.")
        else:
            st.caption("Base de escolas de MG ainda não carregada.")

    # ---------- Contexto do Censo ----------
    with st.expander("Contexto da escola (Censo Escolar)"):
        itens = dados.contexto_censo(bases, periodo[1])
        for col, (rot, val, delta) in zip(st.columns(len(itens)), itens):
            col.metric(rot, val, delta, delta_color="off")
        m = dados.matriz_infra(bases, periodo)
        if len(m):
            _html(estilos.pergunta("Quais estruturas a escola declarou ter?"))
            _grafico(charts.grafico_infra(m.drop(columns="grupo")), "g_infra")
            st.caption("Azul: a escola declarou ter. Cinza: não declarou.")

    # ---------- Dados e exportação ----------
    _html(estilos.secao("Dados e exportação", "Tabelas do período e dos filtros escolhidos.", "dados"))
    tabs = dados.tabelas(bases, etapa, periodo)
    with _cartao():
        b1, b2, _ = st.columns([1, 1, 3])
        b1.download_button("Baixar Excel", relatorio.gerar_xlsx(tabs, frases, descricao),
                           file_name="david_finlay_indicadores.xlsx",
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        try:
            pdf = relatorio.gerar_pdf(kpis, frases, descricao, aviso)
        except Exception:  # fpdf2 ausente ou erro de fonte: o resto do painel continua funcionando
            pdf = None
        if pdf:
            b2.download_button("Baixar PDF", pdf, file_name="david_finlay_resumo.pdf", mime="application/pdf")
        else:
            b2.caption("PDF indisponível (instale fpdf2).")
        if tabs:
            escolhida = st.selectbox("Indicador", list(tabs), key="f_tabela")
            st.dataframe(tabs[escolhida].style.format("{:.1f}", decimal=",", na_rep="–"), use_container_width=True)

    st.divider()
    st.caption(f"Fonte: INEP · dados até {ano_max}. Dados públicos, agregados por escola; não há dados de alunos. "
               "O painel não faz ranking de escolas: serve para acompanhar a evolução da própria escola.")
