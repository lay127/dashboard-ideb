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
import re
import sys
import zipfile

import pandas as pd
import streamlit as st

# Garante que a raiz do projeto esteja no sys.path para importar `src`
ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src import config, escola_alvo
from src.processing.etl_ideb import (
    PASTA_ESCOLAS,
    PASTA_PROCESSED,
    TIPOS as TIPOS_ETL,
    atualizar_base,
    catalogo_escolas,
    inventario_bases,
    pasta_bruta,
    regenerar_longos,
    remover_dados,
)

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
    "IN_LIXO_SERVICO_COLETA", "IN_ALMOXARIFADO", "IN_AREA_VERDE",
    "IN_AUDITORIO", "IN_BIBLIOTECA", "IN_COZINHA", "IN_DESPENSA", "IN_REFEITORIO",
    "IN_LABORATORIO_CIENCIAS", "IN_LABORATORIO_INFORMATICA", "IN_QUADRA_ESPORTES",
    "IN_PARQUE_INFANTIL", "IN_SALA_ATENDIMENTO_ESPECIAL", "IN_ACESSIBILIDADE_CORRIMAO",
    "IN_ACESSIBILIDADE_ELEVADOR", "IN_ACESSIBILIDADE_PISOS_TATEIS", "IN_ACESSIBILIDADE_RAMPAS",
    "IN_IMPRESSORA", "IN_INTERNET", "IN_EQUIP_MULTIMIDIA", "IN_ALIMENTACAO",
    # Matrículas, docentes e turmas (foco nos Anos Iniciais, etapa da E.M. David Finlay)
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


# --------------------------------------------------------------------------------------
# Escolha da escola analisada (estado, cidade e escola)
# --------------------------------------------------------------------------------------
def _assinatura_escolas() -> tuple:
    pasta = PASTA_PROCESSED / PASTA_ESCOLAS
    if not pasta.exists():
        return ()
    return tuple((p.name, p.stat().st_mtime_ns) for p in sorted(pasta.glob("*.parquet")))


@st.cache_data(show_spinner="Carregando a lista de escolas...")
def _catalogo(assinatura: tuple) -> pd.DataFrame:
    return catalogo_escolas(PASTA_PROCESSED)


def _trocar_escola(novo: escola_alvo.EscolaAlvo) -> None:
    """Salva a escolha, refaz os comparativos (escola x município x estado) e recarrega a página."""
    escola_alvo.salvar(novo)
    with st.spinner(f"Recalculando os indicadores para {novo.titulo}..."):
        resumo = regenerar_longos(PASTA_PROCESSED, novo)
    st.cache_data.clear()
    st.session_state["msg_escola"] = (novo, resumo)
    st.rerun()


def _mensagem_troca() -> None:
    if "msg_escola" not in st.session_state:
        return
    novo, resumo = st.session_state.pop("msg_escola")
    com_dados = [config.TIPOS_BASE[t] for t, n in resumo.items() if n]
    sem_dados = [config.TIPOS_BASE[t] for t, n in resumo.items() if not n]
    if com_dados:
        st.success(f"Painel atualizado para **{novo.titulo}** ({novo.nome_municipio}/{novo.uf}). "
                   f"Bases com dados da escola: {', '.join(com_dados)}.")
        if sem_dados:
            st.caption(f"Sem dados da escola em: {', '.join(sem_dados)}.")
    else:
        st.warning(f"Escola **{novo.titulo}** escolhida, mas ela ainda não aparece nas bases carregadas. "
                   f"Envie abaixo as bases do INEP: o tratamento vai ler as escolas de {novo.nome_uf}.")


def _escolha_manual(uf: str) -> escola_alvo.EscolaAlvo | None:
    """Campos para informar a escola quando o estado ainda não tem bases carregadas."""
    cod_uf, nome_uf = config.UFS[uf]
    st.info(f"Ainda não há bases de **{nome_uf}** carregadas, então a lista de escolas está vazia. "
            "Informe a escola abaixo (os códigos estão no Censo Escolar ou no site do INEP) e depois "
            f"envie as bases do INEP: o tratamento passará a ler as escolas de {uf}.")
    c1, c2 = st.columns(2)
    cod_esc = c1.text_input("Código INEP da escola (8 dígitos)", key=f"man_esc_{uf}").strip()
    nome_esc = c2.text_input("Nome da escola", key=f"man_nome_{uf}").strip()
    c3, c4 = st.columns(2)
    cod_mun = c3.text_input(f"Código IBGE do município (7 dígitos, começa com {cod_uf})", key=f"man_mun_{uf}").strip()
    nome_mun = c4.text_input("Nome do município", key=f"man_nmun_{uf}").strip()
    if not any((cod_esc, nome_esc, cod_mun, nome_mun)):
        return None
    erros = []
    if not re.fullmatch(r"\d{8}", cod_esc):
        erros.append("o código INEP da escola tem 8 dígitos")
    if not re.fullmatch(rf"{cod_uf}\d{{5}}", cod_mun):
        erros.append(f"o código do município tem 7 dígitos e começa com {cod_uf} ({uf})")
    if not nome_esc or not nome_mun:
        erros.append("preencha os nomes da escola e do município")
    if erros:
        st.caption("Confira: " + "; ".join(erros) + ".")
        return None
    return escola_alvo.EscolaAlvo(cod_esc, nome_esc, cod_mun, nome_mun, uf)


def _escolha_lista(cat_uf: pd.DataFrame, uf: str, alvo: escola_alvo.EscolaAlvo) -> escola_alvo.EscolaAlvo | None:
    """Selecionar cidade e escola entre as que já estão nas bases tratadas."""
    atual = cat_uf[cat_uf["cod_escola"] == alvo.cod_escola]
    atual_e_municipal = atual.empty or (atual["dependencia"] == "Municipal").all()
    so_municipais = st.checkbox(
        "Mostrar só escolas da rede municipal", value=atual_e_municipal, key=f"esc_so_mun_{alvo.cod_escola}",
        help="O painel compara a escola com a média das escolas municipais da cidade e do estado.",
    )
    if so_municipais:
        cat_uf = cat_uf[cat_uf["dependencia"] == "Municipal"]
    if cat_uf.empty:
        st.info("Nenhuma escola encontrada com esse filtro.")
        return None

    cidades = (cat_uf.dropna(subset=["nome_municipio"]).groupby("cod_municipio")["nome_municipio"].last()
               .sort_values(key=lambda s: s.map(escola_alvo._sem_acento)))
    lista_cid = list(cidades.index)
    cod_mun = st.selectbox(
        "Cidade", lista_cid, format_func=lambda c: cidades[c],
        index=lista_cid.index(alvo.cod_municipio) if alvo.cod_municipio in lista_cid else 0,
        key=f"esc_cid_{uf}",
    )

    escolas = cat_uf[cat_uf["cod_municipio"] == cod_mun].copy()
    escolas["rotulo"] = escolas["nome_escola"].map(escola_alvo.nome_legivel)
    escolas = escolas.sort_values("rotulo", key=lambda s: s.map(escola_alvo._sem_acento)).set_index("cod_escola")
    lista_esc = list(escolas.index)

    def rotulo(c: str) -> str:
        e = escolas.loc[c]
        extra = [str(e["dependencia"])] if pd.notna(e["dependencia"]) and not so_municipais else []
        if not e["tem_ideb"]:
            extra.append("sem IDEB")
        return f"{e['rotulo']} ({c})" + (f" · {' · '.join(extra)}" if extra else "")

    cod_esc = st.selectbox(
        f"Escola ({len(lista_esc)} em {cidades[cod_mun]})", lista_esc, format_func=rotulo,
        index=lista_esc.index(alvo.cod_escola) if alvo.cod_escola in lista_esc else 0,
        key=f"esc_esc_{cod_mun}",
    )
    if cod_esc == str(config.CODIGO_INEP_ESCOLA):
        return escola_alvo.PADRAO
    e = escolas.loc[cod_esc]
    return escola_alvo.EscolaAlvo(cod_esc, str(e["nome_escola"]), cod_mun, str(cidades[cod_mun]), uf)


def render_escolha_escola() -> None:
    """Cartão com a escola analisada e o botão para escolher estado, cidade e escola."""
    alvo = escola_alvo.atual()
    _mensagem_troca()
    with st.container(border=True):
        c1, c2 = st.columns([3, 1.3], vertical_alignment="center")
        with c1:
            st.caption("ESCOLA ANALISADA NO PAINEL")
            st.markdown(f"#### {alvo.titulo}")
            st.caption(f"{alvo.nome_municipio} ({alvo.uf}) · código INEP {alvo.cod_escola}"
                       + (" · escola padrão do projeto" if alvo.eh_padrao else ""))
        with c2:
            if not alvo.eh_padrao and st.button("Voltar para a E.M. David Finlay", use_container_width=True):
                _trocar_escola(escola_alvo.PADRAO)

        with st.expander("🏫 Escolher escola, cidade e estado"):
            siglas = sorted(config.UFS, key=lambda s: escola_alvo._sem_acento(config.UFS[s][1]))
            uf = st.selectbox("Estado", siglas, index=siglas.index(alvo.uf) if alvo.uf in siglas else 0,
                              format_func=lambda s: f"{config.UFS[s][1]} ({s})", key="esc_uf")
            catalogo = _catalogo(_assinatura_escolas())
            cat_uf = catalogo[catalogo["cod_uf"] == config.UFS[uf][0]]
            novo = _escolha_lista(cat_uf, uf, alvo) if len(cat_uf) else _escolha_manual(uf)

            mudou = novo is not None and novo != alvo
            if st.button("Usar esta escola", type="primary", disabled=not mudou, key="esc_usar"):
                _trocar_escola(novo)
            st.caption("O painel, os comparativos (cidade e estado) e a estimativa do próximo ciclo passam a ser "
                       "da escola escolhida. As bases enviadas abaixo são lidas para o estado dela.")


# --------------------------------------------------------------------------------------
# Passo a passo e ajuda de cada base
# --------------------------------------------------------------------------------------
_URL_IDEB = "https://www.gov.br/inep/pt-br/areas-de-atuacao/pesquisas-estatisticas-e-indicadores/ideb/resultados"
_URL_INDICADORES = "https://www.gov.br/inep/pt-br/acesso-a-informacao/dados-abertos/indicadores-educacionais"
_URL_MICRODADOS = "https://www.gov.br/inep/pt-br/acesso-a-informacao/dados-abertos/microdados"

PASSO_A_PASSO = f"""
**1. Confira a escola.** O cartão acima mostra qual escola está sendo analisada. As bases enviadas são
lidas para as escolas do **estado** dela. Se for trocar de escola, troque antes de enviar.

**2. Baixe o arquivo no site do INEP** (veja abaixo onde fica cada base). Pode enviar o **.zip do INEP
do jeito que ele vem**: o sistema tira de dentro o arquivo certo. Não é preciso abrir nem editar a planilha.

**3. Escolha o tipo de base e o ano** nos campos abaixo. No IDEB, escolha também a **etapa**
(anos iniciais, anos finais ou ensino médio).

**4. Selecione o arquivo e clique em "Processar upload".** Envie **um arquivo por vez**.

**5. Espere a mensagem verde.** O painel é atualizado sozinho. Se aparecer uma mensagem vermelha, ela diz o que
corrigir (por exemplo, um arquivo de outra base ou de outra etapa). Nada é gravado quando dá erro.

**Novos anos:** quando o INEP divulgar uma edição nova, é só repetir os passos com o ano novo. Os anos que já
estão no painel continuam lá. Para **corrigir** uma base já enviada, é só enviar de novo: o arquivo novo substitui
o anterior da mesma base e ano (no IDEB, o anterior da mesma etapa) e nada fica duplicado.

| Base | Onde baixar | Que ano informar |
|---|---|---|
| **IDEB** | [Resultados do IDEB]({_URL_IDEB}): planilha de **escolas** da etapa desejada (anos iniciais, anos finais ou ensino médio) | O ano da divulgação mais recente do arquivo. Ele já traz todos os anos anteriores. |
| **Taxa de rendimento** (aprovação, reprovação, abandono) | [Indicadores educacionais]({_URL_INDICADORES}) → Taxas de rendimento escolar → arquivo de **escolas** | O ano dos dados (ex.: taxas de 2024, divulgadas em 2025 → **2024**) |
| **TDI** (distorção idade-série) | [Indicadores educacionais]({_URL_INDICADORES}) → Distorção idade-série → **escolas** | O ano dos dados |
| **HAD** (horas-aula diárias) | [Indicadores educacionais]({_URL_INDICADORES}) → Média de horas-aula diária → **escolas** | O ano dos dados |
| **ATU** (alunos por turma) | [Indicadores educacionais]({_URL_INDICADORES}) → Média de alunos por turma → **escolas** | O ano dos dados |
| **INSE** (nível socioeconômico) | [Indicadores educacionais]({_URL_INDICADORES}) → Indicador de nível socioeconômico → **escolas** | O ano da edição (2019, 2021, 2023...) |
| **Censo Escolar** | [Microdados]({_URL_MICRODADOS}) → Censo Escolar → ano desejado (.zip) | O ano do Censo |
| **SAEB** | [Microdados]({_URL_MICRODADOS}) → SAEB → ano desejado. Envie o arquivo **TS_ESCOLA.csv** (ou o .zip com ele) | O ano da aplicação da prova |

O limite de envio é de **200 MB** por arquivo. Se o .zip do INEP passar disso (comum no Censo e no SAEB),
abra o .zip, pegue só o arquivo indicado (no Censo, `microdados_ed_basica_AAAA.csv`; no SAEB, `TS_ESCOLA.csv`),
compacte só ele em um .zip e envie.
"""

AJUDA_ANO = {
    "ideb": "Ano da divulgação mais recente que vem no arquivo (ex.: 2023). O arquivo do IDEB traz todos os anos "
            "anteriores, que são lidos juntos.",
    "inse": "Ano da edição do INSE (2019, 2021, 2023...). A edição 2011-2013 é registrada como 2013.",
    "censo": "Ano do Censo Escolar.",
    "saeb": "Ano em que a prova do SAEB foi aplicada (2019, 2021, 2023...).",
}
AJUDA_ANO_PADRAO = "Ano a que os dados se referem (não o ano em que o INEP divulgou). Ex.: taxas de 2024 → 2024."

ETAPAS_IDEB_UPLOAD = {
    "anos_iniciais": "Anos iniciais (1º ao 5º ano)",
    "anos_finais": "Anos finais (6º ao 9º ano)",
    "ensino_medio": "Ensino médio",
}


def _membro_do_zip(z: zipfile.ZipFile, tipo: str, etapa_ideb: str | None = None) -> str:
    """Escolhe, dentro do .zip do INEP, o arquivo que interessa para o tipo de base."""
    nomes = [n for n in z.namelist()
             if Path(n).suffix.lower() in {".xlsx", ".xls", ".csv"}
             and not Path(n).name.startswith("._") and "__MACOSX" not in n]
    if not nomes:
        raise ValueError("O .zip não tem planilha (.xlsx, .xls) nem .csv dentro.")
    norm = {n: re.sub(r"[^a-z0-9]+", " ", n.lower()) for n in nomes}
    if tipo == "saeb":
        ts = [n for n in nomes if "ts escola" in norm[n]]
        if ts:
            return ts[0]
        raise ValueError("Não achei o arquivo TS_ESCOLA dentro do .zip do SAEB. Envie o TS_ESCOLA.csv.")
    if tipo == "censo":
        escolas = [n for n in nomes if "ed basica" in norm[n] or "escola" in norm[n]]
        nomes = escolas or nomes
    if tipo == "ideb" and etapa_ideb:
        chave = {"anos_iniciais": "iniciais", "anos_finais": "finais", "ensino_medio": "medio"}[etapa_ideb]
        da_etapa = [n for n in nomes if chave in norm[n]]
        nomes = da_etapa or nomes
    escolas = [n for n in nomes if "escola" in norm[n]]  # o INEP junta Brasil/UF/município/escola no mesmo .zip
    nomes = escolas or nomes
    return max(nomes, key=lambda n: z.getinfo(n).file_size)


# --------------------------------------------------------------------------------------
# Bases no sistema (tabela com remoção)
# --------------------------------------------------------------------------------------
NOMES_BASES = {
    "ideb": "IDEB", "rendimento": "Taxa de rendimento", "tdi": "Distorção idade-série (TDI)",
    "had": "Horas-aula diárias (HAD)", "atu": "Alunos por turma (ATU)", "inse": "Nível socioeconômico (INSE)",
    "censo": "Censo Escolar", "saeb": "SAEB",
}


def _texto_anos(anos: list[int]) -> str:
    """[2005, 2007, ..., 2025] -> '2005 a 2025 (11 anos)'."""
    if not anos:
        return "–"
    if len(anos) == 1:
        return str(anos[0])
    return f"{anos[0]} a {anos[-1]} ({len(anos)} anos)"


@st.cache_data(show_spinner="Conferindo as bases carregadas...")
def _inventario(assinatura: tuple, cod_escola: str) -> pd.DataFrame:
    return inventario_bases(PASTA_PROCESSED, config.DADOS_BRUTOS)


PALAVRA_CONFIRMACAO = "REMOVER"


def _cancelar_remocao() -> None:
    for chave in [k for k in st.session_state if k.startswith("rm_anos_")] + ["remover", "rm_etapa2", "rm_texto"]:
        st.session_state.pop(chave, None)


def _confirmar_remocao(tipo: str, etapa: str | None, anos: list[int], anos_primeira_versao: list[int]) -> None:
    """Caixa que abre logo abaixo da linha da base, em duas etapas:
    1) escolher os anos e clicar em Remover; 2) "Tem certeza?" e "Sim, remover".
    Anos na primeira versão (adicionados uma vez e nunca substituídos) pedem também que a palavra
    REMOVER seja digitada.
    """
    nome = NOMES_BASES[tipo] + (f" · {ETAPAS_IDEB_UPLOAD[etapa]}" if etapa else "")
    chave_anos = f"rm_anos_{tipo}_{etapa or 'todas'}"

    # ---------- Etapa 1: o que remover ----------
    if "rm_etapa2" not in st.session_state:
        st.markdown(f"**Remover dados: {nome}**")
        if chave_anos not in st.session_state:
            st.session_state[chave_anos] = list(anos)
        escolhidos = st.multiselect("Anos a remover", anos, key=chave_anos,
                                    help="Deixe todos para remover a base inteira, ou escolha só alguns anos.")
        if tipo == "ideb" and escolhidos and len(escolhidos) < len(anos):
            st.caption("O arquivo enviado do IDEB traz a série inteira, então ele só é apagado quando todos os anos "
                       "da etapa saem. Os anos escolhidos saem do painel.")
        c1, c2, _ = st.columns([1, 1, 3])
        if c1.button("Remover", type="primary", disabled=not escolhidos, use_container_width=True, key="rm_etapa1"):
            st.session_state["rm_etapa2"] = sorted(escolhidos)
            st.rerun()
        if c2.button("Cancelar", use_container_width=True, key="rm_cancelar1"):
            _cancelar_remocao()
            st.rerun()
        return

    # ---------- Etapa 2: tem certeza? ----------
    escolhidos = st.session_state["rm_etapa2"]
    todos = len(escolhidos) == len(anos)
    originais = [a for a in escolhidos if a in set(anos_primeira_versao)]
    o_que = "a base inteira" if todos else ("o ano " if len(escolhidos) == 1 else "os anos ") + \
        ", ".join(map(str, escolhidos))
    st.markdown(f"### Tem certeza que quer remover {o_que} de **{nome}**?")
    st.warning("Esses dados saem do painel para **todas as escolas** (comparativos da cidade e do estado também) "
               "e os arquivos enviados desses anos são apagados.")
    if originais:
        um = len(originais) == 1
        st.error(f"⚠️ **Atenção: primeira versão.** {'O ano' if um else 'Os anos'} {', '.join(map(str, originais))} "
                 f"{'está' if um else 'estão'} na primeira versão: {'foi adicionado' if um else 'foram adicionados'} "
                 f"uma vez e nunca {'foi substituído' if um else 'foram substituídos'}. "
                 "Para recuperar, será preciso baixar de novo no site do INEP e enviar.")
        texto = st.text_input(f"Para confirmar, digite **{PALAVRA_CONFIRMACAO}**", key="rm_texto",
                              placeholder=PALAVRA_CONFIRMACAO)
        liberado = texto.strip().upper() == PALAVRA_CONFIRMACAO
    else:
        st.caption("Para recuperar depois, basta enviar o arquivo do INEP de novo.")
        liberado = True
    c1, c2, _ = st.columns([1.2, 1, 2.8])
    confirmar = c1.button("Sim, remover", type="primary", disabled=not liberado, use_container_width=True,
                          key="rm_confirmar")
    if c2.button("Voltar", use_container_width=True, key="rm_voltar"):
        st.session_state.pop("rm_etapa2", None)
        st.session_state.pop("rm_texto", None)
        st.session_state[chave_anos] = escolhidos  # volta com os mesmos anos marcados
        st.rerun()
    if confirmar and liberado:
        with st.spinner("Removendo e recalculando o painel..."):
            res = remover_dados(tipo, None if todos else escolhidos, etapa,
                                pasta=PASTA_PROCESSED, raiz_raw=config.DADOS_BRUTOS)
        st.cache_data.clear()
        _cancelar_remocao()
        st.session_state.pop(chave_anos, None)
        texto_anos = "base inteira removida" if todos else "removidos os anos " + ", ".join(map(str, escolhidos))
        linhas = f"{res['linhas']:,}".replace(",", ".")
        st.session_state["msg_remocao"] = (
            f"**{nome}**: {texto_anos} ({linhas} linhas"
            + (f"; arquivos apagados: {', '.join(res['arquivos'])}" if res["arquivos"] else "") + ")."
        )
        st.rerun()


def render_bases_no_sistema() -> None:
    """Tabela com as bases carregadas: anos, escolas, dados da escola analisada e botão para remover."""
    alvo = escola_alvo.atual()
    st.subheader("Bases no sistema")
    if "msg_remocao" in st.session_state:
        st.success(st.session_state.pop("msg_remocao"))
    inv = _inventario(_assinatura_escolas(), alvo.cod_escola)
    if inv.empty:
        st.info("Nenhuma base carregada ainda. Envie as bases do INEP abaixo.")
        return
    st.caption(f"O que já está carregado. A coluna **Escola analisada** mostra em quantos anos a escola "
               f"{alvo.titulo} aparece em cada base. Use 🗑️ para remover uma base ou alguns anos dela. "
               "🔒 = primeira versão (adicionada uma vez e nunca substituída): para remover, é preciso digitar "
               "uma confirmação.")

    larguras = [2.3, 1.7, 2.1, 1.0, 1.4, 2.4, 0.6]
    with st.container(border=True):
        cab = st.columns(larguras, vertical_alignment="center")
        for col, titulo in zip(cab, ["Base", "Etapa", "Anos carregados", "Escolas", "Escola analisada",
                                     "Arquivo enviado"]):
            col.markdown(f"**{titulo}**")
        ordem = {t: i for i, t in enumerate(NOMES_BASES)}
        ordem_etapa = {e: i for i, e in enumerate(ETAPAS_IDEB_UPLOAD)}
        inv = inv.assign(_o=inv["tipo"].map(ordem), _e=inv["etapa_ideb"].map(ordem_etapa).fillna(0)) \
            .sort_values(["_o", "_e"])
        for _, r in inv.iterrows():
            etapa = r["etapa_ideb"] if isinstance(r["etapa_ideb"], str) else None  # NaN do pandas -> None
            st.divider()
            c = st.columns(larguras, vertical_alignment="center")
            c[0].markdown(NOMES_BASES[r["tipo"]])
            c[1].markdown(ETAPAS_IDEB_UPLOAD.get(etapa, "–"))
            c[2].markdown(_texto_anos(r["anos"]), help=", ".join(map(str, r["anos"])))
            c[3].markdown(f"{r['n_escolas']:,}".replace(",", "."))
            n_esc = len(r["anos_escola"])
            c[4].markdown(f"✅ {n_esc} {'ano' if n_esc == 1 else 'anos'}" if n_esc else "— sem dados",
                          help=", ".join(map(str, r["anos_escola"])) or None)
            arqs, n_orig = r["arquivos"], len(r["anos_primeira_versao"])
            partes = [", ".join(arqs[:2]) + (f" e mais {len(arqs) - 2}" if len(arqs) > 2 else "")] if arqs else []
            if n_orig == len(r["anos"]):
                partes.append("🔒 primeira versão")
            elif n_orig:
                partes.append(f"🔒 {n_orig} {'ano' if n_orig == 1 else 'anos'} na primeira versão")
            c[5].caption(" · ".join(partes) or f"carregada em {r['atualizado_em']}",
                         help=("Primeira versão: " + ", ".join(map(str, r["anos_primeira_versao"]))) if n_orig else None)
            chave = f"rm_{r['tipo']}_{etapa or 'todas'}"
            if c[6].button("🗑️", key=chave, help="Remover esta base (ou alguns anos dela)"):
                _cancelar_remocao()  # começa do zero (etapa 1), mesmo se outra remoção estava aberta
                st.session_state["remover"] = (r["tipo"], etapa)
            if st.session_state.get("remover") == (r["tipo"], etapa):
                with st.container(border=True):
                    _confirmar_remocao(r["tipo"], etapa, list(r["anos"]), list(r["anos_primeira_versao"]))


def render_pagina_upload() -> None:
    """Página "Atualizar dados": escola analisada, envio de bases e bases no sistema."""
    st.title("Atualizar dados")
    render_escolha_escola()
    _render_envio()
    st.divider()
    render_bases_no_sistema()  # depois do envio: já mostra a base recém-enviada


def _render_envio() -> None:
    """Envio de uma base do INEP (um arquivo por vez)."""
    st.subheader("Enviar bases do INEP")
    alvo = escola_alvo.atual()
    st.caption(f"As bases enviadas são filtradas para as escolas de {alvo.nome_uf} ({alvo.uf}), "
               "o estado da escola analisada.")
    with st.expander("📖 Como fazer o upload (passo a passo e onde baixar cada base)"):
        st.markdown(PASSO_A_PASSO)

    if "uploader_key" not in st.session_state:
        st.session_state["uploader_key"] = 0

    ano_atual = datetime.datetime.now().year

    # 1. Tipo de base, ano (e etapa, no IDEB)
    col1, col2, col3 = st.columns([2, 1, 1.6])
    with col1:
        categoria_label = st.selectbox("Tipo de base", list(MAPA_CATEGORIAS.keys()))
    tipo_interno = MAPA_CATEGORIAS[categoria_label]
    with col2:
        ano = st.number_input(
            "Ano dos dados", min_value=2005, max_value=ano_atual, value=ano_atual - 1, step=1, format="%d",
            help=AJUDA_ANO.get(tipo_interno, AJUDA_ANO_PADRAO) + f" Aceita qualquer ano de 2005 até {ano_atual}.",
        )
    etapa_ideb = None
    with col3:
        if tipo_interno == "ideb":
            etapa_ideb = st.selectbox(
                "Etapa do IDEB", list(ETAPAS_IDEB_UPLOAD), format_func=ETAPAS_IDEB_UPLOAD.get,
                help="O INEP publica um arquivo do IDEB para cada etapa. Envie um arquivo por etapa; "
                     "o painel mostra todas as etapas enviadas.",
            )
    if tipo_interno == "ideb":
        st.caption("O arquivo do IDEB traz todas as edições até o ano informado. Para incluir anos finais ou ensino "
                   "médio, envie o arquivo de cada etapa separadamente.")
    st.caption(f"ℹ️ {AJUDA_ANO.get(tipo_interno, AJUDA_ANO_PADRAO)}")

    # 2. Arquivo
    tipos_permitidos = ["zip", "csv"] if tipo_interno == "censo" else ["zip", "csv", "xlsx", "xls"]
    uploaded_file = st.file_uploader(
        "Arquivo do INEP (.zip, .xlsx, .xls ou .csv) — um por vez",
        type=tipos_permitidos,
        accept_multiple_files=False,
        key=f"uploader_{st.session_state['uploader_key']}",
    )

    if uploaded_file is not None:
        tamanho_mb = uploaded_file.size / (1024 * 1024)
        st.info(f"**Arquivo selecionado:** `{uploaded_file.name}` ({tamanho_mb:.2f} MB)")
        st.caption("Se esta base e ano já tiverem sido enviados, o arquivo novo **substitui** o anterior "
                   "(no IDEB, substitui o arquivo anterior da mesma etapa, já que ele traz todos os anos). "
                   "Nada fica duplicado.")

        col_btn1, _ = st.columns([1.5, 4.5])
        with col_btn1:
            processar = st.button("Processar upload", type="primary", use_container_width=True)

        if processar:
            # MG (estado da escola padrão) fica em data/raw/<tipo>/<ano>/; outros estados em data/raw/<UF>/<tipo>/<ano>/.
            # IDEB dos anos finais e do ensino médio: data/raw/ideb_<etapa>/<ano>/ (os anos iniciais ficam em ideb/).
            caminho_dir = pasta_bruta(tipo_interno, int(ano), etapa_ideb, alvo.uf)
            raiz_raw, pasta_tipo = caminho_dir.parent.parent, caminho_dir.parent.name
            extensao = Path(uploaded_file.name).suffix.lower()

            # .zip (fora o Censo, tratado à parte): usa o arquivo de dentro que interessa
            membro_zip = None
            if extensao == ".zip" and tipo_interno != "censo":
                try:
                    with zipfile.ZipFile(uploaded_file) as z:
                        membro_zip = _membro_do_zip(z, tipo_interno, etapa_ideb)
                    uploaded_file.seek(0)
                except (ValueError, zipfile.BadZipFile) as e:
                    st.error(f"Não consegui usar o .zip: {e}")
                    return
                extensao = Path(membro_zip).suffix.lower()

            # No caso do Censo, mesmo que enviado em .zip, o arquivo final salvo no disco é o .csv filtrado
            if tipo_interno == "censo":
                nome_arquivo_padrao = f"{tipo_interno}_{ano}.csv"
            else:
                nome_arquivo_padrao = f"{pasta_tipo}_{ano}{extensao}"

            caminho_arquivo_bruto = caminho_dir / nome_arquivo_padrao

            # Arquivos que o novo substitui: os da mesma base e ano. No IDEB, todos os da mesma etapa
            # (o arquivo do IDEB traz a série histórica inteira, então só o mais recente precisa ficar).
            if tipo_interno == "ideb":
                pasta_base = raiz_raw / pasta_tipo
                arquivos_existentes = [p for p in pasta_base.glob("*/*") if p.is_file()] if pasta_base.exists() else []
            else:
                arquivos_existentes = [p for p in caminho_dir.glob("*") if p.is_file()] if caminho_dir.exists() else []
            arquivos_existentes = [p for p in arquivos_existentes if not p.name.endswith(".bak")]
            # guarda os antigos como .bak: se o novo der erro, eles voltam; se der certo, são apagados
            backups = []
            for arq in arquivos_existentes:
                bak = arq.with_name(arq.name + ".bak")
                bak.unlink(missing_ok=True)
                arq.rename(bak)
                backups.append((bak, arq))

            def _restaurar() -> None:
                for bak, original in backups:
                    if bak.exists():
                        original.unlink(missing_ok=True)
                        bak.rename(original)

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
                        _restaurar()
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
                        # Gravação padrão em blocos (chunks) para economizar memória RAM.
                        # Se veio .zip, grava o arquivo escolhido de dentro dele.
                        def _gravar(origem) -> None:
                            with open(caminho_arquivo_bruto, "wb") as f:
                                while True:
                                    chunk = origem.read(4 * 1024 * 1024)
                                    if not chunk:
                                        break
                                    f.write(chunk)

                        if membro_zip:
                            with zipfile.ZipFile(uploaded_file) as z, z.open(membro_zip) as origem:
                                _gravar(origem)
                        else:
                            _gravar(uploaded_file)

                    # Chama o procedimento de tratamento em src/processing/etl_ideb.py se aplicável
                    if tipo_interno in TIPOS_ETL:
                        df_longo = atualizar_base(
                            tipo=tipo_interno,
                            caminho=caminho_arquivo_bruto,
                            ano=int(ano),
                            etapa_ideb=etapa_ideb,
                        )
                        n_escola = int((df_longo["nivel"] == "escola").sum()) if len(df_longo) else 0
                        extra = f" (etapa: {ETAPAS_IDEB_UPLOAD[etapa_ideb].lower()})" if etapa_ideb else ""
                        st.success(
                            f"Base **{categoria_label} ({ano})**{extra} salva e processada com sucesso! "
                            f"({len(df_longo)} registros atualizados"
                            + (f"; {n_escola} da escola analisada)." if n_escola else ").")
                        )
                        if not n_escola:
                            st.warning(f"O arquivo foi processado, mas não tem dados da escola **{alvo.titulo}** "
                                       f"(código INEP {alvo.cod_escola}). Confira se a escola tem essa etapa/ano.")
                    else:
                        st.success(
                            f"Arquivo **{categoria_label} ({ano})** validado e salvo em `{caminho_arquivo_bruto}`!"
                        )
                    for bak, original in backups:  # deu certo: os arquivos antigos podem ir embora
                        bak.unlink(missing_ok=True)
                        try:  # pasta de outro ano que ficou vazia (IDEB)
                            original.parent.rmdir()
                        except OSError:
                            pass
                    if backups:
                        st.caption(f"Substituiu {len(backups)} arquivo(s) enviado(s) antes: "
                                   + ", ".join(f"`{orig.name}`" for _, orig in backups))
                    st.cache_data.clear()

            except ValueError as ve:
                if caminho_arquivo_bruto.exists():
                    caminho_arquivo_bruto.unlink()
                _restaurar()
                st.error(f"Erro de validação na estrutura do arquivo: {ve}")

            except Exception as e:
                if caminho_arquivo_bruto.exists():
                    caminho_arquivo_bruto.unlink()
                _restaurar()
                st.error(f"Ocorreu um erro ao processar o arquivo: {e}")


if __name__ == "__main__":
    render_pagina_upload()
