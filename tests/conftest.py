import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # raiz do repositório
sys.path.insert(0, str(Path(__file__).resolve().parent))

# Os testes usam sempre a escola padrão (E.M. David Finlay), mesmo que outra tenha sido
# escolhida no painel: aponta a escolha para um arquivo que não existe.
os.environ["IDEB_ESCOLA_ARQUIVO"] = str(Path(tempfile.gettempdir()) / "ideb_testes_sem_escola.json")
