# Guia de entrevista

## O projeto em 1 minuto

**Português**

> Construí um lakehouse com os preços de combustíveis dos dados abertos da ANP, projetado para o Microsoft Fabric. Um pipeline baixa os CSVs, guarda o dado como veio na Bronze, corrige tipos e remove repetições na Silver e monta um Star Schema na Gold, com o histórico de bandeira de cada posto em SCD tipo 2. A carga é incremental e idempotente: tenho um teste que roda tudo duas vezes e prova que nenhuma linha muda. Preço suspeito não é corrigido em silêncio: fica marcado e aparece em um relatório. Eu ainda não rodei em um workspace do Fabric. Validei localmente, com as mesmas versões de Spark e Delta do runtime atual, e os itens estão no formato de Git do Fabric. O pipeline e o modelo em Direct Lake estão definidos, mas não executados.

**English**

> I built a lakehouse with Brazil's open fuel price data, designed for Microsoft Fabric. A pipeline downloads the CSV files, keeps the raw data in Bronze, fixes types and removes duplicates in Silver, and builds a star schema in Gold, tracking each station's brand history as a type 2 slowly changing dimension. The load is incremental and idempotent: one test runs everything twice and proves that no row changes. Suspicious prices are never silently fixed. They are flagged and listed in a report. I haven't run it in a Fabric workspace yet. I validated it locally with the same Spark and Delta versions as the current runtime, and the items follow Fabric's Git format. The pipeline and the Direct Lake model are defined but not executed.

## Por que Lakehouse e não Warehouse

- A origem são arquivos CSV e a transformação é em PySpark. O Lakehouse guarda arquivos e tabelas Delta no mesmo lugar.
- A lógica em Python roda fora do Fabric, então consigo testar com pytest e CI.
- O Warehouse faria mais sentido se a equipe trabalhasse em T-SQL, com procedures e transações entre várias tabelas.
- **O que perco:** no Lakehouse, cada MERGE é atômico em uma tabela só. Se a Gold falhar no meio, as dimensões podem estar novas e a fato antiga até a próxima execução. A solução aqui é reexecutar, porque a carga é idempotente.

## Por que Direct Lake

- Lê as tabelas Delta do OneLake sem copiar os dados como no Import, e usa o mesmo motor (VertiPaq). A atualização do modelo lê só metadados.
- Escolhi a variante **on OneLake**, que não cai para DirectQuery. Se algo sair do limite, dá erro em vez de ficar lento sem aviso.
- **Limitações que mudaram o desenho:** o lado "um" do relacionamento precisa ser único, os tipos das chaves precisam ser iguais e tipos complexos não são aceitos. Por isso há teste de unicidade nas dimensões, teste de tipos no modelo, e os motivos de suspeita são texto, não array.
- **Honestidade:** para este volume, Import também atenderia. Direct Lake exige capacidade do Fabric e compensa mais com dado grande ou atualização frequente.

Fonte: [visão geral do Direct Lake](https://learn.microsoft.com/fabric/fundamentals/direct-lake-overview).

## Fabric x Databricks

| Tema | Fabric | Databricks |
|---|---|---|
| Modelo | SaaS, com capacidade compartilhada entre as cargas | PaaS na nuvem escolhida, com controle fino de cluster |
| Armazenamento | OneLake, em Delta | Storage da sua nuvem, em Delta |
| BI | Power BI integrado, com Direct Lake | Dashboards próprios ou Power BI conectado |
| Governança | Workspaces e Purview | Unity Catalog |
| Bom encaixe | Empresa já em Microsoft 365 e Power BI | Engenharia e ML pesados, várias nuvens |

O PySpark e o Delta deste projeto mudariam pouco entre os dois. Mudariam a orquestração, a governança e a camada semântica.

**Se perguntarem da minha experiência com Fabric:** "Conheço por este projeto e pela documentação. Não usei em produção. Uso Azure em produção, e Spark e Delta são a mesma base."

## Como garanti a idempotência

1. **Ingestão:** arquivo com o mesmo conteúdo não é regravado.
2. **Bronze:** compara nome e SHA-256 com o que já foi carregado. Todos os arquivos novos entram em um commit.
3. **Silver:** MERGE por CNPJ, produto e data, que só atualiza se algo mudou. O controle de arquivos processados é gravado por último: se cair antes, reprocessa e o MERGE não duplica.
4. **Quarentena:** `replaceWhere` troca apenas os arquivos do lote.
5. **Gold:** chaves por hash e MERGE só das diferenças.

**Prova:** `tests/test_idempotencia.py` roda a carga duas vezes, exige zero linhas inseridas ou alteradas e compara o conteúdo de todas as tabelas. Outro teste apaga o controle, para simular uma queda depois do MERGE.

## Como fiz a deduplicação

- A repetição real vem do mesmo mês publicado no arquivo mensal e no semestral.
- `ROW_NUMBER` por CNPJ, produto e data, ordenando por prioridade da fonte (semestral primeiro), carga mais recente e critérios de desempate fixos.
- Se a mesma chave vier com preços diferentes, uma linha vence, mas fica marcada como divergente.
- **Armadilha:** sem normalizar o CNPJ, o mesmo posto viraria dois, porque a ANP muda a pontuação entre arquivos.

## Como fiz o SCD tipo 2

- `LAG` encontra a data em que a bandeira muda e `LEAD` fecha a versão anterior no dia antes.
- Cada versão tem `valido_de`, `valido_ate`, `versao` e `atual`. A fato aponta para a versão vigente no dia da coleta.
- Endereço e razão social são tipo 1.
- Recalculo o histórico a partir da Silver e aplico só a diferença com MERGE. Assim, um dado atrasado corrige a vigência, o que o padrão "fecha a atual e insere a nova" não faz.
- **Limite:** a data da troca é a da primeira coleta com a bandeira nova, não a real.

## Um erro meu que os dados mostraram

Minha primeira regra marcava como suspeito o preço distante da mediana da UF. Com dados reais, ela marcou postos que são caros o ano todo, e tirá-los enviesaria a média. Troquei por salto isolado: o preço difere muito da coleta anterior **e** da seguinte do mesmo posto. Ainda assim, suspeito não quer dizer errado: parte dos casos é de poucos postos que alternam entre dois preços ao longo das semanas. Pode ser promoção ou erro de coleta, e o dado sozinho não responde. Por isso a regra marca e não corrige.

## O que eu faria diferente em produção

- Rodar no Fabric com workspaces separados de desenvolvimento, teste e produção, e publicação automática.
- Recalcular na Gold só os postos afetados. Hoje ela lê a Silver inteira, o que é simples e basta para este volume.
- Alertas de falha, de atraso da ANP e de queda no número de coletas por UF.
- Regras de faixa de preço em tabela de configuração, combinadas com a área de negócio.
- Código do IBGE no município, para cruzar com outras bases.
- Manutenção das tabelas (OPTIMIZE e VACUUM) agendada, respeitando os limites do Direct Lake.
