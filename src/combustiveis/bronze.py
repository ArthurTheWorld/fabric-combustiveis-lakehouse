"""Bronze: o CSV como veio, mais a data da carga e o nome do arquivo."""

from datetime import datetime, timezone

from pyspark.sql import functions as F
from pyspark.sql.types import StringType, StructField, StructType

from . import tabelas
from .config import COLUNAS_ANP, Caminhos
from .ingestao import ler_manifesto

TABELA = "bronze.precos_anp"
ESQUEMA = StructType([StructField(destino, StringType()) for _, destino in COLUNAS_ANP])


def arquivos_carregados(spark, caminho: str) -> set[tuple[str, str]]:
    if not tabelas.existe(spark, caminho):
        return set()
    linhas = tabelas.ler(spark, caminho).select("arquivo_origem", "arquivo_sha256").distinct()
    return {tuple(linha) for linha in linhas.collect()}


def carregar(spark, caminhos: Caminhos, agora: datetime | None = None) -> dict:
    """Acrescenta so os arquivos cujo conteudo (SHA-256) ainda nao foi carregado.

    Todos os arquivos novos entram em um unico commit do Delta: se a carga
    falhar no meio, nada fica gravado e a proxima execucao recomeca.
    """
    destino = caminhos.tabela(TABELA)
    manifesto = ler_manifesto(caminhos.landing_python)
    if not manifesto:
        raise RuntimeError("Landing vazia: rode a ingestao antes da Bronze.")
    ja_carregados = arquivos_carregados(spark, destino)
    novos = {
        nome: info
        for nome, info in manifesto.items()
        if (nome, info["sha256"]) not in ja_carregados
    }
    if not novos:
        return {"arquivos": 0, "inseridas": 0}

    agora = agora or datetime.now(timezone.utc)
    leitura = (
        spark.read.schema(ESQUEMA)
        .option("header", True)
        .option("sep", ";")
        .option("encoding", "UTF-8")
        .option("mode", "PERMISSIVE")
        .csv([f"{caminhos.landing_spark}/{nome}" for nome in sorted(novos)])
        .withColumn("arquivo_origem", F.col("_metadata.file_name"))
    )
    hashes = F.create_map(
        *[F.lit(v) for nome, info in novos.items() for v in (nome, info["sha256"])]
    )
    carga = leitura.withColumn("arquivo_sha256", hashes[F.col("arquivo_origem")]).withColumn(
        "data_carga", F.lit(agora.isoformat()).cast("timestamp")
    )
    carga.write.format("delta").mode("append").save(destino)

    inseridas = tabelas._metricas(spark, destino)["inseridas"]
    esperadas = sum(info["linhas"] for info in novos.values())
    if inseridas != esperadas:
        raise RuntimeError(f"Bronze gravou {inseridas} linhas; os arquivos tem {esperadas}.")
    return {"arquivos": len(novos), "inseridas": inseridas}
