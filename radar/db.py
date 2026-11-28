"""Armazenamento local em SQLite."""

from __future__ import annotations

import sqlite3
from pathlib import Path

ESQUEMA = """
CREATE TABLE IF NOT EXISTS compras (
    id                TEXT PRIMARY KEY,      -- numeroControlePNCP
    cnpj_orgao        TEXT NOT NULL,
    ano               INTEGER NOT NULL,
    sequencial        INTEGER NOT NULL,
    orgao_nome        TEXT,
    unidade_nome      TEXT,
    uf                TEXT,
    municipio         TEXT,
    codigo_ibge       TEXT,
    esfera            TEXT,
    modalidade_id     INTEGER,
    modalidade_nome   TEXT,
    objeto            TEXT,
    valor_estimado    REAL,
    valor_homologado  REAL,
    data_publicacao   TEXT,
    link_origem       TEXT,
    itens_coletados   INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS itens (
    compra_id               TEXT NOT NULL REFERENCES compras(id),
    numero_item             INTEGER NOT NULL,
    descricao               TEXT,
    unidade                 TEXT,
    quantidade              REAL,
    valor_unitario_estimado REAL,
    valor_total             REAL,
    material_servico        TEXT,
    orcamento_sigiloso      INTEGER,
    tem_resultado           INTEGER,
    situacao                TEXT,
    chave                   TEXT,          -- assinatura normalizada para comparação
    unidade_norm            TEXT,
    PRIMARY KEY (compra_id, numero_item)
);
CREATE INDEX IF NOT EXISTS idx_itens_chave ON itens(chave, unidade_norm);

CREATE TABLE IF NOT EXISTS resultados (
    compra_id                 TEXT NOT NULL,
    numero_item               INTEGER NOT NULL,
    sequencial                INTEGER NOT NULL,
    fornecedor_ni             TEXT,
    fornecedor_nome           TEXT,
    porte                     TEXT,
    quantidade                REAL,
    valor_unitario_homologado REAL,
    valor_total_homologado    REAL,
    data_resultado            TEXT,
    PRIMARY KEY (compra_id, numero_item, sequencial)
);

CREATE TABLE IF NOT EXISTS resultados_buscados (
    compra_id   TEXT NOT NULL,
    numero_item INTEGER NOT NULL,
    PRIMARY KEY (compra_id, numero_item)
);

CREATE TABLE IF NOT EXISTS alertas (
    compra_id         TEXT NOT NULL,
    numero_item       INTEGER NOT NULL,
    chave             TEXT,
    unidade_norm      TEXT,
    valor_unitario    REAL,
    mediana           REAL,
    razao             REAL,
    z_robusto         REAL,
    excesso_estimado  REAL,   -- (preço - mediana) * quantidade
    grupo_n           INTEGER,
    grupo_orgaos      INTEGER,
    confianca         TEXT,   -- 'alta' | 'media' | 'generica' | 'possivel_erro_unidade'
    teto_cmed         REAL,   -- teto legal por unidade (CMED), quando o item é medicamento casado
    teto_exemplo      TEXT,   -- apresentação da CMED que define o teto
    fonte             TEXT,   -- 'pares' | 'cmed' | 'pares+cmed'
    PRIMARY KEY (compra_id, numero_item)
);

-- Teto por unidade (maior Preço Fábrica) por substância e concentração.
CREATE TABLE IF NOT EXISTS teto_cmed (
    nucleo        TEXT NOT NULL,   -- termos da substância sem o sal, ordenados
    concentracao  TEXT NOT NULL,   -- ex.: 100mg
    teto          REAL NOT NULL,
    apresentacoes INTEGER,
    substancia    TEXT,
    exemplo       TEXT,
    PRIMARY KEY (nucleo, concentracao)
);

-- Itens de outros órgãos usados como referência de cada alerta (um por órgão).
CREATE TABLE IF NOT EXISTS alerta_vizinhos (
    compra_id       TEXT NOT NULL,
    numero_item     INTEGER NOT NULL,
    viz_compra_id   TEXT NOT NULL,
    viz_numero_item INTEGER NOT NULL,
    similaridade    REAL
);
CREATE INDEX IF NOT EXISTS idx_viz ON alerta_vizinhos(compra_id, numero_item);
"""


def conectar(caminho: str | Path = "data/radar.db") -> sqlite3.Connection:
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(caminho)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA foreign_keys=ON")
    con.executescript(ESQUEMA)
    _migrar(con)
    return con


def _migrar(con: sqlite3.Connection) -> None:
    """Adiciona colunas novas a bancos criados por versões anteriores."""
    existentes = {r["name"] for r in con.execute("PRAGMA table_info(alertas)")}
    for coluna, tipo in (("teto_cmed", "REAL"), ("teto_exemplo", "TEXT"), ("fonte", "TEXT")):
        if coluna not in existentes:
            con.execute(f"ALTER TABLE alertas ADD COLUMN {coluna} {tipo}")
    con.commit()
