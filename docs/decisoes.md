# Decisões

Registre aqui: o que foi decidido, o motivo e a alternativa descartada.

## T1. Banco

- **PostgreSQL 18 com pgvector 0.8.7, versão fixa.** Uma imagem com tag móvel poderia mudar os
  resultados sem aviso. Descartado: `pgvector/pgvector:pg18`.
- **Porta aberta só em 127.0.0.1.** A senha do Compose é de uso local e está no Git, então o banco
  não deve aceitar conexões da rede.
- **Testes em um banco separado (`consulta_legal_teste`).** Assim eles nunca apagam os dados
  carregados. Sem banco, os testes que dependem dele são pulados na máquina local e falham no CI.
- **O CI sobe o próprio `docker-compose.yml`.** Isso testa o arquivo que o usuário vai usar.
  Descartado: `services` do GitHub Actions, que testaria outra configuração.
- **Desenvolvimento sem Docker, no começo.** Até 26/12/2026, a máquina não tinha Docker. As execuções locais
  usaram um PostgreSQL 18.6 com pgvector 0.8.7 instalado fora do projeto, na mesma porta. O Compose
  foi testado no GitHub Actions.

## T2. Coleta e divisão

- **As leis coletadas ficam no Git (`dados/*.json`), com a data da coleta.** O texto é público, e assim
  a avaliação pode ser repetida mesmo que o site mude. Descartado: baixar as leis a cada ingestão.
- **Versão compilada, sem o texto riscado.** O Planalto mantém as redações antigas riscadas na mesma
  página. Elas são removidas para o sistema não citar regra revogada.
- **`html5lib` para ler o HTML.** O site não fecha as tags `<p>`. Outros leitores duplicavam texto.
- **Trechos de até 1.500 caracteres.** Cabem no limite de 512 tokens dos modelos locais. O artigo
  só é dividido quando passa disso, sempre entre parágrafos.
- **Link com âncora só quando a página tem uma.** A página do CDC não tem âncoras, e 96 artigos da CLT
  também não. Nesses casos o link abre a lei no início.
- **A coleta falha se vierem artigos de menos.** Isso evita gravar dados ruins se o site mudar.

## T3. Embeddings e ingestão

- **Gemini: `gemini-embedding-2` com 768 dimensões.** É o tamanho menor entre os recomendados pela
  documentação e já vem normalizado. O `gemini-embedding-001` tem desativação marcada para 2028.
- **Alternativa local: `intfloat/multilingual-e5-small` com 384 dimensões.** Roda na CPU, sem chave e
  sem custo. É escolhida com `EMBEDDINGS=local`.
- **Vetores em tabela separada, com o nome do modelo.** Os dois modelos podem conviver no banco e ser
  comparados. Vetores de modelos diferentes nunca são misturados na mesma busca.
- **Sem índice aproximado (HNSW).** São 1.284 trechos. A busca exata é rápida e não perde resultados.
- **A ingestão deixa a tabela igual aos arquivos.** Trechos novos entram, alterados perdem o vetor
  antigo e ausentes são removidos. Os vetores são gravados em lotes, então uma falha no meio não obriga
  a pagar de novo pelos que já foram calculados.

## T4. Busca simples e perguntas

- **As perguntas foram escritas a partir da lei, antes de medir qualquer busca.** Elas usam a linguagem
  de quem não é advogado. Só duas citam o número do artigo.
- **Cada pergunta traz uma frase literal da lei.** Um teste confere que a frase existe no artigo
  indicado. Isso não substitui a revisão humana, que ainda não foi feita.
- **O acerto é medido por artigo, sem usar o filtro de lei.** É a situação mais difícil para a busca.
- **Em cada pergunta só um artigo conta como certo.** Se outro artigo também responder, o resultado
  conta como erro. A medida é conservadora.

## T5. Resposta

- **Modelo `gemini-3.5-flash-lite`.** É a opção estável de baixo custo, tem camada gratuita e não tem
  desativação marcada. Troca-se em `MODELO_DE_RESPOSTA`.
- **O modelo devolve JSON com os ids que usou.** Lei, artigo e link vêm do banco, nunca do modelo.
- **Uma citação errada rejeita a resposta inteira.** Retirar só a citação deixaria no ar um texto sem
  base. A API responde "não encontrei" e registra o motivo no log.
- **O texto também é conferido.** Se a resposta mencionar um artigo que não está nos trechos, é
  rejeitada, mesmo com as citações certas.
- **Campo `aviso` separado.** A spec exige o aviso em toda resposta. Colocá-lo dentro de `resposta`
  mudaria o texto que o Sentinela avalia. A interface na spec foi atualizada.
- **Pergunta e trechos vão em JSON, separados das instruções.** Isso reduz o risco de a pergunta ser
  lida como instrução. A conferência das citações é a segunda barreira.
- **Erros que a spec não previa.** Falha do modelo, como cota esgotada: 502. Chave ausente ou leis não
  carregadas: 503, com a instrução do que fazer.
- **Sem novas tentativas na API.** Repetir a chamada poderia passar dos 60 segundos. O limite vale para
  cada chamada ao modelo. A ingestão e a avaliação tentam de novo.
- **`httpx2` no lugar de `httpx`.** O SDK do Gemini usa `httpx2`, e os erros de uma biblioteca não são
  reconhecidos pela outra. Com `httpx`, o tempo esgotado virava erro 500. O problema só apareceu ao usar
  o SDK de verdade contra um servidor local que não respondia.

- **A pergunta é validada antes do banco e da chave.** Ao executar a API sem a chave, uma pergunta vazia
  dava 503 em vez de 422. Os testes não viam isso porque trocavam as dependências.
- **Sem vetores do modelo configurado, erro 503.** Antes, a busca por palavra respondia sozinha e escondia
  que faltava rodar a ingestão depois de trocar `EMBEDDINGS`.

## T6. Busca híbrida

- **Fusão por posição (RRF, constante 60).** As notas das duas buscas têm escalas diferentes. Somar
  posições evita inventar pesos.
- **Palavras raras valem mais (IDF).** O `ts_rank` do PostgreSQL não considera a raridade. Com o peso,
  a busca por palavra sozinha passou de 19 para 24 acertos em 40. Descartado: uma extensão de BM25, que
  exigiria outra imagem do banco.
- **"Artigo 49 do CDC" vai direto ao artigo.** Nem o vetor nem as palavras garantem um número exato.
- **A híbrida sozinha não superou a simples no top 5.** Perguntas do dia a dia usam palavras diferentes
  das da lei, e a busca por palavra traz ruído. Ela foi mantida porque amplia os candidatos: 38 dos 40
  artigos certos aparecem no conjunto das duas buscas, contra 36 só por sentido. O reranking aproveita
  essa diferença. Os números estão no README.

## T7. Reranking

- **`mmarco-mMiniLMv2-L12-H384-v1` em versão compacta de 118 MB.** É pequeno, multilíngue e tem licença
  Apache 2.0. Roda na CPU. Descartados: `jina-reranker-v2`, cuja licença proíbe uso comercial, e
  `bge-reranker-v2-m3`, com 570 MB ou mais.
- **Reordena 20 candidatos.** O custo cresce com a quantidade: a busca passa de cerca de 16 ms para
  0,8 segundo em um notebook. Em 34 das 40 perguntas, o artigo certo chega ao top 5. O próximo ganho depende de melhorar os candidatos.
- **Um trecho por vez, sem lotes.** A versão compacta calcula a escala dos números pelo lote inteiro. Com
  lotes de 8, tirar um candidato mudava as notas dos outros em até 0,45, e a mesma pergunta dava resultados
  diferentes em bancos diferentes. Sem lotes, a nota só depende da pergunta e do trecho. Também ficou mais
  rápido, porque textos curtos não são mais completados até o tamanho do maior.
- **O artigo pedido pelo número continua em primeiro.** Modelos de reranking confundem números parecidos.
- **Liga e desliga com `RERANKING` na API e com `--modo` na linha de comando.**
- **As escolhas foram feitas olhando as mesmas 40 perguntas.** O resultado pode ser um pouco otimista
  para perguntas novas.

## T8. LangChain

- **A API continua com o SDK direto.** As duas versões têm o mesmo comportamento nos testes. O caminho é
  linear, e a cadeia só acrescentou dependências. A versão em LangChain fica para comparação.
- **As duas versões usam a mesma busca, as mesmas instruções e a mesma conferência.** Assim a comparação
  mede só a orquestração.
- **LangChain e Ragas ficam no grupo `avaliacao`.** Para instalar só a API: `uv sync --no-default-groups`.

## T9. Avaliação das respostas

- **O Ragas acessa o Gemini pelo endereço compatível com OpenAI.** É o caminho que ele suporta melhor e
  evita mais uma dependência.
- **O juiz é o mesmo modelo que responde.** É barato, mas um modelo tende a ser generoso consigo mesmo.
  Por isso há uma amostra para revisão manual.
- **As respostas são salvas antes da fidelidade.** Se o juiz falhar, as respostas já pagas não se perdem.
- **A avaliação continua de onde parou.** A cota gratuita pode acabar no meio. Cada resposta é gravada na
  hora, e o mesmo comando faz só o que falta. As respostas só são aproveitadas se o modelo, os embeddings e
  as instruções forem os mesmos.
- **Pausa de 5 segundos por chamada, como padrão.** O Google deixou de publicar os limites gratuitos em uma
  tabela, então o valor é conservador e pode ser trocado com `--intervalo`.
- **Falha do modelo não conta como recusa.** Contar um erro como "não encontrei" melhoraria a nota sem
  motivo. A linha fica marcada e é refeita na próxima execução.
- **`GEMINI_URL` permite ensaiar com um servidor simulado.** O resultado do ensaio vai para outro arquivo,
  fora do Git, para não ser confundido com uma medição.
- **O custo não inclui o vetor da pergunta nem o juiz.** Modelo sem preço cadastrado fica sem custo.
