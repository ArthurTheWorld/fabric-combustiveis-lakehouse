"""Gera o wheel e o coloca no Environment do Fabric. Rode apos mudar src/."""

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).parents[1]
DESTINO = RAIZ / "fabric" / "env_combustiveis.Environment" / "Libraries" / "CustomLibraries"

with tempfile.TemporaryDirectory() as temporaria:
    copia = Path(temporaria) / "projeto"
    copia.mkdir()
    shutil.copy(RAIZ / "pyproject.toml", copia)
    shutil.copytree(
        RAIZ / "src", copia / "src", ignore=shutil.ignore_patterns("__pycache__", "*.egg-info")
    )
    subprocess.run(
        [sys.executable, "-m", "pip", "wheel", "--no-deps", "-q", "-w", temporaria, str(copia)],
        check=True,
    )
    DESTINO.mkdir(parents=True, exist_ok=True)
    for antigo in DESTINO.glob("*.whl"):
        antigo.unlink()
    for novo in Path(temporaria).glob("*.whl"):
        print(shutil.copy(novo, DESTINO))
