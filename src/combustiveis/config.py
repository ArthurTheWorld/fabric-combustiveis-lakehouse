"""Caminhos, contrato do CSV da ANP e regras de negocio."""

from dataclasses import dataclass

PAGINA_ANP = (
    "https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/"
    "serie-historica-de-precos-de-combustiveis"
)

# (nome no CSV, nome na tabela). O Delta nao aceita espacos em nomes de coluna
# sem column mapping; os valores nao sao alterados na Bronze.
COLUNAS_ANP = [
    ("Regiao - Sigla", "regiao"),
    ("Estado - Sigla", "uf"),
    ("Municipio", "municipio"),
    ("Revenda", "revenda"),
    ("CNPJ da Revenda", "cnpj"),
    ("Nome da Rua", "rua"),
    ("Numero Rua", "numero"),
    ("Complemento", "complemento"),
    ("Bairro", "bairro"),
    ("Cep", "cep"),
    ("Produto", "produto"),
    ("Data da Coleta", "data_coleta"),
    ("Valor de Venda", "valor_venda"),
    ("Valor de Compra", "valor_compra"),
    ("Unidade de Medida", "unidade"),
    ("Bandeira", "bandeira"),
]
CABECALHO_ANP = [origem for origem, _ in COLUNAS_ANP]

# Faixa plausivel por produto. Sao limites de sanidade escolhidos no projeto,
# nao limites oficiais: pegam erro de digitacao, nao preco caro.
FAIXAS_PRECO = {
    "GASOLINA": (3.0, 12.0),
    "GASOLINA ADITIVADA": (3.0, 13.0),
    "ETANOL": (2.0, 10.0),
    "DIESEL": (3.0, 12.0),
    "DIESEL S10": (3.0, 12.0),
    "GNV": (2.0, 10.0),
}
CATEGORIAS = {
    "GASOLINA": "Gasolina",
    "GASOLINA ADITIVADA": "Gasolina",
    "ETANOL": "Etanol",
    "DIESEL": "Diesel",
    "DIESEL S10": "Diesel",
    "GNV": "GNV",
}

# Salto isolado: o preco difere mais que isto da coleta anterior E da seguinte do
# mesmo posto e produto. Comparar com a mediana da cidade ou da UF marcaria como
# erro os postos que sao caros o ano todo.
SALTO_MAXIMO = 0.30
JANELA_VIZINHOS_DIAS = 60


@dataclass(frozen=True)
class Caminhos:
    """Onde ficam os arquivos e as tabelas.

    No Fabric, `arquivos_python` usa o ponto de montagem do lakehouse e
    `arquivos_spark` o caminho relativo. Localmente os dois sao iguais.
    """

    arquivos_python: str
    arquivos_spark: str
    tabelas: str

    @classmethod
    def fabric(cls) -> "Caminhos":
        return cls("/lakehouse/default/Files", "Files", "Tables")

    @classmethod
    def local(cls, raiz: str) -> "Caminhos":
        raiz = str(raiz).rstrip("/")
        return cls(f"{raiz}/Files", f"{raiz}/Files", f"{raiz}/Tables")

    @classmethod
    def resolver(cls, raiz: str = "") -> "Caminhos":
        return cls.local(raiz) if raiz else cls.fabric()

    @property
    def landing_python(self) -> str:
        return f"{self.arquivos_python}/landing"

    @property
    def landing_spark(self) -> str:
        return f"{self.arquivos_spark}/landing"

    def tabela(self, nome: str) -> str:
        """'silver.precos' vira '<tabelas>/silver/precos'."""
        esquema, tabela = nome.split(".")
        return f"{self.tabelas}/{esquema}/{tabela}"
