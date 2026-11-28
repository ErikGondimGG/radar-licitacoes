"""Gera o site estático (site/index.html + site/alertas.csv) a partir dos alertas."""

from __future__ import annotations

import csv
import json
from datetime import datetime
from pathlib import Path

from .pncp import link_edital
from .cmed import MARGEM as MARGEM_CMED
from .sobrepreco import RAZAO_MIN

RELEVANTES = ("alta", "media")
MODELO = Path(__file__).with_name("modelo.html")
REPOSITORIO_PADRAO = "ErikGondimGG/radar-licitacoes"

# Vereditos da verificação manual (arquivo de verificações) -> chave usada no painel.
VEREDITOS = {
    "indicio se sustenta": "sustenta",
    "explicavel": "explicavel",
    "erro de comparacao": "erro",
    "erro de comparacao ou de cadastro": "erro",
    "nao consegui concluir": "inconclusivo",
}
DESCARTADOS = ("explicavel", "erro")   # verificados e derrubados: saem dos totais


def _eh_cpf(ni: str | None) -> bool:
    return bool(ni) and len("".join(ch for ch in ni if ch.isdigit())) == 11


def _chave_veredito(texto: str) -> str | None:
    from .normaliza import sem_acentos

    t = sem_acentos((texto or "").lower()).split("(")[0].strip(" .")
    return VEREDITOS.get(t)


def carregar_verificacoes(caminho: str | Path | None) -> dict[str, dict]:
    """Lê o arquivo de verificações manuais (CSV com ; e colunas id, veredito, explicacao, verificado_em)."""
    if not caminho or not Path(caminho).exists():
        return {}
    with open(caminho, encoding="utf-8-sig", newline="") as f:
        linhas = list(csv.DictReader(f, delimiter=";"))
    saida = {}
    for l in linhas:
        chave = _chave_veredito(l.get("veredito", ""))
        if l.get("id") and chave:
            saida[l["id"]] = {"veredito": chave, "explicacao": l.get("explicacao", ""),
                              "data": l.get("verificado_em", "")}
    return saida


def _comparaveis(con, compra_id: str, numero_item: int, n: int = 8) -> list[dict]:
    """Os itens de outros órgãos mais parecidos com o item do alerta."""
    linhas = con.execute(
        """SELECT i.descricao, i.valor_unitario_estimado AS preco, c.orgao_nome, c.municipio, c.uf,
                  c.cnpj_orgao, c.ano, c.sequencial, v.similaridade
           FROM alerta_vizinhos v
           JOIN itens i ON i.compra_id = v.viz_compra_id AND i.numero_item = v.viz_numero_item
           JOIN compras c ON c.id = i.compra_id
           WHERE v.compra_id = ? AND v.numero_item = ?
           ORDER BY v.similaridade DESC LIMIT ?""",
        (compra_id, numero_item, n),
    ).fetchall()
    return [{
        "descricao": r["descricao"], "preco": r["preco"], "orgao": r["orgao_nome"],
        "local": f'{r["municipio"]}/{r["uf"]}', "similaridade": round(r["similaridade"], 2),
        "link": link_edital(r["cnpj_orgao"], r["ano"], r["sequencial"]),
    } for r in linhas]


def gerar(con, saida: str | Path = "site", limite: int = 1000,
          verificacoes: str | Path | None = "verificacoes.csv", repositorio: str | None = None) -> int:
    import os

    saida = Path(saida)
    saida.mkdir(parents=True, exist_ok=True)
    verificados = carregar_verificacoes(verificacoes)
    repositorio = repositorio or os.environ.get("GITHUB_REPOSITORY") or REPOSITORIO_PADRAO

    linhas = con.execute(
        """SELECT a.*, i.descricao, i.quantidade, i.unidade,
                  c.orgao_nome, c.unidade_nome, c.municipio, c.uf, c.modalidade_nome, c.objeto,
                  c.data_publicacao, c.cnpj_orgao, c.ano, c.sequencial,
                  r.fornecedor_nome, r.fornecedor_ni, r.valor_unitario_homologado
           FROM alertas a
           JOIN itens i ON i.compra_id = a.compra_id AND i.numero_item = a.numero_item
           JOIN compras c ON c.id = a.compra_id
           LEFT JOIN resultados r ON r.compra_id = a.compra_id AND r.numero_item = a.numero_item
                AND r.sequencial = (SELECT MIN(sequencial) FROM resultados
                                    WHERE compra_id = a.compra_id AND numero_item = a.numero_item)
"""
    ).fetchall()

    alertas = []
    for r in linhas:
        homolog = r["valor_unitario_homologado"]
        qtd = r["quantidade"] or 0
        teto = r["teto_cmed"]
        por_pares = r["fonte"] in ("pares", "pares+cmed")
        # Referência conservadora: a maior entre a mediana dos órgãos e o teto legal.
        ref = max(r["mediana"], teto or 0)
        if homolog is None:
            status, excesso = "pendente", r["excesso_estimado"]
        elif (teto and homolog > teto * MARGEM_CMED) or (por_pares and homolog / r["mediana"] >= RAZAO_MIN):
            status, excesso = "confirmado", max(0.0, (homolog - ref) * qtd)
        else:
            status, excesso = "corrigido", max(0.0, (homolog - ref) * qtd)
        alertas.append({
            "id": f'{r["compra_id"]}#{r["numero_item"]}',
            "descricao": r["descricao"],
            "unidade": r["unidade"],
            "quantidade": r["quantidade"],
            "preco": r["valor_unitario"],
            "referencia": r["mediana"],
            "razao": round(r["razao"], 1),
            "excesso_estimado": round(r["excesso_estimado"], 2),
            "excesso": round(excesso, 2),
            "status": status,
            "confianca": r["confianca"],
            "grupo_orgaos": r["grupo_orgaos"],
            "orgao": r["orgao_nome"],
            "unidade_orgao": r["unidade_nome"],
            "municipio": r["municipio"],
            "uf": r["uf"],
            "modalidade": r["modalidade_nome"],
            "objeto": r["objeto"],
            "data": (r["data_publicacao"] or "")[:10],
            "link": link_edital(r["cnpj_orgao"], r["ano"], r["sequencial"]),
            # Pessoa física (CPF, 11 dígitos): nome e documento omitidos (LGPD).
            "fornecedor": "Pessoa física (nome omitido)" if _eh_cpf(r["fornecedor_ni"]) else r["fornecedor_nome"],
            "fornecedor_cnpj": "CPF omitido" if _eh_cpf(r["fornecedor_ni"]) else r["fornecedor_ni"],
            "homologado": homolog,
            "razao_homologado": round(homolog / r["mediana"], 1) if homolog else None,
            "fonte": r["fonte"],
            "teto_cmed": teto,
            "teto_exemplo": r["teto_exemplo"],
            "razao_teto": round(r["valor_unitario"] / teto, 1) if teto else None,
            "razao_homologado_teto": round(homolog / teto, 1) if (homolog and teto) else None,
            "comparaveis": _comparaveis(con, r["compra_id"], r["numero_item"]),
            "verificacao": verificados.get(f'{r["compra_id"]}#{r["numero_item"]}'),
        })

    # Verificado à mão e derrubado (explicável ou erro de comparação) não é alerta relevante.
    for a in alertas:
        if a["verificacao"] and a["verificacao"]["veredito"] in DESCARTADOS:
            a["confianca"] = "descartado"

    # Relevantes primeiro; dentro deles: verificados que se sustentam > confirmados no resultado
    # > sem resultado ainda > corrigidos na disputa.
    ordem_status = {"confirmado": 0, "pendente": 1, "corrigido": 2}
    alertas.sort(key=lambda a: (
        a["confianca"] not in RELEVANTES,
        not (a["verificacao"] and a["verificacao"]["veredito"] == "sustenta"),
        ordem_status[a["status"]],
        -a["excesso"],
    ))

    relevantes = [a for a in alertas if a["confianca"] in RELEVANTES]
    conferidos = [v for v in verificados.values() if v["veredito"] != "inconclusivo"]
    resumo = {
        "alertas": len(relevantes),
        "confirmados": sum(a["status"] == "confirmado" for a in relevantes),
        "excesso_confirmado": sum(a["excesso"] for a in relevantes if a["status"] == "confirmado"),
        "pendentes": sum(a["status"] == "pendente" for a in relevantes),
        "excesso_pendente": sum(a["excesso"] for a in relevantes if a["status"] == "pendente"),
        "corrigidos": sum(a["status"] == "corrigido" for a in relevantes),
        "acima_teto": sum(bool(a["teto_cmed"]) for a in relevantes),
        "verificados": len(verificados),
        "verificados_conclusivos": len(conferidos),
        "verificados_sustentam": sum(v["veredito"] == "sustenta" for v in conferidos),
    }
    alertas = alertas[:limite]

    stats = con.execute(
        """SELECT (SELECT COUNT(*) FROM compras WHERE itens_coletados = 1) AS compras,
                  (SELECT COUNT(*) FROM itens) AS itens,
                  (SELECT COUNT(DISTINCT cnpj_orgao) FROM compras) AS orgaos,
                  (SELECT MIN(substr(data_publicacao,1,10)) FROM compras) AS de,
                  (SELECT MAX(substr(data_publicacao,1,10)) FROM compras) AS ate"""
    ).fetchone()
    # Todos os municípios analisados, inclusive os sem alerta: o painel precisa dizer
    # "analisamos N compras daqui e nada saiu da curva" em vez de mostrar uma página vazia.
    municipios = {
        f'{r["municipio"]}/{r["uf"]}': {"compras": r["compras"], "itens": r["itens"]}
        for r in con.execute(
            """SELECT c.municipio, c.uf, COUNT(DISTINCT c.id) AS compras, COUNT(i.numero_item) AS itens
               FROM compras c LEFT JOIN itens i ON i.compra_id = c.id
               WHERE c.itens_coletados = 1 AND c.municipio IS NOT NULL
               GROUP BY c.municipio, c.uf"""
        )
    }
    meta = dict(stats) | resumo | {
        "gerado_em": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "repositorio": repositorio,
        "mantenedor": repositorio.split("/")[0],
        "municipios": municipios,
        "razao_min": RAZAO_MIN,
        "margem_cmed": MARGEM_CMED,
    }

    dados = json.dumps({"meta": meta, "alertas": alertas}, ensure_ascii=False).replace("</", "<\\/")
    html = MODELO.read_text(encoding="utf-8").replace("/*__DADOS__*/null", dados)
    (saida / "index.html").write_text(html, encoding="utf-8")

    campos = ["id", "descricao", "unidade", "quantidade", "preco", "referencia", "razao", "status",
              "excesso", "excesso_estimado", "confianca", "grupo_orgaos", "orgao", "municipio", "uf", "modalidade", "data", "link",
              "fornecedor", "fornecedor_cnpj", "homologado", "razao_homologado", "fonte", "teto_cmed",
              "razao_teto", "razao_homologado_teto", "teto_exemplo", "verificacao"]
    _rss(saida / "alertas.xml", [a for a in alertas if a["confianca"] in RELEVANTES and a["status"] != "corrigido"][:100])

    with open(saida / "alertas.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=campos, extrasaction="ignore")
        w.writeheader()
        w.writerows({**a, "verificacao": (a["verificacao"] or {}).get("veredito", "")} for a in alertas)
    return len(alertas)


def _rss(caminho: Path, alertas: list[dict]) -> None:
    """Feed RSS com os alertas relevantes (confirmados e sem resultado ainda)."""
    from email.utils import format_datetime
    from xml.sax.saxutils import escape

    agora = format_datetime(datetime.now().astimezone())
    itens = []
    for a in alertas:
        ref = f'{a["razao_teto"]}× o teto legal (CMED)' if a["fonte"] == "cmed" else f'{a["razao"]}× a mediana de {a["grupo_orgaos"]} órgãos'
        titulo = f'{a["municipio"]}/{a["uf"]}: {a["descricao"][:90]} ({ref})'
        texto = (f'{a["orgao"]} estimou R$ {a["preco"]:.2f} por {a["unidade"]}. '
                 f'Situação: {a["status"]}. Indício, não acusação: confira o edital.')
        itens.append(
            f"<item><title>{escape(titulo)}</title><link>{escape(a['link'])}</link>"
            f"<guid isPermaLink=\"false\">{escape(a['id'])}</guid><description>{escape(texto)}</description></item>"
        )
    caminho.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0"><channel>'
        "<title>Radar de Licitações</title><link>https://pncp.gov.br</link>"
        "<description>Indícios de sobrepreço em compras públicas (PNCP)</description>"
        f"<lastBuildDate>{agora}</lastBuildDate>{''.join(itens)}</channel></rss>\n",
        encoding="utf-8",
    )
