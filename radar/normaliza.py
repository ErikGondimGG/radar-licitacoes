"""Normalização das descrições de itens.

Prefeituras descrevem o mesmo produto de mil jeitos ("CANETA ESF. AZUL",
"Caneta esferográfica azul - cx c/ 50"). Para comparar preços, cada item vira
uma *chave*: os primeiros termos relevantes da descrição, sem acentos,
stopwords nem pontuação, com números e unidades de medida colados
("10 mm" -> "10mm").

A chave é propositalmente conservadora: números entram na chave, então
"cabo 10mm" e "cabo 240mm" nunca são comparados entre si. Itens de
especificação diferente que acabam no mesmo grupo são o principal risco de
falso positivo; ver ROADMAP no README (agrupamento semântico).
"""

from __future__ import annotations

import re
import unicodedata

TERMOS_NA_CHAVE = 6

STOPWORDS = {
    "a", "o", "as", "os", "de", "da", "do", "das", "dos", "e", "em", "para", "p", "com", "c",
    "s", "por", "no", "na", "nos", "nas", "ao", "um", "uma", "tipo", "marca", "modelo",
    "referencia", "ref", "similar", "equivalente", "ou", "superior", "qualidade", "cor",
    "aprox", "aproximadamente", "minimo", "maximo", "cerca", "conforme", "termo", "edital",
    "especificacao", "especificacoes", "item", "produto", "unidade", "und", "un", "material",
}

ABREVIACOES = {
    "esf": "esferografica", "esfer": "esferografica", "fem": "feminino", "masc": "masculino",
    "pct": "pacote", "pcte": "pacote", "cx": "caixa", "gde": "grande", "peq": "pequeno",
    "med": "medio", "aut": "automatico", "elet": "eletrico", "flex": "flexivel",
    "galv": "galvanizado", "inox": "inoxidavel", "comp": "comprimido", "comps": "comprimido",
    "amp": "ampola", "sol": "solucao", "inj": "injetavel", "susp": "suspensao",
}

UNIDADES_MEDIDA = (
    r"(mililitros?|litros?|gramas?|quilos?|kilos?|metros?|centimetros?|milimetros?|polegadas?|volts?|watts?"
    r"|mm|cm|m|km|ml|l|lt|g|kg|mg|mcg|ui|v|w|kw|a|mah|gb|tb|pol|awg|%)"
)
# Grafias por extenso -> símbolo, para que "60 litros" e "60l" virem o mesmo termo.
MEDIDA_CANONICA = {
    "mililitro": "ml", "mililitros": "ml", "litro": "l", "litros": "l", "lt": "l",
    "grama": "g", "gramas": "g", "quilo": "kg", "quilos": "kg", "kilo": "kg", "kilos": "kg",
    "metro": "m", "metros": "m", "centimetro": "cm", "centimetros": "cm",
    "milimetro": "mm", "milimetros": "mm", "polegada": "pol", "polegadas": "pol",
    "volt": "v", "volts": "v", "watt": "w", "watts": "w",
}

UNIDADES = {
    "un": "un", "und": "un", "unid": "un", "unidade": "un", "unidades": "un", "unit": "un",
    "uni": "un", "unid.": "un", "unds": "un", "pc": "un", "pç": "un", "peca": "un", "peça": "un", "pecas": "un", "ud": "un", "u": "un",
    "cx": "cx", "caixa": "cx", "cxa": "cx",
    "pct": "pct", "pacote": "pct", "pcte": "pct", "pc.": "pct",
    "kg": "kg", "quilo": "kg", "kilo": "kg", "quilograma": "kg", "kilograma": "kg",
    "g": "g", "grama": "g",
    "l": "l", "lt": "l", "litro": "l", "litros": "l",
    "ml": "ml",
    "m": "m", "mt": "m", "mts": "m", "metro": "m", "metros": "m", "ml.": "m",
    "m2": "m2", "m²": "m2", "metro quadrado": "m2",
    "m3": "m3", "m³": "m3",
    "rl": "rolo", "rolo": "rolo",
    "fr": "frasco", "frasco": "frasco", "fco": "frasco",
    "resma": "resma", "rsm": "resma",
    "par": "par", "pr": "par",
    "kit": "kit", "jg": "jogo", "jogo": "jogo",
    "gl": "galao", "galao": "galao", "galão": "galao",
    "sc": "saco", "saco": "saco",
    "amp": "ampola", "ampola": "ampola",
    "cp": "comprimido", "comp": "comprimido", "comprimido": "comprimido", "cpr": "comprimido",
    "mes": "mes", "mês": "mes", "meses": "mes",
    "hora": "hora", "h": "hora", "hr": "hora", "horas": "hora",
    "dia": "dia", "diaria": "dia", "diária": "dia",
    "km": "km", "servico": "servico", "serviço": "servico", "sv": "servico",
}


def sem_acentos(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))


def normalizar_unidade(unidade: str | None) -> str:
    if not unidade:
        return "?"
    u = unidade.strip().lower()
    if u in UNIDADES:
        return UNIDADES[u]
    u = sem_acentos(u).strip(" .")
    m = re.search(r"\(([^)]+)\)", u)            # "unidade (un)" -> "un"
    if m and m.group(1).strip() in UNIDADES:
        return UNIDADES[m.group(1).strip()]
    return UNIDADES.get(u, u)


def tokens(descricao: str) -> list[str]:
    t = sem_acentos(descricao.lower())
    t = re.sub(r"\b(\d{1,3})(?:\.(\d{3}))+\b(?![.,]\d)",              # 48.000 -> 48000
               lambda m: m.group(0).replace(".", ""), t)
    t = re.sub(r"(\d),(\d)", r"\1.\2", t)                              # 1,5 -> 1.5
    t = re.sub(r"\b0+(\d)", r"\1", t)                                  # 04 -> 4
    t = re.sub(r"\b(?:c/\s*|com\s+|contendo\s+|embalagem\s+(?:com\s+)?|pacote\s+(?:com\s+)?|caixa\s+(?:com\s+)?)?"
               r"(\d+)\s*(?:unidades|unid|und|un|pecas|folhas|fls|saches|envelopes|copos)\b",
               r" c\1 ", t)                                            # 48 unidades -> c48
    t = re.sub(r"(\d+)\s*/\s*(\d+)", r"\1/\2", t)                      # 1 / 2 -> 1/2
    t = re.sub(r"(\d+)\s+(\d+/\d+)", r"\1_\2", t)                      # 2 1/2 -> 2_1/2
    t = re.sub(r"(\d+(?:_\d+)?(?:/\d+)?)\s*(?:\"|''|”|″)", r"\1pol", t)  # 2" -> 2pol
    t = re.sub(                                                          # 10 mm -> 10mm
        rf"(\d+(?:_\d+)?(?:[./]\d+)?)\s*{UNIDADES_MEDIDA}(?![a-z0-9])",
        lambda m: m.group(1) + MEDIDA_CANONICA.get(m.group(2), m.group(2)),
        t,
    )
    t = re.sub(r"\bn\s*(?:o|°|\.)?\s*(\d+)\b", r"n\1", t)              # nº 08 -> n08 (calibre/tamanho)
    t = re.sub(r"\bs/\s*(?=[a-z])", "sem ", t)                          # s/ gas -> sem gas
    t = re.sub(r"\b(c|p|s)/\s*", r"\1_", t)                            # c/ 50 -> c_50
    t = re.sub(r"[^a-z0-9._/ ]+", " ", t)
    t = re.sub(r"(?<!\d)/|/(?!\d)", " ", t)                            # mantém só "/" de frações
    saida = []
    for tok in t.split():
        tok = tok.strip("._")
        if not tok:
            continue
        if tok.startswith(("c_", "p_", "s_")):
            # "c/ 50" (contém 50) vira "c50"; "c/ tampa" vira "tampa".
            resto = tok[2:]
            if resto[:1].isdigit():
                saida.append("c" + resto)
                continue
            tok = resto
        tok = ABREVIACOES.get(tok, tok)
        if tok in STOPWORDS or (len(tok) == 1 and not tok.isdigit()):
            continue
        saida.append(tok)
    return saida


def chave(descricao: str | None, n: int = TERMOS_NA_CHAVE) -> str | None:
    if not descricao:
        return None
    tk = tokens(descricao)
    if len(tk) < 2:
        return None
    return " ".join(tk[:n])
