from __future__ import annotations

from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LinearRegression, RidgeCV
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import LeaveOneOut, cross_val_predict
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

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


def prever_ideb_novo_cenario(pipeline: Pipeline, novo_registro: dict[str, float]) -> float:
    """
    Recebe um dicionário { 'indicador__etapa': valor } com os dados simulados da escola
    e retorna a previsão do IDEB.
    """
    colunas_esperadas = pipeline.feature_names_in_
    df_novo = pd.DataFrame([{col: novo_registro.get(col, np.nan) for col in colunas_esperadas}])
    return float(pipeline.predict(df_novo)[0])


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