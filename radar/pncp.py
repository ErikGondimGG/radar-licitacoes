"""Cliente mínimo da API pública do PNCP (Portal Nacional de Contratações Públicas).

Só usa a biblioteca padrão. Trata respostas vazias (204), limites de taxa (429)
e instabilidade do servidor (5xx) com novas tentativas e backoff exponencial.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Iterator

CONSULTA = "https://pncp.gov.br/api/consulta/v1"
PNCP = "https://pncp.gov.br/api/pncp/v1"
USER_AGENT = "radar-licitacoes/0.1 (+https://github.com/)"

# Modalidades de contratação (Lei 14.133/2021) mais relevantes para sobrepreço.
MODALIDADES = {
    4: "Concorrência - Eletrônica",
    5: "Concorrência - Presencial",
    6: "Pregão - Eletrônico",
    7: "Pregão - Presencial",
    8: "Dispensa de Licitação",
    9: "Inexigibilidade",
}


class ErroPNCP(RuntimeError):
    pass


def _get(url: str, params: dict[str, Any] | None = None, tentativas: int = 6) -> Any:
    if params:
        url = f"{url}?{urllib.parse.urlencode(params)}"
    espera = 1.0
    for tentativa in range(tentativas):
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                corpo = resp.read()
                return json.loads(corpo) if corpo else None
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if e.code not in (429, 500, 502, 503, 504) or tentativa == tentativas - 1:
                raise ErroPNCP(f"HTTP {e.code} em {url}") from e
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            if tentativa == tentativas - 1:
                raise ErroPNCP(f"Falha de rede em {url}: {e}") from e
        time.sleep(espera)
        espera = min(espera * 2, 30)
    raise ErroPNCP(f"Esgotadas as tentativas em {url}")


def contratacoes(data_inicial: str, data_final: str, modalidade: int, uf: str | None = None) -> Iterator[dict]:
    """Itera as contratações publicadas no período (datas no formato AAAAMMDD)."""
    pagina = 1
    while True:
        params = {
            "dataInicial": data_inicial,
            "dataFinal": data_final,
            "codigoModalidadeContratacao": modalidade,
            "pagina": pagina,
            "tamanhoPagina": 50,
        }
        if uf:
            params["uf"] = uf.upper()
        dados = _get(f"{CONSULTA}/contratacoes/publicacao", params)
        if not dados or not dados.get("data"):
            return
        yield from dados["data"]
        if dados.get("paginasRestantes", 0) <= 0:
            return
        pagina += 1


def itens(cnpj: str, ano: int, sequencial: int) -> list[dict]:
    """Todos os itens de uma contratação."""
    todos: list[dict] = []
    pagina, tamanho = 1, 500
    while True:
        lote = _get(
            f"{PNCP}/orgaos/{cnpj}/compras/{ano}/{sequencial}/itens",
            {"pagina": pagina, "tamanhoPagina": tamanho},
        ) or []
        todos.extend(lote)
        if len(lote) < tamanho:
            return todos
        pagina += 1


def resultados(cnpj: str, ano: int, sequencial: int, numero_item: int) -> list[dict]:
    """Fornecedores vencedores e preços homologados de um item."""
    return _get(f"{PNCP}/orgaos/{cnpj}/compras/{ano}/{sequencial}/itens/{numero_item}/resultados") or []


def link_edital(cnpj: str, ano: int, sequencial: int) -> str:
    return f"https://pncp.gov.br/app/editais/{cnpj}/{ano}/{sequencial}"
