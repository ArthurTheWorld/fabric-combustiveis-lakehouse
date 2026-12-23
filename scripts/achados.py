"""Recalcula, a partir da Gold, os numeros usados nos textos do projeto.

Uso: python scripts/achados.py data/anp
"""

import sys

import duckdb
from deltalake import DeltaTable

raiz = sys.argv[1] if len(sys.argv) > 1 else "data/anp"
con = duckdb.connect()
for tabela in ("dim_data", "dim_produto", "dim_posto", "dim_municipio", "fato_preco"):
    origem = DeltaTable(f"{raiz}/Tables/gold/{tabela}")
    con.register(tabela, origem.to_pyarrow_table(engine="datafusion"))
con.sql("""
    CREATE TABLE v AS
    SELECT s.cnpj, s.bandeira, p.produto, m.uf, m.municipio, d.ano_mes, f.preco_venda AS preco
    FROM fato_preco f JOIN dim_data d USING (sk_data) JOIN dim_produto p USING (sk_produto)
    JOIN dim_municipio m USING (sk_municipio) JOIN dim_posto s USING (sk_posto)
    WHERE NOT f.preco_suspeito
""")

CONSULTAS = {
    "1. Variacao nos mesmos postos (fev/26 a abr/26 e fev/26 a nov/26)": """
        WITH m AS (SELECT cnpj, produto, ano_mes, avg(preco) p FROM v GROUP BY ALL)
        SELECT a.produto, a.ano_mes AS de, b.ano_mes AS ate, count(*) AS postos,
               round(avg(a.p), 2) AS preco_de, round(avg(b.p), 2) AS preco_ate,
               round(100 * (avg(b.p) / avg(a.p) - 1), 1) AS variacao_pct
        FROM m a JOIN m b USING (cnpj, produto)
        WHERE a.ano_mes = 202602 AND b.ano_mes IN (202604, 202611)
          AND a.produto IN ('GASOLINA', 'DIESEL S10', 'ETANOL')
        GROUP BY ALL ORDER BY ate, variacao_pct DESC""",
    "2. Posto com bandeira x bandeira branca, na mesma cidade, mes e produto": """
        WITH g AS (
            SELECT uf, municipio, ano_mes, produto,
                   avg(preco) FILTER (bandeira = 'BRANCA') AS branca,
                   avg(preco) FILTER (bandeira <> 'BRANCA') AS com_bandeira,
                   count(*) FILTER (bandeira = 'BRANCA') AS nb,
                   count(*) FILTER (bandeira <> 'BRANCA') AS nc
            FROM v GROUP BY ALL)
        SELECT produto, count(*) AS cidades_mes,
               round(sum((com_bandeira - branca) * (nb + nc)) / sum(nb + nc), 2) AS diferenca_rs,
               round(100 * sum((com_bandeira - branca) * (nb + nc)) / sum(branca * (nb + nc)), 1)
                   AS diferenca_pct
        FROM g WHERE nb >= 5 AND nc >= 5 GROUP BY ALL ORDER BY diferenca_rs DESC""",
    "3. Gasolina em nov/26: maior distancia de preco dentro da mesma cidade": """
        SELECT municipio, uf, count(DISTINCT cnpj) AS postos, min(preco) AS menor,
               median(preco) AS mediana, max(preco) AS maior
        FROM v WHERE ano_mes = 202611 AND produto = 'GASOLINA'
        GROUP BY ALL HAVING postos >= 20 ORDER BY maior - menor DESC LIMIT 3""",
    "SCD2: postos, trocas e postos com troca": """
        SELECT count(DISTINCT cnpj) AS postos, count(*) - count(DISTINCT cnpj) AS trocas,
               count(DISTINCT cnpj) FILTER (versao > 1) AS postos_com_troca FROM dim_posto""",
}
for titulo, sql in CONSULTAS.items():
    print(f"\n{titulo}\n{con.sql(sql).df().to_string(index=False)}")
