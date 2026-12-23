"""Gera CSVs no formato da ANP, com os mesmos defeitos vistos nos arquivos reais.

Os dados sao inventados e servem so para teste. Os defeitos reproduzidos sao:
CNPJ com e sem pontuacao, linhas vazias, "m³" e "m3", o mesmo registro em dois
arquivos, troca de bandeira e preco fora da faixa.
"""

import csv
import io
import random
from datetime import date, timedelta

from .config import CABECALHO_ANP, FAIXAS_PRECO
from .ingestao import gravar_arquivo

MUNICIPIOS = [
    ("CO", "DF", "BRASILIA"),
    ("CO", "GO", "GOIANIA"),
    ("SE", "SP", "SAO PAULO"),
    ("SE", "RJ", "RIO DE JANEIRO"),
    ("NE", "BA", "SALVADOR"),
    ("N", "AM", "MANAUS"),
]
BANDEIRAS = ["BRANCA", "VIBRA", "IPIRANGA", "RAIZEN"]
PRECO_BASE = {
    "GASOLINA": 6.20,
    "GASOLINA ADITIVADA": 6.40,
    "ETANOL": 4.40,
    "DIESEL": 6.10,
    "DIESEL S10": 6.20,
    "GNV": 4.60,
}
assert PRECO_BASE.keys() == FAIXAS_PRECO.keys()

LINHAS_VAZIAS = 7
PRECO_ABSURDO = 62.9


def _cnpj(numero: int, pontuado: bool) -> str:
    digitos = f"{numero:08d}000199"
    if not pontuado:
        return digitos
    d = digitos
    return f" {d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}"


def _csv(linhas: list[list[str]]) -> bytes:
    saida = io.StringIO()
    escritor = csv.writer(saida, delimiter=";", lineterminator="\r\n")
    escritor.writerow(CABECALHO_ANP)
    escritor.writerows(linhas)
    return b"\xef\xbb\xbf" + saida.getvalue().encode("utf-8")


def gerar(postos: int = 60, semente: int = 42) -> tuple[dict[str, bytes], dict]:
    """Devolve ({arquivo: conteudo}, gabarito) para 2025-01 a 2025-07."""
    sorteio = random.Random(semente)
    cadastro = []
    for i in range(postos):
        regiao, uf, municipio = MUNICIPIOS[i % len(MUNICIPIOS)]
        cadastro.append(
            {
                "numero": i + 1,
                "local": (regiao, uf, municipio),
                "bandeira": sorteio.choice(BANDEIRAS),
                "ajuste": sorteio.uniform(-0.15, 0.15),
                "produtos": [p for p in PRECO_BASE if p != "GNV" or i % 4 == 0],
            }
        )
    trocas = {1: date(2025, 4, 1), 2: date(2025, 7, 1)}  # posto -> 1a semana da nova bandeira
    for numero in trocas:
        cadastro[numero - 1]["bandeira"] = "BRANCA"

    semanas = [date(2025, 1, 7) + timedelta(weeks=n) for n in range(30)]
    registros = {}
    for indice, dia in enumerate(semanas):
        for posto in cadastro:
            numero = posto["numero"]
            trocou = numero in trocas and dia >= trocas[numero]
            for produto in posto["produtos"]:
                preco = PRECO_BASE[produto] * (1 + 0.002 * indice) + posto["ajuste"]
                registros[(numero, produto, dia)] = [
                    f"{preco:.2f}",
                    "VIBRA" if trocou else posto["bandeira"],
                ]
    chave_absurda = (3, "GASOLINA", semanas[5])
    registros[chave_absurda][0] = f"{PRECO_ABSURDO:.2f}"

    def linha(chave, pontuado, metro):
        numero, produto, dia = chave
        preco, bandeira = registros[chave]
        regiao, uf, municipio = cadastro[numero - 1]["local"]
        return [
            regiao, uf, municipio, f"POSTO SINTETICO {numero} LTDA", _cnpj(numero, pontuado),
            "RUA DE TESTE", str(numero), "", "CENTRO", "70000-000", produto,
            dia.strftime("%d/%m/%Y"), preco.replace(".", ","), "",
            metro if produto == "GNV" else "R$ / litro", bandeira,
        ]

    semestre = [k for k in registros if k[2] <= date(2025, 6, 30)]
    julho = [k for k in registros if k[2] >= date(2025, 7, 1)]
    junho = [k for k in semestre if k[2] >= date(2025, 6, 1)]
    otto = ("GASOLINA", "GASOLINA ADITIVADA", "ETANOL")
    arquivos = {
        "ca-2025-01.csv": _csv(
            [linha(k, True, "R$ / m³") for k in semestre] + [[""] * 16] * LINHAS_VAZIAS
        ),
        "mensal-2025-06-gasolina-etanol.csv": _csv(
            [linha(k, True, "R$ / m3") for k in junho if k[1] in otto]
        ),
        "mensal-2025-07-gasolina-etanol.csv": _csv(
            [linha(k, False, "R$ / m3") for k in julho if k[1] in otto]
        ),
        "mensal-2025-07-diesel-gnv.csv": _csv(
            [linha(k, False, "R$ / m3") for k in julho if k[1] not in otto]
        ),
    }
    gabarito = {
        "postos": postos,
        "registros_unicos": len(registros),
        "linhas_vazias": LINHAS_VAZIAS,
        "repetidos": sum(1 for k in junho if k[1] in otto),
        "trocas_bandeira": len(trocas),
        "fora_da_faixa": 1,
    }
    gabarito["linhas_brutas"] = (
        gabarito["registros_unicos"] + gabarito["linhas_vazias"] + gabarito["repetidos"]
    )
    return arquivos, gabarito


def ingerir_sintetico(landing: str, postos: int = 60, semente: int = 42) -> dict:
    arquivos, _ = gerar(postos, semente)
    novos = sum(gravar_arquivo(landing, n, c, "sintetico") for n, c in arquivos.items())
    return {"arquivos": len(arquivos), "novos": novos}
