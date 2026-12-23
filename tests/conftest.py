import shutil

import pytest

from combustiveis import bronze, gold, silver
from combustiveis.config import CABECALHO_ANP, Caminhos
from combustiveis.ingestao import gravar_arquivo
from combustiveis.sintetico import _csv, gerar
from combustiveis.spark import criar_sessao


@pytest.fixture(scope="session")
def spark():
    sessao = criar_sessao(memoria="2g", particoes=2)
    yield sessao
    sessao.stop()


def executar_tudo(spark, caminhos):
    return {
        "bronze": bronze.carregar(spark, caminhos),
        "silver": silver.processar(spark, caminhos),
        "gold": gold.construir(spark, caminhos),
    }


@pytest.fixture(scope="session")
def _carga_base(spark, tmp_path_factory):
    """Uma carga completa; os testes que escrevem usam uma copia."""
    raiz = tmp_path_factory.mktemp("base")
    caminhos = Caminhos.local(raiz.as_posix())
    arquivos, gabarito = gerar(postos=24)
    for nome, conteudo in arquivos.items():
        gravar_arquivo(caminhos.landing_python, nome, conteudo, "sintetico")
    return caminhos, gabarito, executar_tudo(spark, caminhos)


@pytest.fixture
def carga(_carga_base):
    """Somente leitura."""
    return _carga_base


@pytest.fixture
def copia(_carga_base, tmp_path):
    origem, gabarito, _ = _carga_base
    raiz = tmp_path / "lake"
    shutil.copytree(origem.arquivos_python.removesuffix("/Files"), raiz)
    return Caminhos.local(raiz.as_posix()), gabarito


def linha_anp(**campos):
    """Linha valida no formato da ANP; os campos usam o nome da coluna de destino."""
    padrao = {
        "regiao": "CO", "uf": "DF", "municipio": "BRASILIA", "revenda": "POSTO TESTE",
        "cnpj": "99.999.001/0001-99", "rua": "RUA A", "numero": "1", "complemento": "",
        "bairro": "CENTRO", "cep": "70000-000", "produto": "GASOLINA",
        "data_coleta": "07/01/2025", "valor_venda": "6,19", "valor_compra": "",
        "unidade": "R$ / litro", "bandeira": "BRANCA",
    }
    valores = list((padrao | campos).values())
    assert len(valores) == len(CABECALHO_ANP)
    return valores


@pytest.fixture
def lago(spark, tmp_path):
    """Lago vazio com atalho para carregar linhas avulsas."""
    caminhos = Caminhos.local(tmp_path.as_posix())

    def carregar(nome, *linhas, ate="silver"):
        gravar_arquivo(caminhos.landing_python, nome, _csv(list(linhas)), "teste")
        bronze.carregar(spark, caminhos)
        saida = silver.processar(spark, caminhos)
        if ate == "gold":
            gold.construir(spark, caminhos)
        return saida

    return caminhos, carregar
