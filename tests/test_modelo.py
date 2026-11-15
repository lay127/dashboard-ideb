"""Modelo do IDEB com todas as escolas, explicação da estimativa (SHAP linear) e pontos de atenção."""
import numpy as np
import pandas as pd
import pytest

from src import escola_alvo
from src.components import dados
from src.components.projecao import estimar_proximo_ciclo, frases_contribuicoes, texto_desempenho
from src.models.predictor import contribuicoes, entradas_da_escola, treinar_modelo_escolas

pytest.importorskip("pyarrow")
ALVO = escola_alvo.EscolaAlvo("31000000", "EM TESTE", "3100000", "Cidade", "MG")
ANOS_IDEB = list(range(2007, 2027, 2))  # 2007 ... 2025


@pytest.fixture()
def escolas(tmp_path):
    """300 escolas municipais de MG em que o IDEB depende do IDEB anterior e da aprovação (mais ruído)."""
    rng = np.random.default_rng(7)
    ideb, rend, tdi, atu, had = [], [], [], [], []
    for i in range(300):
        cod = f"{31000000 + i}"
        nivel = rng.normal(5.5, 0.8)
        anterior = nivel
        for ano in ANOS_IDEB:
            aprov = float(np.clip(rng.normal(95, 3), 70, 100))
            valor = float(np.clip(1.6 + 0.6 * anterior + 0.02 * (aprov - 95) + rng.normal(0, 0.25), 0, 10))
            if i == 0:  # a escola analisada: aprovação alta e IDEB alto
                aprov, valor = 100.0, 7.0
            ideb.append(dict(cod_escola=cod, cod_municipio="3100000", dependencia="Municipal", ano=ano, ideb=valor,
                             etapa_ideb="anos_iniciais"))
            rend.append(dict(cod_escola=cod, ano=ano, taxa_aprovacao_anos_iniciais=aprov))
            tdi.append(dict(cod_escola=cod, ano=ano, tdi_anos_iniciais=float(rng.uniform(0, 20))))
            atu.append(dict(cod_escola=cod, ano=ano, atu_anos_iniciais=float(rng.uniform(15, 30))))
            had.append(dict(cod_escola=cod, ano=ano, had_anos_iniciais=float(rng.uniform(4, 7))))
            anterior = valor
    pasta = tmp_path / "processed"
    (pasta / "escolas").mkdir(parents=True)
    for nome, linhas in (("ideb", ideb), ("rendimento", rend), ("tdi", tdi), ("atu", atu), ("had", had)):
        pd.DataFrame(linhas).to_parquet(pasta / "escolas" / f"{nome}.parquet", index=False)
    return pasta


def test_modelo_testa_nos_ultimos_ciclos_e_ganha_da_referencia(escolas):
    m = treinar_modelo_escolas(escolas, cod_uf="31")["metricas"]
    assert m["anos_teste"] == [2023, 2025]                       # validação temporal, sem embaralhar anos
    assert m["erro_medio"] < m["erro_medio_referencia"]          # requisito: melhor que repetir o último IDEB
    assert m["melhor_que_referencia"]


def test_pesos_tem_o_sentido_esperado(escolas):
    p = treinar_modelo_escolas(escolas, cod_uf="31")["metricas"]["pesos"]
    assert p["ideb_anterior"] > 0 and p["taxa_aprovacao"] > 0   # mais aprovação nunca baixa a estimativa
    assert p["tdi"] <= 0 and p["atu"] <= 0 and p["had"] >= 0


def test_contribuicoes_somam_a_estimativa(escolas):
    """SHAP de modelo linear: ponto de partida + soma das contribuições = valor estimado."""
    modelo = treinar_modelo_escolas(escolas, cod_uf="31")
    ano, entradas = entradas_da_escola(modelo["dados"], ALVO.cod_escola)
    base, tabela = contribuicoes(modelo["pipeline"], entradas)
    previsto = modelo["pipeline"].predict(
        pd.DataFrame([entradas])[list(tabela.sort_index()["indicador"])].pipe(
            lambda X: X * pd.Series({"ideb_anterior": 1, "taxa_aprovacao": 1, "tdi": -1, "atu": -1, "had": 1})))[0]
    assert ano == 2025
    assert base + tabela["contribuicao"].sum() == pytest.approx(previsto)


def test_estimativa_do_painel(escolas):
    proj = estimar_proximo_ciclo({}, escolas, etapa_ideb="anos_iniciais", alvo=ALVO)
    assert proj["ano"] == 2027 and proj["ultimo_ideb"] == 7.0
    assert proj["baixo"] < proj["estimado"] < proj["alto"]
    assert proj["base"] + proj["contribuicoes"]["contribuicao"].sum() == pytest.approx(proj["estimado"])
    # aprovação de 100% (acima da média) puxa a estimativa para cima
    aprov = proj["contribuicoes"].set_index("indicador").loc["taxa_aprovacao", "contribuicao"]
    assert aprov > 0
    assert any("aprovação" in f and "elevou" in f for f in frases_contribuicoes(proj))
    texto = texto_desempenho(proj)
    assert "errou em média" in texto and "repetir o último IDEB" in texto and "Leave-One-Out" not in texto


def test_escola_sem_ideb_nao_tem_estimativa(escolas):
    outra = escola_alvo.EscolaAlvo("31999999", "X", "3100000", "Cidade", "MG")
    assert estimar_proximo_ciclo({}, escolas, alvo=outra) is None


# ------------------------------------------------------------ pontos de atenção
def _linhas(indicador, etapa, valores, nivel="escola"):
    return [dict(ano=a, nivel=nivel, etapa=etapa, indicador=indicador, valor=v, fonte="x") for a, v in valores.items()]


def _bases(**extra):
    ia = "anos_iniciais"
    vazio = pd.DataFrame(columns=dados.COLUNAS)
    b = {k: vazio for k in dados.NOMES_BASES}
    b["ideb"] = pd.DataFrame(_linhas("ideb", ia, {2021: 6.0, 2023: 6.6}) + _linhas("meta_ideb", ia, {2021: 5.8}))
    for nome, linhas in extra.items():
        b[nome] = pd.DataFrame(linhas)
    return b


def test_sem_alertas_sugere_manter():
    pontos = dados.pontos_de_atencao(_bases(), "anos_iniciais", (2005, 2025))
    assert len(pontos) == 1 and pontos[0].startswith("Nos dados mais recentes não há quedas relevantes")


def test_alertas_de_aprovacao_matematica_e_distorcao():
    ia = "anos_iniciais"
    b = _bases(
        rendimento=_linhas("taxa_aprovacao", ia, {2023: 98.0, 2024: 94.0}),
        tdi=_linhas("tdi", ia, {2023: 5.0, 2024: 7.5}),
    )
    b["ideb"] = pd.concat([b["ideb"], pd.DataFrame(
        _linhas("saeb_nota_mt", ia, {2023: 210.0}) + _linhas("saeb_nota_mt", ia, {2023: 225.0}, "municipio"))])
    texto = " ".join(dados.pontos_de_atencao(b, ia, (2005, 2025)))
    assert "aprovação caiu de 98,0% (2023) para 94,0% (2024)" in texto
    assert "turmas concentraram reprovação" in texto
    assert "Matemática no SAEB (210)" in texto and "4º e 5º anos" in texto
    assert "distorção idade-série subiu" in texto


def test_ideb_abaixo_da_meta_aponta_o_caminho():
    ia = "anos_iniciais"
    b = _bases()
    b["ideb"] = pd.DataFrame(_linhas("ideb", ia, {2021: 6.0, 2023: 6.2}) + _linhas("meta_ideb", ia, {2023: 6.5})
                             + _linhas("indicador_rendimento_p", ia, {2023: 0.99}))
    texto = " ".join(dados.pontos_de_atencao(b, ia, (2005, 2025)))
    assert "abaixo da meta (6,5)" in texto and "passa pelas notas do SAEB" in texto
