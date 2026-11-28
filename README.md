# Radar de Licitações

**Detecção automática de indícios de sobrepreço em compras públicas brasileiras, a partir de dados abertos.**

Desde 2023, o [Portal Nacional de Contratações Públicas (PNCP)](https://pncp.gov.br) concentra as licitações,
dispensas e contratos de todos os órgãos públicos do país (União, estados e mais de 5 mil municípios)
com API aberta. São dezenas de milhares de compras por mês, e praticamente ninguém compara
sistematicamente os preços entre elas.

O Radar faz isso: para cada item comprado, encontra o mesmo item comprado por outros órgãos e aponta
quando o preço está muito fora da curva.

> Fenobarbital 100mg, comprimido: **R$ 2,97** estimados por uma prefeitura para 50.000 unidades.
> Outros 6 órgãos estimaram o mesmo medicamento com mediana de **R$ 0,24**. Isso é **12× a referência**
> e cerca de **R$ 136 mil** acima do esperado.

## ⚠️ Indício não é acusação

O Radar aponta itens que **merecem verificação**, não irregularidades comprovadas. Especificação técnica
diferente, frete para regiões remotas, quantidades muito pequenas e erros de cadastro explicam muitos
casos. Todo alerta traz o link para o edital original e as compras usadas como comparação, para que
qualquer pessoa confira o raciocínio.

## Como funciona

```
PNCP (API pública)                        SQLite local                 site/ estático
───────────────────                       ────────────                 ──────────────
contratações ──► coletar ──► compras, itens ──► analisar ──► alertas ──► relatorio ──► index.html
                                                   │                                    alertas.csv
                                    resultados ◄───┘ (vencedor e preço homologado,
                                                      só para os itens com alerta)
```

### O problema central: o mesmo produto escrito de mil jeitos

Prefeituras raramente usam catálogo padronizado. O mesmo produto aparece como `FENOBARBITAL 100 MG COMPRIMIDO`,
`Fenobarbital comprimido 100mg` e `FENOBARBITAL 100MG.`. Para comparar preços, o Radar:

1. **Normaliza** a descrição: remove acentos e palavras irrelevantes, expande abreviações (`esf.` → `esferografica`)
   e cola números às unidades (`2,5 mm` → `2.5mm`, `60 litros` → `60l`, `nº 08` → `n08`, `c/ 50` → `c50`).
2. **Separa em blocos** que só contêm itens realmente comparáveis, com:
   - a mesma unidade de fornecimento (`UN`, `Unidade (UN)` e `UNID` contam como a mesma);
   - **exatamente** as mesmas especificações numéricas, então cabo de 10mm nunca é comparado com cabo de 240mm;
   - o mesmo nome de produto (primeiro termo), então "vaso sanitário" não é comparado com "vassoura para vaso sanitário".
3. **Encontra vizinhos** dentro de cada bloco por similaridade de cosseno TF-IDF, com peso maior nos primeiros
   termos da descrição.

### Estatística robusta

- **Referência:** é a mediana dos preços *típicos de cada órgão vizinho*. Um órgão que compra o mesmo item
  40 vezes conta uma vez só.
- **Dispersão:** é medida pelo MAD (desvio absoluto mediano) em escala log, que é robusto a outliers.
  O próprio item suspeito não distorce a referência.
- **Critérios de alerta:** o item precisa ter pelo menos **5 órgãos** comparáveis, custar **≥ 3× a referência** e
  ter **z-robusto ≥ 3,5**.
- **Confiança:** é "alta" quando há 10 ou mais órgãos de referência com preços coerentes entre si.
  Razões acima de 50× são marcadas como **possível erro de unidade** (por exemplo, preço da caixa cadastrado
  como preço da unidade) e ficam separadas.
- **Ordenação:** pelo **valor acima da referência**, ou seja, (preço − referência) × quantidade.

Descrições sem nenhum número ("FILTRO DE COMBUSTÍVEL", "IMPRESSORA MULTIFUNCIONAL") podem esconder produtos
muito diferentes. Os alertas desses itens ficam numa categoria à parte, **descrição genérica**, e não entram nos totais.

### Medicamentos: teto legal da CMED

Para medicamentos existe uma referência que dispensa estatística: o **Preço Fábrica (PF)** publicado mensalmente pela
[CMED/Anvisa](https://www.gov.br/anvisa/pt-br/assuntos/medicamentos/cmed/precos) é o preço máximo pelo qual fabricantes e
distribuidores podem vender a entes públicos. Para alguns produtos, o teto para o governo é ainda menor (PMVG).

O Radar calcula o teto por unidade **da forma mais favorável possível ao órgão comprador**:

- usa o maior PF entre todas as alíquotas de ICMS;
- usa o maior valor por unidade entre **todas** as apresentações e laboratórios da mesma substância e concentração,
  inclusive a marca de referência;
- considera só comprimidos, cápsulas e drágeas cotados por unidade;
- descarta descrições que falam em caixa, frasco ou embalagem e itens que podem ser associações (por exemplo, sacubitril + valsartana);
- só alerta acima de 125% do teto, com folga para o reajuste anual.

Mesmo assim, o caso mais comum que sobra é o **preço da caixa cadastrado como unidade**. Por isso, razões acima de
3× o teto em unidade ambígua ("UN"), ou de 10× em "comprimido", vão para "possível erro de unidade".

### Estimado × homologado

Para os itens sinalizados, o Radar busca o **vencedor e o preço homologado**. Cada alerta fica numa destas situações:

| Situação | Significado |
|---|---|
| **Confirmado no resultado** | O preço homologado também ficou ≥ 3× a referência. É o caso mais grave. |
| **Sem resultado ainda** | A licitação ainda não tem vencedor publicado. Vale acompanhar. |
| **Corrigido na disputa** | A estimativa estava inflada, mas a competição derrubou o preço. Indica pesquisa de preços mal feita, sem dano consumado. |

## Primeiros resultados: Minas Gerais, outubro de 2026

| | |
|---|---|
| Compras analisadas (pregões e dispensas) | 8.424 |
| Itens | 159.258 |
| Órgãos públicos | 1.326 |
| Alertas (alta e média confiança) | 168 |
| Medicamentos estimados acima do **teto legal da CMED** | 88 |
| Estimativas infladas que **a disputa corrigiu** | 69 |
| Sem resultado ainda | 96 (R$ 932 mil estimados acima da referência) |
| Confirmados no resultado | 3 |

Um achado interessante: **no pregão eletrônico, a competição funciona**. Na maioria dos casos em que o órgão
estimou um medicamento a 5–20× o preço de mercado, os licitantes derrubaram o valor até perto da referência.
O risco maior está onde não há disputa, ou seja, dispensas, inexigibilidades e licitações com um único
participante. Esse é o próximo foco do projeto.

## Uso

Requer Python 3.10+.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

# 1. Coleta (pregões e dispensas de MG em outubro/2026)
radar coletar --uf MG --de 2026-10-01 --ate 2026-10-31 --modalidades 6 7 8

# 2. Detecção de sobrepreço
radar analisar

# 3. Teto legal de medicamentos: baixa a lista mais recente da CMED/Anvisa
#    (ou: radar cmed --importar dados/teto_cmed.json, os tetos já calculados no repositório)
radar cmed --baixar
radar analisar          # rode de novo para aplicar o teto

# 4. Vencedores dos itens sinalizados
radar resultados

# 5. Site estático em site/index.html (+ alertas.csv e feed RSS alertas.xml)
radar relatorio
```

A coleta pode ser interrompida e retomada: compras já baixadas são puladas.

Cada município tem um link próprio para compartilhar, por exemplo `index.html#mun=Guarda-Mor` ou
`index.html#mun=Jaíba&status=confirmado`.

Modalidades: `4`/`5` concorrência eletrônica/presencial, `6`/`7` pregão eletrônico/presencial,
`8` dispensa, `9` inexigibilidade.

## Execução diária (GitHub Actions)

O workflow [`.github/workflows/radar.yml`](.github/workflows/radar.yml) roda todo dia às 6h (horário de Brasília). Ele coleta
os últimos 3 dias, baixa a lista da CMED, analisa e gera o painel. O banco SQLite fica no cache do Actions entre execuções.

- **Primeira execução:** dispare manualmente em *Actions → Radar diário → Run workflow*, com `dias = 35`.
- **CMED:** o gov.br costuma bloquear conexões vindas do GitHub Actions. O workflow usa então
  `dados/teto_cmed.json`. Para atualizar esse arquivo, uma vez por mês, rode localmente
  `radar cmed --baixar --exportar dados/teto_cmed.json` e faça commit.
- **Publicação:** o painel só vai para o GitHub Pages quando a variável do repositório `PUBLICAR_PAINEL` for `true`
  (*Settings → Secrets and variables → Actions → Variables*). Até lá, ele fica disponível como artefato de cada execução,
  para revisão.

## Verificação à mão

Alertas conferidos no edital original entram num arquivo `verificacoes.csv` (separado por `;`), com as colunas
`id;municipio;descricao;veredito;explicacao;verificado_em`. O `id` é o mesmo do `alertas.csv`
(`<numeroControlePNCP>#<numeroItem>`). Os vereditos são "Indício se sustenta", "Explicável",
"Erro de comparação ou de cadastro" e "Não consegui concluir".

O painel mostra um selo em cada alerta verificado e publica a taxa de acerto. Alertas derrubados na verificação
saem dos totais. O relatório lê `verificacoes.csv` da raiz do repositório, ou outro caminho em
`radar relatorio --verificacoes CAMINHO`.

> Só faça commit do `verificacoes.csv` quando os órgãos citados tiverem sido procurados: o arquivo cita municípios pelo nome.

## Como ajudar

Abra uma issue **"Verificar um alerta"** e confira um caso no edital original, ou peça uma região com
**"Quero minha cidade ou meu estado"**.

## Limitações conhecidas

- **Comparação por texto:** descrições genéricas ("CAIXA DE SOM") podem agrupar produtos de faixas de preço
  diferentes. O critério de confiança e a lista de comparáveis existem para tornar isso visível.
- **Preço estimado × preço pago:** a análise principal usa o preço *estimado* do edital. O homologado é
  buscado depois, para confirmar.
- **Cobertura:** depende de os órgãos publicarem no PNCP, que é obrigatório pela Lei 14.133/2021, mas
  a adesão ainda é desigual.

## Roadmap

- [ ] **Empresas de fachada:** cruzar o CNPJ dos vencedores com a base aberta da Receita Federal (data de abertura,
      capital social, CNAE) e sinalizar empresa aberta pouco antes do contrato ou capital incompatível com o valor.
- [ ] **Indícios de cartel:** grafo de sócios, endereços e telefones em comum entre licitantes concorrentes,
      e rodízio de vencedores.
- [ ] **Agrupamento semântico:** usar embeddings ou LLM para casar descrições muito diferentes do mesmo produto.
- [x] **Teto legal de medicamentos (CMED)**, por substância e concentração.
- [x] **Link por município** e feed RSS.
- [ ] **Execução diária:** GitHub Actions coletando e publicando o painel no GitHub Pages.
- [ ] **Alertas por e-mail** para jornalistas, vereadores e observatórios sociais.
- [ ] **Medicamentos via CATMAT:** usar os dados abertos do [Medicamentos Transparentes](https://medicamentos.transparencia.org.br/)
      (Transparência Brasil), que já casam itens do PNCP com o catálogo, no lugar da comparação de texto.

## Inspiração

[Operação Serenata de Amor](https://serenata.ai) (2016), que aplicou ideia semelhante aos reembolsos da
Cota Parlamentar.

## Licença

MIT. Os dados são públicos, fornecidos pelo PNCP.
