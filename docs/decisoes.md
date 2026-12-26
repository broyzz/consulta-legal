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
