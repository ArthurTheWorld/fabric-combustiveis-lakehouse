from pathlib import Path

import pytest

from combustiveis import gold, qualidade, tabelas


def test_carga_limpa_passa_e_gera_relatorio(spark, copia):
    caminhos, gabarito = copia
    resultados = {r.verificacao: r for r in qualidade.executar(spark, caminhos)}
    assert not [r for r in resultados.values() if r.situacao == "FALHOU"]
    assert resultados["fora da faixa plausivel do produto"].violacoes == 1
    assert (
        resultados["linhas sem chave ou preco valido"].violacoes == gabarito["linhas_vazias"]
    )
    texto = Path(caminhos.arquivos_python, "relatorios", "qualidade.md").read_text("utf-8")
    assert "62.900" in texto and "linha_vazia" in texto
    gravados = tabelas.ler(spark, caminhos.tabela(qualidade.RESULTADOS))
    assert gravados.count() == len(resultados)


@pytest.mark.parametrize(
    "estrago, tipo",
    [
        ("INSERT INTO {fato} SELECT * FROM {fato} LIMIT 1", "unicidade"),
        ("UPDATE {fato} SET preco_venda = NULL WHERE sk_data = 20250107", "nulos"),
        ("DELETE FROM {produto} WHERE produto = 'GNV'", "relacionamento"),
        ("UPDATE {posto} SET atual = true", "scd2"),
        ("DELETE FROM {fato} WHERE sk_data = 20250107", "conciliacao"),
    ],
)
def test_erro_critico_interrompe_o_pipeline(spark, copia, estrago, tipo):
    """Estraga a Gold de proposito e confere que o teste certo acusa."""
    caminhos, _ = copia
    nomes = {"fato": gold.FATO, "produto": gold.DIM_PRODUTO, "posto": gold.DIM_POSTO}
    spark.sql(estrago.format(**{k: f"delta.`{caminhos.tabela(v)}`" for k, v in nomes.items()}))
    assert tipo in {r.tipo for r in qualidade.verificar(spark, caminhos) if r.situacao == "FALHOU"}
    with pytest.raises(qualidade.QualidadeError):
        qualidade.executar(spark, caminhos)
