"""IDEB de qualquer etapa (anos iniciais, anos finais, ensino médio) e colunas do ensino médio."""
import io
import zipfile

import pandas as pd
import pytest

import sinteticos as s
from src.components import dados
from src.processing.etl_ideb import ano_do_nome, atualizar_base, detectar_etapa_ideb, formato_longo, tratar_base


@pytest.mark.parametrize("etapa", ["anos_iniciais", "anos_finais", "ensino_medio"])
def test_etapa_do_ideb_e_descoberta_pelo_arquivo(tmp_path, etapa):
    arq = tmp_path / "IDEB escolas.xlsx"  # nome sem pista: a etapa vem da aba
    s.ideb(arq, etapa)
    df = tratar_base("ideb", arq)
    assert set(df["etapa_ideb"]) == {etapa}
    longo = formato_longo(df, "ideb")
    assert set(longo["etapa"]) == {etapa}


def test_etapa_pelo_nome_do_arquivo_do_inep(tmp_path):
    from pathlib import Path
    assert detectar_etapa_ideb(Path("divulgacao_anos_finais_escolas_2023.xlsx")) == "anos_finais"
    assert detectar_etapa_ideb(Path("divulgacao_ensino_medio_escolas_2023.xlsx")) == "ensino_medio"
    assert detectar_etapa_ideb(Path("divulgacao_anos_iniciais_escolas_2023.xlsx")) == "anos_iniciais"
    assert detectar_etapa_ideb(Path("IDEB 2005-2025.xlsx")) is None


def test_etapa_escolhida_diferente_do_arquivo_e_recusada(tmp_path):
    arq = tmp_path / "divulgacao_anos_finais_escolas_2023.xlsx"
    s.ideb(arq, "anos_finais")
    with pytest.raises(ValueError, match="Confira a etapa"):
        tratar_base("ideb", arq, etapa_ideb="ensino_medio")


def test_etapas_do_ideb_convivem_no_mesmo_parquet(tmp_path):
    """Enviar o IDEB dos anos finais não apaga o dos anos iniciais (e reenviar não duplica)."""
    pytest.importorskip("pyarrow")
    saida = tmp_path / "processed"
    ai, af = tmp_path / "ideb_ai.xlsx", tmp_path / "ideb_af.xlsx"
    s.ideb(ai, "anos_iniciais", ideb_escola=6.1)
    s.ideb(af, "anos_finais", ideb_escola=4.9)
    atualizar_base("ideb", ai, pasta_saida=saida, etapa_ideb="anos_iniciais")
    atualizar_base("ideb", af, pasta_saida=saida, etapa_ideb="anos_finais")
    atualizar_base("ideb", af, pasta_saida=saida, etapa_ideb="anos_finais")  # reenvio

    longo = pd.read_parquet(saida / "ideb.parquet")
    assert not longo.duplicated(["ano", "nivel", "etapa", "indicador"]).any()
    escola = longo[(longo.nivel == "escola") & (longo.indicador == "ideb")]
    assert escola.groupby("etapa")["valor"].first().to_dict() == {"anos_iniciais": 6.1, "anos_finais": 4.9}

    largo = pd.read_parquet(saida / "escolas" / "ideb.parquet")
    assert set(largo["etapa_ideb"]) == {"anos_iniciais", "anos_finais"}
    assert not largo.duplicated(["ano", "cod_escola", "etapa_ideb"]).any()

    bases = dados.carregar_bases(saida)
    assert dados.etapas_ideb(bases) == ["anos_iniciais", "anos_finais"]
    assert dados.serie(bases["ideb"], "ideb", "anos_finais")["escola"].iloc[-1] == 4.9


def test_colunas_do_ensino_medio_sao_lidas(tmp_path):
    """Rendimento, TDI, ATU e HAD: o total do ensino médio deixa de ser descartado."""
    casos = [("rendimento", s.rend2019, "tx_rend_escolas_2019.xlsx",
              ["taxa_aprovacao_ensino_medio", "taxa_reprovacao_ensino_medio", "taxa_abandono_ensino_medio"]),
             ("tdi", s.tdi2017, "TDI_ESCOLAS_2017.xlsx", ["tdi_ensino_medio"]),
             ("atu", s.atu2023, "ATU_ESCOLAS_2023.xlsx", ["atu_ensino_medio"]),
             ("had", s.had2015, "HAD_ESCOLAS_2015.xlsx", ["had_ensino_medio"])]
    for tipo, gerar, nome, esperadas in casos:
        arq = tmp_path / nome
        gerar(arq)
        df = tratar_base(tipo, arq, ano_do_nome(arq))
        for c in esperadas:
            assert c in df.columns and df[c].notna().all(), (tipo, c)
        longo = formato_longo(df, tipo)
        assert "ensino_medio" in set(longo["etapa"]), tipo


def test_zip_do_inep_escolhe_o_arquivo_certo():
    from src.ingestion.upload_bases import _membro_do_zip

    def zip_com(*nomes):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            for n, tamanho in nomes:
                z.writestr(n, "x" * tamanho)
        buf.seek(0)
        return zipfile.ZipFile(buf)

    z = zip_com(("divulgacao_anos_iniciais_municipios_2023.xlsx", 900),
                ("divulgacao_anos_iniciais_escolas_2023.xlsx", 500), ("leia_me.pdf", 9999))
    assert _membro_do_zip(z, "ideb", "anos_iniciais") == "divulgacao_anos_iniciais_escolas_2023.xlsx"
    z = zip_com(("DADOS/TS_ALUNO_5EF.csv", 9000), ("DADOS/TS_ESCOLA.csv", 100))
    assert _membro_do_zip(z, "saeb") == "DADOS/TS_ESCOLA.csv"
    z = zip_com(("tx_rend_brasil_regioes_ufs_2024.xlsx", 50), ("tx_rend_escolas_2024.xlsx", 5000))
    assert _membro_do_zip(z, "rendimento") == "tx_rend_escolas_2024.xlsx"
