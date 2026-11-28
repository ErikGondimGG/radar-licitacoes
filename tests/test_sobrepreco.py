from radar import sobrepreco
from radar.db import conectar
from radar.normaliza import chave, normalizar_unidade


def _popular(con, itens):
    for n, (orgao, desc, unidade, preco) in enumerate(itens):
        cid = f"{orgao}-{n}"
        con.execute(
            "INSERT INTO compras (id, cnpj_orgao, ano, sequencial, itens_coletados) VALUES (?,?,2026,?,1)",
            (cid, orgao, n),
        )
        con.execute(
            """INSERT INTO itens (compra_id, numero_item, descricao, unidade, quantidade,
                   valor_unitario_estimado, material_servico, orcamento_sigiloso, tem_resultado, chave, unidade_norm)
               VALUES (?,1,?,?,100,?,'M',0,0,?,?)""",
            (cid, desc, unidade, preco, chave(desc), normalizar_unidade(unidade)),
        )
    con.commit()


def test_detecta_outlier(tmp_path):
    con = conectar(tmp_path / "t.db")
    base = [(f"org{i}", "Dipirona sódica 500mg comprimido", "CP", 0.10 + i * 0.01) for i in range(8)]
    _popular(con, base + [("suspeito", "DIPIRONA SODICA 500 MG", "COMPRIMIDO", 1.50)])
    assert sobrepreco.analisar(con) == 1
    alerta = con.execute("SELECT * FROM alertas").fetchone()
    assert alerta["compra_id"].startswith("suspeito")
    assert alerta["razao"] > 10
    assert con.execute("SELECT COUNT(*) FROM alerta_vizinhos").fetchone()[0] == 8


def test_nao_compara_especificacoes_diferentes(tmp_path):
    con = conectar(tmp_path / "t.db")
    base = [(f"org{i}", "Cabo flexível 2,5mm", "M", 2.0) for i in range(8)]
    _popular(con, base + [("outro", "Cabo flexível 240mm", "M", 150.0)])
    assert sobrepreco.analisar(con) == 0


def test_poucos_orgaos_nao_gera_alerta(tmp_path):
    con = conectar(tmp_path / "t.db")
    base = [(f"org{i}", "Dipirona 500mg", "CP", 0.10) for i in range(3)]
    _popular(con, base + [("suspeito", "Dipirona 500mg", "CP", 5.0)])
    assert sobrepreco.analisar(con) == 0
