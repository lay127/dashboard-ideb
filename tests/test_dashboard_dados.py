"""Testes da camada de dados do painel (sem Streamlit, Plotly nem Parquet)."""
import io

import numpy as np
import pandas as pd
import pytest

from src.components import dados


def _linhas(indicador, etapa, valores, nivel="escola", base="x"):
    return [dict(ano=a, nivel=nivel, etapa=etapa, indicador=indicador, valor=v, fonte=base) for a, v in valores.items()]


@pytest.fixture
def bases():
    ia = "anos_iniciais"
    ideb = pd.DataFrame(
        _linhas("ideb", ia, {2019: 7.6, 2021: 7.1, 2023: 7.1, 2025: 6.9})
        + _linhas("ideb", ia, {2019: 6.0, 2021: 6.5, 2023: 6.6, 2025: 6.8}, "municipio")
        + _linhas("ideb", ia, {2019: 5.8, 2021: 5.9, 2023: 6.0, 2025: 6.2}, "estado")
        + _linhas("meta_ideb", ia, {2019: 7.0, 2021: 7.3})
        + _linhas("indicador_rendimento_p", ia, {2019: 0.99, 2021: 0.99, 2023: 0.99, 2025: 1.0})
    )
    had = pd.DataFrame(_linhas("had", ia, {2021: 4.5, 2023: 6.8, 2025: 6.7}))
    vazio = pd.DataFrame(columns=dados.COLUNAS)
    return {"ideb": ideb, "had": had, "rendimento": vazio, "tdi": vazio, "atu": vazio, "inse": vazio, "censo": vazio}


def test_fmt_usa_virgula_e_ponto_de_milhar():
    assert dados.fmt(6.94) == "6,9"
    assert dados.fmt(1234.4, 0) == "1.234"
    assert dados.fmt(float("nan")) == "–"
    assert dados.fmt_delta(-0.2) == "-0,2"


def test_serie_tem_as_tres_colunas_e_filtra_periodo(bases):
    w = dados.serie(bases["ideb"], "ideb", "anos_iniciais", (2021, 2025))
    assert list(w.columns) == ["escola", "municipio", "estado"]
    assert list(w.index) == [2021, 2023, 2025]


def test_serie_de_base_vazia_nao_quebra(bases):
    assert dados.serie(bases["tdi"], "tdi", "anos_iniciais").empty


def test_kpi_ideb_mostra_ultimo_valor_e_variacao(bases):
    k = dados.montar_kpis(bases, "anos_iniciais", 2025)[0]
    assert k.rotulo == "IDEB · 2025" and k.valor == "6,9" and k.delta == "-0,2 vs 2023"
    assert "Nova Lima 6,8" in k.comparacao


def test_kpi_sem_dados_vira_traco(bases):
    k = dados.montar_kpis(bases, "anos_iniciais", 2025)[2]
    assert k.valor == "–" and k.delta is None


def test_periodo_limita_o_ultimo_valor(bases):
    k = dados.montar_kpis(bases, "anos_iniciais", 2021)[0]
    assert k.rotulo == "IDEB · 2021"


def test_diferenca_para_meta(bases):
    t = dados.diferenca_meta(bases, (2005, 2025))
    assert t["diferenca"].tolist() == [0.6, -0.2]


def test_leituras_citam_ano_comparacao_e_meta(bases):
    texto = " ".join(dados.leituras(bases, "anos_iniciais", (2005, 2025)))
    assert "IDEB de 2025 foi 6,9" in texto and "acima da rede municipal de Nova Lima" in texto
    assert "1 de 2 ciclos" in texto
    assert "tempo integral" in texto


def test_panorama_conta_so_escolas_municipais():
    esc = pd.DataFrame({
        "ano": [2025] * 4, "ideb": [5.0, 6.0, 7.5, 6.9], "dependencia": ["Municipal", "Municipal", "Estadual", "Municipal"],
        "is_escola": [False, False, False, True],
    })
    p = dados.panorama_mg(esc, 2025)
    assert p["n"] == 3 and p["escola"] == 6.9 and p["pct_abaixo"] == pytest.approx(200 / 3)
    assert len(p["valores"]) == 3


def test_xlsx_tem_resumo_e_uma_aba_por_tabela(bases):
    openpyxl = pytest.importorskip("openpyxl")
    from src.components import relatorio
    tabs = dados.tabelas(bases, "anos_iniciais", (2005, 2025))
    arq = relatorio.gerar_xlsx(tabs, dados.leituras(bases, "anos_iniciais", (2005, 2025)), "teste")
    wb = openpyxl.load_workbook(io.BytesIO(arq))
    assert wb.sheetnames[0] == "Resumo" and "IDEB" in wb.sheetnames
    assert wb["IDEB"]["A1"].value == "Ano"


# ---------------------------------------------------------------- respostas de gestão
def test_frase_comparacao_compara_com_nova_lima_e_mg(bases):
    w = dados.serie(bases["ideb"], "ideb", "anos_iniciais")
    assert dados.frase_comparacao(w, "o IDEB da escola foi") == (
        "Em 2025, o IDEB da escola foi 6,9: acima de Nova Lima (6,8) e acima de MG (6,2)."
    )


def test_frase_comparacao_sem_dados(bases):
    assert dados.frase_comparacao(dados.serie(bases["tdi"], "tdi", None), "x") == "Sem dados no período escolhido."


def test_resposta_meta_lista_os_ciclos_abaixo(bases):
    assert dados.resposta_meta(bases, (2005, 2025)) == "A escola atingiu a meta em 1 de 2 ciclos. Ficou abaixo em 2021."


# ---------------------------------------------------------------- blocos HTML
def test_variacao_usa_a_mesma_regra_de_cor_em_todos_os_cartoes():
    from src.components.estilos import classe_variacao as c
    assert c("+0,7 p.p. vs 2024", "normal") == "bom"
    assert c("-0,2 vs 2023", "normal") == "ruim"
    assert c("+0,3 p.p. vs 2024", "inverse") == "ruim"   # distorção subiu: ruim
    assert c("-0,3 p.p. vs 2024", "inverse") == "bom"
    assert c("-0,4 vs 2024", "off") == "neutro" and c(None, "normal") == "neutro" and c("0,0 vs 2023", "normal") == "neutro"


def test_blocos_html_sao_uma_linha_e_escapam_texto(bases):
    from src.components import estilos
    kpis = dados.montar_kpis(bases, "anos_iniciais", 2025)
    html_kpis = estilos.cartoes_kpi(kpis)
    assert "\n" not in html_kpis and html_kpis.count('class="kpi"') == 5
    destaque = estilos.destaque(["**Manchete** <b>", "Outro ponto"])
    assert "\n" not in destaque and "<strong>Manchete</strong>" in destaque and "&lt;b&gt;" in destaque
    assert estilos.destaque([]) == ""
    for bloco in (html_kpis, destaque, estilos.secao("A", "b", "evolucao"), estilos.pergunta("P?", "R")):
        assert bloco.count("<div") == bloco.count("</div>")


def test_css_nao_deixa_marcadores_sem_trocar():
    import re
    from src.components import estilos
    assert re.search(r"@[a-z_]+@", estilos.css()) is None
