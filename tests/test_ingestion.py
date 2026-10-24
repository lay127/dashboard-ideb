"""Testes da ingestão (página de upload). Responsável: Anna."""
import pytest

from src.config import DADOS_BRUTOS, pasta_base_bruta


def test_pasta_base_bruta_segue_o_padrao():
    assert pasta_base_bruta("ideb", 2023) == DADOS_BRUTOS / "ideb" / "2023"


def test_tipo_desconhecido_da_erro():
    with pytest.raises(ValueError):
        pasta_base_bruta("tipo_inexistente", 2023)


# TODO (Anna): base nova é salva, base repetida é recusada, arquivo errado dá aviso.
