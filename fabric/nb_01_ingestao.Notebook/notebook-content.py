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

# # Ingestão
#
# Baixa os CSVs de preços da ANP para `Files/landing` e atualiza o manifesto.
# Com `fonte = "sintetico"`, gera dados inventados no mesmo formato.

# PARAMETERS CELL ********************

# Vazio no Fabric (usa o lakehouse padrao). Preenchido so na execucao local.
raiz_local = ""
fonte = "anp"
inicio = "2025-01"
fim = ""

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

from combustiveis.config import Caminhos

caminhos = Caminhos.resolver(raiz_local)

if fonte == "anp":
    from combustiveis.ingestao import ingerir_anp

    resultado = ingerir_anp(caminhos.landing_python, inicio, fim)
elif fonte == "sintetico":
    from combustiveis.sintetico import ingerir_sintetico

    resultado = ingerir_sintetico(caminhos.landing_python)
else:
    raise ValueError(f"fonte desconhecida: {fonte}")
print(resultado)

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
