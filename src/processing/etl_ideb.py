"""
Tratamento das bases do INEP em nível escola: IDEB, Taxa de Rendimento, TDI, HAD, ATU e INSE.

Saídas (por tipo de base):

- data/processed/<tipo>.parquet: formato longo combinado pelo grupo, lido pelo dashboard:
      ano | nivel | etapa | indicador | valor | fonte
  nivel: "escola" (a escola analisada; padrão: E.M. David Finlay), "municipio" (o município dela,
  padrão Nova Lima) e "estado" (o estado dela, padrão MG). A escola é escolhida na página
  "Atualizar dados" (src/escola_alvo.py); ao trocar, regenerar_longos() refaz estes arquivos.
  Município e estado são a MÉDIA SIMPLES DAS ESCOLAS DA REDE MUNICIPAL (decisão do grupo:
  comparar a escola com a mesma rede). Não é o número oficial do INEP para o município/UF, que
  pondera pelas matrículas; a coluna fonte diz quantas escolas entraram em cada média.
  etapa: "fundamental" (total do EF), "anos_iniciais", "anos_finais", "5_ano" ou "todas" (INSE).
- data/processed/escolas/<tipo>.parquet: tabela larga com todas as escolas do estado (uma linha por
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

from src import config, escola_alvo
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
           "_5ano": "5_ano", "_ensino_medio": "ensino_medio"}
# etapa das colunas sem sufixo: o INSE e o Censo são da escola toda. O IDEB tem um arquivo por etapa
# (anos iniciais, anos finais, ensino médio): a etapa fica na coluna etapa_ideb da tabela de escolas.
_ETAPA_PADRAO = {"ideb": "anos_iniciais", "inse": "todas", "censo": "todas", "saeb": "5_ano"}
ETAPAS_IDEB = {"anos_iniciais": "Anos iniciais (1º ao 5º ano)", "anos_finais": "Anos finais (6º ao 9º ano)",
               "ensino_medio": "Ensino médio"}
# rótulos para o dashboard
ROTULOS_NIVEL = {"escola": config.NOME_ESCOLA, "municipio": "Nova Lima (rede municipal)",
                 "estado": "Minas Gerais (rede municipal)"}
ROTULOS_ETAPA = {"fundamental": "Ensino Fundamental (total)", "anos_iniciais": "Anos iniciais (1º ao 5º ano)",
                 "anos_finais": "Anos finais (6º ao 9º ano)", "5_ano": "5º ano", "ensino_medio": "Ensino médio",
                 "todas": "Escola (todas as etapas)"}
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
        "sg_uf", "co_uf", "cod_uf", "is_escola", "is_municipio", "is_nova_lima", "etapa_ideb",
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
    """Trata a base de microdados do Censo Escolar em nível escola para o estado da escola analisada."""
    caminho = Path(caminho)
    log = relatorio if relatorio is not None else []
    ano_base = ano or ano_do_nome(caminho)
    alvo = escola_alvo.atual()
    sigla, prefixo = alvo.uf, alvo.cod_uf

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
            # Filtro do estado da escola analisada
            filtro_uf = pd.Series(False, index=chunk.index)
            for c_uf in ("SG_UF", "sg_uf"):
                if c_uf in chunk.columns:
                    filtro_uf |= chunk[c_uf].astype(str).str.upper() == sigla
            for c_mun in ("CO_MUNICIPIO", "cod_municipio"):
                if c_mun in chunk.columns:
                    filtro_uf |= chunk[c_mun].astype(str).str.startswith(prefixo)
            for c_uf_num in ("CO_UF", "co_uf"):
                if c_uf_num in chunk.columns:
                    filtro_uf |= chunk[c_uf_num].astype(str).str.startswith(prefixo)
            for c_esc in ("CO_ENTIDADE", "cod_escola"):
                if c_esc in chunk.columns:
                    filtro_uf |= chunk[c_esc].astype(str).str.startswith(prefixo)

            sub = chunk[filtro_uf].copy()
            if not sub.empty:
                chunks.append(sub)

        if not chunks:
            raise ValueError(f"Nenhum registro de {alvo.nome_uf} ({sigla}) foi encontrado no Censo '{caminho.name}'.")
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
                  "localizacao", "dependencia", "is_escola", "is_municipio"] + [c for c in indicadores_cols if c not in ("sg_uf", "co_uf")]
    cols_finais = list(dict.fromkeys(c for c in cols_ordem if c in df.columns))
    df = df.loc[:, ~df.columns.duplicated()].copy()
    df = df[cols_finais].copy()

    n_escola = int(df["is_escola"].sum())
    log.append(f"  {caminho.name}: {len(df)} linhas {sigla}, escola: {n_escola}, indicadores: {len(indicadores_cols)}")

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
    """Trata a base de proficiência e participação do SAEB em nível escola para o estado da escola analisada."""
    caminho = Path(caminho)
    log = relatorio if relatorio is not None else []
    alvo = escola_alvo.atual()
    sigla, prefixo = alvo.uf, alvo.cod_uf

    stream, sep, enc, z_ref = _abrir_csv_ou_zip(caminho)
    try:
        chunks = []
        for chunk in pd.read_csv(stream, sep=sep, encoding=enc, chunksize=50000, low_memory=False):
            # Normaliza nomes de colunas do chunk
            chunk.columns = [c.strip() for c in chunk.columns]
            chunk_upper = {c.upper(): c for c in chunk.columns}

            filtro_uf = pd.Series(False, index=chunk.index)
            col_uf = next((chunk_upper[k] for k in ("ID_UF", "SG_UF", "CO_UF") if k in chunk_upper), None)
            col_mun_raw = next((chunk_upper[k] for k in ("ID_MUNICIPIO", "CO_MUNICIPIO", "COD_MUNICIPIO") if k in chunk_upper), None)
            col_esc_raw = next((chunk_upper[k] for k in ("ID_ESCOLA", "CO_ENTIDADE", "COD_ESCOLA") if k in chunk_upper), None)

            if col_uf:
                filtro_uf |= chunk[col_uf].astype(str).str.strip().str.upper().isin([prefixo, sigla])
            elif col_mun_raw:
                filtro_uf |= chunk[col_mun_raw].astype(str).str.startswith(prefixo)
            elif col_esc_raw:
                filtro_uf |= chunk[col_esc_raw].astype(str).str.startswith(prefixo)
            else:
                filtro_uf = pd.Series(True, index=chunk.index)

            sub = chunk[filtro_uf].copy()
            if not sub.empty:
                chunks.append(sub)

        if not chunks:
            raise ValueError(f"Nenhum registro de {alvo.nome_uf} ({sigla}) foi encontrado no SAEB '{caminho.name}'.")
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

    # UF de cada linha: os códigos de município/escola podem vir anonimizados, então guarda a UF à parte
    col_uf_nome = next((c for c in ("ID_UF", "CO_UF", "SG_UF") if c in cols_map_case), None)
    if col_uf_nome:
        siglas = {s: cod for s, (cod, _) in config.UFS.items()}
        df["cod_uf"] = (df[cols_map_case[col_uf_nome]].map(utils.limpar_codigo).str.upper()
                        .map(lambda v: siglas.get(v, v)))
    else:
        df["cod_uf"] = prefixo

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

    # Mapeamento da David Finlay e Nova Lima (suporta códigos diretos ou anonimizados pós-LGPD).
    # Vale só para a escola padrão do projeto: os códigos anonimizados abaixo foram conferidos para ela.
    is_finlay = (df["cod_escola"] == utils.COD_ESCOLA) | (df["cod_escola"] == "61431455")
    is_nl = (df["cod_municipio"] == utils.COD_MUNICIPIO) | (df["cod_municipio"] == "6324933")

    df.loc[is_nl, "cod_municipio"] = utils.COD_MUNICIPIO
    df.loc[is_nl, "nome_municipio"] = config.NOME_MUNICIPIO

    df.loc[is_finlay, "cod_escola"] = utils.COD_ESCOLA
    df.loc[is_finlay, "nome_escola"] = config.NOME_ESCOLA
    df.loc[is_finlay, "cod_municipio"] = utils.COD_MUNICIPIO
    df.loc[is_finlay, "nome_municipio"] = config.NOME_MUNICIPIO
    df.loc[is_finlay, "dependencia"] = "Municipal"
    df.loc[is_finlay, "localizacao"] = "Urbana"

    df = utils.marcar_recortes(df, alvo)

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

    cols_base = ["ano", "cod_uf", "cod_municipio", "nome_municipio", "cod_escola", "nome_escola",
                 "localizacao", "dependencia", "is_escola", "is_municipio"]
    ind_cols = list(dict.fromkeys(c for c in saeb_map.values() if c in df.columns))
    cols_finais = [c for c in cols_base + ind_cols if c in df.columns]

    df = df.loc[:, ~df.columns.duplicated()].copy()
    df = df[cols_finais].copy()
    df = utils.padronizar_textos(df)

    n_escola = int(df["is_escola"].sum())
    log.append(f"  {caminho.name}: {len(df)} linhas {sigla}, escola: {n_escola}, indicadores: {len(ind_cols)}")

    if validar:
        try:
            from src.processing.schemas import validar as _validar
            df = _validar("saeb", df)
        except ImportError:
            log.append("  ! pandera não instalado: validação pulada")
    return df

    cols_base = ["ano", "cod_municipio", "nome_municipio", "cod_escola", "nome_escola",
                 "localizacao", "dependencia", "is_escola", "is_municipio"]
    ind_cols = list(dict.fromkeys(c for c in saeb_map.values() if c in df.columns))
    cols_finais = [c for c in cols_base + ind_cols if c in df.columns]

    df = df.loc[:, ~df.columns.duplicated()].copy()
    df = df[cols_finais].copy()
    df = utils.padronizar_textos(df)

    n_escola = int(df["is_escola"].sum())
    log.append(f"  {caminho.name}: {len(df)} linhas {sigla}, escola: {n_escola}, indicadores: {len(ind_cols)}")

    if validar:
        try:
            from src.processing.schemas import validar as _validar
            df = _validar("saeb", df)
        except ImportError:
            log.append("  ! pandera não instalado: validação pulada")
    return df


def detectar_etapa_ideb(caminho: Path, bruto: pd.DataFrame | None = None) -> str | None:
    """
    Etapa do arquivo do IDEB (o INEP publica um arquivo por etapa), pelo nome do arquivo, da aba,
    pelo título ou pelas colunas de aprovação ('1º ao 5º ano', '6º ao 9º ano', '1ª série'...).
    Devolve 'anos_iniciais', 'anos_finais', 'ensino_medio' ou None (não deu para saber).
    """
    nomes = utils.normalizar(" ".join([caminho.stem.replace("_", " "),
                                       (bruto.attrs.get("aba", "") if bruto is not None else "").replace("_", " ")]))
    titulo = utils.normalizar(bruto.attrs.get("titulo", "") if bruto is not None else "")
    texto = f"{nomes} {titulo}"
    # siglas (EM, AF, AI) só no nome do arquivo/aba: no título "em" é preposição
    if re.search(r"ensino medio|\bmedio\b", texto) or re.search(r"\bem\b", nomes):
        return "ensino_medio"
    if re.search(r"anos finais|\bfinais\b", texto) or re.search(r"\baf\b", nomes):
        return "anos_finais"
    if re.search(r"anos iniciais|\biniciais\b", texto) or re.search(r"\bai\b", nomes):
        return "anos_iniciais"
    if bruto is not None:  # pelas colunas de aprovação
        cols = utils.normalizar(" ".join(str(c) for c in bruto.columns))
        if re.search(r"\b1 ao 5 ano\b|\b1 a 4 serie\b", cols):
            return "anos_iniciais"
        if re.search(r"\b6 ao 9 ano\b|\b5 a 8 serie\b", cols):
            return "anos_finais"
        if re.search(r"\b1 serie\b|\b3 serie\b|ensino medio", cols):
            return "ensino_medio"
    return None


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
                relatorio: list[str] | None = None, etapa_ideb: str | None = None) -> pd.DataFrame:
    """Lê, renomeia pelo dicionário, converte tipos, marca os recortes e valida. Devolve o DataFrame final.

    etapa_ideb (só IDEB): 'anos_iniciais', 'anos_finais' ou 'ensino_medio'. Se não for informada, é
    descoberta pelo arquivo; se for informada e o arquivo mostrar outra etapa, o envio é recusado.
    """
    if tipo not in TIPOS:
        raise ValueError(f"Tipo desconhecido: {tipo}. Use um de {TIPOS}.")
    caminho = Path(caminho)
    log = relatorio if relatorio is not None else []

    if tipo == "censo":
        return tratar_censo(caminho, ano=ano, validar=validar, relatorio=log)
    if tipo == "saeb":
        return tratar_saeb(caminho, ano=ano, validar=validar, relatorio=log)

    alvo = escola_alvo.atual()
    bruto = utils.ler_arquivo(caminho, apenas_uf=True, cod_uf=alvo.cod_uf)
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
        detectada = detectar_etapa_ideb(caminho, bruto)
        if etapa_ideb and etapa_ideb not in ETAPAS_IDEB:
            raise ValueError(f"Etapa do IDEB desconhecida: {etapa_ideb}. Use uma de {list(ETAPAS_IDEB)}.")
        if etapa_ideb and detectada and detectada != etapa_ideb:
            raise ValueError(f"O arquivo parece ser do IDEB de '{ETAPAS_IDEB[detectada]}', mas foi escolhida a "
                             f"etapa '{ETAPAS_IDEB[etapa_ideb]}'. Confira a etapa escolhida.")
        etapa = etapa_ideb or detectada or "anos_iniciais"
        df = _ideb_largo_para_longo(df)
        df["etapa_ideb"] = etapa
        log.append(f"  etapa do IDEB: {ETAPAS_IDEB[etapa]}")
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
    df = utils.marcar_recortes(df, alvo)

    n_escola = int(df["is_escola"].sum())
    log.append(f"  {caminho.name}: {len(df)} linhas {alvo.uf}, escola: {n_escola}, colunas usadas: {len(mapa)}, "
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


def formato_longo(df: pd.DataFrame, tipo: str, arquivo: str = "", validar: bool = True,
                  alvo: escola_alvo.EscolaAlvo | None = None) -> pd.DataFrame:
    """
    Da tabela larga (todas as escolas do estado) para o formato longo do grupo:
    ano | nivel | etapa | indicador | valor | fonte, com nivel = escola, municipio e estado.
    Município e estado: média simples das escolas da rede municipal que têm o indicador.
    As marcações são refeitas para a escola analisada (alvo; padrão: a escolhida no painel).
    """
    alvo = alvo or escola_alvo.atual()
    if tipo == "ideb" and "etapa_ideb" in df.columns and df["etapa_ideb"].nunique(dropna=False) > 1:
        partes = [formato_longo(sub, tipo, arquivo, validar, alvo)
                  for _, sub in df.groupby(df["etapa_ideb"].fillna("anos_iniciais"))]
        return pd.concat(partes, ignore_index=True).sort_values(["ano", "indicador", "etapa", "nivel"]) \
            .reset_index(drop=True)
    etapa_fixa = None
    if tipo == "ideb":
        etapa_fixa = (df["etapa_ideb"].dropna().iloc[0] if "etapa_ideb" in df.columns and df["etapa_ideb"].notna().any()
                      else "anos_iniciais")
    df = utils.marcar_recortes(df, alvo)
    valores =[c for c in _numericas(df) if c not in ("edicao", "inse_escala") and not c.startswith("is_")]
    rede = df["dependencia"].eq(REDE_COMPARACAO) if "dependencia" in df.columns else pd.Series(True, index=df.index)
    uf = utils.uf_das_linhas(df)
    do_estado = uf.isna() | (uf == alvo.cod_uf)  # NaN = código anonimizado (SAEB), já filtrado pelo estado
    recortes = {"escola": df["is_escola"], "municipio": df["is_municipio"] & rede, "estado": rede & do_estado}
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
    out["etapa"] = etapa_fixa if etapa_fixa else pares.str[1]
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
                   pasta_saida: str | Path = PASTA_PROCESSED, etapa_ideb: str | None = None) -> pd.DataFrame:
    """
    Trata um arquivo e atualiza os dois Parquet do tipo (troca só os anos que vieram no arquivo):
    data/processed/<tipo>.parquet (formato longo) e data/processed/escolas/<tipo>.parquet (largo).
    No IDEB a troca é por ano e etapa (anos iniciais, anos finais, ensino médio).
    Devolve o DataFrame longo.
    """
    caminho = Path(caminho)
    escolas = tratar_base(tipo, caminho, ano, etapa_ideb=etapa_ideb)
    longo = formato_longo(escolas, tipo, caminho.name)
    etapa_reg = (escolas["etapa_ideb"].iloc[0] if tipo == "ideb" and len(escolas) else None)
    anos_antes = set(anos_carregados(tipo, etapa_reg, pasta_saida))
    utils.salvar_parquet(escolas, Path(pasta_saida) / PASTA_ESCOLAS / f"{tipo}.parquet")
    utils.salvar_parquet(longo, Path(pasta_saida) / f"{tipo}.parquet")
    registrar_envio(tipo, etapa_reg, escolas["ano"].astype(int).unique().tolist(), anos_antes, pasta_saida)
    return longo


# --- Versões de cada base e ano ------------------------------------------------------------
# data/processed/versoes_bases.json: {"rendimento|todas|2019": 2, "ideb|anos_finais|2023": 1, ...}
# = quantas vezes os dados daquele ano foram carregados. Ano sem registro = 1 (primeira versão).
ARQUIVO_VERSOES = "versoes_bases.json"


def _chave_versao(tipo: str, etapa: str | None, ano: int) -> str:
    return f"{tipo}|{etapa or 'todas'}|{int(ano)}"


def ler_versoes(pasta: str | Path = PASTA_PROCESSED) -> dict[str, int]:
    import json
    arq = Path(pasta) / ARQUIVO_VERSOES
    try:
        return {k: int(v) for k, v in json.loads(arq.read_text(encoding="utf-8")).items()}
    except (OSError, ValueError, AttributeError):
        return {}


def _gravar_versoes(versoes: dict[str, int], pasta: str | Path) -> None:
    import json
    arq = Path(pasta) / ARQUIVO_VERSOES
    arq.parent.mkdir(parents=True, exist_ok=True)
    arq.write_text(json.dumps(dict(sorted(versoes.items())), ensure_ascii=False, indent=1), encoding="utf-8")


def versao(tipo: str, etapa: str | None, ano: int, pasta: str | Path = PASTA_PROCESSED,
           versoes: dict[str, int] | None = None) -> int:
    """Versão dos dados de uma base e ano: 1 = primeira versão (nunca substituída)."""
    versoes = ler_versoes(pasta) if versoes is None else versoes
    return versoes.get(_chave_versao(tipo, etapa, ano), 1)


def anos_carregados(tipo: str, etapa: str | None = None, pasta: str | Path = PASTA_PROCESSED) -> list[int]:
    """Anos que já estão na tabela de escolas da base (no IDEB, só os da etapa)."""
    arq = Path(pasta) / PASTA_ESCOLAS / f"{tipo}.parquet"
    if not arq.exists():
        return []
    import pyarrow.parquet as pq
    cols = [c for c in ("ano", "etapa_ideb") if c in pq.read_schema(arq).names]
    d = pd.read_parquet(arq, columns=cols)
    if tipo == "ideb" and etapa:
        d = d[_etapa_das_linhas(d) == etapa]
    return sorted(d["ano"].astype(int).unique().tolist())


def registrar_envio(tipo: str, etapa: str | None, anos_novos, anos_antes, pasta: str | Path = PASTA_PROCESSED) -> None:
    """Ano que já existia ganha uma versão a mais (foi substituído); ano novo começa na versão 1."""
    versoes = ler_versoes(pasta)
    for a in anos_novos:
        chave = _chave_versao(tipo, etapa, a)
        versoes[chave] = versoes.get(chave, 1) + 1 if int(a) in anos_antes else 1
    _gravar_versoes(versoes, pasta)


# --- Troca da escola analisada ---------------------------------------------------------
def _manter_arquivo_na_fonte(longo: pd.DataFrame, anterior: Path, tipo: str) -> pd.DataFrame:
    """Recoloca na coluna fonte o nome do arquivo de cada ano, lido do Parquet anterior
    ('INEP - IDEB (divulgação) (IDEB 2005-2025.xlsx)'), já que a tabela de escolas não o guarda."""
    if not anterior.exists() or longo.empty:
        return longo
    base = f"INEP - {config.TIPOS_BASE[tipo]}"
    padrao = re.compile(re.escape(base) + r" \((.+?)\)(?: - |$)")
    antigo = pd.read_parquet(anterior, columns=["ano", "etapa", "fonte"])
    arquivos: dict[tuple[int, str], str] = {}  # (ano, etapa) -> arquivo: o IDEB tem um arquivo por etapa
    for ano, etapa, fonte in zip(antigo["ano"], antigo["etapa"], antigo["fonte"]):
        m = padrao.match(str(fonte))
        if m:
            arquivos.setdefault((int(ano), etapa), m.group(1))
    if not arquivos:
        return longo
    longo = longo.copy()
    arq = pd.Series([arquivos.get((int(a), e)) for a, e in zip(longo["ano"], longo["etapa"])], index=longo.index)
    tem = arq.notna() & longo["fonte"].str.startswith(base)
    longo.loc[tem, "fonte"] = base + " (" + arq[tem] + ")" + longo.loc[tem, "fonte"].str[len(base):]
    return longo


def regenerar_longos(pasta: str | Path = PASTA_PROCESSED,
                     alvo: escola_alvo.EscolaAlvo | None = None,
                     tipos: tuple[str, ...] | list[str] = TIPOS) -> dict[str, int]:
    """
    Refaz data/processed/<tipo>.parquet (escola x município x estado) para a escola analisada,
    a partir das tabelas de todas as escolas em data/processed/escolas/. Não precisa das bases
    brutas. Devolve {tipo: nº de anos com dado da escola} (0 = a escola não aparece naquela base).
    """
    alvo = alvo or escola_alvo.atual()
    pasta = Path(pasta)
    resumo: dict[str, int] = {}
    for tipo in tipos:
        arq_escolas = pasta / PASTA_ESCOLAS / f"{tipo}.parquet"
        if not arq_escolas.exists():
            (pasta / f"{tipo}.parquet").unlink(missing_ok=True)  # sem escolas, sem comparativo
            continue
        escolas = pd.read_parquet(arq_escolas)
        if escolas.empty:
            (pasta / f"{tipo}.parquet").unlink(missing_ok=True)
            continue
        longo = formato_longo(escolas, tipo, alvo=alvo)
        destino = pasta / f"{tipo}.parquet"
        longo = _manter_arquivo_na_fonte(longo, destino, tipo)
        destino.unlink(missing_ok=True)  # arquivo novo: não mistura com a escola anterior
        utils.salvar_parquet(longo, destino)
        resumo[tipo] = int(longo.loc[longo["nivel"] == "escola", "ano"].nunique())
    return resumo


# --- Bases no sistema: inventário e remoção ----------------------------------------------
def pasta_bruta(tipo: str, ano: int | str, etapa_ideb: str | None = None, uf: str | None = None,
                raiz: str | Path = PASTA_RAW) -> Path:
    """Onde fica o arquivo bruto enviado: data/raw/<tipo>/<ano>/ (MG) ou data/raw/<UF>/<tipo>/<ano>/.
    IDEB dos anos finais e do ensino médio: <tipo> = ideb_anos_finais / ideb_ensino_medio."""
    base = Path(raiz) if not uf or uf == config.SIGLA_UF else Path(raiz) / uf
    nome = tipo if tipo != "ideb" or not etapa_ideb or etapa_ideb == "anos_iniciais" else f"ideb_{etapa_ideb}"
    return base / nome / str(ano)


def arquivos_brutos(tipo: str, etapa_ideb: str | None = None, anos=None,
                    raiz: str | Path = PASTA_RAW) -> list[Path]:
    """Arquivos enviados de uma base (de todos os estados). anos=None: todos os anos."""
    raiz = Path(raiz)
    if not raiz.exists():
        return []
    nome = pasta_bruta(tipo, 0, etapa_ideb).parent.name
    bases = [raiz / nome] + [raiz / uf / nome for uf in config.UFS if (raiz / uf / nome).exists()]
    saida = []
    for b in bases:
        for pasta_ano in (b.glob("*") if b.exists() else []):
            if pasta_ano.is_dir() and (anos is None or pasta_ano.name in {str(a) for a in anos}):
                saida += [p for p in pasta_ano.iterdir() if p.is_file() and not p.name.endswith(".bak")]
    return sorted(saida)


def _etapa_das_linhas(df: pd.DataFrame) -> pd.Series:
    if "etapa_ideb" in df.columns:
        return df["etapa_ideb"].fillna("anos_iniciais")
    return pd.Series("anos_iniciais", index=df.index)


def inventario_bases(pasta: str | Path = PASTA_PROCESSED, raiz_raw: str | Path = PASTA_RAW,
                     alvo: escola_alvo.EscolaAlvo | None = None) -> pd.DataFrame:
    """
    Uma linha por base carregada (no IDEB, uma por etapa): tipo, etapa_ideb, anos, n_escolas,
    anos_escola (anos com dado da escola analisada), arquivos (enviados), anos_enviados (anos que têm
    arquivo enviado pela página), anos_primeira_versao (anos adicionados uma vez e nunca substituídos),
    atualizado_em.
    """
    alvo = alvo or escola_alvo.atual()
    versoes = ler_versoes(pasta)
    pasta = Path(pasta) / PASTA_ESCOLAS
    linhas = []
    for tipo in TIPOS:
        arq = pasta / f"{tipo}.parquet"
        if not arq.exists():
            continue
        import pyarrow.parquet as pq
        cols = [c for c in ("ano", "cod_escola", "etapa_ideb") if c in pq.read_schema(arq).names]
        d = pd.read_parquet(arq, columns=cols)
        if d.empty:
            continue
        d["cod_escola"] = d["cod_escola"].astype(str)
        grupos = d.groupby(_etapa_das_linhas(d)) if tipo == "ideb" else [(None, d)]
        for etapa, sub in grupos:
            anos = sorted(sub["ano"].astype(int).unique().tolist())
            anos_escola = sorted(sub.loc[sub["cod_escola"] == alvo.cod_escola, "ano"].astype(int).unique().tolist())
            brutos = arquivos_brutos(tipo, etapa, raiz=raiz_raw)
            if tipo == "ideb":  # o arquivo do IDEB traz a série inteira da etapa
                anos_enviados = list(anos) if brutos else []
            else:
                pastas = {p.parent.name for p in brutos}
                anos_enviados = [a for a in anos if str(a) in pastas]
            linhas.append({
                "tipo": tipo, "etapa_ideb": etapa, "anos": anos, "n_escolas": int(sub["cod_escola"].nunique()),
                "anos_escola": anos_escola, "anos_enviados": anos_enviados,
                "anos_primeira_versao": [a for a in anos if versao(tipo, etapa, a, versoes=versoes) == 1],
                "arquivos": [p.name for p in brutos],
                "atualizado_em": pd.Timestamp(arq.stat().st_mtime, unit="s").tz_localize("UTC")
                .tz_convert("America/Sao_Paulo").strftime("%d/%m/%Y %H:%M"),
            })
    return pd.DataFrame(linhas, columns=["tipo", "etapa_ideb", "anos", "n_escolas", "anos_escola",
                                         "anos_enviados", "anos_primeira_versao", "arquivos", "atualizado_em"])


def remover_dados(tipo: str, anos=None, etapa_ideb: str | None = None,
                  pasta: str | Path = PASTA_PROCESSED, raiz_raw: str | Path = PASTA_RAW,
                  alvo: escola_alvo.EscolaAlvo | None = None) -> dict:
    """
    Remove do sistema os anos escolhidos de uma base (anos=None: todos). No IDEB, só da etapa indicada.
    Apaga as linhas da tabela de escolas, refaz o comparativo do painel e apaga os arquivos enviados
    desses anos (no IDEB, o arquivo da etapa só é apagado quando todos os anos dela saem, porque ele
    traz a série inteira). Devolve {'linhas': n removidas, 'arquivos': [nomes apagados]}.
    """
    if tipo not in TIPOS:
        raise ValueError(f"Tipo desconhecido: {tipo}")
    pasta = Path(pasta)
    arq = pasta / PASTA_ESCOLAS / f"{tipo}.parquet"
    removidas, restantes = 0, None
    if arq.exists():
        d = pd.read_parquet(arq)
        sai = d["ano"].isin(list(anos)) if anos is not None else pd.Series(True, index=d.index)
        if tipo == "ideb" and etapa_ideb:
            sai &= _etapa_das_linhas(d) == etapa_ideb
        removidas = int(sai.sum())
        # registro de versões: os anos removidos voltam a não ter versão (se forem enviados de novo, são a 1ª)
        etapa_reg = (etapa_ideb or "anos_iniciais") if tipo == "ideb" else None
        versoes = ler_versoes(pasta)
        for a in d.loc[sai, "ano"].astype(int).unique():
            versoes.pop(_chave_versao(tipo, etapa_reg, a), None)
        if (pasta / ARQUIVO_VERSOES).exists() or versoes:
            _gravar_versoes(versoes, pasta)
        restantes = d[~sai]
        if restantes.empty:
            arq.unlink()
        else:
            restantes.reset_index(drop=True).to_parquet(arq, index=False)
    regenerar_longos(pasta, alvo, tipos=[tipo])

    # arquivos enviados (brutos)
    if tipo == "ideb":
        sobrou_etapa = restantes is not None and (_etapa_das_linhas(restantes) == (etapa_ideb or "anos_iniciais")).any()
        apagar = [] if sobrou_etapa else arquivos_brutos(tipo, etapa_ideb, raiz=raiz_raw)
    else:
        apagar = arquivos_brutos(tipo, None, anos, raiz=raiz_raw)
    for p in apagar:
        p.unlink(missing_ok=True)
        try:
            p.parent.rmdir()  # pasta do ano vazia
        except OSError:
            pass
    return {"linhas": removidas, "arquivos": [p.name for p in apagar]}


def catalogo_escolas(pasta: str | Path = PASTA_PROCESSED) -> pd.DataFrame:
    """
    Escolas que já estão nas bases tratadas (para escolher estado, cidade e escola).
    Colunas: cod_escola, nome_escola, cod_municipio, nome_municipio, dependencia, cod_uf, tem_ideb.
    Vale o nome mais recente de cada escola.
    """
    pasta = Path(pasta) / PASTA_ESCOLAS
    cols = ["ano", "cod_escola", "nome_escola", "cod_municipio", "nome_municipio", "dependencia"]
    partes = []
    for tipo in ("ideb", "censo", "rendimento", "inse"):
        arq = pasta / f"{tipo}.parquet"
        if arq.exists():
            d = pd.read_parquet(arq, columns=cols)
            d["tem_ideb"] = tipo == "ideb"
            partes.append(d)
    if not partes:
        return pd.DataFrame(columns=cols[1:] + ["cod_uf", "tem_ideb"])
    d = pd.concat(partes, ignore_index=True)
    d["cod_escola"] = d["cod_escola"].map(utils.limpar_codigo)
    d["cod_municipio"] = d["cod_municipio"].map(utils.limpar_codigo)
    d = d[d["cod_escola"].str.fullmatch(r"\d{8}") & d["cod_municipio"].str.fullmatch(r"\d{7}")]
    tem_ideb = d.groupby("cod_escola")["tem_ideb"].any()
    d = d.sort_values("ano").dropna(subset=["nome_escola"]).groupby("cod_escola").last().reset_index()
    d["tem_ideb"] = d["cod_escola"].map(tem_ideb).fillna(False).astype(bool)
    d["cod_uf"] = d["cod_municipio"].str[:2]
    return d[["cod_escola", "nome_escola", "cod_municipio", "nome_municipio", "dependencia", "cod_uf", "tem_ideb"]]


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
    nome = utils.normalizar(caminho.stem.replace("_", " "))
    if nome.startswith("ideb") or nome.startswith("divulgacao") or re.search(r"\bideb\b", partes):
        return "ideb"  # arquivos do INEP: divulgacao_anos_iniciais_escolas_2023.xlsx etc.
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
