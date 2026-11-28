"""Teto legal de preço de medicamentos (CMED/Anvisa).

O Preço Fábrica (PF) publicado pela CMED é o preço máximo pelo qual fabricantes
e distribuidores podem vender um medicamento, inclusive a entes públicos; para
alguns produtos o teto para o governo é ainda menor (PMVG). Um item homologado
acima do PF não depende de nenhuma estatística: passou do teto legal.

Para não acusar à toa, o teto por unidade é calculado da forma mais generosa
possível para o órgão comprador:

  * teto aplicável ao governo: PMVG para produtos sujeitos ao CAP (Coeficiente
    de Adequação de Preços), PF para os demais; sempre o maior entre todas as
    alíquotas de ICMS (inclusive 23%);
  * maior valor por unidade entre TODAS as apresentações e laboratórios com a
    mesma substância e concentração (marca de referência incluída);
  * só formas sólidas orais (comprimido, cápsula, drágea), em que "unidade"
    é inequívoca;
  * só itens de substância única cuja descrição tenha exatamente uma
    concentração (associações como "50mg + 12,5mg" ficam de fora), e que não
    citem todas as substâncias de alguma associação registrada na CMED
    ("SACUBITRIL VALSARTANA 100MG" pode ser o Entresto, que é associação);
  * só itens cotados por unidade (comprimido, cápsula ou "un" sem menção a
    caixa, frasco ou embalagem): preço de caixa cadastrado como unidade é o
    erro de cadastro mais comum.

Fonte: https://www.gov.br/anvisa/pt-br/assuntos/medicamentos/cmed/precos
"""

from __future__ import annotations

import re
import sys
from collections import defaultdict
from pathlib import Path

from .normaliza import sem_acentos, tokens

MARGEM = 1.25   # só alerta acima de 125% do teto (folga para reajuste anual e arredondamentos)
# Acima destas razões, o mais provável é preço de caixa cadastrado como unidade.
RAZAO_ERRO_UN_AMBIGUA = 3.0     # unidade "un"
RAZAO_ERRO_UN_EXPLICITA = 10.0  # unidade "comprimido", "cápsula"...

# Palavras de sal/forma química que não identificam a substância.
SAIS = {
    "cloridrato", "dicloridrato", "maleato", "acetato", "sulfato", "fosfato", "difosfato", "citrato",
    "besilato", "mesilato", "succinato", "tartarato", "bitartarato", "bromidrato", "fumarato",
    "hemifumarato", "valerato", "propionato", "dipropionato", "nitrato", "lactato", "gluconato",
    "sodico", "sodica", "potassico", "potassica", "calcico", "calcica", "magnesico", "magnesica",
    "monoidratado", "monoidratada", "diidratado", "diidratada", "triidratado", "trihidratada",
    "trihidratado", "hidratado", "hidratada", "anidro", "anidra", "de", "base",
}
FORMA_SOLIDA = re.compile(r"\b(COM|CAP|DRG)\b")
DESC_SOLIDA = re.compile(r"\b(comprimidos?|comp|cpr?|capsulas?|caps|drageas?)\b")
DESC_EMBALAGEM = re.compile(
    r"\b(caixas?|cx|embalage(m|ns)|frascos?|blister|cartela|envelope|solucao|suspensao|xarope|gotas|"
    r"injetavel|ampolas?|creme|pomada|bisnaga|c/\s*\d+|com\s+\d+\s+(comprimidos|capsulas))\b"
)
UNIDADES_POR_DOSE = {"comprimido", "capsula", "cp", "cps", "cap", "caps", "comp", "cpr", "drg", "dragea"}


def nucleo_substancia(substancia: str) -> frozenset[str]:
    return frozenset(t for t in tokens(substancia) if t not in SAIS and not t[0].isdigit())


def _preco(v) -> float | None:
    if v is None:
        return None
    s = str(v).replace("*", "").replace(".", "").replace(",", ".").strip()
    try:
        return float(s)
    except ValueError:
        return None


def _unidades(apresentacao: str) -> int | None:
    a = apresentacao.replace("\xa0", " ")
    xs = re.findall(r"\bX\s+(\d+)", a)
    if not xs:
        return None
    n = int(xs[-1])
    mult = re.search(r"\b(?:CT|CX)\s+(\d+)\s+(?:BL|STR|ENV|BLT)\b", a)
    if mult:
        n *= int(mult.group(1))
    return n or None


PAGINA_CMED = "https://www.gov.br/anvisa/pt-br/assuntos/medicamentos/cmed/precos"


def baixar_lista(pasta: str | Path = "data/cmed") -> Path:
    """Baixa a lista de preços (PF/PMVG) mais recente publicada na página da CMED."""
    import urllib.request

    def abrir(url: str):
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (radar-licitacoes)"})
        return urllib.request.urlopen(req, timeout=120)

    html = abrir(PAGINA_CMED).read().decode("utf-8", "replace")
    links = re.findall(r'href="([^"]*lista_pmvg_(\d{8})[^"]*\.xlsx[^"]*)"', html)
    if not links:
        raise RuntimeError(f"Nenhuma lista_pmvg_*.xlsx encontrada em {PAGINA_CMED}")
    href, data = max(links, key=lambda x: x[1])
    url = href if href.startswith("http") else "https://www.gov.br" + href
    destino = Path(pasta) / f"lista_pmvg_{data}.xlsx"
    if not destino.exists():
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_bytes(abrir(url).read())
    return destino


def carregar(con, arquivo: str | Path) -> int:
    import openpyxl

    wb = openpyxl.load_workbook(arquivo, read_only=True)
    ws = wb["Lista PMVG"]
    ws.reset_dimensions()
    linhas = ws.iter_rows(values_only=True)
    cab = next(linhas)
    idx = {nome: i for i, nome in enumerate(cab)}
    cols_pf = [i for nome, i in idx.items() if str(nome).startswith("PF ") and "Sem Impostos" not in str(nome)]
    cols_pmvg = [i for nome, i in idx.items() if str(nome).startswith("PMVG ") and "Sem Impostos" not in str(nome)]

    tetos: dict[tuple, dict] = {}
    combos: set[str] = set()
    for r in linhas:
        subst, apres = r[idx["SUBSTÂNCIA"]], r[idx["APRESENTAÇÃO"]]
        if not subst or not apres:
            continue
        if ";" in subst:
            combos.add(" ".join(sorted(nucleo_substancia(subst.replace(";", " ")))))
            continue
        if not FORMA_SOLIDA.search(apres):
            continue
        if "+" in apres.split(" X ")[0]:
            continue
        conc = [t for t in tokens(apres.split(" X ")[0])[:3] if re.match(r"^\d+(\.\d+)?(mg|mcg|g|ui)$", t)]
        unidades = _unidades(apres)
        # Produto sujeito ao CAP: o teto em vendas ao governo é o PMVG. Senão, o PF.
        cap = str(r[idx["CAP"]] or "").strip().lower() == "sim"
        pf = max((p for p in (_preco(r[i]) for i in (cols_pmvg if cap else cols_pf)) if p), default=None)
        if len(conc) != 1 or not unidades or not pf:
            continue
        nucleo = nucleo_substancia(subst)
        if not nucleo:
            continue
        chave = (" ".join(sorted(nucleo)), conc[0])
        por_un = pf / unidades
        atual = tetos.get(chave)
        if not atual or por_un > atual["teto"]:
            tetos[chave] = {"teto": por_un, "exemplo": f'{r[idx["PRODUTO"]]} {apres} ({"PMVG" if cap else "PF"} máx. R$ {pf:.2f})',
                            "substancia": subst, "n": (atual or {}).get("n", 0) + 1}
        else:
            atual["n"] += 1

    con.execute("DELETE FROM teto_cmed")
    con.executemany(
        "INSERT INTO teto_cmed VALUES (?,?,?,?,?,?)",
        [(k[0], k[1], v["teto"], v["n"], v["substancia"], v["exemplo"]) for k, v in tetos.items()]
        + [(c, "combo", 0, 0, None, None) for c in combos if c],
    )
    con.commit()
    return len(tetos)


def aplicar(con) -> int:
    """Marca itens de medicamento acima do teto CMED; cria alertas novos ou anota os existentes."""
    tetos = defaultdict(list)
    combos = []
    for t in con.execute("SELECT * FROM teto_cmed"):
        nucleo = frozenset(t["nucleo"].split())
        if t["concentracao"] == "combo":
            combos.append(nucleo)
        else:
            tetos[t["concentracao"]].append((nucleo, t))
    if not tetos:
        return 0

    itens = con.execute(
        """SELECT i.compra_id, i.numero_item, i.descricao, i.unidade_norm, i.valor_unitario_estimado AS preco,
                  i.quantidade, a.compra_id AS ja_alerta
           FROM itens i
           LEFT JOIN alertas a ON a.compra_id = i.compra_id AND a.numero_item = i.numero_item
           WHERE i.material_servico = 'M' AND i.valor_unitario_estimado > 0 AND i.orcamento_sigiloso = 0"""
    ).fetchall()

    n = 0
    for it in itens:
        desc = sem_acentos((it["descricao"] or "").lower())
        if DESC_EMBALAGEM.search(desc):
            continue
        if it["unidade_norm"] not in UNIDADES_POR_DOSE and not (it["unidade_norm"] == "un" and DESC_SOLIDA.search(desc)):
            continue
        tk = tokens(it["descricao"])
        concs = {t for t in tk if re.match(r"^\d+(\.\d+)?(mg|mcg|g|ui)$", t)}
        if len(concs) != 1 or "+" in (it["descricao"] or ""):
            continue
        conc = next(iter(concs))
        palavras = set(tk)
        if any(len(c) > 1 and c <= palavras for c in combos):
            continue                  # pode ser uma associação (ex.: Entresto)
        candidatos = [t for nucleo, t in tetos.get(conc, []) if nucleo <= palavras]
        if len(candidatos) != 1:      # nenhum ou ambíguo (ex.: duas substâncias citadas)
            continue
        t = candidatos[0]
        teto = t["teto"]
        if it["preco"] <= teto * MARGEM:
            continue
        razao = it["preco"] / teto
        limite = RAZAO_ERRO_UN_AMBIGUA if it["unidade_norm"] == "un" else RAZAO_ERRO_UN_EXPLICITA
        confianca = "possivel_erro_unidade" if razao >= limite else "alta"
        if it["ja_alerta"]:
            con.execute(
                "UPDATE alertas SET teto_cmed=?, teto_exemplo=?, fonte='pares+cmed' WHERE compra_id=? AND numero_item=?",
                (teto, t["exemplo"], it["compra_id"], it["numero_item"]),
            )
        else:
            con.execute(
                """INSERT INTO alertas (compra_id, numero_item, chave, unidade_norm, valor_unitario, mediana, razao,
                       z_robusto, excesso_estimado, grupo_n, grupo_orgaos, confianca, teto_cmed, teto_exemplo, fonte)
                   VALUES (?,?,?,?,?,?,?,NULL,?,0,0,?,?,?,'cmed')""",
                (it["compra_id"], it["numero_item"], " ".join(tk[:6]), it["unidade_norm"], it["preco"], teto,
                 razao, (it["preco"] - teto) * (it["quantidade"] or 0), confianca, teto, t["exemplo"]),
            )
        n += 1
    con.commit()
    print(f"  {n} itens de medicamento com preço estimado acima do teto CMED", file=sys.stderr)
    return n


def exportar(con, caminho: str | Path) -> int:
    """Salva os tetos já calculados num JSON compacto (para ambientes sem acesso ao gov.br)."""
    import json

    linhas = [dict(r) for r in con.execute("SELECT * FROM teto_cmed ORDER BY nucleo, concentracao")]
    Path(caminho).parent.mkdir(parents=True, exist_ok=True)
    Path(caminho).write_text(json.dumps(linhas, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return len(linhas)


def importar(con, caminho: str | Path) -> int:
    import json

    linhas = json.loads(Path(caminho).read_text(encoding="utf-8"))
    con.execute("DELETE FROM teto_cmed")
    con.executemany(
        "INSERT INTO teto_cmed VALUES (:nucleo,:concentracao,:teto,:apresentacoes,:substancia,:exemplo)", linhas
    )
    con.commit()
    return len(linhas)
