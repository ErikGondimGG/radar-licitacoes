from radar.normaliza import normalizar_unidade, tokens
from radar.sobrepreco import especificacoes


def test_medidas_coladas_e_canonicas():
    assert "60l" in tokens("Balde capacidade de 60 litros")
    assert "60l" in tokens("BALDE 60L")
    assert "2.5mm" in tokens("Cabo flexível 2,5 mm")
    assert "400g" in tokens("Leite em pó 400 gramas")


def test_abreviacoes_e_acentos():
    assert tokens("Caneta esf. azul")[:3] == ["caneta", "esferografica", "azul"]
    assert tokens("SONDA ASPIRAÇÃO")[1] == "aspiracao"


def test_conteudo_e_calibre():
    assert "c50" in tokens("Caneta cx c/ 50")
    assert "tampa" in tokens("Balde c/ tampa")
    assert "n8" in tokens("Sonda traqueal nº 08")
    assert "n8" in tokens("Sonda traqueal N° 8")


def test_polegadas_e_fracoes():
    assert "2pol" in tokens('REGISTRO - ESFERA 2"')
    assert "1/2pol" in tokens('Registro de esfera 1/2"')
    assert "2_1/2pol" in tokens('REGISTRO DE ESFERA DE 2 1/2", METALICO')
    assert especificacoes(tokens('Registro esfera 2"')) != especificacoes(tokens('Registro esfera 1/2"'))


def test_medida_no_fim_da_descricao_conta():
    longa = ("Cabo Rede Computador Cabo Rede Computador, Bitola Condutor:24 AWG, Tipo Condutor:4 Pares, "
             "Tipo Cabo:Utp, Cor:Vermelha, Categoria:6, Comprimento:305 M")
    assert "305m" in especificacoes(tokens(longa))


def test_conteudo_da_embalagem():
    assert "c48" in tokens("ÁGUA MINERAL COPO 200 ML. EMBALAGEM COM 48 UNIDADES")
    assert "c100" in tokens("Copo descartável 200ml pacote 100 unidades")
    assert especificacoes(tokens("Água mineral copo 200ml")) != especificacoes(
        tokens("Água mineral copo 200ml embalagem com 48 unidades"))


def test_milhar_e_zeros_a_esquerda():
    assert "48000" in tokens("Ar condicionado capacidade: 48.000")
    assert "4" in tokens("Arquivo de aço com 04 gavetas")


def test_especificacoes_diferentes_nao_se_misturam():
    assert especificacoes(tokens("Cabo flexível 10mm")) != especificacoes(tokens("Cabo flexível 240mm"))
    assert especificacoes(tokens("Fenobarbital 100mg")) == especificacoes(tokens("FENOBARBITAL 100 MG COMPRIMIDO"))


def test_unidades():
    assert normalizar_unidade("Unidade (UN)") == "un"
    assert normalizar_unidade("UNID") == "un"
    assert normalizar_unidade("KILO") == "kg"
    assert normalizar_unidade("COMPRIMIDO   ") == "comprimido"
    assert normalizar_unidade(None) == "?"


def test_com_e_sem_nao_se_misturam():
    assert especificacoes(tokens("Água mineral com gás 500ml")) != especificacoes(tokens("Água mineral s/ gás 500ml"))
    assert especificacoes(tokens("Água mineral sem gás 500 ml")) == especificacoes(tokens("AGUA MINERAL S/ GAS 500ML"))


def test_galao_completo_nao_compara_com_recarga():
    assert especificacoes(tokens("Água mineral galão completo 20 litros")) != especificacoes(
        tokens("Água mineral galão 20 litros retornável"))
