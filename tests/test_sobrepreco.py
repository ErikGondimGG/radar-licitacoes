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


def test_verificacoes_mapeiam_vereditos(tmp_path):
    from radar.relatorio import carregar_verificacoes

    arq = tmp_path / "v.csv"
    arq.write_text(
        "id;veredito;explicacao;verificado_em\n"
        "a#1;Indício se sustenta (provável erro de pesquisa);ok;2026-11-28\n"
        "a#2;Explicável;galão completo;2026-11-28\n"
        "a#3;Não consegui concluir;pdf ilegível;2026-11-28\n"
        "a#4;veredito desconhecido;x;2026-11-28\n",
        encoding="utf-8",
    )
    v = carregar_verificacoes(arq)
    assert {k: x["veredito"] for k, x in v.items()} == {"a#1": "sustenta", "a#2": "explicavel", "a#3": "inconclusivo"}
    assert carregar_verificacoes(tmp_path / "nao_existe.csv") == {}
