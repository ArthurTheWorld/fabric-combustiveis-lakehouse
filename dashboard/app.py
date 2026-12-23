"""Dashboard local dos precos de combustiveis. Le a camada Gold gerada pelo pipeline."""

import os
from pathlib import Path

import dados
import pandas as pd
import streamlit as st

ROXO, CINZA = "#BF5FFF", "#A1A1AA"
MESES = "jan fev mar abr mai jun jul ago set out nov dez".split()

st.set_page_config(
    page_title="Preços de combustíveis", page_icon=":material/local_gas_station:", layout="wide"
)

PROJETO = Path(__file__).parents[1]
padrao = next((p for p in ("data/anp", "data/sintetico") if (PROJETO / p / "Tables").exists()), "")
raiz = os.environ.get("COMBUSTIVEIS_RAIZ") or (str(PROJETO / padrao) if padrao else "")

st.title("Preços de combustíveis no Brasil")
if not raiz:
    st.error("Nenhuma carga encontrada. Rode antes: python -m combustiveis.local")
    st.stop()


@st.cache_data(show_spinner="Lendo a camada Gold", max_entries=2)
def carregar(caminho: str, _versao: float):
    return dados.carregar_mensal(caminho)


def reais(valor: float, sinal: bool = False) -> str:
    return f"{valor:{'+' if sinal else ''}.2f}".replace(".", ",")


def pct(valor: float) -> str:
    texto = f"{valor:+.1%}".replace(".", ",")
    return "0,0%" if texto in ("+0,0%", "-0,0%") else texto


def rotulo_mes(mes) -> str:
    return f"{MESES[mes.month - 1]}/{mes:%y}"


# A versao entra na chave do cache: nova carga, nova leitura.
log = Path(raiz, "Tables", "gold", "fato_preco", "_delta_log")
mensal = carregar(raiz, max(f.stat().st_mtime for f in log.glob("*.json")))

if dados.dados_sinteticos(raiz):
    st.warning("Dados sintéticos, gerados para teste. Não são preços reais.")
else:
    st.caption(
        "Fonte: dados abertos da ANP. Média simples dos preços coletados, sem os marcados "
        "como suspeitos. Não é a média ponderada oficial."
    )

with st.container(horizontal=True, vertical_alignment="bottom"):
    produtos = sorted(mensal["produto"].unique())
    produto = st.selectbox(
        "Combustível", produtos, index=produtos.index("GASOLINA"), format_func=str.capitalize
    )
    uf = st.selectbox("Local", [dados.BRASIL, *sorted(mensal["uf"].unique())])
    base = dados.serie(mensal, produto, uf)
    if base.empty:
        st.info(f"Sem coletas de {produto.lower()} em {uf}.")
        st.stop()
    mes = st.selectbox(
        "Mês de referência", list(base["mes"])[::-1], format_func=rotulo_mes
    )

de_uf = "do Brasil" if uf == dados.BRASIL else f"de {uf}"
serie = base[base["mes"] <= mes]
atual = serie.iloc[-1]
por_mes = serie.set_index("mes")["preco"]


def variacao(meses: int):
    antes = mes - pd.DateOffset(months=meses)
    return por_mes[mes] / por_mes[antes] - 1 if antes in por_mes.index else None


with st.container(horizontal=True):
    st.metric(f"Preço médio em {rotulo_mes(mes)}", f"R$ {reais(atual['preco'])}", border=True)
    for titulo, meses in [("Variação no mês", 1), ("Variação em 12 meses", 12)]:
        valor = variacao(meses)
        st.metric(titulo, pct(valor) if valor is not None else "sem base", border=True)
    st.metric("Preços coletados", f"{int(atual['coletas']):,}".replace(",", "."), border=True)

with st.card("Preço médio por mês", caption="R$ por litro" if produto != "GNV" else "R$ por m³"):
    linhas = base[["mes", "preco"]].rename(columns={"preco": uf})
    if uf != dados.BRASIL:
        brasil = dados.serie(mensal, produto)[["mes", "preco"]].rename(columns={"preco": "Brasil"})
        linhas = linhas.merge(brasil, on="mes", how="left")
    linhas.insert(0, "rotulo", linhas["mes"].map(rotulo_mes))
    linhas = linhas.drop(columns="mes").round(2)
    st.echarts_chart(
        {
            "legend": {"show": uf != dados.BRASIL, "top": 0, "left": 0},
            "grid": {"left": 8, "right": 24, "top": 36, "bottom": 8, "containLabel": True},
            "tooltip": {"trigger": "axis", "valueFormatter": "localized"},
            "dataset": {"source": linhas},
            "xAxis": {"type": "category", "boundaryGap": False},
            "yAxis": {"type": "value", "scale": True, "axisLabel": {"formatter": "localized"}},
            "series": [
                {
                    "type": "line",
                    "name": nome,
                    "encode": {"x": "rotulo", "y": nome},
                    "color": ROXO if nome == uf else CINZA,
                    "lineStyle": {"width": 2},
                    "symbolSize": 8,
                    "showSymbol": False,
                }
                for nome in linhas.columns[1:]
            ],
        },
        alt=f"{produto.capitalize()} em {uf}: de R$ {reais(base['preco'].iloc[0])} em "
        f"{rotulo_mes(base['mes'].iloc[0])} para R$ {reais(base['preco'].iloc[-1])} em "
        f"{rotulo_mes(base['mes'].iloc[-1])}",
    )
    st.caption("O eixo não começa no zero, para a variação ficar visível.")


def barras(df, valor: str, alt: str, cores: bool = False):
    """Barras horizontais, com o rotulo pronto na ponta."""
    invertido = df.iloc[::-1].reset_index(drop=True)
    partes = [("acima", ROXO, invertido[valor] >= 0), ("abaixo", CINZA, invertido[valor] < 0)]
    for nome, _, filtro in partes:
        invertido[nome] = invertido[valor].where(filtro)
    folga = {"boundaryGap": ["12%", "12%"]} if cores else {}
    st.echarts_chart(
        {
            "grid": {"left": 8, "right": 8 if cores else 52, "top": 8, "bottom": 8, "containLabel": True},
            "tooltip": {"trigger": "item", "formatter": "{b}<br>{@detalhe}"},
            "dataset": {"source": invertido[["cidade", "acima", "abaixo", "rotulo", "detalhe"]]},
            "xAxis": {"type": "value", "show": False, **folga},
            "yAxis": {
                "type": "category", "axisTick": {"show": False}, "axisLine": {"show": False},
                "axisLabel": {"interval": 0},
            },
            "series": [
                {
                    "type": "bar",
                    "stack": "valor",
                    "encode": {"x": nome, "y": "cidade"},
                    "color": cor,
                    "barMaxWidth": 16,
                    "label": {
                        "show": True,
                        "position": "right" if nome == "acima" else "left",
                        "formatter": "{@rotulo}",
                    },
                }
                for nome, cor, filtro in partes
                if filtro.any()
            ],
        },
        height=60 + 26 * len(invertido),
        alt=alt,
    )


esquerda, direita = st.columns(2)

with esquerda.card(
    "Diferença entre cidades", caption=f"R$ acima ou abaixo da média {de_uf} em {rotulo_mes(mes)}"
):
    cidades, media = dados.diferenca_cidades(mensal, produto, uf, mes)
    if len(cidades) < 2:
        st.info("Não há duas cidades com pelo menos 10 coletas neste mês.")
    else:
        cidades["rotulo"] = [reais(v, sinal=True) for v in cidades["diferenca"]]
        cidades["detalhe"] = [
            f"Média R$ {reais(p)} em {n} coletas"
            for p, n in zip(cidades["preco"], cidades["coletas"])
        ]
        barras(
            cidades, "diferenca", cores=True,
            alt=f"Mais cara: {cidades['cidade'].iloc[0]}. Mais barata: {cidades['cidade'].iloc[-1]}",
        )
        st.caption(f"Extremos do recorte. Média {de_uf}: R$ {reais(media)}.")

with direita.card("Maiores altas", caption=f"Alta do preço médio até {rotulo_mes(mes)}") as cartao:
    periodo = cartao.header_extras.segmented_control(
        "Período", [1, 3, 12], default=12, required=True, label_visibility="collapsed",
        format_func=lambda m: f"{m} {'mês' if m == 1 else 'meses'}",
    )
    altas = dados.maiores_altas(mensal, produto, uf, mes, periodo)
    if altas.empty:
        st.info("Nenhuma cidade com alta e pelo menos 10 coletas nos dois meses.")
    else:
        altas["rotulo"] = [pct(v) for v in altas["alta"]]
        altas["detalhe"] = [
            f"De R$ {reais(i)} para R$ {reais(f)}" for i, f in zip(altas["inicio"], altas["fim"])
        ]
        barras(
            altas, "alta",
            alt=f"Maior alta: {altas['cidade'].iloc[0]}, {altas['rotulo'].iloc[0]}",
        )
        st.caption("Só cidades com pelo menos 10 coletas nos dois meses.")

relatorio = Path(raiz, "Files", "relatorios", "qualidade.md")
if relatorio.exists():
    with st.expander("Relatório de qualidade dos dados"):
        st.markdown(relatorio.read_text("utf-8").replace("# ", "#### ", 1).replace("\n## ", "\n##### "))
