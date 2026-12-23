from datetime import date

from conftest import linha_anp

from combustiveis import gold, tabelas


def _versoes(spark, caminhos, cnpj=None):
    df = tabelas.ler(spark, caminhos.tabela(gold.DIM_POSTO))
    if cnpj:
        df = df.where(f"cnpj = '{cnpj}'")
    return [
        (r["bandeira"], r["valido_de"], r["valido_ate"], r["versao"], r["atual"])
        for r in df.orderBy("cnpj", "valido_de").collect()
    ]


ABERTO = date(9999, 12, 31)


def test_troca_de_bandeira_abre_nova_versao(spark, carga):
    caminhos, gabarito, _ = carga
    assert _versoes(spark, caminhos, "00000001000199") == [
        ("BRANCA", date(2025, 1, 7), date(2025, 3, 31), 1, False),
        ("VIBRA", date(2025, 4, 1), ABERTO, 2, True),
    ]
    total = tabelas.ler(spark, caminhos.tabela(gold.DIM_POSTO)).count()
    assert total == gabarito["postos"] + gabarito["trocas_bandeira"]


def test_bandeira_que_volta_gera_terceira_versao(spark, lago):
    caminhos, carregar = lago
    carregar(
        "ca-2025-01.csv",
        linha_anp(data_coleta="07/01/2025", bandeira="ALE"),
        linha_anp(data_coleta="14/01/2025", bandeira="BRANCA"),
        linha_anp(data_coleta="21/01/2025", bandeira="ALE"),
        ate="gold",
    )
    assert [(v[0], v[3], v[4]) for v in _versoes(spark, caminhos)] == [
        ("ALE", 1, False), ("BRANCA", 2, False), ("ALE", 3, True),
    ]


def test_dado_atrasado_corrige_o_historico_e_a_fato(spark, lago):
    caminhos, carregar = lago
    carregar(
        "ca-2025-01.csv",
        linha_anp(data_coleta="07/01/2025", bandeira="ALE"),
        linha_anp(data_coleta="28/01/2025", bandeira="VIBRA"),
        ate="gold",
    )
    carregar(
        "mensal-2025-01-gasolina-etanol.csv",
        linha_anp(data_coleta="14/01/2025", bandeira="VIBRA"),
        ate="gold",
    )
    assert _versoes(spark, caminhos) == [
        ("ALE", date(2025, 1, 7), date(2025, 1, 13), 1, False),
        ("VIBRA", date(2025, 1, 14), ABERTO, 2, True),
    ]
    orfas = tabelas.ler(spark, caminhos.tabela(gold.FATO)).join(
        tabelas.ler(spark, caminhos.tabela(gold.DIM_POSTO)), "sk_posto", "left_anti"
    )
    assert orfas.count() == 0


def test_fato_usa_a_bandeira_vigente_no_dia(spark, carga):
    caminhos, _, _ = carga
    fato = tabelas.ler(spark, caminhos.tabela(gold.FATO))
    posto = tabelas.ler(spark, caminhos.tabela(gold.DIM_POSTO))
    linhas = (
        fato.join(posto, "sk_posto").where("cnpj = '00000001000199'")
        .groupBy("bandeira").agg({"sk_data": "min"}).collect()
    )
    assert dict(tuple(r) for r in linhas) == {"BRANCA": 20250107, "VIBRA": 20250401}


def test_calendario_continuo(spark, carga):
    caminhos, _, _ = carga
    df = tabelas.ler(spark, caminhos.tabela(gold.DIM_DATA))
    assert df.count() == 365
    linha = df.where("sk_data = 20250107").first()
    assert (linha["nome_mes"], linha["dia_semana"], linha["trimestre"]) == ("Jan", "Ter", 1)
