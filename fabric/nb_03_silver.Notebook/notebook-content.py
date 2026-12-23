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

# # Silver
#
# Tipos corrigidos, deduplicação com `ROW_NUMBER` e `MERGE` por posto, produto e data.
# Linha sem chave vai para `silver.quarentena`; preço suspeito fica marcado.

# PARAMETERS CELL ********************

# Vazio no Fabric (usa o lakehouse padrao). Preenchido so na execucao local.
raiz_local = ""

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

from combustiveis import silver
from combustiveis.config import Caminhos

caminhos = Caminhos.resolver(raiz_local)

print(silver.processar(spark, caminhos))

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
