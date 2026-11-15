"""Escola analisada pelo painel.

O padrão é a E.M. David Finlay (src/config.py). Na página "Atualizar dados" dá para escolher
outra escola (estado, cidade e escola); a escolha fica salva em data/escola_selecionada.json
e vale para o tratamento das bases e para o painel.

A variável de ambiente IDEB_ESCOLA_ARQUIVO troca o caminho desse arquivo (usada nos testes).
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass
from pathlib import Path

from src import config

_PALAVRAS_MINUSCULAS = {"de", "da", "do", "das", "dos", "e", "em", "a", "o"}
_SIGLAS = {"EM", "EE", "CEI", "CEMEI", "EMEI", "EMEF", "CMEI", "UMEI", "II", "III", "IV", "VI", "VII", "VIII", "IX", "XI"}


@dataclass(frozen=True)
class EscolaAlvo:
    cod_escola: str       # código INEP (8 dígitos)
    nome_escola: str
    cod_municipio: str    # código IBGE (7 dígitos; os 2 primeiros são a UF)
    nome_municipio: str
    uf: str               # sigla (MG, SP...)

    @property
    def cod_uf(self) -> str:
        return config.UFS.get(self.uf, (self.cod_municipio[:2], ""))[0]

    @property
    def nome_uf(self) -> str:
        return config.UFS.get(self.uf, ("", self.uf))[1]

    @property
    def eh_padrao(self) -> bool:
        """True quando é a escola foco do projeto (E.M. David Finlay)."""
        return self.cod_escola == str(config.CODIGO_INEP_ESCOLA)

    @property
    def titulo(self) -> str:
        """Nome para títulos: 'Escola Municipal David Finlay'."""
        if self.eh_padrao:
            return "Escola Municipal David Finlay"
        return nome_legivel(self.nome_escola) or f"Escola {self.cod_escola}"

    @property
    def slug(self) -> str:
        """Nome para arquivos baixados: 'david_finlay'."""
        if self.eh_padrao:
            return "david_finlay"
        s = re.sub(r"[^a-z0-9]+", "_", _sem_acento(self.titulo).lower()).strip("_")
        return s[:40] or self.cod_escola


PADRAO = EscolaAlvo(
    cod_escola=str(config.CODIGO_INEP_ESCOLA),
    nome_escola=config.NOME_ESCOLA,
    cod_municipio=str(config.CODIGO_MUNICIPIO),
    nome_municipio=config.NOME_MUNICIPIO,
    uf=config.SIGLA_UF,
)


def _sem_acento(texto: str) -> str:
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))


def nome_legivel(nome: str | None) -> str:
    """'ESCOLA MUNICIPAL DAVID FINLAY' -> 'Escola Municipal David Finlay' (mantém siglas como EM, CEI)."""
    if not nome:
        return ""
    if not nome.isupper():
        return nome.strip()
    palavras = []
    for i, p in enumerate(nome.split()):
        if p in _SIGLAS or ("." in p and len(p) <= 5):
            palavras.append(p)
        elif i > 0 and p.lower() in _PALAVRAS_MINUSCULAS:
            palavras.append(p.lower())
        else:
            palavras.append(p.capitalize())
    return " ".join(palavras)


def _arquivo() -> Path:
    return Path(os.environ.get("IDEB_ESCOLA_ARQUIVO", config.ARQUIVO_ESCOLA_SELECIONADA))


def atual() -> EscolaAlvo:
    """Escola escolhida (ou a padrão, se nada foi escolhido ou o arquivo estiver inválido)."""
    arq = _arquivo()
    if not arq.exists():
        return PADRAO
    try:
        d = json.loads(arq.read_text(encoding="utf-8"))
        alvo = EscolaAlvo(**{k: str(d[k]).strip() for k in EscolaAlvo.__dataclass_fields__})
    except (OSError, ValueError, KeyError, TypeError):
        return PADRAO
    if not (re.fullmatch(r"\d{8}", alvo.cod_escola) and re.fullmatch(r"\d{7}", alvo.cod_municipio)):
        return PADRAO
    return alvo


def salvar(alvo: EscolaAlvo) -> None:
    """Grava a escolha. Escolher a escola padrão apaga o arquivo (volta ao padrão do projeto)."""
    arq = _arquivo()
    if alvo == PADRAO:
        arq.unlink(missing_ok=True)
        return
    arq.parent.mkdir(parents=True, exist_ok=True)
    arq.write_text(json.dumps(asdict(alvo), ensure_ascii=False, indent=2), encoding="utf-8")


def assinatura() -> int:
    """Muda quando a escolha muda (usada para renovar o cache do painel)."""
    arq = _arquivo()
    return arq.stat().st_mtime_ns if arq.exists() else 0
