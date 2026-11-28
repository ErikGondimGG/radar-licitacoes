"""Detecção de sobrepreço por comparação entre órgãos.

Prefeituras não usam catálogo padronizado: cada uma descreve o mesmo produto
com palavras diferentes. Por isso não há "grupos" fixos. Para cada item,
buscamos seus *vizinhos*, ou seja, itens de outros órgãos que:

  * têm a mesma unidade de medida normalizada (un, kg, cx...);
  * têm exatamente as mesmas especificações numéricas (10mm, 500g, 63a, c50...),
    para que "cabo 10mm" nunca seja comparado com "cabo 240mm";
  * têm descrição parecida (similaridade de cosseno TF-IDF >= SIM_MIN), com
    peso maior nos primeiros termos, onde costuma estar o nome do produto.

A referência de preço é a mediana dos preços típicos de cada órgão vizinho,
para que um único órgão com muitos itens não domine a estatística. A dispersão
é medida pelo MAD (desvio absoluto mediano) em escala log, que é robusto a
outliers: o próprio item suspeito não "puxa" a referência. Um item vira
alerta quando custa >= RAZAO_MIN vezes a referência E tem z-robusto >= Z_MIN.

Isto aponta *indícios* que merecem verificação humana, nunca uma conclusão.
"""

from __future__ import annotations

import math
import re
import sys
from collections import defaultdict
from statistics import median

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

from .normaliza import tokens

MIN_ORGAOS = 5        # órgãos vizinhos distintos para o item ser comparável
SIM_MIN = 0.55        # similaridade de cosseno mínima entre descrições
RAZAO_MIN = 3.0       # preço / referência
Z_MIN = 3.5           # z-score robusto mínimo (escala log)
MAD_PISO = 0.10       # evita z infinito quando os vizinhos têm preços idênticos
RAZAO_ERRO_UNIDADE = 50.0   # acima disso, provavelmente unidade/quantidade trocada
TERMOS = 16           # termos da descrição considerados na similaridade
BLOCO = 1000          # linhas por bloco na multiplicação de matrizes

TERMOS_DE_ESCOPO = {"completo", "completa", "vasilhame", "casco", "refil", "recarga", "kit", "conjunto", "jogo"}

_MEDIDA = re.compile(
    r"^((?:\d+_)?\d+(?:[./]\d+)?(?:mm|cm|m|km|ml|l|g|kg|mg|mcg|ui|v|w|kw|a|mah|gb|tb|pol|awg|%)|c\d+|n\d+)$"
)


def especificacoes(tk: list[str]) -> frozenset[str]:
    """Todo termo numérico da descrição inteira: medidas (10mm, 500g), conteúdo da
    embalagem (c48), calibre (n08), capacidade (48000) e modelo. Medidas costumam
    vir no fim ("... Comprimento: 305 M"). Preferimos perder comparações a
    comparar produtos diferentes."""
    specs = {t for t in tk if _MEDIDA.match(t) or any(ch.isdigit() for ch in t)}
    # "sem gás", "sem açúcar", "sem tampa": a ausência também é especificação.
    specs |= {f"sem_{b}" for a, b in zip(tk, tk[1:]) if a == "sem"}
    # Termos que mudam o que está sendo comprado: "galão completo" inclui o vasilhame.
    specs |= {t for t in tk if t in TERMOS_DE_ESCOPO}
    return frozenset(specs)


def _documento(tk: list[str]) -> list[str]:
    # Os 3 primeiros termos (normalmente o nome do produto) contam em dobro.
    base = tk[:TERMOS]
    return base + base[:3]


def _vizinhos(docs: list[list[str]]):
    """Para cada documento, devolve (índices, similaridades) dos parecidos."""
    if len(docs) < 2:
        return [(np.array([], dtype=int), np.array([]))] * len(docs)
    vet = TfidfVectorizer(analyzer=lambda d: d, sublinear_tf=True, min_df=1, dtype=np.float32)
    x = vet.fit_transform(docs)
    xt = x.T.tocsr()
    saida = []
    for ini in range(0, x.shape[0], BLOCO):
        s = (x[ini:ini + BLOCO] @ xt).tocsr()
        for k in range(s.shape[0]):
            linha = s.getrow(k)
            m = linha.data >= SIM_MIN
            saida.append((linha.indices[m], linha.data[m]))
    return saida


def analisar(con, incluir_servicos: bool = False) -> int:
    filtro_tipo = "" if incluir_servicos else "AND i.material_servico = 'M'"
    linhas = con.execute(
        f"""SELECT i.compra_id, i.numero_item, i.descricao, i.unidade_norm, i.valor_unitario_estimado AS preco,
                   i.quantidade, c.cnpj_orgao
            FROM itens i JOIN compras c ON c.id = i.compra_id
            WHERE i.descricao IS NOT NULL AND i.valor_unitario_estimado > 0
              AND i.orcamento_sigiloso = 0 {filtro_tipo}"""
    ).fetchall()

    # Bloqueia por (unidade, especificações, nome do produto): só se compara o que
    # é comparável. O 1º termo evita casar "vaso sanitário" com "vassoura p/ vaso".
    blocos: dict[tuple, list[tuple]] = defaultdict(list)
    for r in linhas:
        tk = tokens(r["descricao"])
        if len(tk) >= 2:
            blocos[(r["unidade_norm"], especificacoes(tk), tk[0])].append((r, tk))

    con.execute("DELETE FROM alertas")
    con.execute("DELETE FROM alerta_vizinhos")
    alertas, vizinhos_salvos = [], []
    analisados = 0

    for itens in blocos.values():
        orgaos_bloco = {r["cnpj_orgao"] for r, _ in itens}
        if len(orgaos_bloco) < MIN_ORGAOS + 1:
            continue
        viz = _vizinhos([_documento(tk) for _, tk in itens])

        for idx, (r, tk) in enumerate(itens):
            js, sims = viz[idx]
            por_orgao: dict[str, list[float]] = defaultdict(list)
            melhores = []
            for j, sim in zip(js, sims):
                rv = itens[j][0]
                if rv["cnpj_orgao"] == r["cnpj_orgao"]:
                    continue
                por_orgao[rv["cnpj_orgao"]].append(rv["preco"])
                melhores.append((float(sim), rv))
            if len(por_orgao) < MIN_ORGAOS:
                continue
            analisados += 1

            tipicos = [median(p) for p in por_orgao.values()]
            ref = median(tipicos)
            razao = r["preco"] / ref
            if razao < RAZAO_MIN:
                continue
            med_log = math.log(ref)
            mad = median(abs(math.log(p) - med_log) for p in tipicos)
            z = 0.6745 * (math.log(r["preco"]) - med_log) / max(mad, MAD_PISO)
            if z < Z_MIN:
                continue

            if razao >= RAZAO_ERRO_UNIDADE:
                confianca = "possivel_erro_unidade"
            elif not especificacoes(tk):
                # Sem nenhum número ("FILTRO DE COMBUSTÍVEL"): o produto real pode variar muito.
                confianca = "generica"
            elif len(por_orgao) >= 10 and mad < 0.7:
                confianca = "alta"
            else:
                confianca = "media"
            excesso = (r["preco"] - ref) * (r["quantidade"] or 0)
            alertas.append((
                r["compra_id"], r["numero_item"], " ".join(tk[:6]), r["unidade_norm"], r["preco"], ref,
                razao, z, excesso, len(melhores), len(por_orgao), confianca,
            ))
            vistos = set()
            for sim, rv in sorted(melhores, key=lambda t: -t[0]):
                if rv["cnpj_orgao"] in vistos:
                    continue
                vistos.add(rv["cnpj_orgao"])
                vizinhos_salvos.append((r["compra_id"], r["numero_item"], rv["compra_id"], rv["numero_item"], sim))

    con.executemany(
        """INSERT INTO alertas (compra_id, numero_item, chave, unidade_norm, valor_unitario, mediana, razao,
               z_robusto, excesso_estimado, grupo_n, grupo_orgaos, confianca, fonte)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,'pares')""",
        alertas,
    )
    con.executemany("INSERT INTO alerta_vizinhos VALUES (?,?,?,?,?)", vizinhos_salvos)
    con.commit()
    print(f"  {analisados} itens tinham vizinhos suficientes para comparação", file=sys.stderr)
    return len(alertas)
