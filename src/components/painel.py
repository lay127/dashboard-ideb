"""Página principal do painel: cada gráfico responde a uma pergunta de gestão.

1. Como o IDEB evoluiu?             2. O que acompanha esse resultado?
3. O que esperar do próximo ciclo?  4. Dados e exportação

Sob cada pergunta aparece a resposta, calculada dos dados (nenhum número é escrito à mão).
"""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path

import streamlit as st

from src import escola_alvo
from src.components import charts, dados, estilos, relatorio
from src.components.projecao import estimar_proximo_ciclo, frases_contribuicoes, texto_desempenho
from src.components.rotulos import (
    ESCOLA,
    ETAPAS_IDEB,
    MARCO_INTEGRAL,
    MARCO_PANDEMIA,
    REFERENCIA_SAEB,
    ROTULOS_ETAPA,
    SERIE_SAEB,
    aplicar_escola,
)
from src.components.sidebar import Filtros, render_sidebar
from src.config import DADOS_TRATADOS

CAMINHO_DICIONARIO = str(Path(__file__).resolve().parents[1] / "processing" / "dicionario_colunas.csv")


def _html(bloco: str) -> None:
    st.markdown(bloco, unsafe_allow_html=True)


@contextmanager
def _cartao():
    """Cartão branco arredondado. O marcador (primeiro item) é o que o CSS usa para achar este contêiner."""
    with st.container(border=True):
        _html('<span class="cartao-marca"></span>')
        yield


def _o_que_e(texto: str) -> None:
    """Uma linha explicando, em linguagem simples, o que o indicador mede."""
    st.caption(f"ℹ️ **O que é:** {texto}")


# Resumo simplificado da escala do INSE do INEP (8 níveis; quanto maior, melhores as condições).
NIVEIS_INSE = """
| Nível | Em resumo | Características mais comuns das famílias |
|---|---|---|
| **I e II** | Muito baixo | Renda de até cerca de 1 salário mínimo; responsáveis sem escolaridade ou com o ensino fundamental incompleto; poucos bens em casa (geladeira, um banheiro, sem computador nem carro). |
| **III e IV** | Baixo a médio-baixo | Renda de 1 a 2 salários mínimos; responsáveis com o ensino fundamental (completo ou não); alguns bens a mais, como celular com internet e máquina de lavar. |
| **V e VI** | Médio a médio-alto | Renda de 2 a 5 salários mínimos; responsáveis com o ensino médio completo; mais bens, como computador e carro. |
| **VII e VIII** | Alto | Renda acima de 5 salários mínimos; responsáveis com ensino superior; mais de um banheiro, carro, computador e outros bens. |
"""


def _grafico(fig, chave: str) -> None:
    if fig is None:
        st.info("Sem dados para este gráfico no período escolhido.")
        return
    st.plotly_chart(fig, width="stretch", theme=None, config=charts.CONFIG_PLOTLY, key=chave)


@st.cache_data(show_spinner="Lendo os dados...")
def _ler(pasta: str, assinatura: tuple):
    return dados.carregar_bases(pasta), dados.carregar_panorama_ideb(pasta)


@st.cache_data(show_spinner="Calculando a estimativa...")
def _projetar(pasta: str, assinatura: tuple, etapa_ideb: str = "anos_iniciais"):
    bases, _ = _ler(pasta, assinatura)
    return estimar_proximo_ciclo(bases, pasta, CAMINHO_DICIONARIO, etapa_ideb)


def _texto_projecao(p: dict) -> str:
    return (f"Se os indicadores da escola ficarem como estão, a estimativa para {p['ano']} é "
            f"{dados.fmt(p['estimado'])}, entre {dados.fmt(p['baixo'])} e {dados.fmt(p['alto'])} "
            f"(o último IDEB, de {p['ultimo_ano']}, foi {dados.fmt(p['ultimo_ideb'])}).")


def render_painel() -> None:
    alvo = escola_alvo.atual()
    aplicar_escola(alvo)
    # o tempo integral (jul/2022) é um marco da David Finlay; para outras escolas fica só a pandemia
    marcos = (MARCO_PANDEMIA, MARCO_INTEGRAL) if alvo.eh_padrao else (MARCO_PANDEMIA,)
    pasta = str(DADOS_TRATADOS)
    assinatura = dados.assinatura_pasta(pasta)
    bases, escolas = _ler(pasta, assinatura)

    sem_escola = all(df.empty or not (df["nivel"] == ESCOLA).any() for df in bases.values())
    if sem_escola:
        st.title(alvo.titulo)
        if all(df.empty for df in bases.values()):
            st.warning("Ainda não há dados tratados. Use a página **Atualizar dados** para enviar as bases do INEP.")
        else:
            st.warning(f"As bases carregadas não têm dados da escola **{alvo.titulo}** (código INEP {alvo.cod_escola}). "
                       f"Envie as bases do INEP de {alvo.nome_uf} na página **Atualizar dados** "
                       "ou escolha outra escola lá.")
        return

    ano_min, ano_max = dados.anos_disponiveis(bases)
    f: Filtros = render_sidebar(ano_min, ano_max, dados.etapas_ideb(bases), dados.etapas_indicadores(bases))
    periodo, etapa, ei = f.periodo, f.etapa, f.etapa_ideb
    nome_ei = ETAPAS_IDEB[ei].lower()
    serie_saeb = SERIE_SAEB[ei]
    descricao = f"IDEB: {nome_ei} | Outros indicadores: {ROTULOS_ETAPA[etapa].lower()} | {periodo[0]} a {periodo[1]}"
    nl, mg = f.mostrar_nl, f.mostrar_mg

    # ---------- Cabeçalho, indicadores-chave e destaque ----------
    st.title(alvo.titulo)
    st.caption(f"{alvo.nome_municipio} ({alvo.uf}) · código INEP {alvo.cod_escola} · {descricao}")

    kpis = dados.montar_kpis(bases, etapa, periodo[1], ei)
    _html(estilos.cartoes_kpi(kpis))

    frases = dados.leituras(bases, etapa, periodo, ei)
    _html(estilos.destaque(frases))
    atencao = dados.pontos_de_atencao(bases, etapa, periodo, ei)
    _html(estilos.pontos_atencao(atencao))

    # ---------- 1. IDEB ----------
    _html(estilos.secao("Como o IDEB evoluiu?",
                        f"IDEB ({nome_ei}), divulgado a cada dois anos, comparado às redes e à meta do INEP.",
                        "evolucao"))
    with _cartao():
        esq, dir_ = st.columns([3, 2], gap="large")
        w_ideb = dados.serie(bases["ideb"], "ideb", ei, periodo)
        with esq:
            _html(estilos.pergunta("O IDEB da escola está acima das redes?",
                                   dados.frase_comparacao(w_ideb, "o IDEB da escola foi")))
            meta = dados.serie(bases["ideb"], "meta_ideb", ei, periodo)
            _grafico(charts.grafico_ideb(w_ideb, meta, nl=nl, mg=mg, mostrar_meta=f.mostrar_meta, marcos=marcos), "g_ideb")
        with dir_:
            _html(estilos.pergunta("Em quais ciclos a escola atingiu a meta?", dados.resposta_meta(bases, periodo, ei)))
            _grafico(charts.grafico_diferenca_meta(dados.diferenca_meta(bases, periodo, ei)), "g_meta")
    with st.expander("Como o IDEB é calculado"):
        st.markdown("**IDEB = N × P**, em que **N** é a nota padronizada do SAEB (Português e Matemática, de 0 a 10) "
                    "e **P** é o indicador de rendimento (aprovação). Quando P chega perto de 1, "
                    "o IDEB passa a depender quase só da nota no SAEB.")
        comp = dados.composicao_ideb(bases, periodo, ei)
        if len(comp):
            st.dataframe(comp.style.format({"IDEB": "{:.1f}", "Nota padronizada do SAEB (N)": "{:.2f}",
                                            "Rendimento (P)": "{:.3f}"}, decimal=",", na_rep="–"),
                         width="stretch")

    # ---------- 2. O que acompanha ----------
    _html(estilos.secao("O que acompanha esse resultado?",
                        f"Indicadores que ajudam a entender o IDEB. Etapa: {ROTULOS_ETAPA[etapa]}.", "fatores"))
    with _cartao():
        ta, tb, tc, td = st.tabs(["Notas no SAEB", "Fluxo dos alunos", "Tempo e turma", "Perfil socioeconômico"])

        with ta:
            notas = dados.notas_saeb(bases, periodo, ei)
            ref_lp, ref_mt = REFERENCIA_SAEB[ei]
            _html(estilos.pergunta("Como estão as notas de Português e Matemática?", dados.mensagem_saeb(notas) + "."))
            _o_que_e(f"o **SAEB** é a prova nacional do INEP aplicada a cada dois anos (série avaliada nesta etapa: "
                     f"**{serie_saeb}**). A nota fica numa escala de 0 a 500 (quanto maior, melhor) e é usada no cálculo "
                     f"do IDEB. Como referência, o movimento Todos Pela Educação considera aprendizado adequado, para "
                     f"essa série, a partir de **{ref_lp} em Português** e **{ref_mt} em Matemática**. "
                     "Passe o mouse sobre as linhas para ver os valores de cada ano.")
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
                _o_que_e("**taxa de aprovação** é a porcentagem dos alunos matriculados que passaram de ano. "
                         "O restante foi reprovado ou abandonou a escola. Quanto mais perto de 100%, melhor.")
                _grafico(charts.grafico_comparativo(w, nl=nl, mg=mg, casas=1, sufixo="%", marcos=marcos), "g_aprov")
            with c2:
                w = dados.serie(bases["tdi"], "tdi", etapa, periodo)
                _html(estilos.pergunta("Há alunos atrasados em relação à idade da série?",
                                       dados.frase_comparacao(w, "a distorção idade-série foi de", 1, "%")))
                _o_que_e("**distorção idade-série** é a porcentagem de alunos com 2 anos ou mais de atraso em relação "
                         "à idade esperada para a série (por exemplo, um aluno de 12 anos ainda no 4º ano). "
                         "Costuma ser efeito de reprovações anteriores. Quanto menor, melhor.")
                _grafico(charts.grafico_comparativo(w, nl=nl, mg=mg, casas=1, sufixo="%", incluir_zero=True,
                                                    marcos=marcos), "g_tdi")

        with tc:
            c1, c2 = st.columns(2, gap="large")
            with c1:
                w = dados.serie(bases["had"], "had", etapa, periodo)
                _html(estilos.pergunta("Quanto tempo os alunos passam na escola por dia?",
                                       dados.frase_comparacao(w, "a jornada média foi de", 1, " h")))
                _o_que_e("**horas-aula diárias** é o tempo médio que cada aluno passa em aula por dia. Cerca de 4 a "
                         "5 horas é um turno comum (meio período); a partir de 7 horas o INEP considera tempo integral.")
                _grafico(charts.grafico_comparativo(w, nl=nl, mg=mg, casas=1, sufixo=" h", incluir_zero=True,
                                                    marcos=marcos), "g_had")
            with c2:
                w = dados.serie(bases["atu"], "atu", etapa, periodo)
                _html(estilos.pergunta("Quantos alunos há em cada turma?",
                                       dados.frase_comparacao(w, "as turmas tinham em média", 1, " alunos")))
                _o_que_e("**alunos por turma** é a média de alunos em cada sala. Não existe um número \"certo\": "
                         "turmas menores facilitam a atenção individual, mas o ideal depende da proposta pedagógica.")
                _grafico(charts.grafico_comparativo(w, nl=nl, mg=mg, casas=1, incluir_zero=True, marcos=marcos), "g_atu")

        with td:
            series = dados.series_inse(bases, periodo)
            _html(estilos.pergunta("Qual é o perfil socioeconômico das famílias?", dados.mensagem_inse(series) + "."))
            _o_que_e("o **INSE (Indicador de Nível Socioeconômico)** resume as condições de vida das famílias dos "
                     "alunos: renda, escolaridade dos pais ou responsáveis e bens e serviços em casa (internet, "
                     "computador, carro, número de banheiros...). Vem dos questionários que os alunos respondem no "
                     "SAEB. **Quanto maior o valor, melhores as condições.** Ele não avalia a escola: ajuda a entender "
                     "o contexto em que ela trabalha, já que o nível socioeconômico costuma influenciar as notas.")
            st.warning("O INSE mudou de metodologia em 2019: a escala até 2015 vai de 0 a 100 e a de 2019 em diante vai "
                       "de 0 a 10. **Os dois grupos de barras não podem ser comparados entre si.**")
            _grafico(charts.grafico_inse(series), "g_inse")
            st.caption("Cada barra é a média do INSE dos alunos: da escola (azul), das escolas municipais da cidade "
                       "(laranja) e das escolas municipais do estado (cinza).")
            edicoes = dados.edicoes_inse_com_niveis(bases)
            if edicoes:
                st.markdown("**Distribuição dos alunos por nível socioeconômico**")
                _o_que_e("o INEP classifica cada aluno em um de **8 níveis**, do I (famílias em situação mais "
                         "vulnerável) ao VIII (condições mais altas). Cada barra mostra **que porcentagem dos alunos** "
                         "está naquele nível. Barras concentradas à esquerda indicam famílias com menos recursos; "
                         "à direita, com mais recursos. Veja abaixo o que significa cada nível.")
                ed = st.selectbox("Edição do INSE", edicoes, index=len(edicoes) - 1, key="f_inse_ed")
                n_alunos = dados.alunos_inse(bases, ed)
                _grafico(charts.grafico_niveis_inse(dados.distribuicao_inse(bases, ed)), "g_niveis")
                st.caption(f"Alunos avaliados na escola em {ed}: {dados.fmt(n_alunos, 0)}. "
                           "Com poucos alunos, pequenas mudanças alteram a leitura.")
                with st.expander("O que significa cada nível do INSE?"):
                    st.markdown(NIVEIS_INSE)
                    st.caption("Resumo simplificado da escala do INEP: as faixas de renda e escolaridade são as mais "
                               "comuns em cada nível, não regras exatas. Fonte: Nota técnica do INSE (INEP).")

    # ---------- 3. Próximo ciclo ----------
    _html(estilos.secao("O que esperar do próximo ciclo?",
                        "Estimativa para conversar sobre cenários, não para prometer resultado.", "futuro"))
    proj = _projetar(pasta, assinatura, ei)
    aviso = None
    with _cartao():
        if proj is None:
            st.info("Ainda não há dados suficientes para estimar o próximo IDEB desta escola.")
        else:
            ideb_serie = dados.serie(bases["ideb"], "ideb", ei)[ESCOLA]
            aviso = _texto_projecao(proj) + " " + texto_desempenho(proj)
            c1, c2 = st.columns([3, 2], gap="large")
            with c1:
                _html(estilos.pergunta("Para onde o IDEB pode ir no próximo ciclo?", _texto_projecao(proj)))
                _grafico(charts.grafico_projecao(ideb_serie, proj), "g_proj")
            with c2:
                st.metric(f"Estimativa para {proj['ano']}", dados.fmt(proj["estimado"]),
                          help="Modelo treinado com as escolas da mesma rede e estado, usando o IDEB do último "
                               "ciclo e os indicadores mais recentes da escola.")
                st.markdown(f"**Quanto o modelo costuma errar?** {texto_desempenho(proj)}")
                if not proj["melhor_que_referencia"]:
                    st.warning("Use como referência para conversar, não como meta.")
                st.caption(f"Faixa mostrada no gráfico: a estimativa mais ou menos o erro médio "
                           f"({dados.fmt(proj['erro_medio'], 2)} ponto).")

            # ---------- o que pesou na estimativa (SHAP) ----------
            st.divider()
            _html(estilos.pergunta(
                "O que pesou nessa estimativa?",
                f"O modelo parte da média estimada das escolas da rede {proj['rede'].lower()} de {proj['uf']} "
                f"({dados.fmt(proj['base'], 2)}) e soma o efeito de cada indicador da escola."))
            e1, e2 = st.columns([3, 2], gap="large")
            with e1:
                _grafico(charts.grafico_contribuicoes(proj), "g_shap")
            with e2:
                frases = frases_contribuicoes(proj)
                if frases:
                    st.markdown("\n".join(f"- {f}" for f in frases))
                nulos = [r.rotulo.lower() for r in proj["contribuicoes"].itertuples() if abs(r.contribuicao) < 0.05]
                if nulos:
                    st.caption(f"Quase sem efeito na estimativa: {', '.join(nulos)}. Comparando escolas parecidas, "
                               "esses indicadores não ajudaram a prever o IDEB além do último resultado e da aprovação.")
                st.caption("Verde: puxou a estimativa para cima. Vermelho: puxou para baixo. Isso mostra **associação** "
                           "nos dados das escolas, **não causa e efeito**: não significa que mudar um indicador mude o "
                           "IDEB na mesma medida.")

    # ---------- Panorama MG ----------
    with st.expander(f"Onde a escola está entre as escolas municipais de {alvo.uf}"):
        anos_pan = dados.anos_panorama(escolas, ei)
        if anos_pan:
            ano_p = st.selectbox("Ciclo", anos_pan, index=len(anos_pan) - 1, key="f_pan")
            pan = dados.panorama_mg(escolas, ano_p, ei)
            if pan:
                _html(estilos.pergunta(
                    f"Como o IDEB da escola se compara ao das escolas municipais de {alvo.uf}?",
                    f"Em {pan['ano']}, o IDEB da escola foi maior do que o de {dados.fmt(pan['pct_abaixo'], 0, '%')} "
                    f"das {dados.fmt(pan['n'], 0)} escolas municipais com resultado."))
                _grafico(charts.grafico_panorama(pan), "g_pan")
                st.caption("O gráfico mostra só a distribuição: não identifica outras escolas.")
        else:
            st.caption(f"Base de escolas de {alvo.uf} ainda não carregada.")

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
    tabs = dados.tabelas(bases, etapa, periodo, ei)
    with _cartao():
        # Os arquivos só são gerados quando alguém pede (deixa o painel abrir mais rápido,
        # principalmente na versão do navegador, no GitHub Pages).
        if not st.session_state.get("exportar"):
            st.button("Preparar Excel e PDF para baixar", key="b_exportar",
                      on_click=lambda: st.session_state.update(exportar=True))
        else:
            b1, b2, _ = st.columns([1, 1, 3])
            b1.download_button("Baixar Excel", relatorio.gerar_xlsx(tabs, frases, descricao, atencao),
                               file_name=f"{alvo.slug}_indicadores.xlsx",
                               mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
            try:
                pdf = relatorio.gerar_pdf(kpis, frases, descricao, aviso, atencao)
            except Exception:  # fpdf2 ausente ou erro de fonte: o resto do painel continua funcionando
                pdf = None
            if pdf:
                b2.download_button("Baixar PDF", pdf, file_name=f"{alvo.slug}_resumo.pdf", mime="application/pdf")
            else:
                b2.caption("PDF indisponível no momento. Tente de novo em alguns segundos.")
        if tabs:
            escolhida = st.selectbox("Indicador", list(tabs), key="f_tabela")
            st.dataframe(tabs[escolhida].style.format("{:.1f}", decimal=",", na_rep="–"), width="stretch")

    st.divider()
    st.caption(f"Fonte: INEP · dados até {ano_max}. Dados públicos, agregados por escola; não há dados de alunos. "
               "O painel não faz ranking de escolas: serve para acompanhar a evolução da própria escola.")
