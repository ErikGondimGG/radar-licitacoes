"""Busca vencedores e preços homologados — só para os itens com alerta.

Cada item exige uma requisição, então buscar resultados de tudo seria caro.
Aqui buscamos só o que já foi sinalizado pelo preço estimado.
"""

from __future__ import annotations

import sys
from concurrent.futures import ThreadPoolExecutor, as_completed

from . import pncp


def buscar(con, workers: int = 8, limite: int | None = None) -> int:
    sql = """SELECT a.compra_id, a.numero_item, c.cnpj_orgao, c.ano, c.sequencial
             FROM alertas a JOIN compras c ON c.id = a.compra_id
             JOIN itens i ON i.compra_id = a.compra_id AND i.numero_item = a.numero_item
             LEFT JOIN resultados_buscados rb ON rb.compra_id = a.compra_id AND rb.numero_item = a.numero_item
             WHERE rb.compra_id IS NULL AND i.tem_resultado = 1 AND a.confianca IN ('alta','media')
             ORDER BY a.excesso_estimado DESC"""
    if limite:
        sql += f" LIMIT {int(limite)}"
    pendentes = con.execute(sql).fetchall()
    print(f"  {len(pendentes)} itens com alerta aguardando resultado", file=sys.stderr)

    n = 0
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futuros = {
            ex.submit(pncp.resultados, r["cnpj_orgao"], r["ano"], r["sequencial"], r["numero_item"]): r
            for r in pendentes
        }
        for f in as_completed(futuros):
            r = futuros[f]
            try:
                res = f.result()
            except pncp.ErroPNCP as e:
                print(f"  ! {r['compra_id']} item {r['numero_item']}: {e}", file=sys.stderr)
                continue
            for x in res:
                if x.get("dataCancelamento"):
                    continue
                con.execute(
                    """INSERT OR REPLACE INTO resultados VALUES (?,?,?,?,?,?,?,?,?,?)""",
                    (
                        r["compra_id"], r["numero_item"], x.get("sequencialResultado") or 1,
                        x.get("niFornecedor"), x.get("nomeRazaoSocialFornecedor"), x.get("porteFornecedorNome"),
                        x.get("quantidadeHomologada"), x.get("valorUnitarioHomologado"),
                        x.get("valorTotalHomologado"), x.get("dataResultado"),
                    ),
                )
            con.execute("INSERT OR IGNORE INTO resultados_buscados VALUES (?,?)", (r["compra_id"], r["numero_item"]))
            n += 1
            if n % 100 == 0:
                con.commit()
    con.commit()
    return n
