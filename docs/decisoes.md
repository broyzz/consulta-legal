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
- **Desenvolvimento sem Docker.** A máquina de desenvolvimento não tinha Docker. As execuções locais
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
