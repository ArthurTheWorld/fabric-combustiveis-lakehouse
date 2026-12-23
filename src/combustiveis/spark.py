"""Sessao Spark para execucao local. No Fabric a sessao ja existe."""

import os
import sys
from pathlib import Path


def criar_sessao(raiz_projeto: str | None = None, memoria: str = "4g", particoes: int = 8):
    """Cria uma sessao local com Delta.

    Os JARs do Delta vem da imagem Docker ou de `.ferramentas/jars`. No Windows
    entra tambem um sistema de arquivos em Java puro, que dispensa o winutils.
    """
    ferramentas = Path(raiz_projeto or Path(__file__).parents[2]) / ".ferramentas"
    java = ferramentas / "java"
    if java.exists():
        os.environ["JAVA_HOME"] = str(java)
    os.environ.setdefault("PYSPARK_PYTHON", sys.executable)
    os.environ.setdefault("SPARK_LOCAL_IP", "127.0.0.1")

    from pyspark.sql import SparkSession

    construtor = (
        SparkSession.builder.master(f"local[{particoes}]")
        .appName("combustiveis")
        .config("spark.driver.memory", memoria)
        .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
        .config(
            "spark.sql.catalog.spark_catalog", "org.apache.spark.sql.delta.catalog.DeltaCatalog"
        )
        .config("spark.sql.shuffle.partitions", str(particoes))
        .config("spark.databricks.delta.snapshotPartitions", "2")
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.ui.enabled", "false")
        .config("spark.ui.showConsoleProgress", "false")
        .config("spark.log.level", "ERROR")
    )
    jars = sorted((ferramentas / "jars").glob("*.jar"))
    if jars:
        lista = os.pathsep.join(str(j) for j in jars)
        construtor = construtor.config("spark.driver.extraClassPath", lista)
    if os.name == "nt":
        construtor = construtor.config(
            "spark.hadoop.fs.file.impl",
            "com.globalmentor.apache.hadoop.fs.BareLocalFileSystem",
        ).config("spark.delta.logStore.file.impl", "io.delta.storage.LocalLogStore")
    return construtor.getOrCreate()
