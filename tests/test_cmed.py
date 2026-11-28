from radar import cmed
from radar.db import conectar
from radar.normaliza import chave, normalizar_unidade


def test_unidades_da_apresentacao():
    assert cmed._unidades("100 MG COM CT BL AL PLAS TRANS X 30") == 30
    assert cmed._unidades("500 MG COM CT 25 BL AL PLAS INC X 20") == 500
    assert cmed._unidades("40 MG COM CT BL AL PLAS PVC/PVDC OPC X 530") == 530
    assert cmed._unidades("SOL OR CT FR VD AMB") is None


def test_nucleo_ignora_sal():
    assert cmed.nucleo_substancia("MALEATO DE ENALAPRIL") == {"enalapril"}
    assert cmed.nucleo_substancia("LOSARTANA POTÁSSICA") == {"losartana"}
    assert cmed.nucleo_substancia("CARBONATO DE CÁLCIO") == {"carbonato", "calcio"}


def _item(con, n, desc, unidade, preco):
    cid = f"c{n}"
    con.execute("INSERT INTO compras (id, cnpj_orgao, ano, sequencial, itens_coletados) VALUES (?,?,2026,?,1)",
                (cid, f"org{n}", n))
    con.execute(
        """INSERT INTO itens (compra_id, numero_item, descricao, unidade, quantidade, valor_unitario_estimado,
               material_servico, orcamento_sigiloso, tem_resultado, chave, unidade_norm)
           VALUES (?,1,?,?,1000,?,'M',0,0,?,?)""",
        (cid, desc, unidade, preco, chave(desc), normalizar_unidade(unidade)),
    )


def _tetos(con):
    con.executemany(
        "INSERT INTO teto_cmed VALUES (?,?,?,?,?,?)",
        [("fenobarbital", "100mg", 0.55, 10, "FENOBARBITAL", "GARDENAL"),
         ("sacubitril valsartana", "100mg", 5.80, 3, "SACUBITRIL VALSARTANA", "NEPARVIS"),
         ("sacubitril valsartana", "combo", 0, 0, None, None)],
    )


def test_marca_acima_do_teto_e_ignora_caixa_e_associacao(tmp_path):
    con = conectar(tmp_path / "t.db")
    _tetos(con)
    _item(con, 1, "Fenobarbital comprimido 100mg", "COMPRIMIDO", 2.97)       # acima: alerta
    _item(con, 2, "Fenobarbital 100mg", "COMPRIMIDO", 0.30)                   # abaixo
    _item(con, 3, "VENVANSE FENOBARBITAL 100 MG COMP", "CAIXA", 300.0)        # preço de caixa
    _item(con, 4, "SACUBITRIL VALSARTANA 100MG", "CP", 7.78)                  # pode ser associação
    _item(con, 5, "Fenobarbital 100mg comp", "UNIDADE", 5.00)                 # "un" e 9x: erro de unidade
    con.commit()
    assert cmed.aplicar(con) == 2
    alertas = {r["compra_id"]: r for r in con.execute("SELECT * FROM alertas")}
    assert alertas["c1"]["confianca"] == "alta" and alertas["c1"]["fonte"] == "cmed"
    assert alertas["c5"]["confianca"] == "possivel_erro_unidade"
    assert "c3" not in alertas and "c4" not in alertas


def test_exportar_e_importar_tetos(tmp_path):
    con = conectar(tmp_path / "a.db")
    _tetos(con)
    con.commit()
    assert cmed.exportar(con, tmp_path / "t.json") == 3
    outro = conectar(tmp_path / "b.db")
    assert cmed.importar(outro, tmp_path / "t.json") == 3
    assert outro.execute("SELECT teto FROM teto_cmed WHERE nucleo='fenobarbital'").fetchone()[0] == 0.55
