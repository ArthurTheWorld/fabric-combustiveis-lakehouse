"""Testes de qualidade e relatorio.

Erro critico interrompe o pipeline. Aviso nao interrompe: mostra o que foi
marcado como suspeito ou mandado para a quarentena.
"""

import os
from dataclasses import asdict, dataclass
from datetime import datetime, timezone

from . import tabelas
from .bronze import TABELA as BRONZE
from .config import DESVIO_MAXIMO, FAIXAS_PRECO, Caminhos
from .gold import DIM_DATA, DIM_MUNICIPIO, DIM_POSTO, DIM_PRODUTO, FATO
from .silver import CHAVE, CONTROLE, PRECOS, QUARENTENA

RESULTADOS = "gold.qualidade_resultados"
ESQUEMA = (
    "executado_em string, tipo string, verificacao string, severidade string, "
    "violacoes bigint, avaliadas bigint, situacao string"
)


class QualidadeError(RuntimeError):
    """Alguma verificacao critica falhou."""


@dataclass
class Resultado:
    tipo: str
    verificacao: str
    severidade: str
    violacoes: int
    avaliadas: int

    @property
    def situacao(self) -> str:
        if self.violacoes == 0:
            return "OK"
        return "FALHOU" if self.severidade == "critico" else "AVISO"


def _visoes(spark, caminhos: Caminhos) -> None:
    for nome in (
        BRONZE, PRECOS, QUARENTENA, CONTROLE, DIM_DATA, DIM_PRODUTO, DIM_MUNICIPIO, DIM_POSTO, FATO
    ):
        visao = nome.replace(".", "_")
        tabelas.ler(spark, caminhos.tabela(nome)).createOrReplaceTempView(visao)


def verificar(spark, caminhos: Caminhos) -> list[Resultado]:
    _visoes(spark, caminhos)
    totais: dict[str, int] = {}

    def contar(visao):
        if visao not in totais:
            totais[visao] = spark.table(visao).count()
        return totais[visao]

    def violacoes(sql):
        return int(spark.sql(sql).first()[0] or 0)

    saida = []

    def registrar(tipo, nome, severidade, sql, visao):
        saida.append(Resultado(tipo, nome, severidade, violacoes(sql), contar(visao)))

    unicas = [
        ("silver_precos", ", ".join(CHAVE)),
        ("gold_fato_preco", "id_preco"),
        ("gold_fato_preco", "sk_data, sk_produto, sk_posto"),
        ("gold_dim_data", "sk_data"),
        ("gold_dim_produto", "sk_produto"),
        ("gold_dim_municipio", "sk_municipio"),
        ("gold_dim_posto", "sk_posto"),
    ]
    for visao, chave in unicas:
        registrar(
            "unicidade", f"{visao} ({chave})", "critico",
            f"SELECT sum(n - 1) FROM (SELECT count(*) n FROM {visao} GROUP BY {chave})", visao,
        )

    obrigatorias = {
        "silver_precos": [*CHAVE, "preco_venda", "uf", "municipio"],
        "gold_fato_preco": ["sk_data", "sk_produto", "sk_posto", "sk_municipio", "preco_venda"],
        "gold_dim_posto": ["cnpj", "bandeira", "valido_de", "valido_ate"],
    }
    for visao, colunas in obrigatorias.items():
        nulos = " OR ".join(f"{c} IS NULL" for c in colunas)
        registrar(
            "nulos", f"{visao} ({', '.join(colunas)})", "critico",
            f"SELECT count(*) FROM {visao} WHERE {nulos}", visao,
        )

    for dimensao, chave in [
        ("gold_dim_data", "sk_data"),
        ("gold_dim_produto", "sk_produto"),
        ("gold_dim_posto", "sk_posto"),
        ("gold_dim_municipio", "sk_municipio"),
    ]:
        registrar(
            "relacionamento", f"gold_fato_preco.{chave} em {dimensao}", "critico",
            f"SELECT count(*) FROM gold_fato_preco f LEFT ANTI JOIN {dimensao} d USING ({chave})",
            "gold_fato_preco",
        )

    registrar(
        "scd2", "uma unica versao atual por posto", "critico",
        "SELECT count(*) FROM (SELECT cnpj FROM gold_dim_posto GROUP BY cnpj "
        "HAVING sum(int(atual)) <> 1)", "gold_dim_posto",
    )
    registrar(
        "scd2", "vigencias sem buraco nem sobreposicao", "critico",
        "SELECT count(*) FROM (SELECT valido_ate, lead(valido_de) OVER "
        "(PARTITION BY cnpj ORDER BY valido_de) prox FROM gold_dim_posto) "
        "WHERE prox IS NOT NULL AND prox <> date_add(valido_ate, 1)", "gold_dim_posto",
    )
    registrar(
        "conciliacao", "toda linha da Bronze foi processada pela Silver", "critico",
        "SELECT count(*) FROM bronze_precos_anp b LEFT ANTI JOIN silver_controle_cargas c "
        "USING (arquivo_origem, arquivo_sha256)", "bronze_precos_anp",
    )
    registrar(
        "conciliacao", "fato_preco com o mesmo total da silver.precos", "critico",
        "SELECT abs((SELECT count(*) FROM gold_fato_preco) - "
        "(SELECT count(*) FROM silver_precos))", "gold_fato_preco",
    )
    registrar(
        "faixa de preco", "fora da faixa plausivel do produto", "aviso",
        "SELECT count_if(fora_da_faixa) FROM silver_precos", "silver_precos",
    )
    registrar(
        "faixa de preco", f"mais de {DESVIO_MAXIMO:.0%} da mediana do produto, UF e mes", "aviso",
        "SELECT count_if(fora_do_padrao_local) FROM silver_precos", "silver_precos",
    )
    registrar(
        "divergencia", "mesma chave com precos diferentes entre arquivos", "aviso",
        "SELECT count_if(divergente) FROM silver_precos", "silver_precos",
    )
    registrar(
        "quarentena", "linhas sem chave ou preco valido", "aviso",
        "SELECT count(*) FROM silver_quarentena", "bronze_precos_anp",
    )
    return saida


def _n(valor: int) -> str:
    return f"{valor:,}".replace(",", ".")


def relatorio(spark, resultados: list[Resultado], executado_em: str) -> str:
    linhas = [
        "# Relatorio de qualidade",
        "",
        f"Execucao: {executado_em} (UTC)",
        "",
        "Nenhum valor suspeito foi corrigido. Ele continua na fato, marcado, e fica fora das medias.",
        "",
        "| Situacao | Tipo | Verificacao | Violacoes | Avaliadas |",
        "|---|---|---|---:|---:|",
    ]
    linhas += [
        f"| {r.situacao} | {r.tipo} | {r.verificacao} | {_n(r.violacoes)} | {_n(r.avaliadas)} |"
        for r in resultados
    ]
    linhas += ["", "## Quarentena por motivo", "", "| Arquivo | Motivo | Linhas |", "|---|---|---:|"]
    for r in spark.sql(
        "SELECT arquivo_origem, motivo_rejeicao, count(*) n FROM silver_quarentena "
        "GROUP BY 1, 2 ORDER BY n DESC, 1, 2"
    ).collect():
        linhas.append(f"| {r[0]} | {r[1]} | {_n(r[2])} |")
    linhas += [
        "", "## Precos suspeitos (ate 50)", "",
        "| Data | UF | Municipio | Produto | Preco | Bandeira | Motivos |",
        "|---|---|---|---|---:|---|---|",
    ]
    for r in spark.sql(
        "SELECT data_coleta, uf, municipio, produto, preco_venda, bandeira, motivos_suspeita "
        "FROM silver_precos WHERE suspeito ORDER BY fora_da_faixa DESC, data_coleta, cnpj, produto "
        "LIMIT 50"
    ).collect():
        linhas.append("| " + " | ".join(str(v) for v in r) + " |")
    faixas = "; ".join(f"{p}: {a:.2f} a {b:.2f}" for p, (a, b) in FAIXAS_PRECO.items())
    linhas += ["", f"Faixas usadas, definidas no projeto (nao sao limites oficiais): {faixas}.", ""]
    return "\n".join(linhas)


def executar(spark, caminhos: Caminhos, agora: datetime | None = None) -> list[Resultado]:
    """Verifica, grava o historico e o relatorio, e falha se houver erro critico."""
    executado_em = (agora or datetime.now(timezone.utc)).isoformat(timespec="seconds")
    resultados = verificar(spark, caminhos)
    registros = [
        {"executado_em": executado_em, **asdict(r), "situacao": r.situacao} for r in resultados
    ]
    tabelas.de_registros(spark, registros, ESQUEMA).write.format("delta").mode("append").save(
        caminhos.tabela(RESULTADOS)
    )
    pasta = f"{caminhos.arquivos_python}/relatorios"
    os.makedirs(pasta, exist_ok=True)
    with open(f"{pasta}/qualidade.md", "w", encoding="utf-8") as arquivo:
        arquivo.write(relatorio(spark, resultados, executado_em))
    falhas = [r.verificacao for r in resultados if r.situacao == "FALHOU"]
    if falhas:
        raise QualidadeError("Verificacoes criticas com falha: " + "; ".join(falhas))
    return resultados
