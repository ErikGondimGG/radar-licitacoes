"""Coleta de contratações e itens do PNCP para o banco local.

A coleta pode ser retomada: compras já com itens coletados são puladas.
Requisições rodam em paralelo; só a thread principal escreve no SQLite.
"""

from __future__ import annotations

import sqlite3
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta

from . import pncp
from .normaliza import chave, normalizar_unidade


def _periodos(inicio: date, fim: date, dias: int = 7):
    """Quebra o intervalo em janelas menores (a API pagina mal intervalos longos)."""
    atual = inicio
    while atual <= fim:
        ate = min(atual + timedelta(days=dias - 1), fim)
        yield atual, ate
        atual = ate + timedelta(days=1)


def _salvar_compra(con: sqlite3.Connection, c: dict) -> None:
    org, un = c.get("orgaoEntidade") or {}, c.get("unidadeOrgao") or {}
    con.execute(
        """INSERT INTO compras (id, cnpj_orgao, ano, sequencial, orgao_nome, unidade_nome, uf, municipio,
               codigo_ibge, esfera, modalidade_id, modalidade_nome, objeto, valor_estimado,
               valor_homologado, data_publicacao, link_origem)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
           ON CONFLICT(id) DO UPDATE SET valor_homologado=excluded.valor_homologado""",
        (
            c["numeroControlePNCP"], org.get("cnpj"), c.get("anoCompra"), c.get("sequencialCompra"),
            org.get("razaoSocial"), un.get("nomeUnidade"), un.get("ufSigla"), un.get("municipioNome"),
            un.get("codigoIbge"), org.get("esferaId"), c.get("modalidadeId"), c.get("modalidadeNome"),
            c.get("objetoCompra"), c.get("valorTotalEstimado"), c.get("valorTotalHomologado"),
            c.get("dataPublicacaoPncp"), c.get("linkSistemaOrigem"),
        ),
    )


def coletar_compras(con, inicio: date, fim: date, ufs: list[str], modalidades: list[int]) -> int:
    total = 0
    for uf in ufs:
        for mod in modalidades:
            for a, b in _periodos(inicio, fim):
                n = 0
                for c in pncp.contratacoes(a.strftime("%Y%m%d"), b.strftime("%Y%m%d"), mod, uf):
                    _salvar_compra(con, c)
                    n += 1
                con.commit()
                total += n
                print(f"  {uf} | {pncp.MODALIDADES.get(mod, mod)} | {a}..{b}: {n} compras", file=sys.stderr)
    return total


def _salvar_itens(con, compra_id: str, itens: list[dict]) -> None:
    for i in itens:
        con.execute(
            """INSERT OR REPLACE INTO itens (compra_id, numero_item, descricao, unidade, quantidade,
                   valor_unitario_estimado, valor_total, material_servico, orcamento_sigiloso,
                   tem_resultado, situacao, chave, unidade_norm)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                compra_id, i.get("numeroItem"), i.get("descricao"), i.get("unidadeMedida"),
                i.get("quantidade"), i.get("valorUnitarioEstimado"), i.get("valorTotal"),
                i.get("materialOuServico"), int(bool(i.get("orcamentoSigiloso"))),
                int(bool(i.get("temResultado"))), i.get("situacaoCompraItemNome"),
                chave(i.get("descricao")), normalizar_unidade(i.get("unidadeMedida")),
            ),
        )
    con.execute("UPDATE compras SET itens_coletados=1 WHERE id=?", (compra_id,))


def coletar_itens(con, workers: int = 8) -> int:
    pendentes = con.execute(
        "SELECT id, cnpj_orgao, ano, sequencial FROM compras WHERE itens_coletados=0"
    ).fetchall()
    print(f"  {len(pendentes)} compras com itens pendentes", file=sys.stderr)
    feitos = falhas = n_itens = 0
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futuros = {ex.submit(pncp.itens, r["cnpj_orgao"], r["ano"], r["sequencial"]): r["id"] for r in pendentes}
        for f in as_completed(futuros):
            compra_id = futuros[f]
            try:
                itens = f.result()
            except pncp.ErroPNCP as e:
                falhas += 1
                print(f"  ! {compra_id}: {e}", file=sys.stderr)
                continue
            _salvar_itens(con, compra_id, itens)
            n_itens += len(itens)
            feitos += 1
            if feitos % 100 == 0:
                con.commit()
                print(f"  {feitos}/{len(pendentes)} compras, {n_itens} itens", file=sys.stderr)
    con.commit()
    if falhas:
        print(f"  {falhas} compras falharam; rode de novo para tentar outra vez", file=sys.stderr)
    return n_itens


def recalcular_chaves(con) -> None:
    """Reaplica a normalização (útil depois de melhorar normaliza.py)."""
    linhas = con.execute("SELECT rowid, descricao, unidade FROM itens").fetchall()
    con.executemany(
        "UPDATE itens SET chave=?, unidade_norm=? WHERE rowid=?",
        [(chave(r["descricao"]), normalizar_unidade(r["unidade"]), r["rowid"]) for r in linhas],
    )
    con.commit()
