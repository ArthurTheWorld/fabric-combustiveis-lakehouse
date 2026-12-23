"""Confere a estrutura dos itens do Fabric. Nao substitui importar em um workspace."""

import json
import re
import uuid
import zipfile
from pathlib import Path

import pytest
import yaml

from combustiveis import gold, tabelas
from combustiveis.config import Caminhos
from combustiveis.local import executar_pipeline, ordenar

RAIZ = Path(__file__).parents[1]
FABRIC = RAIZ / "fabric"
ITENS = sorted(p.parent for p in FABRIC.glob("*/.platform"))
MODELO = FABRIC / "sm_combustiveis.SemanticModel" / "definition"
TIPOS = {
    "int": "int64", "bigint": "int64", "string": "string", "date": "dateTime",
    "boolean": "boolean", "decimal(10,3)": "decimal",
}


def _plataforma(item):
    return json.loads((item / ".platform").read_text("utf-8"))


def _pipeline():
    caminho = FABRIC / "pl_combustiveis.DataPipeline" / "pipeline-content.json"
    return json.loads(caminho.read_text("utf-8"))["properties"]


def _colunas(tabela):
    texto = (MODELO / "tables" / f"{tabela}.tmdl").read_text("utf-8")
    return dict(re.findall(r"^\tcolumn (\w+)\n\t\tdataType: (\w+)", texto, re.M))


def test_plataforma_de_cada_item():
    ids = []
    for item in ITENS:
        dados = _plataforma(item)
        assert item.name == f"{dados['metadata']['displayName']}.{dados['metadata']['type']}"
        ids.append(str(uuid.UUID(dados["config"]["logicalId"])))
    assert len(ITENS) == 9 and len(set(ids)) == len(ids)


def test_notebooks_apontam_para_o_lakehouse_e_o_environment():
    ids = {i.name: _plataforma(i)["config"]["logicalId"] for i in ITENS}
    for notebook in FABRIC.glob("*.Notebook/notebook-content.py"):
        texto = notebook.read_text("utf-8")
        assert texto.startswith("# Fabric notebook source\n")
        bloco = texto.split("# METADATA ********************")[1].split("# MARKDOWN")[0]
        meta = json.loads("\n".join(l[7:] for l in bloco.splitlines() if l.startswith("# META ")))
        deps = meta["dependencies"]
        assert deps["lakehouse"]["default_lakehouse"] == ids["lh_combustiveis.Lakehouse"]
        assert deps["environment"]["environmentId"] == ids["env_combustiveis.Environment"]


def test_pipeline_na_ordem_certa():
    atividades = _pipeline()["activities"]
    assert [a["name"] for a in ordenar(atividades)] == [
        "Ingestao", "Bronze", "Silver", "Gold", "Testes",
    ]
    assert all(
        d["dependencyConditions"] == ["Succeeded"] for a in atividades for d in a["dependsOn"]
    )


def test_environment_usa_o_runtime_2_e_o_pacote_atual():
    pasta = FABRIC / "env_combustiveis.Environment"
    texto = (pasta / "Setting" / "Sparkcompute.yml").read_text("utf-8")
    assert yaml.safe_load(texto)["runtime_version"] == 2.0
    (pacote,) = (pasta / "Libraries" / "CustomLibraries").glob("*.whl")
    with zipfile.ZipFile(pacote) as z:
        no_pacote = {
            n: z.read(n).replace(b"\r\n", b"\n") for n in z.namelist() if n.endswith(".py")
        }
    no_codigo = {
        f"combustiveis/{p.name}": p.read_bytes().replace(b"\r\n", b"\n")
        for p in (RAIZ / "src" / "combustiveis").glob("*.py")
    }
    assert no_pacote == no_codigo, "Rode scripts/gerar_pacote.py"


@pytest.mark.parametrize(
    "tabela", [gold.DIM_DATA, gold.DIM_PRODUTO, gold.DIM_MUNICIPIO, gold.DIM_POSTO, gold.FATO]
)
def test_modelo_semantico_bate_com_a_gold(spark, carga, tabela):
    """Mesmas colunas e tipos que o Spark gravou."""
    caminhos, _, _ = carga
    reais = {n: TIPOS[t] for n, t in tabelas.ler(spark, caminhos.tabela(tabela)).dtypes}
    assert _colunas(tabela.split(".")[1]) == reais


def test_medidas_e_relacionamentos_usam_colunas_existentes():
    colunas = {p.stem: _colunas(p.stem) for p in (MODELO / "tables").glob("*.tmdl")}
    fato = (MODELO / "tables" / "fato_preco.tmdl").read_text("utf-8")
    medidas = dict(re.findall(r"^\tmeasure '([^']+)' = (.+)$", fato, re.M))
    for nome, dax in medidas.items():
        for tabela, coluna in re.findall(r"(\w+)\[(\w+)\]", dax):
            assert coluna in colunas[tabela], nome
        for medida in re.findall(r"(?<!\w)\[([^\]]+)\]", dax):
            assert medida in medidas, nome
        assert dax.count("(") == dax.count(")"), nome
    relacoes = (MODELO / "relationships.tmdl").read_text("utf-8")
    pares = re.findall(r"fromColumn: (\w+)\.(\w+)\n\ttoColumn: (\w+)\.(\w+)", relacoes)
    assert len(pares) == 4
    for t1, c1, t2, c2 in pares:
        # O Direct Lake exige o mesmo tipo nos dois lados.
        assert colunas[t1][c1] == colunas[t2][c2]


def test_modelo_e_direct_lake_on_onelake():
    for tabela in (MODELO / "tables").glob("*.tmdl"):
        assert "mode: directLake" in tabela.read_text("utf-8")
    fonte = (MODELO / "expressions.tmdl").read_text("utf-8")
    assert "AzureStorage.DataLake" in fonte and "Sql.Database" not in fonte


def test_pipeline_completo_com_os_notebooks(spark, tmp_path):
    """Roda os notebooks de verdade, na ordem do pipeline, com dados sinteticos."""
    raiz = tmp_path.as_posix()
    executar_pipeline(FABRIC, spark, raiz, fonte="sintetico")
    caminhos = Caminhos.local(raiz)
    assert tabelas.ler(spark, caminhos.tabela(gold.FATO)).count() > 0
    assert Path(caminhos.arquivos_python, "relatorios", "qualidade.md").exists()
