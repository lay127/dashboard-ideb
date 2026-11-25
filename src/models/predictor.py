from __future__ import annotations

from pathlib import Path
import numpy as np
import pandas as pd

# O scikit-learn só é importado dentro de treinar_modelo_ideb (modelo antigo, da série da escola).
# O modelo do painel (treinar_modelo_escolas) usa as classes em numpy mais abaixo, com a mesma conta,
# para o painel abrir mais rápido na versão do navegador (GitHub Pages), sem baixar scikit-learn e SciPy.

# Raiz do projeto: dashboard-ideb/ (dois níveis acima de src/models/predictor.py)
RAIZ_PROJETO = Path(__file__).resolve().parents[2]

try:
    from src import config
    PASTA_PROCESSED_PADRAO = Path(config.DADOS_TRATADOS)
except Exception:
    PASTA_PROCESSED_PADRAO = RAIZ_PROJETO / "data" / "processed"

CAMINHO_DICIONARIO_PADRAO = RAIZ_PROJETO / "src" / "processing" / "dicionario_colunas.csv"

# Conjunto enxuto de indicadores presentes ao longo de toda a série histórica (Anos Iniciais),
# no formato "<indicador>__<etapa>" gerado pelo formato longo dos arquivos Parquet.
FEATURES_ENXUTAS_PADRAO = (
    "taxa_aprovacao__anos_iniciais",
    "tdi__anos_iniciais",
    "atu__anos_iniciais",
    "had__anos_iniciais",
)


def features_da_etapa(etapa: str = "anos_iniciais") -> tuple[str, ...]:
    """Mesmo conjunto enxuto de indicadores, na etapa do IDEB escolhida (anos iniciais, anos finais, ensino médio)."""
    return tuple(f.replace("__anos_iniciais", f"__{etapa}") for f in FEATURES_ENXUTAS_PADRAO)


def carregar_base_escolar(
    pasta_parquet: str | Path = PASTA_PROCESSED_PADRAO,
    caminho_dicionario: str | Path = CAMINHO_DICIONARIO_PADRAO,
    features_selecionadas: tuple[str, ...] | list[str] | None = None,
    min_cobertura: float = 0.8,
    etapa: str = "anos_iniciais",
) -> tuple[pd.DataFrame, pd.Series]:
    """
    Lê os arquivos .parquet em data/processed/, filtra apenas nivel == 'escola',
    valida os indicadores pelo src/processing/dicionario_colunas.csv e aplica redução
    de dimensionalidade mantendo apenas os indicadores históricos selecionados com boa cobertura.
    etapa: etapa do IDEB a prever (anos_iniciais, anos_finais ou ensino_medio).
    """
    if features_selecionadas is None:
        features_selecionadas = features_da_etapa(etapa)
    pasta = Path(pasta_parquet)
    dicionario = pd.read_csv(caminho_dicionario)

    # Nomes base válidos no dicionário (sem sufixo de etapa, como aparecem na coluna 'indicador' do parquet)
    sufixos_etapa = ("_total", "_anos_iniciais", "_anos_finais", "_5ano", "_ensino_medio")
    indicadores_base_validos = set()
    for nome in dicionario["nome_coluna"].dropna():
        base_nome = nome
        for suf in sufixos_etapa:
            if base_nome.endswith(suf):
                base_nome = base_nome[: -len(suf)]
                break
        indicadores_base_validos.add(base_nome)
    indicadores_base_validos.update({f"pc_nivel_{i}" for i in range(1, 9)})
    indicadores_base_validos.update({"inse_valor_ate_2015", "saeb_nota_padronizada"})

    bases_necessarias = ["ideb", "rendimento", "tdi", "had", "atu"]
    registros_escola = []

    for base in bases_necessarias:
        arq = pasta / f"{base}.parquet"
        if not arq.exists():
            continue

        df = pd.read_parquet(arq)

        # 1. Filtro estrito para o nível escolar ("escola")
        df_esc = df[df["nivel"] == "escola"].copy()
        if df_esc.empty:
            continue

        df_esc["base"] = base
        registros_escola.append(df_esc)

    if not registros_escola:
        raise ValueError(
            f"Nenhum registro com nivel == 'escola' foi encontrado nos arquivos Parquet em '{pasta}'."
        )

    longo = pd.concat(registros_escola, ignore_index=True)

    # 2. Extração da variável-alvo: IDEB observado da etapa escolhida
    alvo_df = longo[
        (longo["base"] == "ideb")
        & (longo["indicador"] == "ideb")
        & (longo["etapa"] == etapa)
    ][["ano", "valor"]].rename(columns={"valor": "target_ideb"})

    alvo_df = alvo_df.drop_duplicates(subset=["ano"]).sort_values("ano")

    # 3. Extração e pivotamento das features explicativas (exclui base 'ideb' para evitar data leakage)
    features_longo = longo[
        (longo["base"] != "ideb")
        & (longo["indicador"].isin(indicadores_base_validos))
    ].copy()

    features_longo["feature_nome"] = (
        features_longo["indicador"] + "__" + features_longo["etapa"]
    )

    # Mantém apenas o conjunto enxuto definido na redução de dimensionalidade
    features_longo = features_longo[
        features_longo["feature_nome"].isin(features_selecionadas)
    ]

    matriz_X = (
        features_longo.pivot_table(
            index="ano",
            columns="feature_nome",
            values="valor",
            aggfunc="mean",
        )
        .reset_index()
    )

    # Alinha X e y apenas nos ciclos em que o IDEB da escola foi observado
    dataset = pd.merge(alvo_df, matriz_X, on="ano", how="inner").sort_values("ano")

    y = dataset["target_ideb"].reset_index(drop=True)
    X = dataset.drop(columns=["target_ideb"]).reset_index(drop=True)

    # 4. Filtro de cobertura mínima e variância não-nula (evita colunas esparsas ou constantes)
    colunas_mantidas = ["ano"]
    for col in features_selecionadas:
        if col not in X.columns:
            continue
        taxa_preenchimento = X[col].notna().mean()
        variancia_valida = X[col].nunique(dropna=True) > 1
        if taxa_preenchimento >= min_cobertura and variancia_valida:
            colunas_mantidas.append(col)

    X = X[colunas_mantidas]
    return X, y


def treinar_modelo_ideb(
    pasta_parquet: str | Path = PASTA_PROCESSED_PADRAO,
    caminho_dicionario: str | Path = CAMINHO_DICIONARIO_PADRAO,
    features_selecionadas: tuple[str, ...] | list[str] | None = None,
    usar_regularizacao_ridge: bool = False,
    etapa: str = "anos_iniciais",
) -> dict:
    """
    Treina e avalia o modelo de regressão linear enxuto para prever o IDEB da escola (na etapa escolhida).
    """
    from sklearn.impute import SimpleImputer
    from sklearn.linear_model import LinearRegression, RidgeCV
    from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
    from sklearn.model_selection import LeaveOneOut, cross_val_predict
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import StandardScaler

    X, y = carregar_base_escolar(
        pasta_parquet=pasta_parquet,
        caminho_dicionario=caminho_dicionario,
        features_selecionadas=features_selecionadas,
        etapa=etapa,
    )

    anos = X["ano"]
    X_features = X.drop(columns=["ano"])

    if X_features.empty:
        raise ValueError("Nenhuma feature ativa restou após os filtros de cobertura e variância.")

    regressor = (
        RidgeCV(alphas=np.logspace(-3, 1, 40))
        if usar_regularizacao_ridge
        else LinearRegression()
    )

    pipeline = Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
            ("regressor", regressor),
        ]
    )

    # Validação cruzada Leave-One-Out (cada ciclo histórico é testado fora da amostra)
    loo = LeaveOneOut()
    y_pred_cv = cross_val_predict(pipeline, X_features, y, cv=loo)

    # Ajuste final com toda a série histórica da escola
    pipeline.fit(X_features, y)
    y_pred_in_sample = pipeline.predict(X_features)

    # Coeficientes padronizados (importância relativa) e na escala original
    reg_ajustado = pipeline.named_steps["regressor"]
    scaler_ajustado = pipeline.named_steps["scaler"]

    coefs_padronizados = pd.Series(
        reg_ajustado.coef_,
        index=X_features.columns,
    ).sort_values(key=abs, ascending=False)

    coefs_escala_original = pd.Series(
        reg_ajustado.coef_ / scaler_ajustado.scale_,
        index=X_features.columns,
    ).reindex(coefs_padronizados.index)

    intercepto_original = float(
        reg_ajustado.intercept_
        - np.sum((reg_ajustado.coef_ * scaler_ajustado.mean_) / scaler_ajustado.scale_)
    )

    comparacao = pd.DataFrame(
        {
            "ano": anos,
            "ideb_real": y,
            "ideb_previsto_loo": np.round(y_pred_cv, 2),
            "ideb_ajustado": np.round(y_pred_in_sample, 2),
            "erro_loo": np.round(y - y_pred_cv, 2),
        }
    )

    metricas = {
        "n_ciclos_avaliados": len(y),
        "n_features_ativas": X_features.shape[1],
        "r2_ajuste": r2_score(y, y_pred_in_sample),
        "mae_validacao_loo": mean_absolute_error(y, y_pred_cv),
        "rmse_validacao_loo": float(np.sqrt(mean_squared_error(y, y_pred_cv))),
        "intercepto_original": intercepto_original,
    }

    return {
        "pipeline": pipeline,
        "metricas": metricas,
        "comparacao": comparacao,
        "coeficientes_padronizados": coefs_padronizados,
        "coeficientes_escala_original": coefs_escala_original,
    }


def prever_ideb_novo_cenario(pipeline, novo_registro: dict[str, float]) -> float:
    """
    Recebe um dicionário { 'indicador__etapa': valor } com os dados simulados da escola
    e retorna a previsão do IDEB.
    """
    colunas_esperadas = pipeline.feature_names_in_
    df_novo = pd.DataFrame([{col: novo_registro.get(col, np.nan) for col in colunas_esperadas}])
    return float(pipeline.predict(df_novo)[0])


# =====================================================================================
# Modelo com todas as escolas do estado (usado pelo painel)
# =====================================================================================
# O modelo acima usa só a série da escola (~10 ciclos para 4 indicadores): erra mais do que repetir
# o último IDEB e dá pesos com sinais sem sentido. Este usa todas as escolas da mesma rede e estado
# (data/processed/escolas/), com o IDEB do ciclo anterior como indicador, e trava o sentido de cada
# peso (mais aprovação/horas-aula = mais IDEB; mais distorção/alunos por turma = menos IDEB).
#
# Validação temporal: treina com os ciclos até o antepenúltimo e testa nos dois últimos (não embaralha
# anos). Requisito de desempenho: erro médio no teste menor que o de "repetir o último IDEB".
#
# Previsão do próximo ciclo: os indicadores do próximo ciclo ainda não existem, então usa os mais
# recentes da escola (cenário "se os indicadores ficarem como estão"). A validação reproduz exatamente
# isso: no teste, os indicadores usados são os do ciclo anterior.

# indicador -> (base em data/processed/escolas/, prefixo da coluna, sentido esperado do efeito)
INDICADORES_MODELO = {
    "taxa_aprovacao": ("rendimento", "taxa_aprovacao_", +1),
    "tdi": ("tdi", "tdi_", -1),
    "atu": ("atu", "atu_", -1),
    "had": ("had", "had_", +1),
}
ROTULOS_MODELO = {
    "ideb_anterior": "IDEB do último ciclo",
    "taxa_aprovacao": "Taxa de aprovação",
    "tdi": "Distorção idade-série",
    "atu": "Alunos por turma",
    "had": "Horas-aula por dia",
}
COLUNAS_MODELO = ["ideb_anterior", *INDICADORES_MODELO]
SINAIS_MODELO = {"ideb_anterior": +1, **{k: v[2] for k, v in INDICADORES_MODELO.items()}}


def _ler_escolas(pasta: Path, base: str, colunas: list[str]) -> pd.DataFrame:
    arq = pasta / "escolas" / f"{base}.parquet"
    if not arq.exists():
        return pd.DataFrame(columns=colunas)
    import pyarrow.parquet as pq
    existentes = set(pq.read_schema(arq).names)
    d = pd.read_parquet(arq, columns=[c for c in colunas if c in existentes])
    for c in colunas:
        if c not in d.columns:
            d[c] = np.nan
    d["cod_escola"] = d["cod_escola"].astype(str)
    return d


def montar_base_escolas(pasta_parquet: str | Path = PASTA_PROCESSED_PADRAO, etapa: str = "anos_iniciais",
                        cod_uf: str | None = None, rede: str | None = "Municipal") -> dict[str, pd.DataFrame]:
    """
    Tabelas para o modelo, a partir de data/processed/escolas/ (só a rede e o estado escolhidos):
      'ideb': cod_escola, ano, ideb
      'indicadores': cod_escola, ano, taxa_aprovacao, tdi, atu, had (todos os anos, da etapa)
      'treino': uma linha por escola e ciclo com IDEB e IDEB do ciclo anterior:
                cod_escola, ano, ideb, ideb_anterior, indicadores do mesmo ano e do ciclo anterior (*_ant)
    """
    pasta = Path(pasta_parquet)
    ideb = _ler_escolas(pasta, "ideb", ["cod_escola", "cod_municipio", "dependencia", "ano", "ideb", "etapa_ideb"])
    ideb["etapa_ideb"] = ideb["etapa_ideb"].fillna("anos_iniciais")
    filtro = ideb["etapa_ideb"] == etapa
    if rede:
        filtro &= ideb["dependencia"] == rede
    if cod_uf:
        filtro &= ideb["cod_municipio"].astype(str).str.startswith(cod_uf)
    ideb = ideb.loc[filtro, ["cod_escola", "ano", "ideb"]].dropna()
    ideb = ideb.groupby(["cod_escola", "ano"], as_index=False)["ideb"].mean()
    escolas = set(ideb["cod_escola"])

    indicadores = None
    for nome, (base, prefixo, _) in INDICADORES_MODELO.items():
        col = f"{prefixo}{etapa}"
        d = _ler_escolas(pasta, base, ["cod_escola", "ano", col])
        d = d[d["cod_escola"].isin(escolas)].rename(columns={col: nome})
        d = d.groupby(["cod_escola", "ano"], as_index=False)[nome].mean()
        indicadores = d if indicadores is None else indicadores.merge(d, on=["cod_escola", "ano"], how="outer")
    indicadores["ano"] = indicadores["ano"].astype(int)
    ideb["ano"] = ideb["ano"].astype(int)

    treino = ideb.merge(indicadores, on=["cod_escola", "ano"], how="left")
    anterior = ideb.rename(columns={"ideb": "ideb_anterior"}).assign(ano=lambda d: d["ano"] + 2)
    treino = treino.merge(anterior, on=["cod_escola", "ano"], how="inner")
    ind_ant = indicadores.assign(ano=lambda d: d["ano"] + 2) \
        .rename(columns={k: f"{k}_ant" for k in INDICADORES_MODELO})
    treino = treino.merge(ind_ant, on=["cod_escola", "ano"], how="left")
    return {"ideb": ideb, "indicadores": indicadores, "treino": treino}


class _Imputador:
    """Preenche valores ausentes com a mediana de cada coluna (como SimpleImputer(strategy="median"))."""

    def fit(self, X):
        self.statistics_ = np.nanmedian(np.asarray(X, dtype=float), axis=0)
        return self

    def transform(self, X):
        X = np.array(X, dtype=float)
        faltando = np.isnan(X)
        X[faltando] = np.take(self.statistics_, np.nonzero(faltando)[1])
        return X


class _Padronizador:
    """Deixa cada coluna com média 0 e desvio 1 (como StandardScaler)."""

    def fit(self, X):
        X = np.asarray(X, dtype=float)
        self.mean_ = X.mean(axis=0)
        desvio = X.std(axis=0)
        self.scale_ = np.where(desvio == 0, 1.0, desvio)
        return self

    def transform(self, X):
        return (np.asarray(X, dtype=float) - self.mean_) / self.scale_


def _mmq_nao_negativo(A: np.ndarray, b: np.ndarray, max_iter: int = 500) -> np.ndarray:
    """Mínimos quadrados com pesos >= 0 (algoritmo de Lawson-Hanson, o mesmo do scipy.optimize.nnls)."""
    n = A.shape[1]
    x = np.zeros(n)
    passivo = np.zeros(n, dtype=bool)
    w = A.T @ (b - A @ x)
    tol = 10 * np.finfo(float).eps * np.linalg.norm(A, 1) * max(A.shape)
    for _ in range(max_iter):
        if passivo.all() or w[~passivo].max() <= tol:
            break
        j = np.argmax(np.where(passivo, -np.inf, w))
        passivo[j] = True
        while True:
            z = np.zeros(n)
            z[passivo] = np.linalg.lstsq(A[:, passivo], b, rcond=None)[0]
            if z[passivo].min() > 0:
                break
            neg = passivo & (z <= 0)
            alfa = np.min(x[neg] / (x[neg] - z[neg]))
            x = x + alfa * (z - x)
            passivo &= x > tol
            x[~passivo] = 0
        x = z
        w = A.T @ (b - A @ x)
    return x


class _RegressaoPositiva:
    """Regressão linear com pesos >= 0 e intercepto (como LinearRegression(positive=True))."""

    def fit(self, X, y):
        X, y = np.asarray(X, dtype=float), np.asarray(y, dtype=float)
        mx, my = X.mean(axis=0), y.mean()
        self.coef_ = _mmq_nao_negativo(X - mx, y - my)
        self.intercept_ = float(my - mx @ self.coef_)
        return self

    def predict(self, X):
        return np.asarray(X, dtype=float) @ self.coef_ + self.intercept_


class _Pipeline:
    """Imputador -> padronizador -> regressão, com os passos em named_steps (como o Pipeline do sklearn)."""

    def __init__(self):
        self.named_steps = {"imputer": _Imputador(), "scaler": _Padronizador(), "regressor": _RegressaoPositiva()}

    def fit(self, X, y):
        imp, sc, reg = self.named_steps.values()
        reg.fit(sc.fit(imp.fit(X).transform(X)).transform(imp.transform(X)), y)
        return self

    def predict(self, X):
        imp, sc, reg = self.named_steps.values()
        return reg.predict(sc.transform(imp.transform(X)))


def _novo_pipeline() -> _Pipeline:
    # regressão com pesos >= 0 nas variáveis orientadas pelo sentido esperado = pesos com o sinal certo
    return _Pipeline()


def _orientar(X: pd.DataFrame) -> pd.DataFrame:
    return X[COLUNAS_MODELO] * pd.Series(SINAIS_MODELO)[COLUNAS_MODELO]


def _x_previsao(df: pd.DataFrame) -> pd.DataFrame:
    """Entradas como o painel as tem ao prever: IDEB anterior e indicadores do ciclo anterior."""
    X = df[["ideb_anterior"] + [f"{k}_ant" for k in INDICADORES_MODELO]].copy()
    X.columns = COLUNAS_MODELO
    return X


def treinar_modelo_escolas(pasta_parquet: str | Path = PASTA_PROCESSED_PADRAO, etapa: str = "anos_iniciais",
                           cod_uf: str | None = None, rede: str | None = "Municipal",
                           n_ciclos_teste: int = 2) -> dict:
    """
    Treina o modelo com todas as escolas da rede e do estado e mede o erro nos últimos ciclos.
    Devolve: pipeline (ajustado com todos os ciclos), metricas, dados (saída de montar_base_escolas).
    metricas: erro_medio, rmse, erro_medio_referencia (repetir o último IDEB), rmse_referencia,
              melhor_que_referencia, anos_teste, por_ano, n_escolas, n_linhas_treino, n_linhas_teste, pesos.
    """
    dados = montar_base_escolas(pasta_parquet, etapa, cod_uf, rede)
    base = dados["treino"]
    ciclos = sorted(base["ano"].unique())
    if len(ciclos) < n_ciclos_teste + 2:
        raise ValueError("Poucos ciclos do IDEB para treinar e testar o modelo.")
    anos_teste = ciclos[-n_ciclos_teste:]
    tr, te = base[base["ano"] < anos_teste[0]], base[base["ano"].isin(anos_teste)]
    if len(tr) < 50 or len(te) < 20:
        raise ValueError("Poucas escolas com IDEB para treinar e testar o modelo.")

    # treino: indicadores do mesmo ciclo do IDEB; teste: como na previsão real (indicadores do ciclo anterior)
    modelo_teste = _novo_pipeline().fit(_orientar(tr[COLUNAS_MODELO]), tr["ideb"])
    prev = modelo_teste.predict(_orientar(_x_previsao(te)))
    erro = te["ideb"].to_numpy() - prev
    erro_ref = (te["ideb"] - te["ideb_anterior"]).to_numpy()
    por_ano = {}
    for a in anos_teste:
        m = (te["ano"] == a).to_numpy()
        por_ano[int(a)] = {"erro_medio": float(np.abs(erro[m]).mean()),
                           "erro_medio_referencia": float(np.abs(erro_ref[m]).mean()), "n": int(m.sum())}

    final = _novo_pipeline().fit(_orientar(base[COLUNAS_MODELO]), base["ideb"])
    reg, sc = final.named_steps["regressor"], final.named_steps["scaler"]
    pesos = {c: float(w * SINAIS_MODELO[c] / s) for c, w, s in zip(COLUNAS_MODELO, reg.coef_, sc.scale_)}
    metricas = {
        "erro_medio": float(np.abs(erro).mean()),
        "rmse": float(np.sqrt(np.mean(erro ** 2))),
        "erro_medio_referencia": float(np.abs(erro_ref).mean()),
        "rmse_referencia": float(np.sqrt(np.mean(erro_ref ** 2))),
        "anos_teste": [int(a) for a in anos_teste],
        "por_ano": por_ano,
        "n_escolas": int(base["cod_escola"].nunique()),
        "n_linhas_treino": int(len(tr)),
        "n_linhas_teste": int(len(te)),
        "pesos": pesos,  # efeito de +1 unidade do indicador no IDEB estimado
    }
    metricas["melhor_que_referencia"] = metricas["erro_medio"] < metricas["erro_medio_referencia"]
    return {"pipeline": final, "metricas": metricas, "dados": dados}


def entradas_da_escola(dados: dict, cod_escola: str) -> tuple[int, dict[str, float]] | None:
    """(ano do último IDEB, entradas) para estimar o próximo ciclo da escola: o último IDEB e os
    indicadores mais recentes dela (até o ano desse IDEB, para repetir o que a validação mede)."""
    ideb = dados["ideb"][dados["ideb"]["cod_escola"] == str(cod_escola)].sort_values("ano")
    if ideb.empty:
        return None
    ano, valor = int(ideb["ano"].iloc[-1]), float(ideb["ideb"].iloc[-1])
    ind = dados["indicadores"]
    ind = ind[(ind["cod_escola"] == str(cod_escola)) & (ind["ano"] <= ano)].sort_values("ano")
    entradas = {"ideb_anterior": valor}
    for k in INDICADORES_MODELO:
        s = ind[["ano", k]].dropna()
        entradas[k] = float(s[k].iloc[-1]) if len(s) else np.nan
    return ano, entradas


def contribuicoes(pipeline: _Pipeline, entradas: dict[str, float]) -> tuple[float, pd.DataFrame]:
    """
    Explicação da estimativa (SHAP de um modelo linear): contribuição de cada indicador =
    peso x (valor da escola - média das escolas de treino). base + soma das contribuições = estimativa.
    Devolve (base, tabela com indicador, rotulo, valor, media, contribuicao), ordenada pelo tamanho do efeito.
    Indicador sem valor entra com a mediana (contribuição quase nula) e fica marcado em 'sem_dado'.
    """
    X = pd.DataFrame([{c: entradas.get(c, np.nan) for c in COLUNAS_MODELO}])
    imp, sc, reg = (pipeline.named_steps[k] for k in ("imputer", "scaler", "regressor"))
    xo = imp.transform(_orientar(X))[0]
    z = (xo - sc.mean_) / sc.scale_
    contrib = reg.coef_ * z
    sinais = np.array([SINAIS_MODELO[c] for c in COLUNAS_MODELO])
    tabela = pd.DataFrame({
        "indicador": COLUNAS_MODELO,
        "rotulo": [ROTULOS_MODELO[c] for c in COLUNAS_MODELO],
        "valor": xo * sinais,
        "media": sc.mean_ * sinais,
        "contribuicao": contrib,
        "sem_dado": X.iloc[0].isna().to_numpy(),
    })
    tabela = tabela.reindex(tabela["contribuicao"].abs().sort_values(ascending=False).index).reset_index(drop=True)
    return float(reg.intercept_), tabela


if __name__ == "__main__":
    resultado = treinar_modelo_ideb(usar_regularizacao_ridge=True)

    print("=== MÉTRICAS DO MODELO ENXUTO (NÍVEL ESCOLAR) ===")
    for k, v in resultado["metricas"].items():
        print(f"{k}: {v:.4f}" if isinstance(v, float) else f"{k}: {v}")

    print("\n=== PREVISÃO POR ANO (LEAVE-ONE-OUT) ===")
    print(resultado["comparacao"].to_string(index=False))

    print("\n=== COEFICIENTES PADRONIZADOS (IMPORTÂNCIA RELATIVA) ===")
    print(resultado["coeficientes_padronizados"].to_string())

    print("\n=== COEFICIENTES NA ESCALA ORIGINAL (EQUAÇÃO DE SIMULAÇÃO) ===")
    print(resultado["coeficientes_escala_original"].to_string())