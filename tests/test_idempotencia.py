"""Rodar a carga duas vezes nao pode mudar nada."""

from conftest import executar_tudo

from combustiveis import bronze, gold, silver, tabelas

TABELAS = [
    bronze.TABELA, silver.PRECOS, silver.QUARENTENA, silver.CONTROLE,
    gold.DIM_DATA, gold.DIM_PRODUTO, gold.DIM_MUNICIPIO, gold.DIM_POSTO, gold.FATO,
]


def _iguais(antes, depois):
    return antes.exceptAll(depois).count() == 0 and depois.exceptAll(antes).count() == 0


def _fotografar(spark, caminhos):
    """Conteudo de cada tabela na versao atual do Delta."""
    fotos = {}
    for nome in TABELAS:
        caminho = caminhos.tabela(nome)
        versao = spark.sql(f"DESCRIBE HISTORY delta.`{caminho}` LIMIT 1").first()["version"]
        fotos[nome] = spark.read.format("delta").option("versionAsOf", versao).load(caminho)
    return fotos


def test_rodar_a_carga_duas_vezes_nao_duplica(spark, copia):
    caminhos, gabarito = copia
    antes = _fotografar(spark, caminhos)
    totais = {nome: df.count() for nome, df in antes.items()}

    segunda = executar_tudo(spark, caminhos)

    assert segunda["bronze"] == {"arquivos": 0, "inseridas": 0}
    assert segunda["silver"]["inseridas"] == segunda["silver"]["atualizadas"] == 0
    for metricas in segunda["gold"].values():
        assert metricas == {"inseridas": 0, "atualizadas": 0, "removidas": 0}
    for nome in TABELAS:
        depois = tabelas.ler(spark, caminhos.tabela(nome))
        assert depois.count() == totais[nome], nome
        assert _iguais(antes[nome], depois), nome
    assert totais[gold.FATO] == gabarito["registros_unicos"]


def test_repetir_apos_falha_antes_do_controle_nao_duplica(spark, copia):
    """Simula queda depois do MERGE: sem o controle, a Silver reprocessa tudo."""
    caminhos, _ = copia
    antes = _fotografar(spark, caminhos)
    spark.sql(f"DELETE FROM delta.`{caminhos.tabela(silver.CONTROLE)}`")

    saida = silver.processar(spark, caminhos)

    assert saida["arquivos"] > 0 and saida["lidas"] > 0
    assert saida["inseridas"] == saida["atualizadas"] == 0
    for nome in (silver.PRECOS, silver.QUARENTENA):
        assert _iguais(antes[nome], tabelas.ler(spark, caminhos.tabela(nome))), nome
