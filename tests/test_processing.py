"""Testes do tratamento (pytest + pandera). Usam planilhas sintéticas com os layouts reais do INEP."""
import pandas as pd
import pytest

import sinteticos as s
from src.processing import utils
from src.processing.etl_ideb import ano_do_nome, tratar_base
from src.processing.schemas import ANO_MAX, validar

pa_errors = pytest.importorskip("pandera.errors")


@pytest.fixture()
def pasta(tmp_path):
    s.rend2019(tmp_path / "tx_rend_escolas_2019.xlsx")
    s.atu2023(tmp_path / "ATU_ESCOLAS_2023.xlsx")
    s.had2015(tmp_path / "HAD_ESCOLAS_2015.xlsx")
    s.tdi2017(tmp_path / "TDI_ESCOLAS_2017.xlsx")
    s.inse1113(tmp_path / "Indicador_INSE_por_Escola 2011-2013.xlsx")
    s.inse2019(tmp_path / "INSE_2019_ESCOLAS.xlsx")
    s.ideb(tmp_path / "IDEB 2005-2025.xlsx")
    return tmp_path


@pytest.mark.parametrize("tipo,arquivo", [
    ("rendimento", "tx_rend_escolas_2019.xlsx"), ("atu", "ATU_ESCOLAS_2023.xlsx"),
    ("had", "HAD_ESCOLAS_2015.xlsx"), ("tdi", "TDI_ESCOLAS_2017.xlsx"),
    ("inse", "INSE_2019_ESCOLAS.xlsx"), ("ideb", "IDEB 2005-2025.xlsx"),
])
def test_tratamento_filtra_mg_e_acha_a_escola(pasta, tipo, arquivo):
    df = tratar_base(tipo, pasta / arquivo, ano_do_nome(pasta / arquivo))
    assert df["cod_municipio"].str.startswith("31").all()          # só Minas Gerais
    assert df["is_escola"].sum() >= 1                              # David Finlay presente
    assert (df.loc[df.is_escola, "cod_escola"] == utils.COD_ESCOLA).all()


def test_inse_primeira_edicao_recebe_ano_2013(pasta):
    df = tratar_base("inse", pasta / "Indicador_INSE_por_Escola 2011-2013.xlsx")
    assert set(df["ano"]) == {2013} and set(df["edicao"]) == {"2011-2013"}
    assert set(df["inse_escala"]) == {"ate_2015"}


def test_ideb_vira_uma_linha_por_ano(pasta):
    df = tratar_base("ideb", pasta / "IDEB 2005-2025.xlsx")
    escola = df[df.is_escola]
    assert sorted(escola["ano"]) == [2005, 2007, 2019, 2021, 2023]
    assert escola["ano"].is_unique


def test_arquivo_do_tipo_errado_e_recusado(pasta):
    with pytest.raises(ValueError, match="tipo de base certo"):  # barrado pelo título ou pelas colunas
        tratar_base("tdi", pasta / "ATU_ESCOLAS_2023.xlsx", 2023)


def test_ano_do_nome_ignora_datas():
    from pathlib import Path
    assert ano_do_nome(Path("tx_rendimento_escolas_2010_19082011.xls")) == 2010


# --- pandera: faixas válidas ---------------------------------------------------
def _base(tipo, pasta):
    arq = {"rendimento": "tx_rend_escolas_2019.xlsx", "ideb": "IDEB 2005-2025.xlsx"}[tipo]
    return tratar_base(tipo, pasta / arq, ano_do_nome(pasta / arq), validar=False)


def test_taxa_acima_de_100_e_barrada(pasta):
    df = _base("rendimento", pasta)
    df.loc[df.index[0], "taxa_aprovacao_total"] = 120
    with pytest.raises(pa_errors.SchemaErrors):
        validar("rendimento", df)


def test_soma_das_taxas_diferente_de_100_e_barrada(pasta):
    df = _base("rendimento", pasta)
    df.loc[df.index[0], "taxa_reprovacao_total"] = 40
    with pytest.raises(pa_errors.SchemaErrors):
        validar("rendimento", df)


def test_ideb_fora_de_0_a_10_e_barrado(pasta):
    df = _base("ideb", pasta)
    df.loc[df.index[0], "ideb"] = 11
    with pytest.raises(pa_errors.SchemaErrors):
        validar("ideb", df)


@pytest.mark.parametrize("ano_ruim", [1999, ANO_MAX + 1])
def test_ano_invalido_e_barrado(pasta, ano_ruim):
    df = _base("ideb", pasta)
    df.loc[df.index[0], "ano"] = ano_ruim
    with pytest.raises(pa_errors.SchemaErrors):
        validar("ideb", df)


def test_dados_validos_passam(pasta):
    validar("rendimento", _base("rendimento", pasta))
    validar("ideb", _base("ideb", pasta))


def test_salvar_parquet_troca_so_o_ano_reenviado(pasta, tmp_path):
    pytest.importorskip("pyarrow")
    df = _base("rendimento", pasta)
    destino = tmp_path / "rendimento.parquet"
    utils.salvar_parquet(df, destino)
    utils.salvar_parquet(df, destino)  # reenvio da mesma edição não duplica
    assert len(pd.read_parquet(destino)) == len(df)


# --- Layouts com linha de códigos de variável e rótulos antigos -------------------
@pytest.fixture()
def layouts(tmp_path):
    s.rend2021(tmp_path / "tx_rend_escolas_2021.xlsx")
    s.tdi2013(tmp_path / "TDI_ESCOLAS_2013.xlsx")
    s.atu2015(tmp_path / "ATU_ESCOLAS_2015.xlsx")
    s.had2010(tmp_path / "HAD_ESCOLAS_2010.xlsx")
    s.ideb_codigos(tmp_path / "IDEB 2005-2025.xlsx")
    return tmp_path


@pytest.mark.parametrize("tipo,arquivo,esperadas", [
    ("rendimento", "tx_rend_escolas_2021.xlsx",
     [f"taxa_{m}_{n}" for m in ("aprovacao", "reprovacao", "abandono") for n in ("total", "anos_iniciais", "anos_finais", "5ano")]),
    ("tdi", "TDI_ESCOLAS_2013.xlsx", ["tdi_total", "tdi_anos_iniciais", "tdi_anos_finais", "tdi_5ano"]),
    ("atu", "ATU_ESCOLAS_2015.xlsx", ["atu_total", "atu_anos_iniciais", "atu_anos_finais", "atu_5ano"]),
    ("had", "HAD_ESCOLAS_2010.xlsx", ["had_total", "had_anos_iniciais", "had_anos_finais", "had_5ano"]),
])
def test_layouts_reais_mapeiam_todas_as_colunas(layouts, tipo, arquivo, esperadas):
    df = tratar_base(tipo, layouts / arquivo, ano_do_nome(layouts / arquivo))
    for c in ["cod_escola", "cod_municipio", "nome_escola"] + esperadas:
        assert c in df.columns, c
    assert df["cod_municipio"].str.startswith("31").all()
    assert df["is_escola"].sum() == 1
    assert df[esperadas].notna().all().all()
    assert not any(str(c).startswith("coluna_") for c in df.columns)


def test_linha_de_codigos_nao_entra_no_nome(layouts):
    bruto = utils.ler_arquivo(layouts / "tx_rend_escolas_2021.xlsx")
    assert "Código da Escola" in bruto.columns
    assert bruto.attrs["codigos_variaveis"]["Código da Escola"] == "CO_ENTIDADE"
    assert not any("CAT_FUN" in c for c in bruto.columns)


def test_ideb_metas_por_ano_e_codigo_da_escola(layouts):
    df = tratar_base("ideb", layouts / "IDEB 2005-2025.xlsx")
    escola = df[df.is_escola].set_index("ano")
    assert sorted(escola.index) == [2005, 2007, 2009]
    assert escola.loc[2007, "meta_ideb"] == 4.8 and escola.loc[2009, "meta_ideb"] == 5.1
    assert escola.loc[2009, "ideb"] == 6.1


def test_inse_de_edicoes_diferentes_salva_no_mesmo_parquet(pasta, tmp_path):
    """INSE 2015 tem código no lugar do nome do município e localização/dependência numéricas."""
    pytest.importorskip("pyarrow")
    s.inse2015(pasta / "INSE_2015.xlsx")
    partes = [tratar_base("inse", pasta / a, ano_do_nome(pasta / a))
              for a in ("Indicador_INSE_por_Escola 2011-2013.xlsx", "INSE_2015.xlsx", "INSE_2019_ESCOLAS.xlsx")]
    destino = tmp_path / "inse.parquet"
    utils.salvar_parquet(pd.concat(partes, ignore_index=True), destino)
    df = pd.read_parquet(destino)
    escola = df[df.is_escola].set_index("ano")
    assert sorted(escola.index) == [2013, 2015, 2019]
    assert set(escola["localizacao"]) == {"Urbana"}
    assert set(escola["dependencia"]) == {"Municipal"}
    assert set(escola["nome_municipio"]) == {"Nova Lima"}  # o mais recente vale para todas as edições


def test_particular_vira_privada():
    df = pd.DataFrame({"dependencia": ["Particular", "PRIVADA", 4, "Municipal"], "localizacao": [1, "Urbana", "RURAL", 2]})
    out = utils.padronizar_textos(df)
    assert list(out["dependencia"]) == ["Privada", "Privada", "Privada", "Municipal"]
    assert list(out["localizacao"]) == ["Urbana", "Urbana", "Rural", "Rural"]


def test_salvar_parquet_cria_arquivo(tmp_path):
    """Teste que já existia no repositório."""
    df = pd.DataFrame({"ano": [2021, 2023], "valor": [1.0, 2.0]})
    destino = tmp_path / "sub" / "teste.parquet"
    utils.salvar_parquet(df, destino)
    assert pd.read_parquet(destino).equals(df)


# --- Formato longo do grupo: ano | nivel | etapa | indicador | valor | fonte -----------
from src.processing.etl_ideb import COLUNAS_LONGO, atualizar_base, formato_longo


def _largo_rendimento():
    """Escola (municipal, Nova Lima), outra municipal de Nova Lima, uma estadual de Nova Lima e uma municipal de BH."""
    return pd.DataFrame({
        "ano": [2023] * 4,
        "cod_escola": [utils.COD_ESCOLA, "31000002", "31000003", "31000004"],
        "cod_municipio": [utils.COD_MUNICIPIO, utils.COD_MUNICIPIO, utils.COD_MUNICIPIO, "3106200"],
        "dependencia": ["Municipal", "Municipal", "Estadual", "Municipal"],
        "taxa_aprovacao_anos_iniciais": [90.0, 80.0, 50.0, 70.0],
        "taxa_aprovacao_anos_finais": [None, 60.0, 40.0, None],
        "is_escola": [True, False, False, False],
        "is_nova_lima": [True, True, True, False],
    })


def test_formato_longo_tem_as_colunas_combinadas():
    longo = formato_longo(_largo_rendimento(), "rendimento", "tx_rend_escolas_2023.xlsx")
    assert list(longo.columns) == COLUNAS_LONGO
    assert set(longo["nivel"]) == {"escola", "municipio", "estado"}
    assert not longo.duplicated(["ano", "nivel", "etapa", "indicador"]).any()


def test_municipio_e_estado_sao_media_da_rede_municipal():
    longo = formato_longo(_largo_rendimento(), "rendimento").set_index(["nivel", "etapa"])
    ai = longo[longo.indicador == "taxa_aprovacao"]
    assert ai.loc[("escola", "anos_iniciais"), "valor"] == 90.0
    assert ai.loc[("municipio", "anos_iniciais"), "valor"] == 85.0       # 90 e 80; a estadual (50) fica de fora
    assert ai.loc[("estado", "anos_iniciais"), "valor"] == 80.0          # 90, 80 e 70
    assert "média de 2 escolas da rede municipal" in ai.loc[("municipio", "anos_iniciais"), "fonte"]
    assert ("escola", "anos_finais") not in ai.index                     # sem valor, sem linha


def test_inse_de_escalas_diferentes_vira_indicadores_diferentes(pasta):
    partes = [tratar_base("inse", pasta / a, ano_do_nome(pasta / a))
              for a in ("Indicador_INSE_por_Escola 2011-2013.xlsx", "INSE_2019_ESCOLAS.xlsx")]
    longo = pd.concat([formato_longo(p, "inse") for p in partes])
    escola = longo[(longo.nivel == "escola") & longo.indicador.str.startswith("inse_valor")]
    assert dict(zip(escola.ano, escola.indicador)) == {2013: "inse_valor_ate_2015", 2019: "inse_valor"}
    assert set(longo.etapa) == {"todas"}
    assert longo[longo.ano == 2013]["fonte"].str.contains("edição 2011-2013").all()


def test_ideb_no_formato_longo(layouts):
    escolas = tratar_base("ideb", layouts / "IDEB 2005-2025.xlsx")
    longo = formato_longo(escolas, "ideb")
    escola = longo[longo.nivel == "escola"].set_index(["ano", "indicador"])["valor"]
    assert escola[(2009, "ideb")] == 6.1 and escola[(2009, "meta_ideb")] == 5.1
    assert set(longo.etapa) == {"anos_iniciais"}


def test_atualizar_base_grava_longo_e_tabela_das_escolas(pasta, tmp_path):
    pytest.importorskip("pyarrow")
    saida = tmp_path / "processed"
    longo = atualizar_base("rendimento", pasta / "tx_rend_escolas_2019.xlsx", 2019, pasta_saida=saida)
    lido = pd.read_parquet(saida / "rendimento.parquet")
    assert list(lido.columns) == COLUNAS_LONGO and len(lido) == len(longo)
    escolas = pd.read_parquet(saida / "escolas" / "rendimento.parquet")
    assert escolas["cod_escola"].str.startswith("31").all() and escolas["is_escola"].sum() == 1
    atualizar_base("rendimento", pasta / "tx_rend_escolas_2019.xlsx", 2019, pasta_saida=saida)  # reenvio
    assert len(pd.read_parquet(saida / "rendimento.parquet")) == len(longo)
