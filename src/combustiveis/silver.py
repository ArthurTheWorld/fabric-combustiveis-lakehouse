"""Silver: tipos corrigidos, deduplicacao e carga incremental com MERGE."""

from datetime import datetime, timezone

from delta.tables import DeltaTable
from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F

from . import tabelas
from .bronze import TABELA as BRONZE
from .config import (
    COLUNAS_ANP,
    FAIXAS_PRECO,
    JANELA_VIZINHOS_DIAS,
    SALTO_MAXIMO,
    Caminhos,
)

PRECOS = "silver.precos"
QUARENTENA = "silver.quarentena"
CONTROLE = "silver.controle_cargas"
CHAVE = ["cnpj", "produto", "data_coleta"]

COLUNAS_NEGOCIO = [
    "regiao", "uf", "municipio", "revenda", "rua", "numero", "complemento", "bairro", "cep",
    "unidade", "bandeira", "preco_venda", "ano_mes",
]
MARCAS = ["fora_da_faixa", "divergente", "salto_isolado"]


def _texto(coluna: str):
    """Maiusculas, sem espacos nas pontas nem repetidos; vazio vira nulo."""
    limpo = F.upper(F.trim(F.regexp_replace(F.col(coluna), r"\s+", " ")))
    return F.when(limpo != "", limpo)


def normalizar(bronze: DataFrame) -> DataFrame:
    """Converte os tipos e marca o motivo de rejeicao, sem descartar nada."""
    originais = [destino for _, destino in COLUNAS_ANP]
    vazia = F.concat_ws("", *[F.trim(F.coalesce(F.col(c), F.lit(""))) for c in originais]) == ""
    numero = F.regexp_replace(F.trim("valor_venda"), ",", ".")
    data = F.trim("data_coleta")

    df = bronze.withColumn("_vazia", vazia).withColumn(
        "_preco", F.when(numero.rlike(r"^\d{1,6}(\.\d{1,3})?$"), numero).cast("decimal(10,3)")
    )
    df = df.withColumn(
        "_data",
        F.when(data.rlike(r"^\d{2}/\d{2}/\d{4}$"), F.expr(
            "cast(try_to_timestamp(trim(data_coleta), 'dd/MM/yyyy') as date)"
        )),
    )
    for coluna in originais:
        if coluna not in ("cnpj", "data_coleta", "valor_venda", "valor_compra"):
            df = df.withColumn(coluna, _texto(coluna))
    df = (
        df.withColumn("cnpj_original", F.col("cnpj"))
        .withColumn("data_original", F.col("data_coleta"))
        .withColumn("cnpj", F.regexp_replace("cnpj", r"\D", ""))
        .withColumn("data_coleta", F.col("_data"))
        .withColumn("preco_venda", F.col("_preco"))
        .withColumn("unidade", F.regexp_replace("unidade", "M³", "M3"))
        .withColumn("ano_mes", F.year("_data") * 100 + F.month("_data"))
        # O semestral e o arquivo consolidado da ANP: vence o mensal no empate.
        .withColumn("prioridade", F.when(F.col("arquivo_origem").startswith("ca-"), 2).otherwise(1))
    )
    motivo = (
        F.when(F.col("_vazia"), "linha_vazia")
        .when(F.col("cnpj").isNull() | (F.length("cnpj") != 14), "cnpj_invalido")
        .when(F.col("produto").isNull(), "produto_ausente")
        .when(F.col("data_coleta").isNull(), "data_invalida")
        .when(F.col("preco_venda").isNull() | (F.col("preco_venda") <= 0), "preco_invalido")
        .when(F.col("uf").isNull() | F.col("municipio").isNull(), "local_ausente")
    )
    return df.withColumn("motivo_rejeicao", motivo)


def fora_da_faixa():
    """Verdadeiro quando o preco sai da faixa do produto ou o produto e desconhecido."""
    regra = F.lit(True)
    for produto, (minimo, maximo) in FAIXAS_PRECO.items():
        regra = F.when(
            F.col("produto") == produto, ~F.col("preco_venda").between(minimo, maximo)
        ).otherwise(regra)
    return regra


def deduplicar(df: DataFrame) -> DataFrame:
    """Uma linha por posto, produto e dia, escolhida com ROW_NUMBER.

    Precos diferentes para a mesma chave nao somem: a linha fica `divergente`.
    """
    por_chave = Window.partitionBy(*CHAVE)
    ordem = por_chave.orderBy(
        F.desc("prioridade"),
        F.desc("data_carga"),
        F.desc("arquivo_origem"),
        F.desc("preco_venda"),
        F.desc("bandeira"),
    )
    return (
        df.withColumn(
            "divergente",
            F.min("preco_venda").over(por_chave) != F.max("preco_venda").over(por_chave),
        )
        .withColumn("_ordem", F.row_number().over(ordem))
        .where("_ordem = 1")
        .drop("_ordem")
    )


def _derivar_suspeita() -> dict:
    """Expressoes das colunas que resumem as marcas."""
    casos = ", ".join(f"CASE WHEN {m} THEN '{m}' END" for m in MARCAS)
    return {
        "suspeito": " OR ".join(MARCAS),
        "motivos_suspeita": f"nullif(concat_ws(', ', {casos}), '')",
    }


def _gravar_precos(spark, caminho: str, novos: DataFrame) -> dict:
    if not tabelas.existe(spark, caminho):
        novos.write.format("delta").save(caminho)
        return tabelas._metricas(spark, caminho)

    comparar = COLUNAS_NEGOCIO + ["fora_da_faixa"]
    mudou = " OR ".join(f"NOT (t.{c} <=> s.{c})" for c in comparar)
    divergente = "(t.divergente OR s.divergente OR t.preco_venda <> s.preco_venda)"
    # Fonte menos confiavel, ou carga mais antiga, nao sobrescreve a atual.
    vence = (
        "(s.prioridade > t.prioridade OR "
        "(s.prioridade = t.prioridade AND s.data_carga >= t.data_carga))"
    )
    atualiza = {c: f"s.{c}" for c in comparar + ["arquivo_origem", "prioridade", "data_carga"]}
    atualiza |= {"divergente": divergente, "atualizado_em": "s.atualizado_em"}
    (
        DeltaTable.forPath(spark, caminho)
        .alias("t")
        .merge(novos.alias("s"), " AND ".join(f"t.{c} = s.{c}" for c in CHAVE))
        .whenMatchedUpdate(condition=f"{vence} AND ({mudou})", set=atualiza)
        .whenMatchedUpdate(
            condition=f"NOT t.divergente AND {divergente}",
            set={"divergente": "true", "atualizado_em": "s.atualizado_em"},
        )
        .whenNotMatchedInsertAll()
        .execute()
    )
    return tabelas._metricas(spark, caminho)


def marcar_suspeitos(spark, caminho: str, postos: DataFrame) -> dict:
    """Procura saltos isolados no historico dos postos afetados e resume as marcas.

    So um salto que volta ao normal na coleta seguinte e marcado: reajuste real
    permanece. Por isso a ultima coleta de um posto so e avaliada quando chega a
    proxima, e a etapa roda depois do MERGE.
    """
    precos = tabelas.ler(spark, caminho).join(postos.select("cnpj").distinct(), "cnpj", "left_semi")
    historico = Window.partitionBy("cnpj", "produto").orderBy("data_coleta")

    def salto(funcao):
        vizinho = funcao("preco_venda").over(historico).cast("double")
        dias = F.abs(F.datediff("data_coleta", funcao("data_coleta").over(historico)))
        variacao = F.col("preco_venda").cast("double") / vizinho - 1
        return F.when(dias <= JANELA_VIZINHOS_DIAS, variacao)

    calculo = (
        precos.withColumn("_antes", salto(F.lag))
        .withColumn("_depois", salto(F.lead))
        .withColumn(
            "salto_isolado",
            F.coalesce(
                (F.least("_antes", "_depois") > SALTO_MAXIMO)
                | (F.greatest("_antes", "_depois") < -SALTO_MAXIMO),
                F.lit(False),
            )
            & F.col("_antes").isNotNull()
            & F.col("_depois").isNotNull(),
        )
    )
    for nome, expressao in _derivar_suspeita().items():
        calculo = calculo.withColumn(nome, F.expr(expressao))
    colunas = ["salto_isolado", "suspeito", "motivos_suspeita"]
    mudou = " OR ".join(f"NOT (t.{c} <=> s.{c})" for c in colunas)
    (
        DeltaTable.forPath(spark, caminho)
        .alias("t")
        .merge(
            calculo.select(*CHAVE, *colunas).alias("s"),
            " AND ".join(f"t.{c} = s.{c}" for c in CHAVE),
        )
        .whenMatchedUpdate(condition=mudou, set={c: f"s.{c}" for c in colunas})
        .execute()
    )
    return tabelas._metricas(spark, caminho)


def processar(spark, caminhos: Caminhos, agora: datetime | None = None) -> dict:
    """Processa so os arquivos da Bronze que a Silver ainda nao viu.

    O controle e gravado por ultimo. Se algo falhar antes, a proxima execucao
    repete os mesmos arquivos e o MERGE garante que nada duplica.
    """
    agora = agora or datetime.now(timezone.utc)
    bronze = tabelas.ler(spark, caminhos.tabela(BRONZE))
    controle = caminhos.tabela(CONTROLE)
    if tabelas.existe(spark, controle):
        feitos = tabelas.ler(spark, controle).select("arquivo_origem", "arquivo_sha256")
        bronze = bronze.join(feitos, ["arquivo_origem", "arquivo_sha256"], "left_anti")

    cargas = bronze.groupBy("arquivo_origem", "arquivo_sha256").agg(
        F.count("*").alias("linhas"), F.max("data_carga").alias("data_carga")
    )
    pendentes = [linha["arquivo_sha256"] for linha in cargas.collect()]
    zero = {"inseridas": 0, "atualizadas": 0}
    if not pendentes:
        return {"arquivos": 0, "lidas": 0, "quarentena": 0, "repetidas": 0, **zero}

    normalizado = normalizar(bronze).persist()
    try:
        lidas = normalizado.count()
        rejeitadas = normalizado.where("motivo_rejeicao IS NOT NULL")
        validas = normalizado.where("motivo_rejeicao IS NULL")

        # replaceWhere troca so os arquivos deste lote, em um commit atomico.
        lista = ", ".join(f"'{sha}'" for sha in pendentes)
        quarentena = caminhos.tabela(QUARENTENA)
        escrita = rejeitadas.select(
            "arquivo_origem", "arquivo_sha256", "data_carga", "motivo_rejeicao",
            "cnpj_original", "data_original", "valor_venda", "produto", "uf", "municipio",
        ).write.format("delta").mode("overwrite")
        if tabelas.existe(spark, quarentena):
            escrita = escrita.option("replaceWhere", f"arquivo_sha256 IN ({lista})")
        escrita.save(quarentena)

        unicas = deduplicar(validas)
        novos = unicas.select(
            *CHAVE,
            *COLUNAS_NEGOCIO,
            fora_da_faixa().alias("fora_da_faixa"),
            "divergente",
            F.lit(False).alias("salto_isolado"),
            F.lit(False).alias("suspeito"),
            F.lit(None).cast("string").alias("motivos_suspeita"),
            "arquivo_origem",
            "prioridade",
            "data_carga",
            F.lit(agora.isoformat()).cast("timestamp").alias("atualizado_em"),
        )
        total_rejeitadas = rejeitadas.count()
        total_unicas = validas.select(*CHAVE).distinct().count()
        metricas = _gravar_precos(spark, caminhos.tabela(PRECOS), novos)
        marcar_suspeitos(spark, caminhos.tabela(PRECOS), validas)
        tabelas.upsert(spark, cargas, controle, ["arquivo_origem", "arquivo_sha256"])
    finally:
        normalizado.unpersist()
    return {
        "arquivos": len(pendentes),
        "lidas": lidas,
        "quarentena": total_rejeitadas,
        "repetidas": lidas - total_rejeitadas - total_unicas,
        "inseridas": metricas["inseridas"],
        "atualizadas": metricas["atualizadas"],
    }
