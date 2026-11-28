"""Linha de comando: python -m radar <comando>"""

from __future__ import annotations

import argparse
import sys
from datetime import date, timedelta

from . import cmed, coleta, relatorio, resultados, sobrepreco
from .db import conectar


def _data(s: str) -> date:
    return date.fromisoformat(s)


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="radar", description="Radar de Licitações: indícios de sobrepreço no PNCP")
    p.add_argument("--db", default="data/radar.db", help="arquivo SQLite (padrão: data/radar.db)")
    sub = p.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("coletar", help="baixa compras e itens do PNCP")
    c.add_argument("--uf", nargs="+", required=True, help="siglas das UFs, ex.: MG SP")
    c.add_argument("--de", type=_data, default=date.today() - timedelta(days=30), help="AAAA-MM-DD")
    c.add_argument("--ate", type=_data, default=date.today(), help="AAAA-MM-DD")
    c.add_argument("--modalidades", type=int, nargs="+", default=[6, 7, 8],
                   help="códigos de modalidade (padrão: 6 7 8 = pregões e dispensa)")
    c.add_argument("--workers", type=int, default=8)

    a = sub.add_parser("analisar", help="detecta sobrepreço nos itens coletados")
    a.add_argument("--servicos", action="store_true", help="inclui serviços (padrão: só materiais)")
    a.add_argument("--renormalizar", action="store_true", help="recalcula as chaves dos itens antes")

    m = sub.add_parser("cmed", help="carrega a lista de preços da CMED (teto legal de medicamentos)")
    m.add_argument("arquivo", nargs="?", help="planilha lista_pmvg_*.xlsx de gov.br/anvisa (cmed/precos)")
    m.add_argument("--baixar", action="store_true", help="baixa a lista mais recente da página da CMED")
    m.add_argument("--exportar", metavar="JSON", help="salva os tetos calculados num JSON compacto")
    m.add_argument("--importar", metavar="JSON", help="carrega os tetos de um JSON salvo com --exportar")

    r = sub.add_parser("resultados", help="busca vencedores dos itens com alerta")
    r.add_argument("--limite", type=int, help="máximo de itens a buscar")
    r.add_argument("--workers", type=int, default=8)

    g = sub.add_parser("relatorio", help="gera o site estático em site/")
    g.add_argument("--saida", default="site")
    g.add_argument("--limite", type=int, default=1000)
    g.add_argument("--verificacoes", default="verificacoes.csv",
                   help="CSV (;) com id, veredito, explicacao, verificado_em das verificações manuais")
    g.add_argument("--repositorio", help="dono/repo no GitHub (padrão: $GITHUB_REPOSITORY)")

    args = p.parse_args(argv)
    con = conectar(args.db)

    if args.cmd == "coletar":
        n = coleta.coletar_compras(con, args.de, args.ate, args.uf, args.modalidades)
        print(f"{n} compras listadas; baixando itens...", file=sys.stderr)
        n = coleta.coletar_itens(con, args.workers)
        print(f"{n} itens coletados.")
    elif args.cmd == "analisar":
        if args.renormalizar:
            coleta.recalcular_chaves(con)
        n = sobrepreco.analisar(con, args.servicos)
        n_cmed = cmed.aplicar(con)
        print(f"{n} alertas por comparação entre órgãos; {n_cmed} itens acima do teto CMED.")
    elif args.cmd == "cmed":
        if args.importar:
            print(f"{cmed.importar(con, args.importar)} tetos importados de {args.importar}.")
        elif args.arquivo or args.baixar:
            arquivo = cmed.baixar_lista() if args.baixar else args.arquivo
            print(f"{cmed.carregar(con, arquivo)} tetos (substância + concentração) carregados de {arquivo}.")
        elif not args.exportar:
            p.error("informe o arquivo, --baixar ou --importar")
        if args.exportar:
            print(f"{cmed.exportar(con, args.exportar)} tetos exportados para {args.exportar}.")
    elif args.cmd == "resultados":
        print(f"{resultados.buscar(con, args.workers, args.limite)} itens consultados.")
    elif args.cmd == "relatorio":
        n = relatorio.gerar(con, args.saida, args.limite, args.verificacoes, args.repositorio)
        print(f"{n} alertas em {args.saida}/index.html")


if __name__ == "__main__":
    main()
