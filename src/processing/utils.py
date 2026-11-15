"""
Funções comuns do tratamento das bases do INEP (nível escola).

As planilhas do INEP têm título nas primeiras linhas e cabeçalho em 2 ou 3 níveis
(células mescladas), e o layout muda de ano para ano. Por isso este módulo:

1. acha sozinho a linha do cabeçalho (procura "Código da Escola" e variantes);
2. separa a linha de códigos de variável que o INEP passou a pôr logo acima dos dados
   (ATU/HAD desde 2013, Rendimento/TDI desde 2015, IDEB: CO_ENTIDADE, tap_FUN, 1_CAT_FUN,
   FUN_CAT_0, VL_PROJECAO_2009...). Esses códigos mudam a cada edição, então não entram no nome;
   ficam guardados em df.attrs["codigos_variaveis"] só para conferência;
3. junta os níveis do cabeçalho num nome único ("Taxa de Aprovação | Ensino Fundamental | Total");
4. renomeia só as colunas que estão no dicionario_colunas.csv (as demais são descartadas);
5. já filtra o estado da escola analisada durante a leitura, para não carregar o Brasil
   inteiro na memória.

A escola analisada vem de src/escola_alvo.py (padrão: E.M. David Finlay, Nova Lima, MG).
"""
from __future__ import annotations

import csv
import re
import unicodedata
from pathlib import Path
from typing import Iterator

import pandas as pd

from src import config, escola_alvo

# --- Escola padrão do projeto (src/config.py) ----------------------------------------
# A escola analisada no momento pode ser outra: use escola_alvo.atual().
COD_ESCOLA = str(config.CODIGO_INEP_ESCOLA)    # E.M. David Finlay
COD_MUNICIPIO = str(config.CODIGO_MUNICIPIO)   # Nova Lima (código IBGE)
COLUNAS_RECORTE = ("is_escola", "is_municipio")

DICIONARIO_PADRAO = Path(__file__).with_name("dicionario_colunas.csv")

# Rótulos (já normalizados) que marcam a coluna do código da escola
_ROTULOS_COD_ESCOLA = {"codigo da escola", "codigo escola", "cod escola", "co escola", "id escola",
                       "co entidade", "pk cod entidade"}
_ROTULOS_COD_MUNICIPIO = {"codigo do municipio", "codigo municipio", "cod municipio", "co municipio",
                          "pk cod municipio"}
# Rótulos de colunas de identificação (usados para saber onde acabam e onde começam os valores)
_ROTULOS_IDENTIFICACAO = re.compile(
    r"^(ano|nu ano censo|regiao|no regiao|uf|sigla|sigla da uf|sg uf|co uf|codigo da uf|no uf|nome uf|nome da uf|"
    r"cod estado|nome estado|municipio|"
    r"codigo do municipio|codigo municipio|cod municipio|co municipio|pk cod municipio|"
    r"nome do municipio|nome municipio|no municipio|"
    r"codigo da escola|codigo escola|cod escola|co escola|id escola|co entidade|pk cod entidade|"
    r"nome da escola|nome escola|no escola|no entidade|"
    r"localizacao|id localizacao|tp localizacao|tipoloca|no categoria|dependencia administrativa|rede|id rede|"
    r"tp dependencia|tp tipo rede|dependad|no dependencia|tp capital|id area|area|nu ano saeb)$"
)
# Célula com cara de código de variável: CO_ENTIDADE, tap_FUN, 1_CAT_FUN, TIPOLOCA, VL_PROJECAO_2009
_CELULA_CODIGO = re.compile(r"^[A-Za-z0-9]+(?:_[A-Za-z0-9]+)+$|^[A-Z][A-Z0-9]{3,}$")
_MAX_LINHAS_PROCURA = 40


# --- Texto -----------------------------------------------------------------------
def normalizar(texto) -> str:
    """minúsculas, sem acento, sem º/ª, só letras/números/espaços. '1º ao 5º Ano' -> '1 ao 5 ano'."""
    if texto is None or (isinstance(texto, float) and pd.isna(texto)):
        return ""
    t = str(texto).replace("º", "").replace("ª", "").replace("°", "")
    t = unicodedata.normalize("NFKD", t)
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = re.sub(r"[^a-zA-Z0-9]+", " ", t).lower().strip()
    return t


def limpar_codigo(valor) -> str:
    """Código como texto sem '.0' (Excel costuma guardar códigos como número)."""
    if valor is None or (isinstance(valor, float) and pd.isna(valor)):
        return ""
    s = str(valor).strip()
    return s[:-2] if s.endswith(".0") else s


def para_numero(serie: pd.Series) -> pd.Series:
    """Converte para número aceitando vírgula decimal; '-', '*', 'ND' viram NaN."""
    return pd.to_numeric(serie.astype(str).str.strip().str.replace(",", ".", regex=False), errors="coerce")


# --- Dicionário ------------------------------------------------------------------
def carregar_dicionario(caminho: str | Path = DICIONARIO_PADRAO) -> pd.DataFrame:
    return pd.read_csv(caminho, dtype=str, keep_default_na=False, encoding="utf-8")


_REGEX_ANO = re.compile(r"(?<!\d)(20\d\d)\d?(?!\d)")  # aceita '20211' (2021 + nota de rodapé)


def mapear_colunas(nomes: list[str], tipo: str, dicionario: pd.DataFrame | None = None, com_ano: bool = False):
    """
    Para cada nome de coluna (já com os níveis juntos), acha a regra do dicionário.
    Devolve (mapa {posição: nome_padrão}, não_usadas [nomes], duplicadas [nomes]).
    Regras do tipo vêm antes das regras 'comum'; vale a primeira que casar.
    As regras 'comum' (identificação) são testadas no nome inteiro e também em cada nível
    separado, para que um nível extra ('Código da Escola | CO_ENTIDADE') não impeça o casamento.
    Com com_ano=True (IDEB, que traz um bloco de colunas por ano) o ano achado no nome
    é anexado ao destino: 'ideb__2019'. Vale o ano do nível mais baixo que tiver ano
    ('Metas do 1º ciclo (2007-2021) | 2009' -> 2009).
    """
    dic = carregar_dicionario() if dicionario is None else dicionario
    regras = pd.concat([dic[dic["tipo_base"] == tipo], dic[dic["tipo_base"] == "comum"]])
    regras = list(regras.itertuples(index=False))
    mapa, usados, nao_usadas, duplicadas = {}, set(), [], []
    for pos, nome in enumerate(nomes):
        partes = [p for p in (normalizar(x) for x in str(nome).split(" | ")) if p]
        texto = " | ".join(partes)
        destino = None
        for r in regras:
            candidatos = [texto] + (partes if r.tipo_base == "comum" and len(partes) > 1 else [])
            for cand in candidatos:
                m = re.search(r.incluir, cand)
                if m and not (r.excluir and re.search(r.excluir, cand)):
                    destino = m.expand(r.nome_coluna)
                    break
            if destino is None:
                continue
            if com_ano and r.tipo_base != "comum":
                ano = next((ma.group(1) for p in reversed(partes) if (ma := _REGEX_ANO.search(p))), None)
                if ano:
                    destino = f"{destino}__{ano}"
            break
        if destino is None:
            nao_usadas.append(nome)
        elif destino in usados:
            duplicadas.append(f"{destino} <- {nome}")
        else:
            usados.add(destino)
            mapa[pos] = destino
    return mapa, nao_usadas, duplicadas


def renomear_colunas(df: pd.DataFrame, tipo: str, dicionario: pd.DataFrame | None = None) -> pd.DataFrame:
    """Renomeia pelo dicionário e descarta as colunas que ele não lista."""
    nomes = [str(c) for c in df.columns]
    mapa, _, _ = mapear_colunas(nomes, tipo, dicionario)
    saida = df.iloc[:, list(mapa.keys())].copy()
    saida.columns = list(mapa.values())
    return saida


# --- Leitura ---------------------------------------------------------------------
# 1º dígito do código IBGE da UF -> região (nome da aba nos arquivos antigos, já normalizado)
_REGIAO_DA_UF = {"1": "norte", "2": "nordeste", "3": "sudeste", "4": "sul", "5": "centro oeste"}


def escolher_abas(caminho: Path, cod_uf: str | None = None) -> list[str]:
    """
    Arquivos antigos (2007-2011) vêm uma aba por região: lê só a região do estado da escola
    analisada ('Sudeste' para MG). Nos demais, lê a primeira aba que não seja dicionário.
    """
    regiao = _REGIAO_DA_UF.get((cod_uf or escola_alvo.atual().cod_uf)[:1], "sudeste")
    ext = caminho.suffix.lower()
    if ext == ".csv":
        return [""]
    if ext == ".xlsx":
        import openpyxl
        wb = openpyxl.load_workbook(caminho, read_only=True)
        abas = list(wb.sheetnames)
        wb.close()
    else:
        import xlrd
        book = xlrd.open_workbook(caminho, on_demand=True)
        abas = book.sheet_names()
        book.release_resources()
    for a in abas:
        if normalizar(a) == regiao:
            return [a]
    for a in abas:
        if not normalizar(a).startswith("dicionario"):
            return [a]
    return abas[:1]


def _iterar_linhas(caminho: Path, aba: str) -> Iterator[tuple]:
    ext = caminho.suffix.lower()
    if ext == ".xlsx":
        import openpyxl
        wb = openpyxl.load_workbook(caminho, read_only=True, data_only=True)
        ws = wb[aba]
        ws.reset_dimensions()
        yield from ws.iter_rows(values_only=True)
        wb.close()
    elif ext == ".xls":
        import xlrd
        book = xlrd.open_workbook(caminho, on_demand=True)
        sh = book.sheet_by_name(aba)
        for i in range(sh.nrows):
            yield tuple(None if v == "" else v for v in sh.row_values(i))
        book.release_resources()
    elif ext == ".csv":
        for enc in ("utf-8-sig", "latin-1"):
            try:
                with open(caminho, newline="", encoding=enc) as f:
                    amostra = f.read(4096)
                    f.seek(0)
                    dialeto = csv.Sniffer().sniff(amostra, delimiters=";,\t|")
                    for linha in csv.reader(f, dialeto):
                        yield tuple(v if v != "" else None for v in linha)
                return
            except UnicodeDecodeError:
                continue
    else:
        raise ValueError(f"Formato não suportado: {ext}")


def _achar_linhas_cabecalho(linhas: list[tuple]) -> tuple[int, int]:
    """(linha dos rótulos, primeira linha de dados). Procura 'Código da Escola' e o 1º código de 8 dígitos."""
    for i, linha in enumerate(linhas[:_MAX_LINHAS_PROCURA]):
        for j, cel in enumerate(linha):
            if normalizar(cel) in _ROTULOS_COD_ESCOLA:
                for k in range(i + 1, min(len(linhas), i + 8)):
                    if re.fullmatch(r"\d{8}", limpar_codigo(linhas[k][j] if j < len(linhas[k]) else None)):
                        return i, k
    raise ValueError("Não encontrei a linha de cabeçalho ('Código da Escola'). O arquivo é do tipo escolhido?")


def _eh_linha_de_codigos(linha) -> bool:
    """Linha de nomes de variável (CO_ENTIDADE, tap_FUN, 1_CAT_FUN...) e não de rótulos para pessoas."""
    cel = [str(c).strip() for c in linha if c is not None and str(c).strip()]
    if len(cel) < 3:
        return False
    return sum(bool(_CELULA_CODIGO.match(c)) for c in cel) / len(cel) >= 0.7


def _separar_codigos(bloco: list[tuple]) -> tuple[list[tuple], list[str | None]]:
    """
    Tira do bloco de cabeçalho as linhas de códigos de variável e as linhas vazias
    (a 1ª linha, a dos rótulos, fica sempre). Devolve (bloco_limpo, códigos por coluna).
    """
    n = max(len(l) for l in bloco)
    codigos: list[str | None] = [None] * n
    limpo = [bloco[0]]
    for linha in bloco[1:]:
        if _eh_linha_de_codigos(linha):
            for j, c in enumerate(linha):
                if c is not None and str(c).strip():
                    codigos[j] = str(c).strip()
        elif any(normalizar(c) for c in linha):
            limpo.append(linha)
    return limpo, codigos


def _montar_nomes(bloco: list[tuple]) -> list[str]:
    """
    Junta os níveis do cabeçalho. A linha de rótulos (1ª do bloco) é a referência dos grupos:
    o grupo vale até o próximo grupo (células mescladas). As linhas do meio herdam o rótulo
    dentro do grupo; a última linha (subcabeçalho) não herda nada.
    Linhas de códigos de variável e linhas vazias são ignoradas (ver _separar_codigos).
    """
    n = max(len(l) for l in bloco)
    bloco, _ = _separar_codigos(bloco)
    bloco = [list(l) + [None] * (n - len(l)) for l in bloco]
    topo = bloco[0]
    ultimo_id = max((j for j, c in enumerate(topo) if _ROTULOS_IDENTIFICACAO.match(normalizar(c))), default=-1)
    grupo, g = [], -1
    for j in range(n):
        if j > ultimo_id and normalizar(topo[j]):
            g += 1
        grupo.append(g if j > ultimo_id else -1)
    niveis = [topo[:]]
    for r in range(1, len(bloco)):
        linha = bloco[r][:]
        if r < len(bloco) - 1:  # linhas do meio: herdam dentro do grupo
            for j in range(ultimo_id + 1, n):
                if not normalizar(linha[j]) and j > 0 and grupo[j] == grupo[j - 1]:
                    linha[j] = linha[j - 1]
        niveis.append(linha)
    # grupo do topo herdado ao longo do span
    for j in range(ultimo_id + 1, n):
        if not normalizar(topo[j]) and j > 0 and grupo[j] == grupo[j - 1]:
            niveis[0][j] = niveis[0][j - 1]
    nomes = []
    for j in range(n):
        partes = []
        for nivel in niveis:
            t = nivel[j]
            if normalizar(t) and (not partes or normalizar(partes[-1]) != normalizar(t)):
                partes.append(str(t).strip())
        nomes.append(" | ".join(partes) if partes else f"coluna_{j}")
    return nomes


def ler_arquivo(caminho: str | Path, apenas_uf: bool = True, cod_uf: str | None = None) -> pd.DataFrame:
    """
    Lê uma planilha do INEP e devolve um DataFrame de texto com o cabeçalho já montado.
    Com apenas_uf=True mantém só as escolas do estado da escola analisada (código IBGE da UF,
    ex.: 31 = MG, que é o início do código do município e do código INEP da escola).
    """
    caminho = Path(caminho)
    prefixo_uf = cod_uf or escola_alvo.atual().cod_uf
    quadros, titulo = [], ""
    abas = escolher_abas(caminho, prefixo_uf)
    for aba in abas:
        it = _iterar_linhas(caminho, aba)
        buffer = []
        for linha in it:
            buffer.append(linha)
            if len(buffer) >= _MAX_LINHAS_PROCURA:
                break
        r_rot, r_dados = _achar_linhas_cabecalho(buffer)
        nomes = _montar_nomes(buffer[r_rot:r_dados])
        _, codigos = _separar_codigos(buffer[r_rot:r_dados])
        if not titulo:
            titulo = " ".join(normalizar(c) for l in buffer[:r_rot] for c in l if normalizar(c))
        rotulos = [normalizar(c) for c in buffer[r_rot]]
        pos_mun = next((j for j, r in enumerate(rotulos) if r in _ROTULOS_COD_MUNICIPIO), None)
        pos_esc = next(j for j, r in enumerate(rotulos) if r in _ROTULOS_COD_ESCOLA)
        linhas_ok = []

        def aceitar(l):
            cod_esc = limpar_codigo(l[pos_esc] if pos_esc < len(l) else None)
            if not re.fullmatch(r"\d{8}", cod_esc):
                return False  # rodapé, notas, linhas vazias
            if not apenas_uf:
                return True
            if pos_mun is not None and pos_mun < len(l):
                return limpar_codigo(l[pos_mun]).startswith(prefixo_uf)
            return cod_esc.startswith(prefixo_uf)

        resto = buffer[r_dados:]
        for l in resto:
            if aceitar(l):
                linhas_ok.append(l)
        for l in it:
            if aceitar(l):
                linhas_ok.append(l)
        n = len(nomes)
        dados = [list(l[:n]) + [None] * (n - len(l)) for l in linhas_ok]
        quadros.append(pd.DataFrame(dados, columns=nomes, dtype=object))
    saida = pd.concat(quadros, ignore_index=True)
    saida.attrs["titulo"] = titulo  # títulos acima do cabeçalho (normalizados), usados p/ conferir o tipo da base
    saida.attrs["aba"] = " ".join(a for a in abas if a)  # nome da aba lida (ajuda a saber a etapa do IDEB)
    saida.attrs["codigos_variaveis"] = dict(zip(nomes, codigos))  # só para conferência
    return saida


# --- Padronização dos textos de identificação ------------------------------------
# Algumas edições trazem códigos do Censo/SAEB em vez do texto (INSE 2015-2023: TP_LOCALIZACAO,
# TP_DEPENDENCIA, TP_TIPO_REDE). Sem isso a mesma coluna fica com número e texto misturados.
_LOCALIZACAO = {"1": "Urbana", "2": "Rural"}
_DEPENDENCIA = {"1": "Federal", "2": "Estadual", "3": "Municipal", "4": "Privada",
                "Particular": "Privada", "PARTICULAR": "Privada"}  # bases até 2015 usam "Particular"
COLUNAS_TEXTO = ("nome_municipio", "nome_escola", "localizacao", "dependencia", "inse_classificacao", "edicao")


def _texto(valor, codigos: dict | None = None):
    s = limpar_codigo(valor).strip()
    if not s or s in {"-", "--", "*", "nan", "None"}:
        return None
    if codigos is not None:
        if s in codigos:
            return codigos[s]
        if s.isupper():  # 'ESTADUAL' -> 'Estadual'
            return s.capitalize()
    return s


def padronizar_textos(df: pd.DataFrame) -> pd.DataFrame:
    """Localização/dependência por extenso, nomes sempre texto, nome de município que é código vira vazio."""
    df = df.copy()
    if "localizacao" in df.columns:
        df["localizacao"] = df["localizacao"].map(lambda v: _texto(v, _LOCALIZACAO))
    if "dependencia" in df.columns:
        df["dependencia"] = df["dependencia"].map(lambda v: _texto(v, _DEPENDENCIA))
    for c in COLUNAS_TEXTO:
        if c in df.columns and c not in ("localizacao", "dependencia"):
            df[c] = df[c].map(_texto)
    if "nome_municipio" in df.columns:  # INSE 2015 traz o código IBGE na coluna NOME_MUNICIPIO
        df["nome_municipio"] = df["nome_municipio"].map(lambda s: None if isinstance(s, str) and s.isdigit() else s)
    return df


def _unificar_nome_municipio(df: pd.DataFrame) -> pd.DataFrame:
    """Um nome por código de município (o da edição mais recente), preenchendo os vazios."""
    if not {"nome_municipio", "cod_municipio"} <= set(df.columns):
        return df
    ref = df.dropna(subset=["nome_municipio"])
    if "ano" in ref.columns:
        ref = ref.sort_values("ano")
    nomes = ref.groupby("cod_municipio")["nome_municipio"].last()
    df = df.copy()
    df["nome_municipio"] = df["cod_municipio"].map(nomes).fillna(df["nome_municipio"])
    return df


# --- Filtros e saída -------------------------------------------------------------
def filtrar_escola(df: pd.DataFrame, cod_escola: str | None = None) -> pd.DataFrame:
    cod_escola = cod_escola or escola_alvo.atual().cod_escola
    return df[df["cod_escola"].map(limpar_codigo) == cod_escola]


def filtrar_municipio(df: pd.DataFrame, cod_municipio: str | None = None) -> pd.DataFrame:
    cod_municipio = cod_municipio or escola_alvo.atual().cod_municipio
    return df[df["cod_municipio"].map(limpar_codigo) == cod_municipio]


_CODIGOS_UF = {cod for cod, _ in config.UFS.values()}


def uf_das_linhas(df: pd.DataFrame) -> pd.Series:
    """Código IBGE da UF de cada linha (coluna cod_uf ou início do cod_municipio).

    Códigos anonimizados (SAEB pós-LGPD: municípios 60xxxxx-63xxxxx) não têm UF válida e viram
    NaN: o arquivo já foi filtrado pelo estado na leitura, então essas linhas são tratadas como
    do estado carregado.
    """
    if "cod_municipio" in df.columns:
        uf = df["cod_municipio"].map(limpar_codigo).str[:2]
    else:
        uf = pd.Series("", index=df.index)
    if "cod_uf" in df.columns:
        uf = df["cod_uf"].map(limpar_codigo).where(lambda s: s != "", uf)
    return uf.where(uf.isin(_CODIGOS_UF))


def marcar_recortes(df: pd.DataFrame, alvo: escola_alvo.EscolaAlvo | None = None) -> pd.DataFrame:
    """Colunas booleanas que o dashboard usa para comparar escola x município x estado.

    is_escola = a escola analisada; is_municipio = escolas do município dela.
    (is_nova_lima é o nome antigo de is_municipio e é descartado.)
    """
    alvo = alvo or escola_alvo.atual()
    df = df.drop(columns=["is_nova_lima"], errors="ignore").copy()
    df["is_escola"] = df["cod_escola"].map(limpar_codigo) == alvo.cod_escola
    df["is_municipio"] = df["cod_municipio"].map(limpar_codigo) == alvo.cod_municipio
    return df


def salvar_parquet(df: pd.DataFrame, caminho: str | Path, chaves_ano: bool = True) -> Path:
    """
    Salva em Parquet. Se o arquivo já existe, troca só os anos presentes em df
    (reenviar uma edição não duplica linhas) e mantém os demais.
    Nas tabelas de escolas (com cod_municipio) a troca é por ano E estado: enviar a base de
    outro estado não apaga as escolas já carregadas dos demais.
    """
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    if caminho.exists() and chaves_ano and "ano" in df.columns:
        antigo = pd.read_parquet(caminho)
        trocar = antigo["ano"].isin(df["ano"].unique())
        if "cod_municipio" in df.columns and "cod_municipio" in antigo.columns:
            ufs = set(uf_das_linhas(df).fillna("??"))
            trocar &= uf_das_linhas(antigo).fillna("??").isin(ufs)
        if "etapa_ideb" in df.columns:  # IDEB: um arquivo por etapa; tabelas antigas eram só dos anos iniciais
            etapa_antiga = antigo["etapa_ideb"] if "etapa_ideb" in antigo.columns else pd.Series(None, index=antigo.index)
            antigo["etapa_ideb"] = etapa_antiga.fillna("anos_iniciais")
            trocar &= antigo["etapa_ideb"].isin(df["etapa_ideb"].unique())
        elif {"nivel", "etapa"} <= set(df.columns) and {"nivel", "etapa"} <= set(antigo.columns):
            # formato longo: troca só os pares (ano, etapa) que vieram no arquivo novo
            novos = set(zip(df["ano"].astype(int), df["etapa"]))
            trocar = pd.Series([(int(a), e) in novos for a, e in zip(antigo["ano"], antigo["etapa"])],
                               index=antigo.index)
        df = pd.concat([antigo[~trocar], df], ignore_index=True)
    if {"cod_escola", "cod_municipio"} <= set(df.columns):
        df = marcar_recortes(df)  # marcações sempre da escola analisada no momento
    df = _unificar_nome_municipio(padronizar_textos(df))
    # garantia final: coluna de texto nunca sai com número misturado (o Parquet recusa)
    for c in df.columns:
        if df[c].dtype == object:
            df[c] = df[c].map(lambda v: None if v is None or (isinstance(v, float) and pd.isna(v)) else str(v))
    colunas_ord = [c for c in ("ano", "cod_escola", "indicador", "etapa", "nivel") if c in df.columns]
    df = df.sort_values(colunas_ord).reset_index(drop=True)
    df.to_parquet(caminho, index=False)
    return caminho
