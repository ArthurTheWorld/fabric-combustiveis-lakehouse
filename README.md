# Lakehouse de preços de combustíveis (ANP) para Microsoft Fabric

> **Projetado para o Microsoft Fabric e validado localmente com PySpark e Delta. Ainda não executado em um workspace do Fabric.**

Pipeline de dados com os preços de combustíveis dos [dados abertos da ANP](https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/serie-historica-de-precos-de-combustiveis): ingestão, camadas Bronze, Silver e Gold em Delta, histórico de bandeira com SCD tipo 2, testes de qualidade, modelo semântico em Direct Lake e um dashboard local.

## Arquitetura

```mermaid
flowchart LR
    ANP[CSVs da ANP] --> I[nb_01_ingestao]
    SIN[Dados sintéticos] -.-> I
    subgraph Fabric["Data Pipeline pl_combustiveis"]
        I --> L[(Files/landing)]
        L --> B[(Bronze<br/>como veio)]
        B --> S[(Silver<br/>tipos, ROW_NUMBER, MERGE)]
        S --> Q[(Quarentena)]
        S --> G[(Gold<br/>Star Schema, SCD2)]
        G --> T[nb_05_testes]
    end
    G --> SM[Modelo semântico<br/>Direct Lake]
    G --> D[Streamlit local]
    T --> R[Relatório de qualidade]
```

**Granularidade da `fato_preco`:** um preço de venda por posto (CNPJ), produto e data de coleta.

```mermaid
erDiagram
    dim_data ||--o{ fato_preco : sk_data
    dim_produto ||--o{ fato_preco : sk_produto
    dim_municipio ||--o{ fato_preco : sk_municipio
    dim_posto ||--o{ fato_preco : sk_posto
    dim_posto {
        bigint sk_posto PK
        string cnpj
        string bandeira
        date valido_de
        date valido_ate
        boolean atual
    }
```

## O que foi testado e o que só foi definido

| Parte | Situação |
|---|---|
| Ingestão, Bronze, Silver, Gold e SCD2 | Executado localmente com dados reais e coberto por testes |
| Carga repetida sem duplicar | Testado: `tests/test_idempotencia.py` |
| Notebooks do Fabric | Executados localmente, na ordem do pipeline. Não abertos no Fabric |
| Dashboard Streamlit | Executado localmente com dados reais |
| Data Pipeline | Só definido. A ordem e os parâmetros são lidos na execução local; o JSON não foi importado |
| Modelo semântico, Direct Lake e medidas DAX | Só definido. Os testes conferem nomes e tipos das colunas; nenhuma medida foi executada |
| Lakehouse, Environment e `parameter.yml` | Só definido |

## Como rodar

**Windows, sem Docker.** Requer o [uv](https://docs.astral.sh/uv). Java e Python ficam dentro do projeto; nada é instalado no sistema.

```powershell
powershell -ExecutionPolicy Bypass -File scripts\preparar_windows.ps1
$env:PYTHONPATH = "src"
.venv\Scripts\python.exe -m pytest
.venv\Scripts\python.exe -m combustiveis.local --fonte sintetico --raiz data/sintetico
.venv\Scripts\python.exe -m combustiveis.local --fonte anp --raiz data/anp --inicio 2025-01
.venv\Scripts\streamlit.exe run dashboard/app.py
```

**Docker.**

```bash
docker compose build app
docker compose run --rm app pytest
docker compose run --rm app python -m combustiveis.local --fonte anp --raiz data/anp
docker compose up dashboard   # http://localhost:8501
```

O relatório de qualidade sai em `<raiz>/Files/relatorios/qualidade.md`. A pasta `data/` não vai para o Git.

### Levar para o Fabric

1. Conecte um workspace com capacidade do Fabric à pasta `fabric/` deste repositório.
2. Publique o `env_combustiveis`: a sincronização do Git só o deixa em rascunho.
3. Em `sm_combustiveis/definition/expressions.tmdl`, troque os dois IDs de exemplo pelos do workspace e do lakehouse. Com o `fabric-cicd`, o `parameter.yml` faz a troca.
4. Execute o `pl_combustiveis` antes de abrir o modelo semântico, para as tabelas existirem.

Pontos a conferir na primeira execução: acesso de saída ao site da ANP, caminhos relativos `Files/` e `Tables/` no lakehouse com schemas, e o nome do campo de parâmetros da atividade de notebook (segui `parameters`, da [referência da API](https://learn.microsoft.com/rest/api/fabric/articles/item-management/definitions/datapipeline-definition); há exemplo da própria Microsoft com `notebookParameters`).

## Decisões técnicas

- **Versões iguais às do [Fabric Runtime 2.0](https://learn.microsoft.com/fabric/data-engineering/runtime-2-0)**: Spark 4.1, Delta 4.2, Java 21 e Python 3.13. O 1.3 está em fim de suporte.
- **Lógica em um pacote Python, notebooks finos.** O mesmo código roda nos testes e no Fabric, onde chega como wheel pelo Environment.
- **Links lidos da página da ANP.** Os nomes dos arquivos não seguem um padrão, então a URL nunca é montada.
- **Bronze controlada por SHA-256.** Arquivo já carregado é ignorado; se a ANP republicar com outro conteúdo, ele entra de novo.
- **CNPJ só com dígitos.** A ANP publica com pontuação em um semestre e sem em outro.
- **Semestral vence o mensal** quando os dois trazem a mesma coleta. Se os preços forem diferentes, a linha fica marcada como divergente.
- **SCD2 recalculado a partir da Silver.** Dado atrasado corrige a vigência. A ANP não informa a data da troca, então `valido_de` é a primeira coleta com a bandeira nova.
- **Chaves substitutas por hash**, para a mesma entrada gerar sempre a mesma chave.
- **Suspeito é salto isolado no histórico do próprio posto**, não distância da mediana da região. O preço continua na fato, marcado, e fica fora das médias. Suspeito não quer dizer errado: um posto que alterna entre dois preços também é marcado.
- **Direct Lake on OneLake**, sem retorno para DirectQuery. Por isso não há coluna calculada: tudo é resolvido na Gold.

## Limites

- As médias são simples, sobre os preços coletados. Não são a média ponderada oficial da ANP.
- A ANP pesquisa uma amostra de postos e cidades, e essa amostra muda com o tempo.
- Mudança de nome da distribuidora também aparece como troca de bandeira.
- GLP fica fora: tem outra unidade e outro arquivo.

## Estrutura

```
src/combustiveis/   lógica: ingestão, Bronze, Silver, Gold e qualidade
fabric/             itens do Fabric no formato do Git
dashboard/          Streamlit
tests/              pytest
scripts/            preparo do ambiente, wheel e números dos textos
docs/               perguntas de entrevista e números para o LinkedIn
```

Autor: Luiz Arthur ([ArthurTheWorld](https://github.com/ArthurTheWorld)). Dados: ANP.
