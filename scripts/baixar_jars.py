"""Baixa do Maven Central os JARs do Delta para `.ferramentas/jars` e confere o SHA-1."""

import hashlib
import urllib.request
from pathlib import Path

MAVEN = "https://repo1.maven.org/maven2"
JARS = [
    "io/delta/delta-spark_4.1_2.13/4.2.0/delta-spark_4.1_2.13-4.2.0.jar",
    "io/delta/delta-storage/4.2.0/delta-storage-4.2.0.jar",
    # So e usado no Windows: sistema de arquivos em Java puro, dispensa o winutils.
    "com/globalmentor/hadoop-bare-naked-local-fs/0.1.0/hadoop-bare-naked-local-fs-0.1.0.jar",
]
DESTINO = Path(__file__).parents[1] / ".ferramentas" / "jars"


def ler(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=120) as resposta:
        return resposta.read()


DESTINO.mkdir(parents=True, exist_ok=True)
for jar in JARS:
    arquivo = DESTINO / Path(jar).name
    esperado = ler(f"{MAVEN}/{jar}.sha1").decode()[:40]
    if not arquivo.exists() or hashlib.sha1(arquivo.read_bytes()).hexdigest() != esperado:
        conteudo = ler(f"{MAVEN}/{jar}")
        if hashlib.sha1(conteudo).hexdigest() != esperado:
            raise SystemExit(f"SHA-1 nao confere: {jar}")
        arquivo.write_bytes(conteudo)
    print("ok", arquivo.name)
