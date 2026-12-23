import sys
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

DASHBOARD = Path(__file__).parents[1] / "dashboard"
sys.path.insert(0, str(DASHBOARD))
import dados  # noqa: E402


def _mensal(*linhas):
    colunas = ["mes", "produto", "uf", "municipio", "coletas", "soma"]
    df = pd.DataFrame(linhas, columns=colunas).assign(postos=1, suspeitos=0)
    df["mes"] = pd.to_datetime(df["mes"])
    return df


def test_media_pondera_pelas_coletas_e_nao_pela_cidade():
    df = _mensal(
        ("2025-01-01", "GASOLINA", "DF", "BRASILIA", 30, 180.0),
        ("2025-01-01", "GASOLINA", "GO", "GOIANIA", 10, 70.0),
    )
    assert dados.serie(df, "GASOLINA")["preco"].tolist() == [6.25]


def test_maiores_altas_exige_amostra_nos_dois_meses():
    df = _mensal(
        ("2025-01-01", "GASOLINA", "DF", "BRASILIA", 20, 120.0),
        ("2025-02-01", "GASOLINA", "DF", "BRASILIA", 20, 132.0),
        ("2025-01-01", "GASOLINA", "GO", "GOIANIA", 2, 10.0),
        ("2025-02-01", "GASOLINA", "GO", "GOIANIA", 20, 200.0),
    )
    altas = dados.maiores_altas(df, "GASOLINA", "Brasil", pd.Timestamp("2025-02-01"), 1)
    assert altas["cidade"].tolist() == ["Brasilia - DF"]
    assert altas["alta"].iloc[0] == pytest.approx(0.10)


def test_suspeito_fica_fora_da_media(carga):
    caminhos, gabarito, _ = carga
    df = dados.carregar_mensal(caminhos.tabelas.removesuffix("/Tables"))
    assert df["suspeitos"].sum() == gabarito["fora_da_faixa"]
    assert df["coletas"].sum() == gabarito["registros_unicos"] - gabarito["fora_da_faixa"]
    assert dados.serie(df, "GASOLINA")["preco"].max() < 7


def test_dashboard_abre_e_filtra(carga, monkeypatch):
    caminhos, _, _ = carga
    monkeypatch.setenv("COMBUSTIVEIS_RAIZ", caminhos.tabelas.removesuffix("/Tables"))
    app = AppTest.from_file(str(DASHBOARD / "app.py"), default_timeout=60).run()
    assert not app.exception and "sint" in app.warning[0].value
    app.selectbox[1].select("DF").run()
    assert not app.exception
    assert app.metric[0].value.startswith("R$ ")
