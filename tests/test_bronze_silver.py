from datetime import date
from decimal import Decimal

import pytest
from conftest import linha_anp

from combustiveis import bronze, silver, tabelas


def _precos(spark, caminhos):
    return tabelas.ler(spark, caminhos.tabela(silver.PRECOS))


def test_bronze_guarda_o_dado_como_veio(spark, carga):
    caminhos, gabarito, _ = carga
    df = tabelas.ler(spark, caminhos.tabela(bronze.TABELA))
    assert df.count() == gabarito["linhas_brutas"]
    linha = df.where("arquivo_origem = 'ca-2025-01.csv' AND produto = 'GNV'").first()
    assert linha["cnpj"].startswith(" ") and "/" in linha["cnpj"]
    assert "," in linha["valor_venda"] and linha["unidade"] == "R$ / m\u00b3"
    assert linha["data_carga"] is not None
    assert df.where("arquivo_origem IS NULL OR arquivo_sha256 IS NULL").count() == 0


def test_silver_concilia_com_o_gabarito(spark, carga):
    caminhos, gabarito, saida = carga
    assert saida["silver"]["quarentena"] == gabarito["linhas_vazias"]
    assert saida["silver"]["repetidas"] == gabarito["repetidos"]
    assert _precos(spark, caminhos).count() == gabarito["registros_unicos"]


def test_cnpj_com_e_sem_pontuacao_e_o_mesmo_posto(spark, carga):
    caminhos, gabarito, _ = carga
    df = _precos(spark, caminhos)
    assert df.select("cnpj").distinct().count() == gabarito["postos"]
    assert [r[0] for r in df.where("produto = 'GNV'").select("unidade").distinct().collect()] == [
        "R$ / M3"
    ]


def test_tipos_decimal_e_data(spark, lago):
    caminhos, carregar = lago
    carregar("ca-2025-01.csv", linha_anp(valor_venda="5,699", data_coleta="03/02/2025"))
    df = _precos(spark, caminhos)
    assert dict(df.dtypes)["preco_venda"] == "decimal(10,3)"
    linha = df.first()
    assert linha["preco_venda"] == Decimal("5.699")
    assert linha["data_coleta"] == date(2025, 2, 3)  # 3 de fevereiro, nao 2 de marco


@pytest.mark.parametrize(
    "campos, motivo",
    [
        ({"cnpj": "123"}, "cnpj_invalido"),
        ({"data_coleta": "31/02/2025"}, "data_invalida"),
        ({"valor_venda": "abc"}, "preco_invalido"),
        ({"valor_venda": "0,00"}, "preco_invalido"),
        ({"municipio": ""}, "local_ausente"),
    ],
)
def test_linha_sem_chave_ou_preco_vai_para_quarentena(spark, lago, campos, motivo):
    caminhos, carregar = lago
    saida = carregar("ca-2025-01.csv", linha_anp(), linha_anp(**{"produto": "ETANOL"} | campos))
    assert saida["quarentena"] == 1 and saida["inseridas"] == 1
    linhas = tabelas.ler(spark, caminhos.tabela(silver.QUARENTENA)).collect()
    assert [r["motivo_rejeicao"] for r in linhas] == [motivo]


def test_preco_suspeito_e_marcado_e_nao_corrigido(spark, carga):
    caminhos, _, _ = carga
    suspeitos = _precos(spark, caminhos).where("suspeito").collect()
    assert len(suspeitos) == 1
    assert suspeitos[0]["preco_venda"] == Decimal("62.900")
    assert "fora_da_faixa" in suspeitos[0]["motivos_suspeita"]


def test_semestral_vence_o_mensal_e_divergencia_fica_marcada(spark, lago):
    caminhos, carregar = lago
    carregar("mensal-2025-01-gasolina-etanol.csv", linha_anp(valor_venda="6,00"))
    carregar("ca-2025-01.csv", linha_anp(valor_venda="6,50"))
    linha = _precos(spark, caminhos).first()
    assert linha["preco_venda"] == Decimal("6.500") and linha["divergente"]
    assert linha["motivos_suspeita"] == "divergente"
    # Um mensal republicado depois nao derruba o valor consolidado.
    carregar("mensal-2025-01-gasolina-etanol.csv", linha_anp(valor_venda="7,00"))
    df = _precos(spark, caminhos)
    assert df.count() == 1 and df.first()["preco_venda"] == Decimal("6.500")


def test_repeticao_no_mesmo_lote_com_preco_igual_nao_e_suspeita(spark, lago):
    caminhos, carregar = lago
    saida = carregar("ca-2025-01.csv", linha_anp(), linha_anp())
    assert saida["repetidas"] == 1
    assert _precos(spark, caminhos).first()["suspeito"] is False


def _semanas(*precos):
    dias = ["07/01/2025", "14/01/2025", "21/01/2025", "28/01/2025"]
    return [linha_anp(data_coleta=d, valor_venda=p) for d, p in zip(dias, precos)]


@pytest.mark.parametrize(
    "precos, marcados",
    [
        (("3,59", "6,59", "3,59"), ["6.590"]),  # volta ao normal: erro provavel
        (("6,59", "3,59", "6,59"), ["3.590"]),
        (("4,00", "6,00", "6,10"), []),  # reajuste que fica
        (("9,19", "9,19", "9,19"), []),  # caro o tempo todo
    ],
)
def test_so_salto_isolado_e_suspeito(spark, lago, precos, marcados):
    caminhos, carregar = lago
    carregar("ca-2025-01.csv", *_semanas(*precos))
    suspeitos = _precos(spark, caminhos).where("salto_isolado AND suspeito").collect()
    assert [str(r["preco_venda"]) for r in suspeitos] == marcados


def test_salto_so_e_confirmado_quando_chega_a_coleta_seguinte(spark, lago):
    caminhos, carregar = lago
    linhas = _semanas("3,59", "6,59", "3,59")
    carregar("ca-2025-01.csv", *linhas[:2])
    assert _precos(spark, caminhos).where("suspeito").count() == 0
    carregar("mensal-2025-01-gasolina-etanol.csv", linhas[2])
    assert _precos(spark, caminhos).where("suspeito").count() == 1
