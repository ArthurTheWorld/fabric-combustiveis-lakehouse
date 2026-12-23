# Post para o LinkedIn

Números gerados por `scripts/achados.py` e pelo relatório de qualidade, com dados da ANP de janeiro de 2025 a novembro de 2026. A comparação entre as duas regras de preço suspeito veio de uma análise avulsa, que não está no repositório.

## Texto do post

Entre fevereiro e abril de 2026, o diesel S10 subiu 21% nos mesmos postos. A gasolina, 7%.

Cheguei nesse número montando um lakehouse com os dados abertos da ANP, projetado para o Microsoft Fabric. São 1,68 milhão de linhas brutas e 1,6 milhão de preços depois da limpeza.

Outras duas coisas que os dados mostraram:

O posto de bandeira branca cobra menos que o de marca na mesma cidade e no mesmo mês. Em média, R$ 0,15 a menos na gasolina e R$ 0,17 no etanol.

E, em novembro de 2026, a gasolina na cidade de São Paulo ia de R$ 5,49 a R$ 8,97.

Mas confesso que o que mais me ensinou foram os problemas:

O CNPJ vem com pontuação em um semestre e sem em outro. Sem tratar isso, cada posto viraria dois.

Um dos arquivos traz 9.114 linhas vazias.

E a minha primeira regra de preço suspeito estava errada. Ela marcou 5.256 preços, e a maior parte vinha de postos que quase sempre fogem da média do estado. Não era erro, era o preço deles. Troquei por outra pergunta: esse preço destoa do histórico do próprio posto? Sobraram 162. E nem esses são erro com certeza: alguns postos alternam entre dois preços ao longo das semanas. Por isso marco, mas não corrijo.

Ainda não rodei em um workspace do Fabric. Validei localmente com PySpark e Delta, nas mesmas versões do runtime atual. O pipeline e o modelo em Direct Lake estão definidos, mas não executados.

Como você separa um preço errado de um preço só muito alto?

#EngenhariaDeDados #MicrosoftFabric #PySpark #DeltaLake #DadosAbertos

## Primeiro comentário

Código: https://github.com/ArthurTheWorld/fabric-combustiveis-lakehouse
Dados da ANP: https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/serie-historica-de-precos-de-combustiveis

## Números de apoio

| Número | Valor | Origem |
|---|---|---|
| Linhas brutas | 1.683.797 | Bronze, 15 arquivos |
| Preços únicos | 1.596.808 | `fato_preco` |
| Repetidas entre mensal e semestral | 77.875 | Silver |
| Linhas vazias em quarentena | 9.114 | `ca-2025-01.csv` |
| Diesel S10, fev/26 a abr/26 | +21,4% (R$ 6,15 para R$ 7,46) | 3.606 postos presentes nos dois meses |
| Gasolina, fev/26 a abr/26 | +7,2% (R$ 6,31 para R$ 6,76) | 5.190 postos presentes nos dois meses |
| Com bandeira x branca, gasolina | +R$ 0,15 (2,4%) | mesma cidade, mês e produto |
| Com bandeira x branca, etanol | +R$ 0,17 (4,0%) | mesma cidade, mês e produto |
| Gasolina em São Paulo, nov/26 | R$ 5,49 a R$ 8,97 | 307 postos |
| Postos que trocaram de bandeira | 751 de 10.095 | SCD tipo 2 |
| Regra antiga de suspeita | 5.256 marcados | 4.529 em pares posto/produto marcados em pelo menos metade das coletas |
| Regra atual | 162 marcados | 52 ocorrências únicas; 110 em 19 pares posto/produto que se repetem |

## Cuidados se perguntarem

- As médias são simples, sobre a amostra da ANP. Não são o número oficial.
- Os dados mostram a alta do diesel, não a causa. Não atribuir motivo sem fonte.
- Bandeira branca mais barata é uma diferença média, não prova de causa.
- Parte das trocas de bandeira pode ser só mudança de nome da distribuidora (por exemplo, TotalEnergies para Nexta).
