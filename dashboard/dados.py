"""Consultas do dashboard sobre a camada Gold, com DuckDB."""

import json
from pathlib import Path

import duckdb
import pandas as pd
from deltalake import DeltaTable

TABELAS = ["dim_data", "dim_produto", "dim_posto", "dim_municipio", "fato_preco"]
BRASIL = "Brasil"


def carregar_mensal(raiz: str):
    """Agrega a fato por mes, produto e municipio. Preco suspeito fica fora da media."""
    con = duckdb.connect()
    for tabela in TABELAS:
        origem = DeltaTable(f"{raiz}/Tables/gold/{tabela}")
        con.register(tabela, origem.to_pyarrow_table(engine="datafusion"))
    return con.sql("""
        SELECT d.primeiro_dia_mes AS mes, p.produto, m.uf, m.municipio,
               count(*) FILTER (NOT f.preco_suspeito) AS coletas,
               count(*) FILTER (f.preco_suspeito) AS suspeitos,
               coalesce(sum(f.preco_venda) FILTER (NOT f.preco_suspeito), 0)::DOUBLE AS soma,
               count(DISTINCT s.cnpj) AS postos
        FROM fato_preco f
        JOIN dim_data d USING (sk_data)
        JOIN dim_produto p USING (sk_produto)
        JOIN dim_municipio m USING (sk_municipio)
        JOIN dim_posto s USING (sk_posto)
        GROUP BY ALL
        ORDER BY ALL
    """).df()


def _recorte(mensal, produto: str, uf: str):
    df = mensal[mensal["produto"] == produto]
    return df if uf == BRASIL else df[df["uf"] == uf]


def _nome_cidade(df):
    nome = df["municipio"].str.title()
    for ligacao in ("Da", "De", "Do", "Das", "Dos", "E"):
        nome = nome.str.replace(f" {ligacao} ", f" {ligacao.lower()} ")
    return nome + " - " + df["uf"]


def serie(mensal, produto: str, uf: str = BRASIL):
    """Preco medio por mes: media simples dos precos coletados."""
    grupo = _recorte(mensal, produto, uf).groupby("mes")[["soma", "coletas", "postos"]].sum()
    grupo = grupo[grupo["coletas"] > 0]
    grupo["preco"] = grupo["soma"] / grupo["coletas"]
    return grupo.reset_index()[["mes", "preco", "coletas", "postos"]]


def diferenca_cidades(mensal, produto: str, uf: str, mes, minimo: int = 10, quantas: int = 7):
    """Cidades mais caras e mais baratas em relacao a media do recorte no mes."""
    df = _recorte(mensal, produto, uf)
    df = df[(df["mes"] == mes) & (df["coletas"] > 0)].copy()
    media = df["soma"].sum() / max(df["coletas"].sum(), 1)
    df = df[df["coletas"] >= minimo]
    df["preco"] = df["soma"] / df["coletas"]
    df["diferenca"] = df["preco"] - media
    df = df.sort_values(["diferenca", "uf", "municipio"], ascending=[False, True, True])
    if len(df) > 2 * quantas:
        df = df.iloc[[*range(quantas), *range(len(df) - quantas, len(df))]]
    df["cidade"] = _nome_cidade(df)
    return df[["cidade", "preco", "diferenca", "coletas"]].reset_index(drop=True), media


def maiores_altas(mensal, produto, uf, mes, meses: int, minimo: int = 10, quantas: int = 10):
    """Cidades com maior alta percentual entre `mes` e `meses` antes.

    So entram cidades com pelo menos `minimo` coletas nos dois meses.
    """
    df = _recorte(mensal, produto, uf)
    df = df[df["coletas"] >= minimo].assign(preco=lambda d: d["soma"] / d["coletas"])
    antes = pd.Timestamp(mes) - pd.DateOffset(months=meses)
    chave = ["uf", "municipio"]
    fim = df[df["mes"] == mes].set_index(chave)["preco"]
    inicio = df[df["mes"] == antes].set_index(chave)["preco"]
    par = pd.concat([inicio.rename("inicio"), fim.rename("fim")], axis=1, join="inner").reset_index()
    par["alta"] = par["fim"] / par["inicio"] - 1
    par = par[par["alta"] > 0].sort_values(["alta", "uf", "municipio"], ascending=[False, True, True])
    par["cidade"] = _nome_cidade(par)
    return par.head(quantas)[["cidade", "inicio", "fim", "alta"]].reset_index(drop=True)


def dados_sinteticos(raiz: str) -> bool:
    manifesto = Path(raiz, "Files", "landing", "_manifesto.json")
    if not manifesto.exists():
        return False
    itens = json.loads(manifesto.read_text("utf-8")).values()
    return any(i["url"] == "sintetico" for i in itens)
