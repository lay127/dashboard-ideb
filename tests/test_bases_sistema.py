"""Tabela 'Bases no sistema': inventário do que está carregado e remoção de bases ou anos."""
import shutil

import pandas as pd
import pytest

import sinteticos as s
from src.processing.etl_ideb import (
    arquivos_brutos,
    atualizar_base,
    inventario_bases,
    pasta_bruta,
    remover_dados,
)

pytest.importorskip("pyarrow")


@pytest.fixture()
def sistema(tmp_path):
    """Sistema com rendimento 2019 e 2021, TDI 2017 e IDEB dos anos iniciais e finais (com arquivos enviados)."""
    proc, raw, fontes = tmp_path / "processed", tmp_path / "raw", tmp_path / "fontes"
    fontes.mkdir()
    s.rend2019(fontes / "tx_rend_escolas_2019.xlsx")
    s.rend2021(fontes / "tx_rend_escolas_2021.xlsx")
    s.tdi2017(fontes / "TDI_ESCOLAS_2017.xlsx")
    s.ideb(fontes / "ideb_ai.xlsx", "anos_iniciais")
    s.ideb(fontes / "ideb_af.xlsx", "anos_finais", ideb_escola=4.9)
    envios = [("rendimento", "tx_rend_escolas_2019.xlsx", 2019, None),
              ("rendimento", "tx_rend_escolas_2021.xlsx", 2021, None),
              ("tdi", "TDI_ESCOLAS_2017.xlsx", 2017, None),
              ("ideb", "ideb_ai.xlsx", 2023, "anos_iniciais"),
              ("ideb", "ideb_af.xlsx", 2023, "anos_finais")]
    for tipo, nome, ano, etapa in envios:
        destino = pasta_bruta(tipo, ano, etapa, "MG", raiz=raw)
        destino.mkdir(parents=True)
        shutil.copy(fontes / nome, destino / nome)  # como a página de upload guarda o arquivo enviado
        atualizar_base(tipo, destino / nome, ano, pasta_saida=proc, etapa_ideb=etapa)
    return proc, raw


def test_inventario_lista_cada_base_e_etapa(sistema):
    proc, raw = sistema
    inv = inventario_bases(proc, raw).set_index(["tipo", "etapa_ideb"], drop=False)
    assert set(zip(inv.tipo, inv.etapa_ideb.fillna("-"))) == {
        ("rendimento", "-"), ("tdi", "-"), ("ideb", "anos_iniciais"), ("ideb", "anos_finais")}
    rend = inv[inv.tipo == "rendimento"].iloc[0]
    assert rend["anos"] == [2019, 2021] and rend["anos_escola"] == [2019, 2021]
    assert rend["arquivos"] == ["tx_rend_escolas_2019.xlsx", "tx_rend_escolas_2021.xlsx"]
    af = inv[(inv.tipo == "ideb") & (inv.etapa_ideb == "anos_finais")].iloc[0]
    assert af["arquivos"] == ["ideb_af.xlsx"] and af["anos"] == [2005, 2007, 2019, 2021, 2023]


def _primeira_versao(proc, raw, tipo, etapa=None):
    inv = inventario_bases(proc, raw)
    linha = inv[(inv.tipo == tipo) & (inv.etapa_ideb.fillna("-") == (etapa or "-"))].iloc[0]
    return linha["anos_primeira_versao"]


def test_primeira_versao_e_o_que_foi_adicionado_uma_vez(sistema, tmp_path):
    """Adicionado uma vez = primeira versão (remoção pede confirmação escrita). Substituído = deixa de ser."""
    proc, raw = sistema
    assert _primeira_versao(proc, raw, "rendimento") == [2019, 2021]
    # reenvio de 2019 substitui a primeira versão: 2019 passa à versão 2
    atualizar_base("rendimento", tmp_path / "fontes" / "tx_rend_escolas_2019.xlsx", 2019, pasta_saida=proc)
    assert _primeira_versao(proc, raw, "rendimento") == [2021]
    # removido e enviado de novo: volta a ser primeira versão
    remover_dados("rendimento", [2019], pasta=proc, raiz_raw=raw)
    atualizar_base("rendimento", tmp_path / "fontes" / "tx_rend_escolas_2019.xlsx", 2019, pasta_saida=proc)
    assert _primeira_versao(proc, raw, "rendimento") == [2019, 2021]


def test_versao_do_ideb_e_por_etapa(sistema, tmp_path):
    proc, raw = sistema
    atualizar_base("ideb", tmp_path / "fontes" / "ideb_af.xlsx", 2023, pasta_saida=proc, etapa_ideb="anos_finais")
    assert _primeira_versao(proc, raw, "ideb", "anos_finais") == []          # substituída
    assert len(_primeira_versao(proc, raw, "ideb", "anos_iniciais")) == 5    # intocada


def test_remover_um_ano_tira_do_painel_e_apaga_o_arquivo(sistema):
    proc, raw = sistema
    res = remover_dados("rendimento", [2019], pasta=proc, raiz_raw=raw)
    assert res["linhas"] > 0 and res["arquivos"] == ["tx_rend_escolas_2019.xlsx"]
    assert sorted(pd.read_parquet(proc / "escolas" / "rendimento.parquet")["ano"].unique()) == [2021]
    assert sorted(pd.read_parquet(proc / "rendimento.parquet")["ano"].unique()) == [2021]
    assert [p.name for p in arquivos_brutos("rendimento", raiz=raw)] == ["tx_rend_escolas_2021.xlsx"]
    assert not (raw / "rendimento" / "2019").exists()  # pasta vazia também sai


def test_remover_base_inteira(sistema):
    proc, raw = sistema
    remover_dados("tdi", None, pasta=proc, raiz_raw=raw)
    assert not (proc / "escolas" / "tdi.parquet").exists() and not (proc / "tdi.parquet").exists()
    assert arquivos_brutos("tdi", raiz=raw) == []
    assert "tdi" not in set(inventario_bases(proc, raw)["tipo"])


def test_remover_uma_etapa_do_ideb_mantem_a_outra(sistema):
    proc, raw = sistema
    remover_dados("ideb", None, "anos_finais", pasta=proc, raiz_raw=raw)
    longo = pd.read_parquet(proc / "ideb.parquet")
    assert set(longo["etapa"]) == {"anos_iniciais"}
    assert [p.name for p in arquivos_brutos("ideb", "anos_iniciais", raiz=raw)] == ["ideb_ai.xlsx"]
    assert arquivos_brutos("ideb", "anos_finais", raiz=raw) == []


def test_remover_alguns_anos_do_ideb_mantem_o_arquivo(sistema):
    """O arquivo do IDEB traz a série inteira: só é apagado quando a etapa sai toda."""
    proc, raw = sistema
    res = remover_dados("ideb", [2005, 2007], "anos_iniciais", pasta=proc, raiz_raw=raw)
    assert res["arquivos"] == []
    longo = pd.read_parquet(proc / "ideb.parquet")
    assert sorted(longo.loc[longo.etapa == "anos_iniciais", "ano"].unique()) == [2019, 2021, 2023]
    assert sorted(longo.loc[longo.etapa == "anos_finais", "ano"].unique()) == [2005, 2007, 2019, 2021, 2023]
