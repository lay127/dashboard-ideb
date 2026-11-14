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
import io
import re
import shutil
import sys
import zipfile
from pathlib import Path

import pandas as pd

from src import config
from src.processing import utils

# Tipos de indicadores tratados no projeto
TIPOS = ("ideb", "rendimento", "tdi", "had", "atu", "inse", "censo", "saeb")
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
# etapa das colunas sem sufixo: o IDEB do arquivo é o dos anos iniciais; o INSE e Censo são da escola toda
_ETAPA_PADRAO = {"ideb": "anos_iniciais", "inse": "todas", "censo": "todas", "saeb": "5_ano"}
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
    "saeb_taxa_participacao": "SAEB - Taxa de participação (%)",
    "saeb_nota_padronizada": "SAEB - Nota média padronizada (N)",
    "inse_valor": "INSE (escala desde 2019, ~0-10)", "inse_valor_ate_2015": "INSE (escala até 2015, ~0-100)",
    "qtd_alunos_inse": "Alunos com INSE calculado",
    **{f"pc_nivel_{i}": f"% de alunos no nível {i} do INSE" for i in range(1, 9)},
    # Censo Escolar:
    "in_agua_potavel": "Água potável",
    "in_energia_rede_publica": "Energia elétrica (rede pública)",
    "in_esgoto_rede_publica": "Esgoto sanitário (rede pública)",
    "in_lixo_servico_coleta": "Coleta periódica de lixo",
    "in_almoxarifado": "Almoxarifado",
    "in_area_verde": "Área verde",
    "in_auditorio": "Auditório",
    "in_biblioteca": "Biblioteca",
    "in_cozinha": "Cozinha",
    "in_despensa": "Despensa",
    "in_refeitorio": "Refeitório",
    "in_laboratorio_ciencias": "Laboratório de ciências",
    "in_laboratorio_informatica": "Laboratório de informática",
    "in_quadra_esportes": "Quadra de esportes",
    "in_parque_infantil": "Parque infantil",
    "in_sala_atendimento_especial": "Atendimento educacional especializado (AEE)",
    "in_acessibilidade_corrimao": "Acessibilidade: Corrimão",
    "in_acessibilidade_elevador": "Acessibilidade: Elevador",
    "in_acessibilidade_pisos_tateis": "Acessibilidade: Pisos táteis",
    "in_acessibilidade_rampas": "Acessibilidade: Rampas",
    "in_impressora": "Impressora",
    "in_internet": "Acesso à Internet",
    "in_equip_multimidia": "Equipamento multimídia",
    "in_alimentacao": "Alimentação escolar para alunos",
    "qt_mat_bas": "Matrículas na Educação Básica",
    "qt_mat_fund": "Matrículas no Ensino Fundamental",
    "qt_mat_esp": "Matrículas na Educação Especial",
    "qt_doc_bas": "Docentes na Educação Básica",
    "qt_doc_fund": "Docentes no Ensino Fundamental",
    "qt_tur_bas": "Turmas na Educação Básica",
    "qt_tur_fund": "Turmas no Ensino Fundamental",
}

# Coluna que prova que o arquivo é mesmo do tipo escolhido (usado na validação do upload)
_PREFIXO_ESPERADO = {
    "ideb": "ideb__", "rendimento": "taxa_", "tdi": "tdi_", "had": "had_", "atu": "atu_", "inse": "inse_valor",
    "censo": ("in_", "qt_"), "saeb": "saeb_",
}
# Texto que tem de aparecer no título da planilha (quando ela tem título). ATU, HAD e TDI têm colunas
# quase iguais, então o título é o que impede enviar uma base como se fosse outra.
_TITULO_ESPERADO = {
    "ideb": r"\bideb\b", "rendimento": r"rendimento", "tdi": r"distorcao",
    "had": r"horas aula", "atu": r"alunos por turma", "inse": r"nivel socioeconomico",
    "censo": r"censo|educacao basica|ed_basica|escola", "saeb": r"saeb|ts_escola|escola|proficiencia",
}
# A 1ª edição do INSE junta 2011 e 2013 e vem sem coluna de ano: fica registrada como 2013.
INSE_EDICAO_2011_2013 = (2013, "2011-2013")


def ano_do_nome(caminho: Path) -> int | None:
    """Primeiro ano de 4 dígitos do nome (ignora datas como 19082011)."""
    m = re.search(r"(?<!\d)(20\d{2})(?!\d)", caminho.stem)
    return int(m.group(1)) if m else None


def _numericas(df: pd.DataFrame) -> list[str]:
    ids = {
        "ano", "cod_escola", "cod_municipio", "nome_escola", "nome_municipio",
        "localizacao", "dependencia", "inse_classificacao", "edicao", "inse_escala",
        "sg_uf", "co_uf", "is_escola", "is_nova_lima",
    }
    return [c for c in df.columns if c not in ids]


def _abrir_csv_ou_zip(caminho: Path) -> tuple[io.IOBase, str, str, zipfile.ZipFile | None]:
    """Abre um arquivo CSV diretamente ou seleciona o CSV principal de um ZIP.

    Retorna uma tupla (stream, separador, encoding, zipfile_aberto_ou_none).
    """
    caminho = Path(caminho)
    ext = caminho.suffix.lower()
    z_ref = None
    if ext == ".zip":
        z_ref = zipfile.ZipFile(caminho)
        csvs = [
            n for n in z_ref.namelist()
            if n.lower().endswith(".csv") and not Path(n).name.startswith("._") and "__MACOSX" not in n
        ]
        if not csvs:
            z_ref.close()
            raise ValueError(f"Nenhum arquivo CSV encontrado dentro do arquivo ZIP '{caminho.name}'.")
        alvo = max(csvs, key=lambda n: z_ref.getinfo(n).file_size)
        stream = z_ref.open(alvo)
    elif ext in {".csv", ".txt"}:
        stream = open(caminho, "rb")
    else:
        raise ValueError(f"Extensão não suportada para microdados: '{ext}'. Envie .csv ou .zip.")

    sample = stream.read(65536)
    stream.seek(0)
    for enc in ("utf-8", "latin1"):
        for sep in (";", ","):
            try:
                df_test = pd.read_csv(io.BytesIO(sample), sep=sep, encoding=enc, nrows=3, low_memory=False)
                if len(df_test.columns) > 1:
                    return stream, sep, enc, z_ref
            except Exception:
                continue
    if z_ref:
        z_ref.close()
    stream.close()
    raise ValueError(f"Não foi possível detectar o formato CSV de '{caminho.name}'.")


def tratar_censo(caminho: str | Path, ano: int | None = None, validar: bool = True,
                 relatorio: list[str] | None = None) -> pd.DataFrame:
    """Trata a base de microdados do Censo Escolar em nível escola para MG."""
    caminho = Path(caminho)
    log = relatorio if relatorio is not None else []
    ano_base = ano or ano_do_nome(caminho)

    stream, sep, enc, z_ref = _abrir_csv_ou_zip(caminho)
    try:
        head = pd.read_csv(stream, sep=sep, encoding=enc, nrows=5, low_memory=False)
        stream.seek(0)

        col_id_map = {
            "NU_ANO_CENSO": "ano",
            "CO_MUNICIPIO": "cod_municipio",
            "NO_MUNICIPIO": "nome_municipio",
            "CO_ENTIDADE": "cod_escola",
            "NO_ENTIDADE": "nome_escola",
            "TP_DEPENDENCIA": "dependencia",
            "TP_LOCALIZACAO": "localizacao",
            "SG_UF": "sg_uf",
            "CO_UF": "co_uf",
        }

        col_ind_map = {
            "IN_AGUA_POTAVEL": "in_agua_potavel",
            "IN_ENERGIA_REDE_PUBLICA": "in_energia_rede_publica",
            "IN_ESGOTO_REDE_PUBLICA": "in_esgoto_rede_publica",
            "IN_LIXO_SERVICO_COLETA": "in_lixo_servico_coleta",
            "IN_ALMOXARIFADO": "in_almoxarifado",
            "IN_AREA_VERDE": "in_area_verde",
            "IN_AUDITORIO": "in_auditorio",
            "IN_BIBLIOTECA": "in_biblioteca",
            "IN_COZINHA": "in_cozinha",
            "IN_DESPENSA": "in_despensa",
            "IN_REFEITORIO": "in_refeitorio",
            "IN_LABORATORIO_CIENCIAS": "in_laboratorio_ciencias",
            "IN_LABORATORIO_INFORMATICA": "in_laboratorio_informatica",
            "IN_QUADRA_ESPORTES": "in_quadra_esportes",
            "IN_PARQUE_INFANTIL": "in_parque_infantil",
            "IN_SALA_ATENDIMENTO_ESPECIAL": "in_sala_atendimento_especial",
            "IN_ACESSIBILIDADE_CORRIMAO": "in_acessibilidade_corrimao",
            "IN_ACESSIBILIDADE_ELEVADOR": "in_acessibilidade_elevador",
            "IN_ACESSIBILIDADE_PISOS_TATEIS": "in_acessibilidade_pisos_tateis",
            "IN_ACESSIBILIDADE_RAMPAS": "in_acessibilidade_rampas",
            "IN_IMPRESSORA": "in_impressora",
            "IN_EQUIP_IMPRESSORA": "in_impressora",
            "IN_INTERNET": "in_internet",
            "IN_EQUIP_MULTIMIDIA": "in_equip_multimidia",
            "IN_ALIMENTACAO": "in_alimentacao",
            "QT_MAT_BAS": "qt_mat_bas",
            "QT_MAT_FUND": "qt_mat_fund_total",
            "QT_MAT_FUND_AI": "qt_mat_fund_anos_iniciais",
            "QT_MAT_ESP": "qt_mat_esp",
            "QT_DOC_BAS": "qt_doc_bas",
            "QT_DOC_FUND": "qt_doc_fund_total",
            "QT_TUR_BAS": "qt_tur_bas",
            "QT_TUR_FUND": "qt_tur_fund_total",
        }

        # Aceita também nomes já em minúsculas
        cols_presentes = set(head.columns)
        for orig in list(col_id_map.keys()):
            if orig.lower() in cols_presentes and orig not in cols_presentes:
                col_id_map[orig.lower()] = col_id_map[orig]
        for orig in list(col_ind_map.keys()):
            if orig.lower() in cols_presentes and orig not in cols_presentes:
                col_ind_map[orig.lower()] = col_ind_map[orig]

        cols_leitura = [c for c in list(col_id_map.keys()) + list(col_ind_map.keys()) if c in cols_presentes]

        chunks = []
        for chunk in pd.read_csv(stream, sep=sep, encoding=enc, chunksize=50000, usecols=cols_leitura, low_memory=False):
            # Filtro Minas Gerais
            filtro_mg = pd.Series(False, index=chunk.index)
            for c_uf in ("SG_UF", "sg_uf"):
                if c_uf in chunk.columns:
                    filtro_mg |= chunk[c_uf].astype(str).str.upper() == "MG"
            for c_mun in ("CO_MUNICIPIO", "cod_municipio"):
                if c_mun in chunk.columns:
                    filtro_mg |= chunk[c_mun].astype(str).str.startswith("31")
            for c_uf_num in ("CO_UF", "co_uf"):
                if c_uf_num in chunk.columns:
                    filtro_mg |= chunk[c_uf_num].astype(str).str.startswith("31")
            for c_esc in ("CO_ENTIDADE", "cod_escola"):
                if c_esc in chunk.columns:
                    filtro_mg |= chunk[c_esc].astype(str).str.startswith("31")

            sub = chunk[filtro_mg].copy()
            if not sub.empty:
                chunks.append(sub)

        if not chunks:
            raise ValueError(f"Nenhum registro de Minas Gerais (MG) foi encontrado no Censo '{caminho.name}'.")
        df = pd.concat(chunks, ignore_index=True)
    finally:
        if z_ref:
            z_ref.close()
        stream.close()

    mapa_renomear = {c: col_id_map[c] for c in col_id_map if c in df.columns}
    mapa_renomear.update({c: col_ind_map[c] for c in col_ind_map if c in df.columns})
    df = df.rename(columns=mapa_renomear)

    if "ano" not in df.columns or df["ano"].isna().all():
        if ano_base is None:
            raise ValueError("Não consegui descobrir o ano do Censo; informe o ano.")
        df["ano"] = ano_base
    df["ano"] = pd.to_numeric(df["ano"], errors="coerce").fillna(ano_base or 0).astype(int)

    df["cod_escola"] = df["cod_escola"].map(utils.limpar_codigo)
    df["cod_municipio"] = df["cod_municipio"].map(utils.limpar_codigo)
    df = utils.padronizar_textos(df)
    df = utils.marcar_recortes(df)

    indicadores_cols = [c for c in df.columns if c.startswith(("in_", "qt_"))]
    for c in indicadores_cols:
        df[c] = pd.to_numeric(df[c], errors="coerce")

    cols_ordem = ["ano", "cod_municipio", "nome_municipio", "cod_escola", "nome_escola",
                  "localizacao", "dependencia", "is_escola", "is_nova_lima"] + [c for c in indicadores_cols if c not in ("sg_uf", "co_uf")]
    cols_finais = list(dict.fromkeys(c for c in cols_ordem if c in df.columns))
    df = df.loc[:, ~df.columns.duplicated()].copy()
    df = df[cols_finais].copy()

    n_escola = int(df["is_escola"].sum())
    log.append(f"  {caminho.name}: {len(df)} linhas MG, escola: {n_escola}, indicadores: {len(indicadores_cols)}")

    if validar:
        try:
            from src.processing.schemas import validar as _validar
            df = _validar("censo", df)
        except ImportError:
            log.append("  ! pandera não instalado: validação pulada")
    return df


# Colunas esperadas / utilizadas da base do SAEB (TS_ESCOLA e bases consolidadas)
COLUNAS_ESPERADAS_SAEB = [
    # Identificação da escola e localidade
    "ID_SAEB", "ID_UF", "ID_MUNICIPIO", "ID_ESCOLA", "ID_LOCALIZACAO",
    # Proficiências e participação do 5º ano (etapa da E.M. David Finlay)
    "MEDIA_5EF_LP", "MEDIA_5EF_MT", "TAXA_PARTICIPACAO_5EF",
    # Nomenclaturas alternativas de bases consolidadas
    "PROFICIENCIA_LP_SAEB", "PROFICIENCIA_MT_SAEB",
]


def tratar_saeb(caminho: str | Path, ano: int | None = None, validar: bool = True,
                relatorio: list[str] | None = None) -> pd.DataFrame:
    """Trata a base de proficiência e participação do SAEB em nível escola para MG."""
    caminho = Path(caminho)
    log = relatorio if relatorio is not None else []

    stream, sep, enc, z_ref = _abrir_csv_ou_zip(caminho)
    try:
        chunks = []
        for chunk in pd.read_csv(stream, sep=sep, encoding=enc, chunksize=50000, low_memory=False):
            # Normaliza nomes de colunas do chunk
            chunk.columns = [c.strip() for c in chunk.columns]
            chunk_upper = {c.upper(): c for c in chunk.columns}

            filtro_mg = pd.Series(False, index=chunk.index)
            col_uf = next((chunk_upper[k] for k in ("ID_UF", "SG_UF", "CO_UF") if k in chunk_upper), None)
            col_mun_raw = next((chunk_upper[k] for k in ("ID_MUNICIPIO", "CO_MUNICIPIO", "COD_MUNICIPIO") if k in chunk_upper), None)
            col_esc_raw = next((chunk_upper[k] for k in ("ID_ESCOLA", "CO_ENTIDADE", "COD_ESCOLA") if k in chunk_upper), None)

            if col_uf:
                filtro_mg |= chunk[col_uf].astype(str).str.strip().str.upper().isin(["31", "MG"])
            elif col_mun_raw:
                filtro_mg |= chunk[col_mun_raw].astype(str).str.startswith("31")
            elif col_esc_raw:
                filtro_mg |= chunk[col_esc_raw].astype(str).str.startswith("31")
            else:
                filtro_mg = pd.Series(True, index=chunk.index)

            sub = chunk[filtro_mg].copy()
            if not sub.empty:
                chunks.append(sub)

        if not chunks:
            raise ValueError(f"Nenhum registro de Minas Gerais (MG) foi encontrado no SAEB '{caminho.name}'.")
        df = pd.concat(chunks, ignore_index=True)
    finally:
        if z_ref:
            z_ref.close()
        stream.close()

    # Normaliza nomes de colunas
    df.columns = [c.strip() for c in df.columns]
    cols_map_case = {c.upper(): c for c in df.columns}

    # Validação prévia de colunas esperadas do SAEB (case-insensitive)
    colunas_saeb_presentes = [c for c in COLUNAS_ESPERADAS_SAEB if c.upper() in cols_map_case]
    if not colunas_saeb_presentes:
        raise ValueError(
            f"O arquivo '{caminho.name}' não possui nenhuma das colunas esperadas do SAEB. "
            f"Colunas esperadas incluem: {', '.join(COLUNAS_ESPERADAS_SAEB[:6])}..."
        )

    ano_saeb = None
    if "ID_SAEB" in cols_map_case:
        ano_saeb = pd.to_numeric(df[cols_map_case["ID_SAEB"]], errors="coerce").dropna().iloc[0]
    elif "NU_ANO_SAEB" in cols_map_case:
        ano_saeb = pd.to_numeric(df[cols_map_case["NU_ANO_SAEB"]], errors="coerce").dropna().iloc[0]
    ano_final = ano or (int(ano_saeb) if ano_saeb else None) or ano_do_nome(caminho) or 2023
    df["ano"] = int(ano_final)

    col_esc_nome = next((c for c in ("ID_ESCOLA", "CO_ENTIDADE", "COD_ESCOLA", "cod_escola") if c.upper() in cols_map_case), None)
    if col_esc_nome:
        df["cod_escola"] = df[cols_map_case[col_esc_nome.upper()]].astype(str).map(utils.limpar_codigo)
    elif "cod_escola" not in df.columns:
        raise ValueError("Coluna de identificação da escola ('ID_ESCOLA' ou 'CO_ENTIDADE') não encontrada.")

    col_mun_nome = next((c for c in ("ID_MUNICIPIO", "CO_MUNICIPIO", "COD_MUNICIPIO", "cod_municipio") if c.upper() in cols_map_case), None)
    if col_mun_nome:
        df["cod_municipio"] = df[cols_map_case[col_mun_nome.upper()]].astype(str).map(utils.limpar_codigo)
    else:
        # Recupera cod_municipio pelo cadastro de escolas de MG do projeto se não vier no arquivo
        df["cod_municipio"] = ""
        caminho_ref_escolas = PASTA_PROCESSED / PASTA_ESCOLAS / "ideb.parquet"
        if caminho_ref_escolas.exists():
            try:
                ref = pd.read_parquet(
                    caminho_ref_escolas,
                    columns=["cod_escola", "cod_municipio", "nome_municipio", "nome_escola"]
                ).drop_duplicates(subset=["cod_escola"])
                mapa_mun = dict(zip(ref["cod_escola"], ref["cod_municipio"]))
                mapa_nome_mun = dict(zip(ref["cod_escola"], ref["nome_municipio"]))
                mapa_nome_esc = dict(zip(ref["cod_escola"], ref["nome_escola"]))
                df["cod_municipio"] = df["cod_escola"].map(mapa_mun).fillna("")
                df["nome_municipio"] = df["cod_escola"].map(mapa_nome_mun)
                df["nome_escola"] = df["cod_escola"].map(mapa_nome_esc)
            except Exception:
                pass

    if "nome_escola" not in df.columns or df["nome_escola"].isna().all():
        df["nome_escola"] = "Escola " + df["cod_escola"]
    else:
        df["nome_escola"] = df["nome_escola"].fillna("Escola " + df["cod_escola"])

    if "nome_municipio" not in df.columns or df["nome_municipio"].isna().all():
        df["nome_municipio"] = "Município " + df["cod_municipio"].replace("", "Desconhecido")
    else:
        df["nome_municipio"] = df["nome_municipio"].fillna("Município " + df["cod_municipio"])

    if "dependencia" not in df.columns:
        df["dependencia"] = "Municipal"

    if "ID_LOCALIZACAO" in cols_map_case:
        df["localizacao"] = df[cols_map_case["ID_LOCALIZACAO"]].astype(str).str.strip().map({"1": "Urbana", "2": "Rural"}).fillna("Urbana")
    elif "TP_LOCALIZACAO" in cols_map_case:
        df["localizacao"] = df[cols_map_case["TP_LOCALIZACAO"]].astype(str).str.strip().map({"1": "Urbana", "2": "Rural"}).fillna("Urbana")
    else:
        df["localizacao"] = "Urbana"

    # Mapeamento da David Finlay e Nova Lima (suporta códigos diretos ou anonimizados pós-LGPD)
    is_finlay = (df["cod_escola"] == utils.COD_ESCOLA) | (df["cod_escola"] == "61431455")
    is_nl = (df["cod_municipio"] == utils.COD_MUNICIPIO) | (df["cod_municipio"] == "6324933")

    df.loc[is_nl, "cod_municipio"] = utils.COD_MUNICIPIO
    df.loc[is_nl, "nome_municipio"] = "Nova Lima"

    df.loc[is_finlay, "cod_escola"] = utils.COD_ESCOLA
    df.loc[is_finlay, "nome_escola"] = config.NOME_ESCOLA
    df.loc[is_finlay, "cod_municipio"] = utils.COD_MUNICIPIO
    df.loc[is_finlay, "nome_municipio"] = "Nova Lima"
    df.loc[is_finlay, "dependencia"] = "Municipal"
    df.loc[is_finlay, "localizacao"] = "Urbana"

    df = utils.marcar_recortes(df)

    saeb_map = {
        "MEDIA_5EF_LP": "saeb_nota_lp_5ano",
        "PROFICIENCIA_LP_SAEB": "saeb_nota_lp_5ano",
        "MEDIA_5EF_MT": "saeb_nota_mt_5ano",
        "PROFICIENCIA_MT_SAEB": "saeb_nota_mt_5ano",
        "TAXA_PARTICIPACAO_5EF": "saeb_taxa_participacao_5ano",
    }

    for orig, dest in saeb_map.items():
        if orig.upper() in cols_map_case:
            df[dest] = utils.para_numero(df[cols_map_case[orig.upper()]])

    cols_base = ["ano", "cod_municipio", "nome_municipio", "cod_escola", "nome_escola",
                 "localizacao", "dependencia", "is_escola", "is_nova_lima"]
    ind_cols = list(dict.fromkeys(c for c in saeb_map.values() if c in df.columns))
    cols_finais = [c for c in cols_base + ind_cols if c in df.columns]

    df = df.loc[:, ~df.columns.duplicated()].copy()
    df = df[cols_finais].copy()
    df = utils.padronizar_textos(df)

    n_escola = int(df["is_escola"].sum())
    log.append(f"  {caminho.name}: {len(df)} linhas MG, escola: {n_escola}, indicadores: {len(ind_cols)}")

    if validar:
        try:
            from src.processing.schemas import validar as _validar
            df = _validar("saeb", df)
        except ImportError:
            log.append("  ! pandera não instalado: validação pulada")
    return df

    cols_base = ["ano", "cod_municipio", "nome_municipio", "cod_escola", "nome_escola",
                 "localizacao", "dependencia", "is_escola", "is_nova_lima"]
    ind_cols = list(dict.fromkeys(c for c in saeb_map.values() if c in df.columns))
    cols_finais = [c for c in cols_base + ind_cols if c in df.columns]

    df = df.loc[:, ~df.columns.duplicated()].copy()
    df = df[cols_finais].copy()
    df = utils.padronizar_textos(df)

    n_escola = int(df["is_escola"].sum())
    log.append(f"  {caminho.name}: {len(df)} linhas MG, escola: {n_escola}, indicadores: {len(ind_cols)}")

    if validar:
        try:
            from src.processing.schemas import validar as _validar
            df = _validar("saeb", df)
        except ImportError:
            log.append("  ! pandera não instalado: validação pulada")
    return df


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

    if tipo == "censo":
        return tratar_censo(caminho, ano=ano, validar=validar, relatorio=log)
    if tipo == "saeb":
        return tratar_saeb(caminho, ano=ano, validar=validar, relatorio=log)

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
    if "censo" in partes or "ed basica" in partes:
        return "censo"
    if "saeb" in partes or "ts escola" in partes:
        return "saeb"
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
