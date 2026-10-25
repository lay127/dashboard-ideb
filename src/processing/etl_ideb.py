"""
Tratamento das bases do INEP em nível escola: IDEB, Taxa de Rendimento, TDI, HAD, ATU e INSE.

Saídas (por tipo de base):

- data/processed/<tipo>.parquet: formato longo combinado pelo grupo, lido pelo dashboard:
      ano | nivel | etapa | indicador | valor | fonte
  nivel: "escola" (a E.M. David Finlay), "municipio" (Nova Lima) e "estado" (MG).
  Município e estado são a MÉDIA SIMPLES DAS ESCOLAS DA REDE MUNICIPAL (decisão do grupo:
  comparar a escola com a mesma rede). Não é o número oficial do INEP para o município/UF, que
  pondera pelas matrículas; a coluna fonte diz quantas escolas entraram em cada média.
  etapa: "fundamental" (total do EF), "anos_iniciais", "anos_finais", "5_ano" ou "todas" (INSE).
- data/processed/escolas/<tipo>.parquet: tabela larga com todas as escolas de MG (uma linha por
  escola e ano, uma coluna por indicador), para o modelo preditivo e para conferência.

Uso pela página de upload (uma base por vez):
    from src.processing.etl_ideb import atualizar_base
    atualizar_base("rendimento", "data/raw/rendimento/2024/tx_rend_escolas_2024.xlsx", ano=2024)
    # devolve o DataFrame longo; levanta ValueError (arquivo do tipo errado) ou
    # pandera.errors.SchemaErrors (valores fora das faixas válidas)

Uso em lote (carga inicial, a partir da pasta de downloads):
    python -m src.processing.etl_ideb --dados "C:\\Users\\annal\\Downloads\\Dados"
"""
from __future__ import annotations

import argparse
import re
import shutil
import sys
from pathlib import Path

import pandas as pd

from src import config
from src.processing import utils

# Tipos tratados aqui; Censo e SAEB (também em config.TIPOS_BASE) têm tratamento próprio.
TIPOS = ("ideb", "rendimento", "tdi", "had", "atu", "inse")
assert set(TIPOS) <= set(config.TIPOS_BASE), "tipos de base fora de src/config.py"
PASTA_PROCESSED = config.DADOS_TRATADOS
PASTA_ESCOLAS = "escolas"  # subpasta de PASTA_PROCESSED com a tabela larga de todas as escolas
PASTA_RAW = config.DADOS_BRUTOS

# --- Formato longo -------------------------------------------------------------------
COLUNAS_LONGO = ["ano", "nivel", "etapa", "indicador", "valor", "fonte"]
NIVEIS = ("escola", "municipio", "estado")
REDE_COMPARACAO = "Municipal"  # rede das escolas que entram nas médias de município e estado
# sufixo da coluna larga -> etapa
_ETAPAS = {"_total": "fundamental", "_anos_iniciais": "anos_iniciais", "_anos_finais": "anos_finais",
           "_5ano": "5_ano"}
# etapa das colunas sem sufixo: o IDEB do arquivo é o dos anos iniciais; o INSE é da escola toda
_ETAPA_PADRAO = {"ideb": "anos_iniciais", "inse": "todas"}
# rótulos para o dashboard
ROTULOS_NIVEL = {"escola": config.NOME_ESCOLA, "municipio": "Nova Lima (rede municipal)",
                 "estado": "Minas Gerais (rede municipal)"}
ROTULOS_ETAPA = {"fundamental": "Ensino Fundamental (total)", "anos_iniciais": "Anos iniciais (1º ao 5º ano)",
                 "anos_finais": "Anos finais (6º ao 9º ano)", "5_ano": "5º ano", "todas": "Escola (todas as etapas)"}
ROTULOS_INDICADOR = {
    "taxa_aprovacao": "Taxa de aprovação (%)", "taxa_reprovacao": "Taxa de reprovação (%)",
    "taxa_abandono": "Taxa de abandono (%)", "tdi": "Distorção idade-série (%)",
    "atu": "Média de alunos por turma", "had": "Média de horas-aula diárias",
    "ideb": "IDEB observado", "meta_ideb": "Meta do IDEB", "indicador_rendimento_p": "Indicador de rendimento (P)",
    "saeb_nota_mt": "SAEB - Matemática", "saeb_nota_lp": "SAEB - Língua Portuguesa",
    "saeb_nota_padronizada": "SAEB - Nota média padronizada (N)",
    "inse_valor": "INSE (escala desde 2019, ~0-10)", "inse_valor_ate_2015": "INSE (escala até 2015, ~0-100)",
    "qtd_alunos_inse": "Alunos com INSE calculado",
    **{f"pc_nivel_{i}": f"% de alunos no nível {i} do INSE" for i in range(1, 9)},
}

# Coluna que prova que o arquivo é mesmo do tipo escolhido (usado na validação do upload)
_PREFIXO_ESPERADO = {
    "ideb": "ideb__", "rendimento": "taxa_", "tdi": "tdi_", "had": "had_", "atu": "atu_", "inse": "inse_valor",
}
# Texto que tem de aparecer no título da planilha (quando ela tem título). ATU, HAD e TDI têm colunas
# quase iguais, então o título é o que impede enviar uma base como se fosse outra.
_TITULO_ESPERADO = {
    "ideb": r"\bideb\b", "rendimento": r"rendimento", "tdi": r"distorcao",
    "had": r"horas aula", "atu": r"alunos por turma", "inse": r"nivel socioeconomico",
}
# A 1ª edição do INSE junta 2011 e 2013 e vem sem coluna de ano: fica registrada como 2013.
INSE_EDICAO_2011_2013 = (2013, "2011-2013")


def ano_do_nome(caminho: Path) -> int | None:
    """Primeiro ano de 4 dígitos do nome (ignora datas como 19082011)."""
    m = re.search(r"(?<!\d)(20\d{2})(?!\d)", caminho.stem)
    return int(m.group(1)) if m else None


def _numericas(df: pd.DataFrame) -> list[str]:
    ids = {"ano", "cod_escola", "cod_municipio", "nome_escola", "nome_municipio", "localizacao",
           "dependencia", "inse_classificacao"}
    return [c for c in df.columns if c not in ids]


def _ideb_largo_para_longo(df: pd.DataFrame) -> pd.DataFrame:
    ids = [c for c in df.columns if "__" not in c]
    anos = sorted({c.split("__")[1] for c in df.columns if "__" in c})
    bases = sorted({c.split("__")[0] for c in df.columns if "__" in c})
    partes = []
    for ano in anos:
        sub = df[ids].copy()
        sub["ano"] = int(ano)
        for b in bases:
            col = f"{b}__{ano}"
            sub[b] = utils.para_numero(df[col]) if col in df.columns else float("nan")
        if bases:
            sub = sub.dropna(subset=bases, how="all")
        partes.append(sub)
    return pd.concat(partes, ignore_index=True)


def tratar_base(tipo: str, caminho: str | Path, ano: int | None = None, validar: bool = True,
                relatorio: list[str] | None = None) -> pd.DataFrame:
    """Lê, renomeia pelo dicionário, converte tipos, marca os recortes e valida. Devolve o DataFrame final."""
    if tipo not in TIPOS:
        raise ValueError(f"Tipo desconhecido: {tipo}. Use um de {TIPOS}.")
    caminho = Path(caminho)
    log = relatorio if relatorio is not None else []

    bruto = utils.ler_arquivo(caminho, apenas_mg=True)
    mapa, nao_usadas, duplicadas = utils.mapear_colunas(list(bruto.columns), tipo, com_ano=(tipo == "ideb"))
    df = bruto.iloc[:, list(mapa.keys())].copy()
    df.columns = list(mapa.values())
    if duplicadas:
        log.append(f"  ! colunas repetidas ignoradas ({len(duplicadas)}): {duplicadas[:4]}")

    # o arquivo é do tipo escolhido?
    titulo = bruto.attrs.get("titulo", "")
    if titulo and not re.search(_TITULO_ESPERADO[tipo], titulo):
        raise ValueError(f"O título da planilha não corresponde a '{tipo}'. "
                         f"Confira se escolheu o tipo de base certo.")
    faltando = [c for c in ("cod_escola", "cod_municipio") if c not in df.columns]
    if not any(c.startswith(_PREFIXO_ESPERADO[tipo]) for c in df.columns):
        faltando.append(f"{_PREFIXO_ESPERADO[tipo]}*")
    if faltando:
        amostra = [str(c) for c in bruto.columns[:12]]
        raise ValueError(f"O arquivo não tem as colunas esperadas de '{tipo}' (faltando: {', '.join(faltando)}). "
                         f"Confira se escolheu o tipo de base certo. Cabeçalho lido: {amostra}")

    df["cod_escola"] = df["cod_escola"].map(utils.limpar_codigo)
    df["cod_municipio"] = df["cod_municipio"].map(utils.limpar_codigo)
    df = utils.padronizar_textos(df)

    if tipo == "ideb":
        df = _ideb_largo_para_longo(df)
    else:
        if "ano" not in df.columns:
            df["ano"] = ano
        df["ano"] = pd.to_numeric(df["ano"], errors="coerce").astype("Float64")
        ano_padrao = ano if ano is not None else ano_do_nome(caminho)
        if ano_padrao is not None:
            df["ano"] = df["ano"].fillna(ano_padrao)
        if df["ano"].isna().any():
            raise ValueError("Não consegui descobrir o ano da base; informe o ano.")
        if tipo == "inse" and re.search(r"2011\D+2013", caminho.stem):
            df["ano"], df["edicao"] = INSE_EDICAO_2011_2013
        elif tipo == "inse":
            df["edicao"] = df["ano"].astype(int).astype(str)
        for c in _numericas(df):
            if c != "edicao":
                df[c] = utils.para_numero(df[c])
    df["ano"] = df["ano"].astype(int)
    if tipo == "inse":
        df["inse_escala"] = df["ano"].map(lambda a: "ate_2015" if a <= 2015 else "desde_2019")

    for c in _numericas(df):
        if c not in ("edicao", "inse_escala"):
            df[c] = pd.to_numeric(df[c], errors="coerce")
    df = utils.marcar_recortes(df)

    n_escola = int(df["is_escola"].sum())
    log.append(f"  {caminho.name}: {len(df)} linhas MG, escola: {n_escola}, colunas usadas: {len(mapa)}, "
               f"descartadas: {len(nao_usadas)}")
    if validar:
        try:
            from src.processing.schemas import validar as _validar
            df = _validar(tipo, df)
        except ImportError:
            log.append("  ! pandera não instalado: validação pulada")
    return df


def _indicador_e_etapa(coluna: str, tipo: str) -> tuple[str, str]:
    for sufixo, etapa in _ETAPAS.items():
        if coluna.endswith(sufixo):
            return coluna[: -len(sufixo)], etapa
    return coluna, _ETAPA_PADRAO.get(tipo, "fundamental")


def formato_longo(df: pd.DataFrame, tipo: str, arquivo: str = "", validar: bool = True) -> pd.DataFrame:
    """
    Da tabela larga (todas as escolas de MG) para o formato longo do grupo:
    ano | nivel | etapa | indicador | valor | fonte, com nivel = escola, municipio e estado.
    Município e estado: média simples das escolas da rede municipal que têm o indicador.
    """
    valores = [c for c in _numericas(df) if c not in ("edicao", "inse_escala") and not c.startswith("is_")]
    rede = df["dependencia"].eq(REDE_COMPARACAO) if "dependencia" in df.columns else pd.Series(True, index=df.index)
    recortes = {"escola": df["is_escola"], "municipio": df["is_nova_lima"] & rede, "estado": rede}
    base = f"INEP - {config.TIPOS_BASE[tipo]}" + (f" ({arquivo})" if arquivo else "")

    partes = []
    for nivel, filtro in recortes.items():
        sub = df.loc[filtro, ["ano", *valores]]
        if sub.empty:
            continue
        longo = sub.melt(id_vars="ano", var_name="coluna", value_name="valor").dropna(subset=["valor"])
        g = longo.groupby(["ano", "coluna"])["valor"].agg(["mean", "count"]).reset_index()
        g["nivel"] = nivel
        g["fonte"] = base if nivel == "escola" else \
            base + " - média de " + g["count"].astype(str) + " escolas da rede municipal"
        partes.append(g.rename(columns={"mean": "valor"}))
    if not partes:
        return pd.DataFrame(columns=COLUNAS_LONGO)
    out = pd.concat(partes, ignore_index=True)

    pares = out["coluna"].map(lambda c: _indicador_e_etapa(c, tipo))
    out["indicador"] = pares.str[0]
    out["etapa"] = pares.str[1]
    if tipo == "inse":  # escalas diferentes não podem virar a mesma série
        antiga = (out["indicador"] == "inse_valor") & (out["ano"] <= 2015)
        out.loc[antiga, "indicador"] = "inse_valor_ate_2015"
        out.loc[out["ano"] == INSE_EDICAO_2011_2013[0], "fonte"] += f" - edição {INSE_EDICAO_2011_2013[1]}"
    out["ano"] = out["ano"].astype(int)
    out["valor"] = out["valor"].astype(float)
    out = out[COLUNAS_LONGO].sort_values(["ano", "indicador", "etapa", "nivel"]).reset_index(drop=True)
    if validar:
        try:
            from src.processing.schemas import validar_longo
            out = validar_longo(out)
        except ImportError:
            pass
    return out


def atualizar_base(tipo: str, caminho: str | Path, ano: int | None = None,
                   pasta_saida: str | Path = PASTA_PROCESSED) -> pd.DataFrame:
    """
    Trata um arquivo e atualiza os dois Parquet do tipo (troca só os anos que vieram no arquivo):
    data/processed/<tipo>.parquet (formato longo) e data/processed/escolas/<tipo>.parquet (largo).
    Devolve o DataFrame longo.
    """
    caminho = Path(caminho)
    escolas = tratar_base(tipo, caminho, ano)
    longo = formato_longo(escolas, tipo, caminho.name)
    utils.salvar_parquet(escolas, Path(pasta_saida) / PASTA_ESCOLAS / f"{tipo}.parquet")
    utils.salvar_parquet(longo, Path(pasta_saida) / f"{tipo}.parquet")
    return longo


# --- Carga em lote ---------------------------------------------------------------
def _tipo_da_pasta(caminho: Path, raiz: Path) -> str | None:
    partes = " ".join(utils.normalizar(p) for p in caminho.relative_to(raiz).parts)
    if re.search(r"censo|saeb", partes):
        return None
    if "distorcao" in partes:
        return "tdi"
    if "rendimento" in partes:
        return "rendimento"
    if re.search(r"\binse\b", partes):
        return "inse"
    if re.search(r"\bhad\b", partes):
        return "had"
    if re.search(r"\batu\b", partes):
        return "atu"
    if utils.normalizar(caminho.stem).startswith("ideb"):
        return "ideb"
    return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dados", required=True, help="pasta com as subpastas de cada indicador")
    ap.add_argument("--saida", default=str(PASTA_PROCESSED))
    ap.add_argument("--tipo", choices=TIPOS, help="processa só este tipo")
    ap.add_argument("--copiar-raw", action="store_true", help="copia cada arquivo para data/raw/<tipo>/<ano>/")
    a = ap.parse_args(argv)

    raiz = Path(a.dados)
    arquivos = sorted(p for p in raiz.rglob("*") if p.suffix.lower() in {".xlsx", ".xls", ".csv"})
    por_tipo: dict[str, list[pd.DataFrame]] = {}
    longos: dict[str, list[pd.DataFrame]] = {}
    for arq in arquivos:
        tipo = _tipo_da_pasta(arq, raiz)
        if tipo is None or (a.tipo and tipo != a.tipo):
            continue
        log: list[str] = []
        print(f"[{tipo}] {arq.name} ...", flush=True)
        try:
            df = tratar_base(tipo, arq, ano_do_nome(arq), relatorio=log)
            por_tipo.setdefault(tipo, []).append(df)
            longos.setdefault(tipo, []).append(formato_longo(df, tipo, arq.name))
            if a.copiar_raw:
                ano_pasta = "todos" if tipo == "ideb" else int(df["ano"].iloc[0]) if len(df) else "sem_ano"
                destino = PASTA_RAW / tipo / str(ano_pasta)
                destino.mkdir(parents=True, exist_ok=True)
                shutil.copy2(arq, destino / arq.name)
        except Exception as e:  # noqa: BLE001
            log.append(f"  ERRO: {type(e).__name__}: {str(e)[:300]}")
        print("\n".join(log), flush=True)

    print("\n=== RESUMO ===")
    for tipo, dfs in por_tipo.items():
        todo = pd.concat(dfs, ignore_index=True)
        longo = pd.concat(longos[tipo], ignore_index=True)
        utils.salvar_parquet(todo, Path(a.saida) / PASTA_ESCOLAS / f"{tipo}.parquet")
        utils.salvar_parquet(longo, Path(a.saida) / f"{tipo}.parquet")
        esc = longo[longo["nivel"] == "escola"]
        print(f"{tipo}: {len(longo)} linhas no formato longo ({len(todo)} escola-ano em escolas/) | "
              f"anos da escola: {sorted(esc['ano'].unique().tolist())}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
