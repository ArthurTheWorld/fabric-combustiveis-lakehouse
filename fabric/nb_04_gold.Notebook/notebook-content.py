# Fabric notebook source

# METADATA ********************

# META {
# META   "kernel_info": {
# META     "name": "synapse_pyspark"
# META   },
# META   "dependencies": {
# META     "lakehouse": {
# META       "default_lakehouse": "12b8172f-0d88-5bcd-8b58-c87c3f5caa1d",
# META       "default_lakehouse_name": "lh_combustiveis",
# META       "default_lakehouse_workspace_id": "00000000-0000-0000-0000-000000000000",
# META       "known_lakehouses": [
# META         {
# META           "id": "12b8172f-0d88-5bcd-8b58-c87c3f5caa1d"
# META         }
# META       ]
# META     },
# META     "environment": {
# META       "environmentId": "9672c143-fb37-5946-bfa2-e5bb8347d2b8",
# META       "workspaceId": "00000000-0000-0000-0000-000000000000"
# META     }
# META   }
# META }

# MARKDOWN ********************

# # Gold
#
# Granularidade de `fato_preco`: um preço por posto, produto e data de coleta.
# `dim_posto` guarda o histórico de bandeira (SCD tipo 2).

# PARAMETERS CELL ********************

# Vazio no Fabric (usa o lakehouse padrao). Preenchido so na execucao local.
raiz_local = ""

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

from combustiveis import gold
from combustiveis.config import Caminhos

caminhos = Caminhos.resolver(raiz_local)

for tabela, metricas in gold.construir(spark, caminhos).items():
    print(tabela, metricas)

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
