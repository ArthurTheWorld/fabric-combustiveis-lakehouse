import io
import json
import zipfile

import pytest

from combustiveis import ingestao
from combustiveis.sintetico import gerar

BASE = "https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/arquivos/shpc"
# Nomes reais da pagina da ANP, com as irregularidades dela.
PAGINA = "".join(
    f'<a href="{BASE}/{c}">x</a>'
    for c in [
        "dsas/ca/ca-2021-02.csv",
        "dsas/ca/ca-2025-02.zip",
        "dsas/ca/ca-2026-01.zip",
        "dsas/ca/precos-semestrais-ca.zip",
        "dsas/glp/glp-2026-01.csv",
        "dsan/2025/precos-glp-06.csv",
        "dsan/2026/02-cados-abertos-preco-gasolina-etanol.csv",
        "dsan/2026/04-dados-abertos-precos-diesel-gnv",
        "dsan/2026/06-dados-abertos-precos-2026-06-gasolina-etanol.csv",
        "dsan/2026/07-dados-abertos-precos-glp.csv",
        "dsan/2026/11-diesel-gnv.csv",
        "qus/ultimas-4-semanas-diesel-gnv.csv",
    ]
)


def test_descobre_nomes_irregulares_e_ignora_glp():
    nomes = [f.nome for f in ingestao.descobrir(PAGINA)]
    assert nomes == [
        "ca-2021-02.csv",
        "ca-2025-02.csv",
        "ca-2026-01.csv",
        "mensal-2026-02-gasolina-etanol.csv",
        "mensal-2026-04-diesel-gnv.csv",
        "mensal-2026-06-gasolina-etanol.csv",
        "mensal-2026-11-diesel-gnv.csv",
    ]


def test_seleciona_semestrais_e_mensais_com_um_mes_de_sobreposicao():
    fontes = ingestao.descobrir(PAGINA)
    assert [f.nome for f in ingestao.selecionar(fontes, "2025-07")] == [
        "ca-2025-02.csv",
        "ca-2026-01.csv",
        "mensal-2026-06-gasolina-etanol.csv",
        "mensal-2026-11-diesel-gnv.csv",
    ]
    assert "mensal-2026-11-diesel-gnv.csv" not in [
        f.nome for f in ingestao.selecionar(fontes, "2025-07", "2026-10")
    ]


def test_contrato_do_csv():
    with pytest.raises(ValueError, match="cabecalho"):
        ingestao.validar_csv(b"a;b;c\r\n1;2;3\r\n", "x.csv")
    with pytest.raises(ValueError, match="UTF-8"):
        ingestao.validar_csv("Regi\u00e3o".encode("cp1252"), "x.csv")


def test_extrai_o_csv_do_zip():
    pacote = io.BytesIO()
    with zipfile.ZipFile(pacote, "w") as z:
        z.writestr("Precos semestrais.csv", b"conteudo")
    assert ingestao.extrair_csv(pacote.getvalue(), "x") == b"conteudo"
    assert ingestao.extrair_csv(b"ja e csv", "x") == b"ja e csv"


def test_mesmo_conteudo_nao_conta_como_novo(tmp_path):
    arquivos, _ = gerar(postos=6)
    nome, conteudo = next(iter(arquivos.items()))
    assert ingestao.gravar_arquivo(str(tmp_path), nome, conteudo, "u") is True
    antes = json.loads((tmp_path / ingestao.MANIFESTO).read_text("utf-8"))
    assert ingestao.gravar_arquivo(str(tmp_path), nome, conteudo, "u") is False
    assert json.loads((tmp_path / ingestao.MANIFESTO).read_text("utf-8")) == antes


def test_sintetico_e_reprodutivel():
    assert gerar(postos=6) == gerar(postos=6)
