"""Gold: Star Schema com dim_posto em SCD tipo 2.

Granularidade da fato_preco: um preco de venda por posto (CNPJ), produto e data
de coleta.

As chaves substitutas sao hashes deterministicos: a mesma entrada gera a mesma
chave em qualquer execucao, entao refazer a Gold nao troca chaves.
"""

from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F

from . import tabelas
from .config import CATEGORIAS, Caminhos
from .silver import CHAVE, PRECOS

DIM_DATA = "gold.dim_data"
DIM_PRODUTO = "gold.dim_produto"
DIM_MUNICIPIO = "gold.dim_municipio"
DIM_POSTO = "gold.dim_posto"
FATO = "gold.fato_preco"
FIM_ABERTO = "9999-12-31"

MESES = "Jan Fev Mar Abr Mai Jun Jul Ago Set Out Nov Dez".split()
DIAS = "Dom Seg Ter Qua Qui Sex Sab".split()


def _mapa(valores: dict):
    return F.create_map(*[F.lit(v) for par in valores.items() for v in par])


def dim_data(spark, precos: DataFrame) -> DataFrame:
    """Calendario continuo, de janeiro do primeiro ano a dezembro do ultimo."""
    inicio, fim = precos.agg(F.min(F.year("data_coleta")), F.max(F.year("data_coleta"))).first()
    dias = spark.sql(
        f"SELECT explode(sequence(DATE'{inicio}-01-01', DATE'{fim}-12-31')) AS data"
    )
    return dias.select(
        F.date_format("data", "yyyyMMdd").cast("int").alias("sk_data"),
        "data",
        F.year("data").alias("ano"),
        F.month("data").alias("mes"),
        _mapa(dict(enumerate(MESES, 1)))[F.month("data")].alias("nome_mes"),
        F.quarter("data").alias("trimestre"),
        F.when(F.month("data") <= 6, 1).otherwise(2).alias("semestre"),
        (F.year("data") * 100 + F.month("data")).alias("ano_mes"),
        F.trunc("data", "month").alias("primeiro_dia_mes"),
        F.weekofyear("data").alias("semana_iso"),
        _mapa(dict(enumerate(DIAS, 1)))[F.dayofweek("data")].alias("dia_semana"),
    )


def dim_produto(precos: DataFrame) -> DataFrame:
    return (
        precos.groupBy("produto")
        .agg(F.max("unidade").alias("unidade"))
        .select(
            F.xxhash64("produto").alias("sk_produto"),
            "produto",
            F.coalesce(_mapa(CATEGORIAS)[F.col("produto")], F.lit("Outros")).alias("categoria"),
            "unidade",
        )
    )


def dim_municipio(precos: DataFrame) -> DataFrame:
    return (
        precos.groupBy("uf", "municipio")
        .agg(F.max("regiao").alias("regiao"))
        .select(F.xxhash64("uf", "municipio").alias("sk_municipio"), "municipio", "uf", "regiao")
    )


def dim_posto(precos: DataFrame) -> DataFrame:
    """SCD tipo 2 pela bandeira; cadastro e endereco sao tipo 1 (valor mais recente).

    LAG acha o dia em que a bandeira muda e LEAD fecha a versao anterior. Se um
    dado atrasado chega, o historico do posto e recalculado por inteiro.
    A ANP nao informa a data real da troca: `valido_de` e a primeira coleta em
    que a bandeira nova aparece.
    """
    no_dia = Window.partitionBy("cnpj", "data_coleta").orderBy(
        F.desc("prioridade"), F.desc("data_carga"), F.asc("bandeira")
    )
    por_posto = Window.partitionBy("cnpj").orderBy("data_coleta")
    versoes = (
        precos.withColumn("bandeira", F.coalesce("bandeira", F.lit("NAO INFORMADA")))
        .withColumn("_n", F.row_number().over(no_dia))
        .where("_n = 1")
        .withColumn("_anterior", F.lag("bandeira").over(por_posto))
        .where("_anterior IS NULL OR _anterior <> bandeira")
        .select("cnpj", "bandeira", F.col("data_coleta").alias("valido_de"))
    )
    por_versao = Window.partitionBy("cnpj").orderBy("valido_de")
    proxima = F.lead("valido_de").over(por_versao)
    versoes = (
        versoes.withColumn(
            "valido_ate", F.coalesce(F.date_sub(proxima, 1), F.lit(FIM_ABERTO).cast("date"))
        )
        .withColumn("versao", F.row_number().over(por_versao))
        .withColumn("atual", F.col("valido_ate") == F.lit(FIM_ABERTO).cast("date"))
    )
    recente = Window.partitionBy("cnpj").orderBy(
        F.desc("data_coleta"), F.desc("prioridade"), F.desc("data_carga"), F.asc("produto")
    )
    cadastro = (
        precos.withColumn("_n", F.row_number().over(recente))
        .where("_n = 1")
        .select("cnpj", "revenda", "rua", "numero", "bairro", "cep")
    )
    return versoes.join(cadastro, "cnpj").select(
        F.xxhash64("cnpj", "valido_de").alias("sk_posto"),
        "cnpj", "revenda", "bandeira", "rua", "numero", "bairro", "cep",
        "valido_de", "valido_ate", "versao", "atual",
    )


def fato_preco(precos: DataFrame, posto: DataFrame) -> DataFrame:
    """Liga cada preco a versao do posto valida na data da coleta."""
    p, d = precos.alias("p"), posto.alias("d")
    return p.join(
        d,
        (F.col("p.cnpj") == F.col("d.cnpj"))
        & F.col("p.data_coleta").between(F.col("d.valido_de"), F.col("d.valido_ate")),
        "left",
    ).select(
        F.xxhash64(*[F.col(f"p.{c}") for c in CHAVE]).alias("id_preco"),
        F.date_format("p.data_coleta", "yyyyMMdd").cast("int").alias("sk_data"),
        F.xxhash64("p.produto").alias("sk_produto"),
        F.col("d.sk_posto").alias("sk_posto"),
        F.xxhash64("p.uf", "p.municipio").alias("sk_municipio"),
        F.col("p.preco_venda").alias("preco_venda"),
        F.col("p.suspeito").alias("preco_suspeito"),
        F.col("p.motivos_suspeita").alias("motivos_suspeita"),
    )


def construir(spark, caminhos: Caminhos) -> dict:
    """Recalcula a Gold a partir da Silver e grava so as diferencas com MERGE."""
    precos = tabelas.ler(spark, caminhos.tabela(PRECOS))
    resultado = {}
    dimensoes = [
        (DIM_DATA, dim_data(spark, precos), "sk_data"),
        (DIM_PRODUTO, dim_produto(precos), "sk_produto"),
        (DIM_MUNICIPIO, dim_municipio(precos), "sk_municipio"),
        (DIM_POSTO, dim_posto(precos), "sk_posto"),
    ]
    for nome, dados, chave in dimensoes:
        resultado[nome] = tabelas.upsert(
            spark, dados, caminhos.tabela(nome), [chave], apagar_ausentes=True
        )
    posto = tabelas.ler(spark, caminhos.tabela(DIM_POSTO))
    resultado[FATO] = tabelas.upsert(
        spark, fato_preco(precos, posto), caminhos.tabela(FATO), ["id_preco"], apagar_ausentes=True
    )
    return resultado
