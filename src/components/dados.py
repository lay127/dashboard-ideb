"""Camada de dados do painel: lê os Parquets e entrega séries, números e frases prontos.

Não importa Streamlit nem Plotly, então dá para testar com pytest sem abrir o painel.

Formato dos Parquets (um por indicador, gerados pelo tratamento):
    ano | nivel (escola, municipio, estado) | etapa | indicador | valor | fonte
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from src.components.rotulos import (
    ESCOLA,
    ESTADO,
    INFRA,
    INSE_ATE_2015,
    INSE_DESDE_2019,
    MARCO_INTEGRAL,
    MUNICIPIO,
    NIVEIS,
    ROMANOS,
    ROTULOS_CURTOS,
    ROTULOS_NIVEL,
)
from src import escola_alvo


def _nome_mun() -> str:
    return ROTULOS_CURTOS[MUNICIPIO]


def _nome_uf() -> str:
    return ROTULOS_CURTOS[ESTADO]

NOMES_BASES = ("ideb", "rendimento", "tdi", "had", "atu", "inse", "censo")
COLUNAS = ["ano", "nivel", "etapa", "indicador", "valor", "fonte"]


# --------------------------------------------------------------------------------------
# Leitura
# --------------------------------------------------------------------------------------
def carregar_bases(pasta: str | Path) -> dict[str, pd.DataFrame]:
    """Lê data/processed/<base>.parquet. Base que ainda não existe vira tabela vazia."""
    bases = {}
    for nome in NOMES_BASES:
        arq = Path(pasta) / f"{nome}.parquet"
        bases[nome] = pd.read_parquet(arq) if arq.exists() else pd.DataFrame(columns=COLUNAS)
    return bases


def assinatura_pasta(pasta: str | Path) -> tuple:
    """Muda sempre que um Parquet é atualizado (usada para renovar o cache do Streamlit)."""
    pasta = Path(pasta)
    arqs = [pasta / f"{n}.parquet" for n in NOMES_BASES] + [pasta / "escolas" / "ideb.parquet"]
    return tuple((a.name, a.stat().st_mtime_ns if a.exists() else 0) for a in arqs) + \
        (("escola", escola_alvo.assinatura()),)


def carregar_panorama_ideb(pasta: str | Path, alvo: escola_alvo.EscolaAlvo | None = None) -> pd.DataFrame:
    """IDEB de todas as escolas do estado da escola analisada (data/processed/escolas/ideb.parquet)."""
    colunas = ["ano", "ideb", "dependencia", "is_escola", "etapa_ideb"]
    arq = Path(pasta) / "escolas" / "ideb.parquet"
    if not arq.exists():
        return pd.DataFrame(columns=colunas)
    alvo = alvo or escola_alvo.atual()
    import pyarrow.parquet as pq
    existentes = set(pq.read_schema(arq).names)
    ler = ["ano", "ideb", "dependencia", "cod_escola", "cod_municipio"] + (["etapa_ideb"] if "etapa_ideb" in existentes else [])
    d = pd.read_parquet(arq, columns=ler)
    d = d[d["cod_municipio"].astype(str).str.startswith(alvo.cod_uf)].copy()
    d["is_escola"] = d["cod_escola"].astype(str) == alvo.cod_escola
    d["etapa_ideb"] = d["etapa_ideb"].fillna("anos_iniciais") if "etapa_ideb" in d.columns else "anos_iniciais"
    return d[colunas].reset_index(drop=True)


# --------------------------------------------------------------------------------------
# Etapas disponíveis
# --------------------------------------------------------------------------------------
_ORDEM_ETAPAS = ("anos_iniciais", "5_ano", "anos_finais", "ensino_medio", "fundamental")


def etapas_ideb(bases: dict[str, pd.DataFrame]) -> list[str]:
    """Etapas do IDEB com resultado da escola (anos iniciais, anos finais, ensino médio)."""
    d = bases.get("ideb")
    if d is None or d.empty:
        return []
    tem = set(d.loc[(d["nivel"] == ESCOLA) & (d["indicador"] == "ideb"), "etapa"])
    return [e for e in ("anos_iniciais", "anos_finais", "ensino_medio") if e in tem]


def etapas_indicadores(bases: dict[str, pd.DataFrame]) -> list[str]:
    """Etapas com dado da escola em aprovação, distorção, horas-aula ou alunos por turma."""
    tem = set()
    for nome in ("rendimento", "tdi", "had", "atu"):
        d = bases.get(nome)
        if d is not None and len(d):
            tem |= set(d.loc[d["nivel"] == ESCOLA, "etapa"])
    return [e for e in _ORDEM_ETAPAS if e in tem]


# --------------------------------------------------------------------------------------
# Formatação (números do jeito brasileiro: 6,9 e 1.234)
# --------------------------------------------------------------------------------------
def fmt(valor, casas: int = 1, sufixo: str = "") -> str:
    if valor is None or pd.isna(valor):
        return "–"
    texto = f"{valor:,.{casas}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return texto + sufixo


def fmt_delta(valor: float, casas: int = 1) -> str:
    """+0,1 / -0,2 (o Streamlit escolhe a seta pelo primeiro caractere)."""
    return f"{valor:+.{casas}f}".replace(".", ",")


def _lista_anos(anos) -> str:
    anos = [str(int(a)) for a in anos]
    return anos[0] if len(anos) == 1 else ", ".join(anos[:-1]) + " e " + anos[-1]


# --------------------------------------------------------------------------------------
# Séries
# --------------------------------------------------------------------------------------
def serie(df: pd.DataFrame, indicador: str, etapa: str | None = None,
          periodo: tuple[int, int] | None = None) -> pd.DataFrame:
    """Tabela larga: uma linha por ano; colunas escola, municipio, estado."""
    vazio = pd.DataFrame(columns=list(NIVEIS), dtype=float)
    vazio.index.name = "ano"
    if df is None or df.empty or "indicador" not in df.columns:
        return vazio
    d = df[df["indicador"] == indicador]
    if etapa is not None and "etapa" in d.columns:
        d = d[d["etapa"] == etapa]
    if d.empty:
        return vazio
    # mesmo resultado do pivot_table(aggfunc="mean"), mas mais rápido (pesa na versão do navegador)
    w = d.groupby(["ano", "nivel"])["valor"].mean().unstack("nivel").dropna(how="all")
    w = w.reindex(columns=list(NIVEIS)).sort_index()
    w.index = w.index.astype(int)
    w.index.name = "ano"
    if periodo is not None:
        w = w.loc[(w.index >= periodo[0]) & (w.index <= periodo[1])]
    return w


def _validos(w: pd.DataFrame, col: str = ESCOLA) -> pd.Series:
    return w[col].dropna() if col in w.columns else pd.Series(dtype=float)


def ultimo_valor(w: pd.DataFrame, col: str = ESCOLA) -> tuple[int | None, float]:
    s = _validos(w, col)
    return (int(s.index[-1]), float(s.iloc[-1])) if len(s) else (None, np.nan)


def valor_anterior(w: pd.DataFrame, col: str = ESCOLA) -> tuple[int | None, float]:
    s = _validos(w, col)
    return (int(s.index[-2]), float(s.iloc[-2])) if len(s) > 1 else (None, np.nan)


def valor_em(w: pd.DataFrame, ano: int | None, col: str) -> float:
    if ano is None or col not in w.columns or ano not in w.index:
        return np.nan
    return float(w.at[ano, col])


def anos_disponiveis(bases: dict[str, pd.DataFrame]) -> tuple[int, int]:
    """Menor e maior ano com dado da escola em qualquer base (limites do filtro de período)."""
    anos = []
    for df in bases.values():
        if len(df) and {"ano", "nivel"}.issubset(df.columns):
            anos += df.loc[df["nivel"] == ESCOLA, "ano"].astype(int).tolist()
    return (min(anos), max(anos)) if anos else (2005, 2025)


# --------------------------------------------------------------------------------------
# Indicadores-chave (cartões do topo)
# --------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Kpi:
    rotulo: str
    valor: str
    delta: str | None
    delta_cor: str   # "normal", "inverse" ou "off" (valores do st.metric)
    ajuda: str
    comparacao: str


# rótulo, base, indicador, etapa ("etapa" = a escolhida no filtro), sufixo, melhor, ajuda
_KPIS = (
    ("IDEB", "ideb", "ideb", "etapa_ideb", "", "mais",
     "Índice de 0 a 10 que combina a nota no SAEB e a aprovação dos alunos da etapa escolhida. "
     "Divulgado de dois em dois anos."),
    ("Aprovação", "rendimento", "taxa_aprovacao", "etapa", "%", "mais",
     "Percentual de alunos aprovados no fim do ano letivo."),
    ("Distorção idade-série", "tdi", "tdi", "etapa", "%", "menos",
     "Percentual de alunos com 2 anos ou mais de atraso em relação à idade esperada para a série."),
    ("Horas-aula por dia", "had", "had", "etapa", " h", "mais",
     "Média de horas-aula diárias dos alunos."),
    ("Alunos por turma", "atu", "atu", "etapa", "", "neutro",
     "Média de alunos por turma. Não há valor 'certo': depende da proposta pedagógica."),
)
_COR_DELTA = {"mais": "normal", "menos": "inverse", "neutro": "off"}


def montar_kpis(bases: dict[str, pd.DataFrame], etapa: str, ano_fim: int,
                etapa_ideb: str = "anos_iniciais") -> list[Kpi]:
    kpis = []
    for rotulo, base, ind, etapa_fixa, sufixo, melhor, ajuda in _KPIS:
        et = {"etapa": etapa, "etapa_ideb": etapa_ideb}.get(etapa_fixa, etapa_fixa)
        w = serie(bases.get(base), ind, et, (0, ano_fim))
        ano, v = ultimo_valor(w)
        if ano is None:
            kpis.append(Kpi(rotulo, "–", None, "off", ajuda, "Sem dados neste período"))
            continue
        ano_ant, ant = valor_anterior(w)
        delta = None
        if ano_ant is not None:
            dif = round(v - ant, 1)
            delta = f"{fmt_delta(dif)}{sufixo.replace('%', ' p.p.')} vs {ano_ant}" if dif else f"0,0 vs {ano_ant}"
        cor = _COR_DELTA[melhor] if delta and not delta.startswith("0,0") else "off"
        nl, mg = valor_em(w, ano, MUNICIPIO), valor_em(w, ano, ESTADO)
        comp = f"{_nome_mun()} {fmt(nl, 1, sufixo)} · {_nome_uf()} {fmt(mg, 1, sufixo)}"
        kpis.append(Kpi(f"{rotulo} · {ano}", fmt(v, 1, sufixo), delta, cor, ajuda, comp))
    return kpis


# --------------------------------------------------------------------------------------
# Respostas curtas para as perguntas de gestão (uma frase por gráfico, calculada dos dados)
# --------------------------------------------------------------------------------------
def frase_comparacao(w: pd.DataFrame, abertura: str, casas: int = 1, sufixo: str = "") -> str:
    """'Em 2025, a aprovação foi de 100,0%: acima de Nova Lima (99,6%) e acima de MG (99,2%).'"""
    ano, v = ultimo_valor(w)
    if ano is None:
        return "Sem dados no período escolhido."
    partes = []
    for col, nome in ((MUNICIPIO, _nome_mun()), (ESTADO, _nome_uf())):
        ref = valor_em(w, ano, col)
        if pd.notna(ref):
            partes.append(f"{_relacao(v, ref)} de {nome} ({fmt(ref, casas, sufixo)})")
    texto = f"Em {ano}, {abertura} {fmt(v, casas, sufixo)}"
    return texto + (": " + " e ".join(partes) + "." if partes else ".")


def resposta_meta(bases: dict[str, pd.DataFrame], periodo: tuple[int, int], etapa_ideb: str = "anos_iniciais") -> str:
    dm = diferenca_meta(bases, periodo, etapa_ideb)
    if dm.empty:
        return "Não há meta do IDEB definida no período escolhido."
    abaixo = [int(a) for a in dm.index[dm["diferenca"] < 0]]
    if not abaixo:
        return f"A escola atingiu a meta em todos os {len(dm)} ciclos com meta definida."
    atingiu = len(dm) - len(abaixo)
    return f"A escola atingiu a meta em {atingiu} de {len(dm)} ciclos. Ficou abaixo em {_lista_anos(abaixo)}."


# --------------------------------------------------------------------------------------
# IDEB e metas
# --------------------------------------------------------------------------------------
def diferenca_meta(bases: dict[str, pd.DataFrame], periodo: tuple[int, int],
                   etapa_ideb: str = "anos_iniciais") -> pd.DataFrame:
    """Resultado da escola menos a meta, nos ciclos em que há meta."""
    ideb = serie(bases.get("ideb"), "ideb", etapa_ideb, periodo)[ESCOLA]
    meta = serie(bases.get("ideb"), "meta_ideb", etapa_ideb, periodo)[ESCOLA]
    t = pd.DataFrame({"ideb": ideb, "meta": meta}).dropna()
    t["diferenca"] = (t["ideb"].round(1) - t["meta"].round(1)).round(1)
    t.index.name = "ano"
    return t


def _relacao(v: float, ref: float) -> str:
    d = v - ref
    return "acima" if d > 0.05 else "abaixo" if d < -0.05 else "no mesmo nível"


def leituras(bases: dict[str, pd.DataFrame], etapa: str, periodo: tuple[int, int],
             etapa_ideb: str = "anos_iniciais") -> list[str]:
    """Frases do 'Em resumo', calculadas a partir dos dados (nada escrito à mão com número)."""
    frases: list[str] = []
    ideb = serie(bases.get("ideb"), "ideb", etapa_ideb, periodo)
    ano, v = ultimo_valor(ideb)
    if ano is None:
        return ["Ainda não há dados do IDEB no período escolhido."]

    comp = []
    for col, nome in ((MUNICIPIO, f"a rede municipal de {_nome_mun()}"),
                      (ESTADO, f"a média das escolas municipais de {_nome_uf()}")):
        ref = valor_em(ideb, ano, col)
        if pd.notna(ref):
            rel = _relacao(v, ref)
            comp.append(f"{rel} d{nome} ({fmt(ref)})")
    frase = f"**O IDEB de {ano} foi {fmt(v)}**"
    frases.append(frase + (": " + " e ".join(comp) + "." if comp else "."))

    ano_ant, ant = valor_anterior(ideb)
    s = _validos(ideb)
    melhor = s[s == s.max()]
    trecho = ""
    if ano_ant is not None:
        dif = round(v - ant, 1)
        movimento = "subiu" if dif > 0 else "caiu" if dif < 0 else "ficou igual"
        trecho = f"Em relação a {ano_ant} ({fmt(ant)}), o IDEB {movimento}" + (f" {fmt(abs(dif))}." if dif else ".")
    frases.append(f"{trecho} O melhor resultado do período foi {fmt(s.max())}, em {_lista_anos(melhor.index)}.".strip())

    dm = diferenca_meta(bases, periodo, etapa_ideb)
    if len(dm):
        atingiu = int((dm["diferenca"] >= 0).sum())
        frases.append(
            f"A escola atingiu a meta do IDEB em **{atingiu} de {len(dm)} ciclos** com meta definida "
            f"({dm.index.min()}–{dm.index.max()})."
        )

    p = _validos(serie(bases.get("ideb"), "indicador_rendimento_p", etapa_ideb, periodo)).tail(3)
    if len(p) == 3 and p.min() >= 0.98:
        frases.append(
            f"Nos três últimos ciclos ({p.index[0]}–{p.index[-1]}) o rendimento escolar ficou acima de 98%: "
            "com a aprovação perto do teto, **o IDEB passa a depender sobretudo da nota no SAEB**."
        )
    elif len(p) and p.iloc[-1] < 0.95:
        frases.append(
            f"O indicador de rendimento em {p.index[-1]} foi {fmt(p.iloc[-1] * 100, 0, '%')}: "
            "melhorar o fluxo escolar também eleva o IDEB."
        )

    if not escola_alvo.atual().eh_padrao:  # o tempo integral (jul/2022) é um marco só da David Finlay
        return frases
    had = serie(bases.get("had"), "had", etapa, periodo)
    ano_h, vh = ultimo_valor(had)
    antes = _validos(had)
    antes = antes[antes.index < int(MARCO_INTEGRAL[0])]  # até 2021; 2022 já foi o ano da mudança
    if ano_h is not None and len(antes) and vh >= antes.iloc[-1] + 0.5:
        frases.append(
            f"A jornada diária média passou de {fmt(antes.iloc[-1])} h ({antes.index[-1]}) para {fmt(vh)} h ({ano_h}), "
            "depois do início do tempo integral (jul/2022)."
        )
    return frases


# --------------------------------------------------------------------------------------
# Pontos de atenção (recomendações práticas, calculadas dos dados)
# --------------------------------------------------------------------------------------
# Séries que antecedem a prova do SAEB em cada etapa do IDEB
_SERIES_ANTES_DO_SAEB = {"anos_iniciais": "4º e 5º anos", "anos_finais": "8º e 9º anos",
                         "ensino_medio": "2ª e 3ª séries do ensino médio"}


def _ultimos_dois(w: pd.DataFrame, col: str = ESCOLA) -> tuple:
    s = _validos(w, col)
    if len(s) < 2:
        return None
    return int(s.index[-2]), float(s.iloc[-2]), int(s.index[-1]), float(s.iloc[-1])


def pontos_de_atencao(bases: dict[str, pd.DataFrame], etapa: str, periodo: tuple[int, int],
                      etapa_ideb: str = "anos_iniciais", maximo: int = 4) -> list[str]:
    """
    Sugestões de ação a partir dos dados (regras simples, na ordem de prioridade). O tom é de sugestão
    para a equipe, não de cobrança. Sem nenhum alerta, devolve uma frase de manutenção.
    """
    pontos: list[str] = []
    nome_mun = _nome_mun()

    # 1. IDEB abaixo da meta, se o último ciclo divulgado tem meta (as metas do INEP vão até 2021)
    dm = diferenca_meta(bases, periodo, etapa_ideb)
    ultimo_ideb, _ = ultimo_valor(serie(bases.get("ideb"), "ideb", etapa_ideb, periodo))
    if len(dm) and int(dm.index[-1]) == ultimo_ideb and dm["diferenca"].iloc[-1] < 0:
        ano, r = int(dm.index[-1]), dm.iloc[-1]
        p = valor_em(serie(bases.get("ideb"), "indicador_rendimento_p", etapa_ideb, periodo), ano, ESCOLA)
        caminho = ("Como a aprovação já está perto de 100%, o caminho para subir o IDEB passa pelas notas do SAEB."
                   if pd.notna(p) and p >= 0.97 else
                   "Vale ver se pesou mais a nota do SAEB ou a aprovação (veja \"Como o IDEB é calculado\").")
        pontos.append(f"O IDEB de {ano} ({fmt(r['ideb'])}) ficou abaixo da meta ({fmt(r['meta'])}). {caminho}")

    # 2. IDEB caiu em relação ao ciclo anterior
    u = _ultimos_dois(serie(bases.get("ideb"), "ideb", etapa_ideb, periodo))
    if u and u[3] - u[1] <= -0.3:
        pontos.append(f"O IDEB caiu de {fmt(u[1])} ({u[0]}) para {fmt(u[3])} ({u[2]}). Vale olhar as notas do SAEB "
                      "por disciplina e conversar com os professores das turmas avaliadas.")

    # 3. Notas do SAEB abaixo da rede municipal (ou do estado, se não houver município)
    for disciplina, ind in (("Matemática", "saeb_nota_mt"), ("Português", "saeb_nota_lp")):
        w = serie(bases.get("ideb"), ind, etapa_ideb, periodo)
        ano, v = ultimo_valor(w)
        if ano is None:
            continue
        for col, nome in ((MUNICIPIO, f"a rede municipal de {nome_mun}"), (ESTADO, f"as escolas municipais de {_nome_uf()}")):
            ref = valor_em(w, ano, col)
            if pd.notna(ref):
                if v <= ref - 5:
                    pontos.append(f"Em {ano}, a nota de {disciplina} no SAEB ({fmt(v, 0)}) ficou abaixo da de {nome} "
                                  f"({fmt(ref, 0)}). Pode ajudar reforçar {disciplina} nos "
                                  f"{_SERIES_ANTES_DO_SAEB.get(etapa_ideb, 'anos avaliados')}.")
                break

    # 4. Aprovação caiu ou ficou abaixo da rede municipal
    w = serie(bases.get("rendimento"), "taxa_aprovacao", etapa, periodo)
    u = _ultimos_dois(w)
    if u and u[3] - u[1] <= -1:
        pontos.append(f"A aprovação caiu de {fmt(u[1], 1, '%')} ({u[0]}) para {fmt(u[3], 1, '%')} ({u[2]}). "
                      "Vale olhar quais turmas concentraram reprovação e abandono.")
    else:
        ano, v = ultimo_valor(w)
        ref = valor_em(w, ano, MUNICIPIO) if ano else np.nan
        if ano and pd.notna(ref) and v <= ref - 1:
            pontos.append(f"Em {ano}, a aprovação ({fmt(v, 1, '%')}) ficou abaixo da rede municipal de {nome_mun} "
                          f"({fmt(ref, 1, '%')}). Vale olhar quais turmas concentraram reprovação.")

    # 5. Abandono no último ano
    ano, ab = ultimo_valor(serie(bases.get("rendimento"), "taxa_abandono", etapa, periodo))
    if ano and ab >= 1:
        pontos.append(f"Houve {fmt(ab, 1, '%')} de abandono em {ano}. Vale acompanhar a frequência e procurar as "
                      "famílias dos alunos que começam a faltar.")

    # 6. Distorção idade-série subiu
    u = _ultimos_dois(serie(bases.get("tdi"), "tdi", etapa, periodo))
    if u and u[3] - u[1] >= 1:
        pontos.append(f"A distorção idade-série subiu de {fmt(u[1], 1, '%')} ({u[0]}) para {fmt(u[3], 1, '%')} "
                      f"({u[2]}). Vale acompanhar de perto os alunos com atraso escolar (reforço e recuperação).")

    if not pontos:
        return ["Nos dados mais recentes não há quedas relevantes nem indicadores abaixo da rede municipal. Vale manter "
                "as práticas que sustentaram esses resultados e acompanhar a próxima divulgação do INEP."]
    return pontos[:maximo]


def composicao_ideb(bases: dict[str, pd.DataFrame], periodo: tuple[int, int],
                    etapa_ideb: str = "anos_iniciais") -> pd.DataFrame:
    """IDEB = nota padronizada do SAEB (N) x indicador de rendimento (P). Só a escola."""
    d = bases.get("ideb")
    t = pd.DataFrame({
        "IDEB": serie(d, "ideb", etapa_ideb, periodo)[ESCOLA],
        "Nota padronizada do SAEB (N)": serie(d, "saeb_nota_padronizada", etapa_ideb, periodo)[ESCOLA],
        "Rendimento (P)": serie(d, "indicador_rendimento_p", etapa_ideb, periodo)[ESCOLA],
    }).dropna(how="all")
    t.index.name = "Ano"
    return t


# --------------------------------------------------------------------------------------
# SAEB (vem do arquivo do IDEB, que traz a nota da escola em todos os ciclos)
# --------------------------------------------------------------------------------------
def notas_saeb(bases: dict[str, pd.DataFrame], periodo: tuple[int, int],
               etapa_ideb: str = "anos_iniciais") -> dict[str, pd.DataFrame]:
    d = bases.get("ideb")
    return {
        "Língua Portuguesa": serie(d, "saeb_nota_lp", etapa_ideb, periodo),
        "Matemática": serie(d, "saeb_nota_mt", etapa_ideb, periodo),
    }


def mensagem_saeb(notas: dict[str, pd.DataFrame]) -> str:
    lp, mt = notas["Língua Portuguesa"], notas["Matemática"]
    ano, vlp = ultimo_valor(lp)
    if ano is None:
        return "Notas do SAEB por disciplina"
    vmt = valor_em(mt, ano, ESCOLA)
    mg_lp, mg_mt = valor_em(lp, ano, ESTADO), valor_em(mt, ano, ESTADO)
    return (
        f"Em {ano}, a nota média da escola foi {fmt(vlp, 0)} em Português ({_nome_uf()}: {fmt(mg_lp, 0)}) "
        f"e {fmt(vmt, 0)} em Matemática ({_nome_uf()}: {fmt(mg_mt, 0)})"
    )


# --------------------------------------------------------------------------------------
# INSE (duas escalas diferentes: nunca juntar)
# --------------------------------------------------------------------------------------
def series_inse(bases: dict[str, pd.DataFrame], periodo: tuple[int, int]) -> dict[str, pd.DataFrame]:
    d = bases.get("inse")
    return {
        "Até 2015 (escala de 0 a 100)": serie(d, INSE_ATE_2015, None, periodo),
        "Desde 2019 (escala de 0 a 10)": serie(d, INSE_DESDE_2019, None, periodo),
    }


def mensagem_inse(series: dict[str, pd.DataFrame]) -> str:
    ultimo = None
    for w in series.values():
        ano, v = ultimo_valor(w)
        if ano is not None and (ultimo is None or ano > ultimo[0]):
            ultimo = (ano, v, w)
    if ultimo is None:
        return "Perfil socioeconômico das famílias (INSE)"
    ano, v, w = ultimo
    mg = valor_em(w, ano, ESTADO)
    base = f"Na edição {ano} do INSE, o nível socioeconômico das famílias da escola ({fmt(v)}) "
    if pd.isna(mg):
        return base + "foi calculado"
    return base + f"ficou {_relacao(v, mg)} da média das escolas municipais de {_nome_uf()} ({fmt(mg)})"


def edicoes_inse_com_niveis(bases: dict[str, pd.DataFrame]) -> list[int]:
    d = bases.get("inse")
    if d is None or d.empty:
        return []
    s = d[(d["indicador"] == "pc_nivel_1") & (d["nivel"] == ESCOLA)]["ano"].astype(int)
    return sorted(s.unique().tolist())


def distribuicao_inse(bases: dict[str, pd.DataFrame], ano: int) -> pd.DataFrame:
    """% de alunos em cada nível do INSE (I a VIII) na edição escolhida."""
    d = bases["inse"]
    linhas = {}
    for n, romano in ROMANOS.items():
        w = serie(d, f"pc_nivel_{n}", None, (ano, ano))
        linhas[f"Nível {romano}"] = {c: valor_em(w, ano, c) for c in NIVEIS}
    return pd.DataFrame(linhas).T[list(NIVEIS)]


def alunos_inse(bases: dict[str, pd.DataFrame], ano: int) -> float:
    return valor_em(serie(bases.get("inse"), "qtd_alunos_inse", None, (ano, ano)), ano, ESCOLA)


# --------------------------------------------------------------------------------------
# Panorama de MG (histograma do IDEB das escolas municipais)
# --------------------------------------------------------------------------------------
def _da_etapa(escolas: pd.DataFrame, etapa_ideb: str) -> pd.DataFrame:
    if "etapa_ideb" not in escolas.columns:
        return escolas if etapa_ideb == "anos_iniciais" else escolas.iloc[0:0]
    return escolas[escolas["etapa_ideb"].fillna("anos_iniciais") == etapa_ideb]


def panorama_mg(escolas: pd.DataFrame, ano: int, etapa_ideb: str = "anos_iniciais") -> dict | None:
    if escolas is None or escolas.empty:
        return None
    escolas = _da_etapa(escolas, etapa_ideb)
    d = escolas[(escolas["ano"] == ano) & (escolas["dependencia"] == "Municipal") & escolas["ideb"].notna()]
    nossa = escolas[(escolas["ano"] == ano) & (escolas["is_escola"] == True) & escolas["ideb"].notna()]  # noqa: E712
    if d.empty or nossa.empty:
        return None
    v = float(nossa["ideb"].iloc[0])
    return {
        "ano": ano,
        "valores": d["ideb"].astype(float).to_numpy(),
        "escola": v,
        "n": int(len(d)),
        "pct_abaixo": float((d["ideb"] < v).mean() * 100),
    }


def anos_panorama(escolas: pd.DataFrame, etapa_ideb: str = "anos_iniciais") -> list[int]:
    if escolas is None or escolas.empty:
        return []
    escolas = _da_etapa(escolas, etapa_ideb)
    return sorted(escolas.loc[escolas["is_escola"] == True, "ano"].astype(int).unique().tolist())  # noqa: E712


# --------------------------------------------------------------------------------------
# Censo Escolar
# --------------------------------------------------------------------------------------
def contexto_censo(bases: dict[str, pd.DataFrame], ano_fim: int) -> list[tuple[str, str, str | None]]:
    """(rótulo, valor, variação) de matrículas, docentes e turmas no último Censo do período."""
    itens = []
    for rotulo, ind in (("Matrículas", "qt_mat_bas"), ("Docentes", "qt_doc_bas"), ("Turmas", "qt_tur_bas")):
        w = serie(bases.get("censo"), ind, None, (0, ano_fim))
        ano, v = ultimo_valor(w)
        if ano is None:
            itens.append((rotulo, "–", None))
            continue
        ano_ant, ant = valor_anterior(w)
        delta = f"{fmt_delta(v - ant, 0)} vs {ano_ant}" if ano_ant is not None and v != ant else None
        itens.append((f"{rotulo} · {ano}", fmt(v, 0), delta))
    return itens


def matriz_infra(bases: dict[str, pd.DataFrame], periodo: tuple[int, int]) -> pd.DataFrame:
    """Linhas = itens de infraestrutura (na ordem dos grupos); colunas = anos; valores 0 ou 1."""
    d = bases.get("censo")
    if d is None or d.empty:
        return pd.DataFrame()
    d = d[(d["nivel"] == ESCOLA) & (d["indicador"].isin(INFRA))]
    d = d[(d["ano"] >= periodo[0]) & (d["ano"] <= periodo[1])]
    if d.empty:
        return pd.DataFrame()
    m = d.pivot_table(index="indicador", columns="ano", values="valor", aggfunc="max")
    ordem = [i for i in INFRA if i in m.index]
    m = m.loc[ordem]
    m.columns = m.columns.astype(int)
    m.insert(0, "grupo", [INFRA[i][0] for i in m.index])
    m.index = [INFRA[i][1] for i in m.index]
    return m


# --------------------------------------------------------------------------------------
# Tabelas (aba "Dados" e relatório em Excel)
# --------------------------------------------------------------------------------------
def tabelas(bases: dict[str, pd.DataFrame], etapa: str, periodo: tuple[int, int],
            etapa_ideb: str = "anos_iniciais") -> dict[str, pd.DataFrame]:
    """Uma tabela por indicador: linhas = anos; colunas = escola, Nova Lima e MG (nomes legíveis)."""
    def renomear(w: pd.DataFrame) -> pd.DataFrame:
        t = w.rename(columns=ROTULOS_NIVEL)
        t.index.name = "Ano"
        return t.dropna(how="all")

    ideb = bases.get("ideb")
    saida = {
        "IDEB": renomear(serie(ideb, "ideb", etapa_ideb, periodo)),
        "Meta do IDEB": renomear(serie(ideb, "meta_ideb", etapa_ideb, periodo)),
        "SAEB Português": renomear(serie(ideb, "saeb_nota_lp", etapa_ideb, periodo)),
        "SAEB Matemática": renomear(serie(ideb, "saeb_nota_mt", etapa_ideb, periodo)),
        "Aprovação (%)": renomear(serie(bases.get("rendimento"), "taxa_aprovacao", etapa, periodo)),
        "Reprovação (%)": renomear(serie(bases.get("rendimento"), "taxa_reprovacao", etapa, periodo)),
        "Abandono (%)": renomear(serie(bases.get("rendimento"), "taxa_abandono", etapa, periodo)),
        "Distorção idade-série (%)": renomear(serie(bases.get("tdi"), "tdi", etapa, periodo)),
        "Horas-aula por dia": renomear(serie(bases.get("had"), "had", etapa, periodo)),
        "Alunos por turma": renomear(serie(bases.get("atu"), "atu", etapa, periodo)),
        "INSE até 2015 (0-100)": renomear(serie(bases.get("inse"), INSE_ATE_2015, None, periodo)),
        "INSE desde 2019 (0-10)": renomear(serie(bases.get("inse"), INSE_DESDE_2019, None, periodo)),
    }
    return {nome: t for nome, t in saida.items() if len(t)}
