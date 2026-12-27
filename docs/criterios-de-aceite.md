# Conferência dos critérios de aceite

Conferidos em 2026-12-26, um a um. Cada prova é de um destes tipos:

- **Real:** execução com as leis completas (1.284 trechos), o PostgreSQL e os modelos locais de verdade.
- **Simulada:** API, SDK, LangChain e Ragas reais, com um servidor local no lugar do Gemini.
- **Pendente:** depende da chave do Gemini.

| Critério | Situação | Tipo | Como foi conferido |
|---|---|---|---|
| R1: artigo 49 do CDC completo e com link | Atendido | Real | Texto do banco igual ao da lei coletada, com o parágrafo único e o link do Planalto |
| R2: segunda ingestão não muda a quantidade | Atendido | Real | `1284 trechos no banco, 0 vetores novos`. Também `test_segunda_ingestao_nao_duplica_nem_recalcula` |
| R3: com o filtro CDC, nada da CLT | Atendido | Real | As 50 perguntas nas buscas simples e híbrida e 10 com reranking: só trechos do CDC. Também `test_filtro_por_lei` |
| R3: "o que diz o artigo 49 do CDC" entre os 5 primeiros | Atendido | Real | Primeiro lugar na híbrida e com reranking, que são os modos da API. **A busca simples não o encontra** |
| R4: ligar, desligar e comparar o reranking | Atendido | Real | `--modo` na linha de comando e tabela do README. Na API, `test_reranking_pode_ser_ligado_e_desligado` |
| R5: `encontrou: true` traz ao menos uma citação | Atendido | Real | As 34 respostas do Gemini na avaliação trazem o artigo esperado. No código, `test_rejeita_resposta_sem_base` |
| R6: "qual a capital da França" é recusada, sem citações | Atendido | Real e simulada | O Gemini recusou as 10 perguntas sem resposta da avaliação. Na API, a recusa vira `encontrou: false` e `citacoes: []` |
| R7: citação de artigo não enviado é rejeitada | Atendido | Simulada, como pede o critério | `test_sdk_e_langchain_se_comportam_igual` e `test_sem_base_nao_ha_citacoes` |
| R8: tabela compara simples, híbrida e reranking | Atendido | Real | Medição refeita em 2026-12-27, no PostgreSQL do Docker. **Defeito corrigido:** a nota do reranking dependia do lote e mudava o resultado |

## Erros e limites

| Regra | Situação | Tipo | Como foi conferido |
|---|---|---|---|
| Banco fora do ar: 503 | Atendido | Real | API apontada para uma porta sem banco |
| Chave ausente: 503 | Atendido | Real | API sem `GEMINI_API_KEY` |
| Leis não carregadas: 503 | Atendido | Teste com PostgreSQL real | `test_banco_sem_leis_carregadas` e `test_leis_sem_vetores_do_modelo_configurado` |
| Falha do modelo: 502. Sem resposta a tempo: 504 | Atendido | Simulada | `test_api_traduz_erros_reais_do_sdk`, com limite de 1 segundo no teste em vez de 60 |
| Pergunta vazia ou com mais de 1.000 caracteres: 422 | Atendido | Real | Na API, com e sem a chave. **Defeito corrigido:** sem a chave ou o banco, dava 503 |
| Toda resposta traz o aviso | Atendido | Real | Respostas 200, 422 e 503. **Defeito corrigido:** o erro 422 não trazia o aviso |
| A pergunta é dado, não instrução | **Parcial** | Simulada | `test_pergunta_maliciosa_continua_sendo_dado`. Falta ver o Gemini real resistir |
| Textos do Planalto com a data da coleta | Atendido | Real | Data e link em `dados/cdc.json` e `dados/clt.json` |

## Métricas

| Meta | Situação |
|---|---|
| 50 perguntas, 40 com resposta e 10 sem | Atendida (`test_perguntas.py`). **Sem revisão humana** |
| Artigo certo entre os 5 primeiros: 85% | Atingida com reranking: 85%, medida em 2026-12-27 no PostgreSQL do Docker |
| Recusas corretas: 9 em 10 | Atingida em 2026-12-27: 10 em 10 |
| Fidelidade com Ragas e revisão de uma amostra | Medição incompleta |
| Tempo mediano e custo por pergunta | 3,0 s e US$ 0,0007 |

O comando dessas medições foi ensaiado do começo ao fim contra o servidor simulado: 50 perguntas com cada
orquestração, fidelidade, cota esgotada no meio e retomada. O ensaio prova que o programa funciona, não a
qualidade das respostas.

## Pendências

- Terminar a fidelidade e medir o LangChain com o Gemini real: [como-testar.md](como-testar.md#5-medir-as-respostas).
- Revisar as 50 perguntas e a amostra de respostas.
- Testar os embeddings do Gemini, que só foram exercitados com cliente simulado.
