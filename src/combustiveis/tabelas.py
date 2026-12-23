"""Leitura, escrita e MERGE em tabelas Delta por caminho."""

import json

from delta.tables import DeltaTable
from pyspark.sql import functions as F


def existe(spark, caminho: str) -> bool:
    return DeltaTable.isDeltaTable(spark, caminho)


def ler(spark, caminho: str):
    return spark.read.format("delta").load(caminho)


def de_registros(spark, registros: list[dict], esquema: str):
    """DataFrame a partir de dicionarios, sem passar por worker Python."""
    texto = json.dumps(registros, ensure_ascii=False)
    return (
        spark.range(1)
        .select(F.explode(F.from_json(F.lit(texto), f"array<struct<{esquema}>>")).alias("r"))
        .select("r.*")
    )


def _metricas(spark, caminho: str) -> dict:
    ultima = DeltaTable.forPath(spark, caminho).history(1).select("operationMetrics").first()[0]
    return {
        "inseridas": int(ultima.get("numTargetRowsInserted", ultima.get("numOutputRows", 0))),
        "atualizadas": int(ultima.get("numTargetRowsUpdated", 0)),
        "removidas": int(ultima.get("numTargetRowsDeleted", 0)),
    }


def upsert(spark, origem, caminho: str, chaves: list[str], apagar_ausentes: bool = False) -> dict:
    """MERGE que so toca nas linhas que mudaram.

    Reexecutar com a mesma origem resulta em zero linhas gravadas.
    """
    if not existe(spark, caminho):
        origem.write.format("delta").save(caminho)
        return _metricas(spark, caminho)
    colunas = [c for c in origem.columns if c not in chaves]
    iguais = " AND ".join(f"t.{c} <=> s.{c}" for c in colunas)
    merge = (
        DeltaTable.forPath(spark, caminho)
        .alias("t")
        .merge(origem.alias("s"), " AND ".join(f"t.{c} = s.{c}" for c in chaves))
        .whenMatchedUpdateAll(condition=f"NOT ({iguais})")
        .whenNotMatchedInsertAll()
    )
    if apagar_ausentes:
        merge = merge.whenNotMatchedBySourceDelete()
    merge.execute()
    return _metricas(spark, caminho)
