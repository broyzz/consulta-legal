"""Grava os trechos das leis e seus vetores no banco. Pode ser repetida sem duplicar nada.

Uso: python -m consulta_legal.ingestao
"""

from collections.abc import Sequence

from consulta_legal.banco import Conexao, conectar, criar_tabelas
from consulta_legal.coleta import carregar_artigos
from consulta_legal.divisao import Trecho, dividir_em_trechos
from consulta_legal.embeddings import Embeddings, criar_embeddings
from consulta_legal.linha_de_comando import erros_claros

TAMANHO_DO_LOTE = 50


def gravar_trechos(conexao: Conexao, trechos: Sequence[Trecho]) -> None:
    """Deixa a tabela igual à lista recebida."""
    with conexao.transaction(), conexao.cursor() as cursor:
        ids = [t.id for t in trechos]
        cursor.execute("DELETE FROM trechos WHERE id <> ALL(%s)", (ids,))
        # Se o texto mudou, o vetor antigo não vale mais.
        cursor.executemany(
            """DELETE FROM vetores USING trechos
               WHERE trecho_id = id AND id = %s AND texto_para_busca <> %s""",
            [(t.id, t.texto_para_busca) for t in trechos],
        )
        cursor.executemany(
            """INSERT INTO trechos (id, lei, artigo, parte, texto, texto_para_busca, link)
               VALUES (%s, %s, %s, %s, %s, %s, %s)
               ON CONFLICT (id) DO UPDATE SET
                   lei = excluded.lei, artigo = excluded.artigo, parte = excluded.parte,
                   texto = excluded.texto, texto_para_busca = excluded.texto_para_busca,
                   link = excluded.link""",
            [
                (t.id, t.lei, t.artigo, t.parte, t.texto, t.texto_para_busca, t.link)
                for t in trechos
            ],
        )


def gravar_vetores(conexao: Conexao, embeddings: Embeddings) -> int:
    """Calcula só os vetores que faltam. Grava por lote, para continuar de onde parou."""
    faltam = conexao.execute(
        """SELECT id, texto_para_busca FROM trechos
           WHERE NOT EXISTS (SELECT 1 FROM vetores WHERE trecho_id = id AND modelo = %s)
           ORDER BY id""",
        (embeddings.modelo,),
    ).fetchall()
    for inicio in range(0, len(faltam), TAMANHO_DO_LOTE):
        lote = faltam[inicio : inicio + TAMANHO_DO_LOTE]
        vetores = embeddings.documentos([texto for _, texto in lote])
        with conexao.transaction(), conexao.cursor() as cursor:
            cursor.executemany(
                "INSERT INTO vetores (trecho_id, modelo, vetor) VALUES (%s, %s, %s)",
                [(id_, embeddings.modelo, v) for (id_, _), v in zip(lote, vetores, strict=True)],
            )
        print(f"  {inicio + len(lote)}/{len(faltam)} vetores")
    return len(faltam)


def main() -> None:
    trechos = [t for artigo in carregar_artigos() for t in dividir_em_trechos(artigo)]
    with erros_claros(), conectar() as conexao:
        conexao.autocommit = True
        criar_tabelas(conexao)
        gravar_trechos(conexao, trechos)
        embeddings = criar_embeddings(tentativas=8)
        novos = gravar_vetores(conexao, embeddings)
    print(f"{len(trechos)} trechos no banco, {novos} vetores novos ({embeddings.modelo})")


if __name__ == "__main__":
    main()
