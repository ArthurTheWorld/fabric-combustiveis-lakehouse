"""Executa localmente os mesmos notebooks e a mesma ordem do pipeline do Fabric.

Uso: python -m combustiveis.local --raiz data/anp --fonte anp
"""

import argparse
import json
import re
import time
from pathlib import Path

PARAMETROS = "# PARAMETERS CELL ********************"
MARCADOR = re.compile(r"^# (?:PARAMETERS CELL|CELL|MARKDOWN|METADATA) \*{20}$", re.M)


def _celulas(texto: str) -> list[tuple[str, str]]:
    marcas = list(MARCADOR.finditer(texto))
    fins = [m.start() for m in marcas[1:]] + [len(texto)]
    return [(m.group(0), texto[m.end() : fim]) for m, fim in zip(marcas, fins)]


def executar_notebook(pasta: Path, spark, parametros: dict) -> None:
    """Roda as celulas; os parametros entram depois da celula de parametros, como no Fabric."""
    texto = (pasta / "notebook-content.py").read_text("utf-8")
    escopo = {"spark": spark, "__name__": "__main__"}
    for tipo, codigo in _celulas(texto):
        if "METADATA" in tipo or "MARKDOWN" in tipo:
            continue
        exec(compile(codigo, str(pasta), "exec"), escopo)
        if tipo == PARAMETROS:
            desconhecidos = set(parametros) - set(escopo)
            if desconhecidos:
                raise ValueError(f"{pasta.name} nao declara {sorted(desconhecidos)}")
            escopo.update(parametros)


def ordenar(atividades: list[dict]) -> list[dict]:
    """Ordem de execucao a partir de dependsOn."""
    pendentes = {a["name"]: a for a in atividades}
    ordem = []
    while pendentes:
        prontas = [
            a
            for a in pendentes.values()
            if not any(d["activity"] in pendentes for d in a.get("dependsOn", []))
        ]
        if not prontas:
            raise ValueError("Dependencia circular no pipeline.")
        for atividade in prontas:
            ordem.append(pendentes.pop(atividade["name"]))
    return ordem


def _resolver(valor, parametros: dict):
    if isinstance(valor, dict) and valor.get("type") == "Expression":
        nome = re.fullmatch(r"@pipeline\(\)\.parameters\.(\w+)", valor["value"])
        if not nome:
            raise ValueError(f"Expressao nao suportada localmente: {valor['value']}")
        return parametros[nome.group(1)]
    return valor


def executar_pipeline(fabric: Path, spark, raiz_local: str, **informados) -> None:
    propriedades = json.loads(
        (fabric / "pl_combustiveis.DataPipeline" / "pipeline-content.json").read_text("utf-8")
    )["properties"]
    parametros = {n: p.get("defaultValue") for n, p in propriedades["parameters"].items()}
    parametros |= informados
    notebooks = {
        json.loads((p / ".platform").read_text("utf-8"))["config"]["logicalId"]: p
        for p in fabric.glob("*.Notebook")
    }
    for atividade in ordenar(propriedades["activities"]):
        tipo = atividade["typeProperties"]
        valores = {
            n: _resolver(p["value"], parametros) for n, p in tipo.get("parameters", {}).items()
        }
        print(f"\n== {atividade['name']}", flush=True)
        inicio = time.time()
        executar_notebook(
            notebooks[tipo["notebookId"]], spark, valores | {"raiz_local": raiz_local}
        )
        print(f"   {time.time() - inicio:.0f}s", flush=True)


def main() -> None:
    from .spark import criar_sessao

    argumentos = argparse.ArgumentParser(description=__doc__)
    argumentos.add_argument("--raiz", default="data/sintetico")
    argumentos.add_argument("--fonte", choices=["anp", "sintetico"], default="sintetico")
    argumentos.add_argument("--inicio", default="2025-01")
    argumentos.add_argument("--fim", default="")
    a = argumentos.parse_args()
    spark = criar_sessao()
    try:
        fabric = Path(__file__).parents[2] / "fabric"
        executar_pipeline(fabric, spark, a.raiz, fonte=a.fonte, inicio=a.inicio, fim=a.fim)
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
