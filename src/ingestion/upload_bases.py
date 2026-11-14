"""Página de upload das bases do INEP.

Fluxo esperado:
1. O usuário escolhe o tipo de base e o ano e envia o arquivo do INEP.
2. Se data/raw/<tipo>/<ano>/ já tiver arquivo, avisa e não salva de novo.
3. Se for nova, salva o arquivo bruto nessa pasta, chama o tratamento daquele
   tipo (src/processing) e atualiza o Parquet em data/processed/.

Caso especial - Censo Escolar:
- Devido às restrições de tamanho de upload no Streamlit Community Cloud (limite de 200 MB),
  os arquivos do Censo Escolar devem ser enviados compactados em formato .zip.
- O arquivo CSV contido no .zip é descompactado e filtrado em blocos (chunks) para conter
  apenas as colunas listadas em COLUNAS_ESPERADAS["censo"], economizando espaço em disco e RAM.
"""
from __future__ import annotations

import datetime
import io
from pathlib import Path
import sys
import zipfile

import pandas as pd
import streamlit as st

# Garante que a raiz do projeto esteja no sys.path para importar `src`
ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.processing.etl_ideb import atualizar_base, TIPOS as TIPOS_ETL

# Mapeamento entre o rótulo exibido na interface e o identificador interno do ETL/pastas
MAPA_CATEGORIAS = {
    "IDEB": "ideb",
    "Taxa de Rendimento Escolar": "rendimento",
    "TDI": "tdi",
    "INSE": "inse",
    "HAD": "had",
    "ATU": "atu",
    "Censo": "censo",
    "SAEB": "saeb",
}

# Colunas esperadas para validação e filtragem do Censo Escolar (sincronizadas com src/processing/etl_ideb.py)
COLUNAS_ESPERADAS_CENSO = [
    # Identificação da escola e localidade
    "NU_ANO_CENSO", "CO_ENTIDADE", "NO_ENTIDADE", "CO_MUNICIPIO", "NO_MUNICIPIO",
    "SG_UF", "CO_UF", "TP_DEPENDENCIA", "TP_LOCALIZACAO",
    # Infraestrutura e recursos escolares
    "IN_AGUA_POTAVEL", "IN_ENERGIA_REDE_PUBLICA", "IN_ESGOTO_REDE_PUBLICA",
    "IN_LIXO_SERVICO_COLETA", "IN_ALMOXARIFADO", "IN_AREA_VERDE", "IN_AREA_PLANTIO",
    "IN_AUDITORIO", "IN_BIBLIOTECA", "IN_COZINHA", "IN_DESPENSA", "IN_REFEITORIO",
    "IN_LABORATORIO_CIENCIAS", "IN_LABORATORIO_INFORMATICA", "IN_QUADRA_ESPORTES",
    "IN_PARQUE_INFANTIL", "IN_SALA_ATENDIMENTO_ESPECIAL", "IN_ACESSIBILIDADE_CORRIMAO",
    "IN_ACESSIBILIDADE_ELEVADOR", "IN_ACESSIBILIDADE_PISOS_TATEIS", "IN_ACESSIBILIDADE_RAMPAS",
    "IN_IMPRESSORA", "IN_INTERNET", "IN_EQUIP_MULTIMIDIA", "IN_ALIMENTACAO",
    # Matrículas, docentes e turmas (focado até o 5º ano / Anos Iniciais da E.M. David Finlay)
    "QT_MAT_BAS", "QT_MAT_FUND", "QT_MAT_FUND_AI",
    "QT_MAT_ESP", "QT_DOC_BAS", "QT_DOC_FUND", "QT_TUR_BAS", "QT_TUR_FUND",
]
COLUNAS_ESPERADAS = {"censo": COLUNAS_ESPERADAS_CENSO}

# Sinônimos/variações conhecidas de nomes de variáveis do Censo entre edições do INEP
SINONIMOS_CENSO = {
    "CO_ENTIDADE": ["CO_ENTIDADE", "ID_ESCOLA", "COD_ESCOLA", "CO_ESCOLA"],
    "NO_ENTIDADE": ["NO_ENTIDADE", "NO_ESCOLA", "NOME_ESCOLA"],
    "CO_MUNICIPIO": ["CO_MUNICIPIO", "ID_MUNICIPIO", "COD_MUNICIPIO"],
    "NO_MUNICIPIO": ["NO_MUNICIPIO", "NOME_MUNICIPIO"],
    "IN_IMPRESSORA": ["IN_IMPRESSORA", "IN_EQUIP_IMPRESSORA"],
}


def obter_nome_csv_no_zip(zip_obj: zipfile.ZipFile) -> str:
    """Retorna o nome do arquivo CSV principal dentro do arquivo ZIP.

    Ignora metadados do macOS e seleciona o CSV de maior tamanho.
    """
    csvs = [
        nome for nome in zip_obj.namelist()
        if nome.lower().endswith(".csv")
        and not Path(nome).name.startswith("._")
        and "__MACOSX" not in nome
    ]
    if not csvs:
        raise ValueError("Nenhum arquivo CSV encontrado dentro do arquivo ZIP.")
    return max(csvs, key=lambda n: zip_obj.getinfo(n).file_size)


def validar_colunas_censo(df: pd.DataFrame) -> list[str]:
    """Retorna lista de colunas faltantes para o Censo Escolar."""
    faltantes = []
    for col in COLUNAS_ESPERADAS_CENSO:
        aliases = SINONIMOS_CENSO.get(col, [col])
        if not any(a in df.columns for a in aliases):
            faltantes.append(col)
    return faltantes


def ler_cabecalho_csv(arquivo_obj) -> tuple[pd.DataFrame, str, str]:
    """Lê as primeiras linhas detectando separador (; ou ,) e encoding (utf-8 ou latin1).

    Retorna (df_amostra, separador, encoding).
    """
    pos_inicial = arquivo_obj.tell() if hasattr(arquivo_obj, "tell") else 0
    sample_bytes = arquivo_obj.read(65536)
    if hasattr(arquivo_obj, "seek"):
        arquivo_obj.seek(pos_inicial)

    for enc in ("utf-8", "latin1"):
        for sep in (";", ","):
            try:
                buf = io.BytesIO(sample_bytes)
                df = pd.read_csv(buf, sep=sep, encoding=enc, nrows=5, low_memory=False)
                if len(df.columns) > 1:
                    return df, sep, enc
            except Exception:
                continue
    raise ValueError("Não foi possível ler o arquivo CSV. Verifique se está separado por ';' ou ','.")


def salvar_censo_filtrado(
    stream_csv,
    caminho_destino: Path,
    df_amostra: pd.DataFrame,
    sep: str,
    enc: str,
) -> tuple[int, int]:
    """Lê o CSV do Censo em blocos (chunks), filtra apenas as COLUNAS_ESPERADAS e salva no destino.

    Retorna uma tupla (total_linhas, total_colunas_filtradas).
    """
    cols_censo = COLUNAS_ESPERADAS["censo"]
    cols_presentes = []
    mapa_renomear = {}

    for col in cols_censo:
        aliases = SINONIMOS_CENSO.get(col, [col])
        encontrado = next((a for a in aliases if a in df_amostra.columns), None)
        if encontrado:
            cols_presentes.append(encontrado)
            if encontrado != col:
                mapa_renomear[encontrado] = col

    caminho_destino.parent.mkdir(parents=True, exist_ok=True)
    primeiro_chunk = True
    total_linhas = 0

    for chunk in pd.read_csv(
        stream_csv,
        sep=sep,
        encoding=enc,
        usecols=cols_presentes,
        chunksize=50000,
        low_memory=False,
    ):
        if mapa_renomear:
            chunk = chunk.rename(columns=mapa_renomear)
        chunk.to_csv(
            caminho_destino,
            mode="w" if primeiro_chunk else "a",
            sep=";",
            index=False,
            header=primeiro_chunk,
            encoding="utf-8",
        )
        primeiro_chunk = False
        total_linhas += len(chunk)

    return total_linhas, len(cols_presentes)


def render_pagina_upload() -> None:
    """Desenha a página de upload no Streamlit."""
    st.title("Upload de Bases de Dados")

    if "uploader_key" not in st.session_state:
        st.session_state["uploader_key"] = 0

    ano_atual = datetime.datetime.now().year

    # 1. Seleção padronizada de categoria e ano
    col1, col2 = st.columns([2, 1])
    with col1:
        categoria_label = st.selectbox(
            "Selecione a Categoria/Tipo de Base",
            list(MAPA_CATEGORIAS.keys())
        )
    with col2:
        ano = st.number_input(
            "Ano de Referência",
            min_value=2000,
            max_value=ano_atual,
            value=ano_atual,
            step=1,
            format="%d"
        )

    tipo_interno = MAPA_CATEGORIAS[categoria_label]

    # Instrução específica para gestores quando selecionarem Censo
    if tipo_interno == "censo":
        with st.expander("Instruções para envio do Censo Escolar (Caso Especial)", expanded=True):
            st.markdown(
                """
                Devido à restrição de tamanho de arquivo na Streamlit Community Cloud (limite de 200 MB por upload),
                **os dados do Censo Escolar devem ser zipados (.zip) antes de realizar o upload**.
                
                * **Formato aceito:** Compacte o arquivo `.csv` dos microdados do Censo em um `.zip` e faça o envio abaixo.
                * **Filtragem automática:** O sistema irá descompactar e **filtrar os dados para conter apenas as colunas esperadas** (`COLUNAS_ESPERADAS`), reduzindo em mais de 70% o tamanho da base em disco e poupando recursos do servidor.
                """
            )

    # 2. Upload com tipos permitidos conforme a base selecionada
    st.markdown("---")
    tipos_permitidos = ["zip", "csv"] if tipo_interno == "censo" else ["csv", "xlsx", "xls"]
    rotulo_uploader = (
        "Selecione o arquivo do Censo compactado (.zip) ou .csv"
        if tipo_interno == "censo"
        else "Selecione o arquivo da base (apenas 1 arquivo por vez)"
    )
    uploaded_file = st.file_uploader(
        rotulo_uploader,
        type=tipos_permitidos,
        accept_multiple_files=False,
        key=f"uploader_{st.session_state['uploader_key']}",
    )

    if uploaded_file is not None:
        tamanho_mb = uploaded_file.size / (1024 * 1024)
        st.info(f"**Arquivo selecionado:** `{uploaded_file.name}` ({tamanho_mb:.2f} MB)")

        col_btn1, col_btn2, _ = st.columns([1.5, 1.5, 3])
        with col_btn1:
            processar = st.button("Processar Upload", type="primary", use_container_width=True)
        with col_btn2:
            if st.button("Remover / Trocar Arquivo", use_container_width=True):
                st.session_state["uploader_key"] += 1
                st.rerun()

        if processar:
            caminho_dir = Path("data") / "raw" / tipo_interno / str(ano)
            extensao = Path(uploaded_file.name).suffix.lower()

            # No caso do Censo, mesmo que enviado em .zip, o arquivo final salvo no disco é o .csv filtrado
            if tipo_interno == "censo":
                nome_arquivo_padrao = f"{tipo_interno}_{ano}.csv"
            else:
                nome_arquivo_padrao = f"{tipo_interno}_{ano}{extensao}"

            caminho_arquivo_bruto = caminho_dir / nome_arquivo_padrao

            # Verifica se já existe arquivo salvo para aquela base e ano
            arquivos_existentes = list(caminho_dir.glob("*")) if caminho_dir.exists() else []
            if arquivos_existentes:
                st.error(
                    f"A base **{categoria_label}** para o ano **{ano}** já existe em `{caminho_dir}`. "
                    "Remova o arquivo anterior antes de enviar um novo."
                )
                return

            try:
                # Validação prévia de colunas exclusiva para o Censo Escolar (caso especial)
                df_amostra = None
                sep_detectado, enc_detectado = ";", "utf-8"

                if tipo_interno == "censo":
                    if extensao == ".zip":
                        with zipfile.ZipFile(uploaded_file) as z:
                            nome_csv = obter_nome_csv_no_zip(z)
                            with z.open(nome_csv) as f_csv:
                                df_amostra, sep_detectado, enc_detectado = ler_cabecalho_csv(f_csv)
                        uploaded_file.seek(0)
                    elif extensao == ".csv":
                        df_amostra, sep_detectado, enc_detectado = ler_cabecalho_csv(uploaded_file)
                        uploaded_file.seek(0)
                    else:
                        df_amostra = pd.read_excel(uploaded_file, nrows=5)
                        uploaded_file.seek(0)

                    faltantes = validar_colunas_censo(df_amostra)
                    if faltantes:
                        st.error(
                            f"O arquivo não possui todas as colunas esperadas para **{categoria_label}**. "
                            f"Colunas ausentes (amostra): `{', '.join(faltantes[:6])}`..."
                        )
                        return

                with st.spinner("Salvando arquivo e processando dados..."):
                    caminho_dir.mkdir(parents=True, exist_ok=True)

                    if tipo_interno == "censo":
                        # Caso especial do Censo: descompacta (se .zip) e filtra para conter apenas COLUNAS_ESPERADAS
                        if extensao == ".zip":
                            with zipfile.ZipFile(uploaded_file) as z:
                                nome_csv = obter_nome_csv_no_zip(z)
                                with z.open(nome_csv) as f_csv:
                                    total_linhas, total_cols = salvar_censo_filtrado(
                                        f_csv, caminho_arquivo_bruto, df_amostra, sep_detectado, enc_detectado
                                    )
                        else:
                            total_linhas, total_cols = salvar_censo_filtrado(
                                uploaded_file, caminho_arquivo_bruto, df_amostra, sep_detectado, enc_detectado
                            )

                        tam_mb = caminho_arquivo_bruto.stat().st_size / (1024 * 1024)
                        st.success(
                            f"Base **{categoria_label} ({ano})** descompactada, filtrada e salva com sucesso em `{caminho_arquivo_bruto}`! "
                            f"({total_linhas:,} registros, {total_cols} colunas filtradas, tamanho final: {tam_mb:.1f} MB)."
                        )
                    else:
                        # Gravação padrão em blocos (chunks) para economizar memória RAM
                        with open(caminho_arquivo_bruto, "wb") as f:
                            while True:
                                chunk = uploaded_file.read(4 * 1024 * 1024)
                                if not chunk:
                                    break
                                f.write(chunk)

                        # Chama o procedimento de tratamento em src/processing/etl_ideb.py se aplicável
                        if tipo_interno in TIPOS_ETL:
                            df_longo = atualizar_base(
                                tipo=tipo_interno,
                                caminho=caminho_arquivo_bruto,
                                ano=int(ano)
                            )
                            st.success(
                                f"Base **{categoria_label} ({ano})** salva e processada com sucesso! "
                                f"({len(df_longo)} registros atualizados em `data/processed/`)."
                            )
                        else:
                            st.success(
                                f"Arquivo **{categoria_label} ({ano})** validado e salvo em `{caminho_arquivo_bruto}`!"
                            )

            except ValueError as ve:
                if caminho_arquivo_bruto.exists():
                    caminho_arquivo_bruto.unlink()
                st.error(f"Erro de validação na estrutura do arquivo: {ve}")

            except Exception as e:
                if caminho_arquivo_bruto.exists():
                    caminho_arquivo_bruto.unlink()
                st.error(f"Ocorreu um erro ao processar o arquivo: {e}")


if __name__ == "__main__":
    render_pagina_upload()
