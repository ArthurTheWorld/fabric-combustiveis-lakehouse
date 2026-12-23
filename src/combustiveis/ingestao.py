"""Ingestao: descobre, baixa e valida os CSVs publicados pela ANP.

So usa a biblioteca padrao, para nao exigir pacote extra no Fabric.
"""

import csv
import hashlib
import html
import io
import json
import os
import re
import time
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import urljoin, urlparse

from .config import CABECALHO_ANP, PAGINA_ANP

MANIFESTO = "_manifesto.json"
AGENTE = "Mozilla/5.0 (compatible; dados-abertos-anp)"


@dataclass(frozen=True)
class Fonte:
    nome: str  # nome padronizado na landing
    url: str
    inicio: str  # AAAA-MM
    fim: str


def descobrir(pagina_html: str) -> list[Fonte]:
    """Extrai da pagina os arquivos de combustiveis automotivos.

    Os nomes publicados nao seguem um padrao unico (ha arquivo sem extensao e
    com erro de digitacao), entao o link e lido da pagina, nunca montado.
    """
    fontes: dict[str, Fonte] = {}
    for href in re.findall(r'href="([^"]+)"', pagina_html):
        url = urljoin(PAGINA_ANP, html.unescape(href))
        caminho = urlparse(url).path
        semestral = re.search(r"/shpc/dsas/ca/ca-(\d{4})-0([12])\.(?:csv|zip)$", caminho)
        mensal = re.search(r"/shpc/dsan/(\d{4})/([^/]+)$", caminho)
        if semestral:
            ano, semestre = semestral.groups()
            meses = ("01", "06") if semestre == "1" else ("07", "12")
            nome = f"ca-{ano}-0{semestre}.csv"
            fonte = Fonte(nome, url, f"{ano}-{meses[0]}", f"{ano}-{meses[1]}")
        elif mensal:
            ano, arquivo = mensal.groups()
            grupo = re.search(r"diesel-gnv|gasolina-etanol", arquivo)
            mes = re.search(r"(?<!\d)(0[1-9]|1[0-2])(?!\d)", arquivo)
            if not grupo or not mes:
                continue
            ano_mes = f"{ano}-{mes.group(1)}"
            nome = f"mensal-{ano_mes}-{grupo.group(0)}.csv"
            fonte = Fonte(nome, url, ano_mes, ano_mes)
        else:
            continue
        fontes.setdefault(fonte.nome, fonte)
    return sorted(fontes.values(), key=lambda f: f.nome)


def selecionar(fontes: list[Fonte], inicio: str, fim: str = "") -> list[Fonte]:
    """Escolhe os semestrais e completa com os mensais mais recentes.

    O ultimo mes coberto por um semestral tambem e baixado no arquivo mensal:
    essa sobreposicao de um mes pega correcoes publicadas so em um dos dois, e
    a Silver remove as repeticoes.
    """
    limite = fim or "9999-12"
    semestrais = [
        f for f in fontes if f.nome.startswith("ca-") and f.fim >= inicio and f.inicio <= limite
    ]
    corte = max((f.fim for f in semestrais), default=inicio)
    mensais = [
        f
        for f in fontes
        if f.nome.startswith("mensal-") and max(corte, inicio) <= f.inicio <= limite
    ]
    return semestrais + mensais


def validar_csv(conteudo: bytes, nome: str) -> int:
    """Confere codificacao e cabecalho. Devolve o numero de linhas de dados."""
    try:
        texto = conteudo.decode("utf-8-sig")
    except UnicodeDecodeError as erro:
        raise ValueError(f"{nome}: esperado UTF-8 ({erro})") from erro
    leitor = csv.reader(io.StringIO(texto), delimiter=";")
    cabecalho = next(leitor, [])
    if cabecalho != CABECALHO_ANP:
        raise ValueError(f"{nome}: cabecalho diferente do contrato: {cabecalho}")
    return sum(1 for _ in leitor)


def extrair_csv(conteudo: bytes, nome: str) -> bytes:
    if not conteudo.startswith(b"PK\x03\x04"):
        return conteudo
    with zipfile.ZipFile(io.BytesIO(conteudo)) as pacote:
        csvs = [m for m in pacote.namelist() if m.lower().endswith(".csv")]
        if len(csvs) != 1:
            raise ValueError(f"{nome}: esperado 1 CSV no ZIP, vieram {len(csvs)}")
        return pacote.read(csvs[0])


def _baixar(url: str, modificado: str = "", tentativas: int = 4):
    """Devolve (conteudo, last_modified). Conteudo None quer dizer sem mudanca."""
    cabecalhos = {"User-Agent": AGENTE}
    if modificado:
        cabecalhos["If-Modified-Since"] = modificado
    for tentativa in range(1, tentativas + 1):
        try:
            pedido = urllib.request.Request(url, headers=cabecalhos)
            with urllib.request.urlopen(pedido, timeout=120) as resposta:
                return resposta.read(), resposta.headers.get("Last-Modified", "")
        except urllib.error.HTTPError as erro:
            if erro.code == 304:
                return None, modificado
            if erro.code < 500 and erro.code != 429:
                raise
            falha = erro
        except (urllib.error.URLError, TimeoutError, ConnectionError) as erro:
            falha = erro
        if tentativa < tentativas:
            time.sleep(2**tentativa)
    raise RuntimeError(f"Falha ao baixar {url}: {falha}")


def ler_manifesto(landing: str) -> dict:
    caminho = os.path.join(landing, MANIFESTO)
    if not os.path.exists(caminho):
        return {}
    with open(caminho, encoding="utf-8") as arquivo:
        return json.load(arquivo)


def gravar_arquivo(landing: str, nome: str, conteudo: bytes, url: str, modificado: str = "") -> bool:
    """Valida e grava o CSV e o manifesto. Devolve False se o conteudo e igual ao atual."""
    linhas = validar_csv(conteudo, nome)
    os.makedirs(landing, exist_ok=True)
    manifesto = ler_manifesto(landing)
    sha = hashlib.sha256(conteudo).hexdigest()
    destino = os.path.join(landing, nome)
    igual = manifesto.get(nome, {}).get("sha256") == sha and os.path.exists(destino)
    if not igual:
        with open(destino, "wb") as arquivo:
            arquivo.write(conteudo)
    manifesto[nome] = {
        "url": url,
        "sha256": sha,
        "linhas": linhas,
        "bytes": len(conteudo),
        "last_modified": modificado,
        "baixado_em": (
            manifesto[nome]["baixado_em"]
            if igual
            else datetime.now(timezone.utc).isoformat(timespec="seconds")
        ),
    }
    with open(os.path.join(landing, MANIFESTO), "w", encoding="utf-8") as arquivo:
        json.dump(manifesto, arquivo, ensure_ascii=False, indent=2, sort_keys=True)
    return not igual


def ingerir_anp(landing: str, inicio: str, fim: str = "") -> dict:
    pagina, _ = _baixar(PAGINA_ANP)
    fontes = selecionar(descobrir(pagina.decode("utf-8", errors="replace")), inicio, fim)
    if not fontes:
        raise RuntimeError("Nenhum arquivo da ANP encontrado para o periodo.")
    manifesto = ler_manifesto(landing)
    novos = 0
    for fonte in fontes:
        existe = os.path.exists(os.path.join(landing, fonte.nome))
        modificado = manifesto.get(fonte.nome, {}).get("last_modified", "") if existe else ""
        conteudo, modificado = _baixar(fonte.url, modificado)
        if conteudo is None:
            print(f"sem mudanca  {fonte.nome}")
            continue
        novo = gravar_arquivo(
            landing, fonte.nome, extrair_csv(conteudo, fonte.nome), fonte.url, modificado
        )
        novos += novo
        print(f"{'baixado' if novo else 'sem mudanca':<12} {fonte.nome}")
    return {"arquivos": len(fontes), "novos": novos}
