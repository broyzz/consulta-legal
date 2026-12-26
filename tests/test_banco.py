from consulta_legal.banco import Conexao


def test_banco_calcula_distancia_entre_vetores(conexao: Conexao) -> None:
    linha = conexao.execute("SELECT '[1,0]'::vector <=> '[0,1]'::vector").fetchone()
    assert linha == (1.0,)
