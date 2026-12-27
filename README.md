# Consulta Legal

[![CI](https://github.com/broyzz/consulta-legal/actions/workflows/ci.yml/badge.svg)](https://github.com/broyzz/consulta-legal/actions/workflows/ci.yml)
[![Python 3.13+](https://img.shields.io/badge/python-3.13+-blue.svg)](pyproject.toml)
[![Licença MIT](https://img.shields.io/badge/licen%C3%A7a-MIT-green.svg)](LICENSE)

Responde perguntas sobre o Código de Defesa do Consumidor (CDC) e a CLT, cita o artigo usado e diz
"não encontrei" quando a lei não traz a resposta.

> **In English:** retrieval-augmented question answering over two Brazilian laws. Hybrid search (pgvector and
> full text) with a local reranker finds the right article in the top 5 for 85% of 40 test questions. Any
> answer citing something the model was not given is rejected by code.

> Conteúdo informativo. Não é aconselhamento jurídico.

**Situação:** a busca e as respostas com o Gemini real foram executadas e medidas. Faltam terminar a medição de
fidelidade (Ragas) e comparar as respostas do LangChain, por causa dos limites da camada gratuita.

## O problema

Achar uma regra em leis longas é demorado. Um chatbot comum responde rápido, mas pode inventar artigos.
Aqui o modelo só vê trechos da lei, e o sistema rejeita qualquer resposta que cite algo fora deles.

## Como funciona

```mermaid
flowchart LR
    subgraph Preparação
        A[Site do Planalto] --> B[Divisão por artigo] --> C[Vetores] --> D[(PostgreSQL + pgvector)]
    end
    P[Pergunta] --> S[Busca por sentido]
    P --> W[Busca por palavra]
    D --> S & W
    S & W --> F[Fusão das listas] --> R[Reranking] --> G[Gemini] --> V{Citações conferem?}
    V -- sim --> OK[Resposta com artigo e link]
    V -- não --> N[Não encontrei]
```

1. As leis são baixadas do Planalto e divididas por artigo: 1.157 artigos e 1.284 trechos.
2. Cada pergunta passa por duas buscas, e as listas são unidas pela posição (RRF).
3. Um modelo local reordena os 20 melhores candidatos e ficam 5.
4. O Gemini responde em JSON e informa quais trechos usou.
5. O sistema confere as citações. Se alguma não foi enviada ao modelo, a resposta é descartada.

## Exemplo da busca

Pergunta: *"posso vender parte das minhas férias?"*. O artigo certo não usa a palavra "vender": fala em "converter em
abono pecuniário". A resposta está no artigo 143 da CLT.

| Posição | Busca simples | Híbrida com reranking |
|---|---|---|
| 1 | CLT, art. 138 | **CLT, art. 143** |
| 2 | CLT, art. 136 | CLT, art. 138 |
| 3 | CLT, art. 134 | CLT, art. 130 |
| 4 | CLT, art. 144 | CLT, art. 51 |
| 5 | CLT, art. 130 | CLT, art. 134 |

Saída real de `uv run python -m consulta_legal.busca`, com os embeddings locais.

## Resultados

### Busca

Medida em 27/12/2026 com 40 perguntas, no PostgreSQL do `docker-compose.yml`, embeddings `intfloat/multilingual-e5-small` e reranking
`mmarco-mMiniLMv2-L12-H384-v1`, os dois em CPU. Meta: artigo certo entre os 5 primeiros em 85%.

| Versão | Certo em 1º | Certo nos 5 primeiros | MRR@5 | Tempo mediano |
|---|---|---|---|---|
| Simples (só sentido) | 42,5% | 72,5% | 0,552 | 12 ms |
| Híbrida (sentido + palavra) | 47,5% | 67,5% | 0,547 | 16 ms |
| **Híbrida com reranking** | **60,0%** | **85,0%** | **0,673** | 761 ms |

- A híbrida sozinha **piorou** o top 5. As pessoas perguntam com palavras diferentes das da lei, e a busca
  por palavra traz ruído. Ela compensa porque traz candidatos que o reranking aproveita.
- O reranking atinge a meta, sem folga, e custa cerca de 0,8 segundo por pergunta.
- A medição anterior dava 87,5%. A nota de um trecho dependia dos outros do mesmo lote, e o resultado mudava
  de um banco para outro. Agora cada trecho é avaliado sozinho: ficou reproduzível e mais rápido.
- As perguntas estão **sem revisão humana**, e as escolhas da busca foram feitas olhando esse mesmo
  conjunto. Com 40 perguntas, cada uma vale 2,5 pontos.

Dados completos: [avaliacao/resultados](avaliacao/resultados).

### Respostas

Medidas em 27/12/2026 com o `gemini-3.5-flash-lite` e o SDK direto, uma vez, nas 50 perguntas:

| Medida | Resultado | Meta |
|---|---|---|
| Recusou quando a lei não traz a resposta | **10 de 10** | 9 de 10 |
| Citou o artigo esperado | 34 de 40 | — |
| Recusou, embora a lei traga a resposta | 6 de 40 | — |
| Citações rejeitadas pela conferência | 0 | — |
| Tempo mediano | 3,0 s | — |
| Custo médio por pergunta | US$ 0,0007 | — |
| Fidelidade (Ragas) | **medição incompleta** | — |

- **Toda resposta dada citou o artigo esperado.** As outras 6 são as mesmas em que a busca não
  achou o artigo: sem a base, o modelo disse "não encontrei" em vez de inventar.
- **O custo** é o preço da camada paga. A medição usou a gratuita.
- Para continuar de onde parou, siga [docs/como-testar.md](docs/como-testar.md#5-medir-as-respostas).

### SDK direto ou LangChain

| | SDK direto | LangChain |
|---|---|---|
| Comportamento nos testes | igual | igual |
| Tempo gasto pela orquestração | cerca de 2 ms | cerca de 7 ms |
| Dependências a mais | nenhuma | `langchain-core`, `langchain-google-genai` |

O tempo foi medido em 26/12/2026, com 100 chamadas a um servidor local e sem contar a busca. A API usa o
SDK direto: o caminho é curto e linear, e a cadeia não simplificou o código. A qualidade das respostas não
foi comparada com o modelo real.

## Como rodar

Requisitos: [uv](https://docs.astral.sh/uv/), Docker e uma chave do
[Google AI Studio](https://aistudio.google.com/apikey). A busca funciona sem a chave.

```powershell
uv sync
Copy-Item .env.example .env      # preencha GEMINI_API_KEY e use EMBEDDINGS=local
docker compose up -d --wait
uv run python -m consulta_legal.ingestao
uv run fastapi dev src/consulta_legal/main.py --port 8002
```

Passo a passo, exemplos e resultados esperados: [docs/como-testar.md](docs/como-testar.md).

## Decisões principais

- **Lei, artigo e link vêm do banco**, nunca do modelo. O modelo só devolve ids.
- **Uma citação errada descarta a resposta inteira.** Tirar só a citação deixaria um texto sem base.
- **Sem índice vetorial aproximado.** Com 1.284 trechos, a busca exata é rápida e não perde resultados.
- **Embeddings do Gemini ou locais**, por configuração. Os números acima são dos locais.

Todas as decisões, com motivos e alternativas: [docs/decisoes.md](docs/decisoes.md).

## Onde está cada conceito

| Conceito | Arquivo |
|---|---|
| Coleta e limpeza de HTML | [coleta.py](src/consulta_legal/coleta.py), [divisao.py](src/consulta_legal/divisao.py) |
| Divisão em trechos (*chunking*) | [divisao.py](src/consulta_legal/divisao.py) |
| Embeddings | [embeddings.py](src/consulta_legal/embeddings.py) |
| Banco vetorial (pgvector) | [banco.py](src/consulta_legal/banco.py) |
| Ingestão que pode ser repetida | [ingestao.py](src/consulta_legal/ingestao.py) |
| Busca híbrida, IDF, RRF e filtro | [busca.py](src/consulta_legal/busca.py) |
| Reranking (*cross-encoder*) | [reranking.py](src/consulta_legal/reranking.py) |
| Saída estruturada, citações e recusa | [resposta.py](src/consulta_legal/resposta.py) |
| Proteção contra instruções na pergunta | [resposta.py](src/consulta_legal/resposta.py) |
| API e tratamento de erros | [main.py](src/consulta_legal/main.py) |
| Orquestração com LangChain | [com_langchain.py](src/consulta_legal/com_langchain.py) |
| Avaliação da busca | [avaliacao_busca.py](src/consulta_legal/avaliacao_busca.py) |
| Fidelidade com Ragas, tempo e custo | [avaliacao_respostas.py](src/consulta_legal/avaliacao_respostas.py) |
| Integração contínua | [ci.yml](.github/workflows/ci.yml) |

## O que foi testado, e como

Cada critério da especificação, com a prova: [docs/criterios-de-aceite.md](docs/criterios-de-aceite.md).

| Parte | Como |
|---|---|
| Coleta, ingestão e busca | Execução real, com as leis completas |
| Docker Compose | No Docker Desktop (Windows) e no GitHub Actions |
| SDK do Gemini, LangChain e Ragas | Bibliotecas reais contra um [servidor HTTP simulado](tests/gemini_falso.py) |
| Embeddings do Gemini | Só com cliente simulado |
| Respostas, recusas, tempo e custo | Gemini real, com o SDK direto, nas 50 perguntas |
| Fidelidade e respostas do LangChain | **Pendente** com o Gemini real |

## Limitações

- Só o CDC e a CLT, como estavam no Planalto em 26/12/2026. As leis não são atualizadas sozinhas.
- Não considera jurisprudência, outras leis nem convenções coletivas. A resposta pode estar incompleta.
- Conferir a citação garante que o artigo existe e foi enviado ao modelo. Não garante que ele foi bem
  interpretado.
- A página do CDC não tem âncoras, então o link abre a lei no início. O mesmo vale para 96 artigos da CLT.
- A busca por palavra depende dos acentos: "ferias" não encontra "férias".

## Licença

[MIT](LICENSE).
