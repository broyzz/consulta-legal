# Spec: Consulta Legal

Situação: aprovada para desenvolvimento. Os números são metas, não resultados.

## Problema
Achar uma regra em leis longas é demorado, e um chatbot comum inventa artigos que não existem.

## Objetivo
Responder perguntas sobre leis brasileiras citando o artigo usado e admitindo quando não há base para responder.

## Fora do escopo
- Aconselhamento jurídico ou análise de casos pessoais
- Jurisprudência e leis além das escolhidas
- Conversa com memória, login e interface elaborada
- Envio de documentos pelo usuário

## Requisitos
- **R1. Ingestão:** carregar o Código de Defesa do Consumidor e a CLT, divididos por artigo, com lei, número e link oficial.
- **R2. Repetição segura:** rodar a ingestão de novo sem duplicar trechos.
- **R3. Busca:** combinar busca por sentido e por palavra, com filtro opcional por lei.
- **R4. Reranking:** reordenar os resultados antes de enviá-los ao modelo.
- **R5. Resposta:** responder usando só os trechos encontrados e citar cada um.
- **R6. Recusa:** responder "não encontrei" quando faltar base.
- **R7. Conferência:** recusar citações que não estejam entre os trechos enviados.
- **R8. Avaliação:** medir cada versão da busca com o mesmo conjunto de perguntas.

## Interface
Porta 8002. PostgreSQL na porta 5442.
- `POST /perguntas` com `{"pergunta": "...", "lei": "CDC"}`. A lei é opcional.
- Resposta:

```json
{
  "encontrou": true,
  "resposta": "...",
  "citacoes": [{"trecho_id": "cdc-art-49", "lei": "CDC", "artigo": "49", "link": "..."}],
  "trechos": [{"id": "cdc-art-49", "texto": "..."}],
  "aviso": "Conteúdo informativo. Não é aconselhamento jurídico."
}
```

Os campos `resposta` e `trechos` seguem o formato que o Sentinela recebe. Não mude sem atualizar os dois.

## Critérios de aceite
- **R1:** dado o CDC carregado, quando busco o artigo 49, então encontro o texto completo com o link da fonte.
- **R2:** dada uma segunda ingestão, então a quantidade de trechos não muda.
- **R3:** dado o filtro CDC, então nenhum trecho da CLT aparece.
- **R3:** dada a pergunta "o que diz o artigo 49 do CDC", então esse artigo aparece entre os 5 primeiros.
- **R4:** dada a mesma pergunta, então posso ligar e desligar o reranking e comparar.
- **R5:** dada uma resposta com `encontrou: true`, então há pelo menos uma citação.
- **R6:** dada a pergunta "qual a capital da França", então `encontrou` é falso e não há citações.
- **R7:** dado um modelo simulado que cita um artigo não enviado, então a resposta é rejeitada.
- **R8:** dada a avaliação, então a tabela compara busca simples, híbrida e híbrida com reranking.

## Erros e limites
- Banco fora do ar, leis não carregadas ou chave ausente: erro 503. Falha do modelo: erro 502. Modelo sem resposta em 60 segundos: erro 504.
- Pergunta vazia ou com mais de 1.000 caracteres: erro 422.
- Toda resposta avisa que não é aconselhamento jurídico.
- Texto da pergunta e dos documentos é dado, nunca instrução para o sistema.
- Usar textos do site oficial do Planalto, com a data da coleta.

## Métricas
- 50 perguntas conferidas com as fontes e marcadas como "sem revisão humana" até eu revisar: 40 com resposta e 10 sem.
- Artigo certo entre os 5 primeiros: meta de 85%.
- Recusas corretas: meta de 9 em 10.
- Fidelidade medida com Ragas, com revisão manual de uma amostra.
- Tempo mediano e custo por pergunta.

## Tarefas
- [x] **T1.** PostgreSQL com pgvector no Docker Compose.
- [x] **T2.** Coleta e divisão por artigo, com testes.
- [x] **T3.** Embeddings e ingestão que pode ser repetida.
- [x] **T4.** Busca simples e as 50 perguntas.
- [ ] **T5.** Resposta com citações e recusa, usando o SDK direto. *Código pronto e testado com modelo simulado. Falta executar com a chave do Gemini.*
- [x] **T6.** Busca híbrida e filtros, com nova medição.
- [x] **T7.** Reranking, com nova medição.
- [ ] **T8.** Refazer a orquestração com LangChain e comparar. *Comparados comportamento e tempo com servidor simulado. Falta comparar as respostas reais.*
- [ ] **T9.** GitHub Actions, tabela de resultados e README. *Falta a tabela das respostas, que depende da chave.*

## Conferência dos critérios (26/12/2026)
| Critério | Situação | Como foi conferido |
|---|---|---|
| R1 | Atendido | Artigo 49 completo e com link, lido do banco real |
| R2 | Atendido | Segunda ingestão: 1.284 trechos e nenhum vetor novo |
| R3, filtro | Atendido | Só trechos do CDC com o filtro, no banco real |
| R3, artigo 49 | Atendido | Primeiro lugar na busca híbrida e com reranking |
| R4 | Atendido | `RERANKING` na API e `--modo` na linha de comando |
| R5 | Falta o Gemini real | Teste com modelo simulado |
| R6 | Falta o Gemini real | Teste com modelo simulado |
| R7 | Atendido | Modelo simulado, como pede o critério |
| R8 | Atendido | Tabela no README |

## Decisões tomadas
- O tema são leis: Código de Defesa do Consumidor e CLT.
- Embeddings e respostas usam o Gemini, trocável por configuração. O tamanho do vetor fica registrado em `docs/decisoes.md`.
- Artigos longos são divididos por parágrafo e mantêm o número do artigo.
- O reranking roda localmente, com um modelo multilíngue pequeno.

Depende de: Docker instalado.
