# Smart Stock

[![CI](https://github.com/FelipeBarboza1990/smart-stock/actions/workflows/ci.yml/badge.svg)](https://github.com/FelipeBarboza1990/smart-stock/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.12-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-0.168-009688)
![React](https://img.shields.io/badge/React-19-61dafb)
![TypeScript](https://img.shields.io/badge/TypeScript-6-3178c6)
![License](https://img.shields.io/badge/license-MIT-green)

Gestão de estoque para uma pequena empresa, com **razão de movimentos** (o saldo nunca é editado, só
derivado), **custo médio ponderado**, **pedidos de compra com recebimento parcial** e **reposição inteligente**:
previsão de demanda por produto, estoque de segurança, ponto de pedido e geração dos pedidos agrupados por fornecedor.

> Projeto de portfólio. A empresa "Empório Vila Serena", os fornecedores, os produtos e os 12 meses de
> movimentação são **dados de demonstração fictícios**, gerados por simulação.

**🔗 Demo online:** <https://felipebarboza1990.github.io/smart-stock/> · usuários `admin` (administrador) e
`operador`, senha `demo1234` (a tela de login mostra e preenche) ·
[API (Swagger)](https://smart-stock-api-eok2.onrender.com/docs)

A API roda no plano gratuito do Render, que hiberna sem uso: **o primeiro acesso pode levar cerca de 50 segundos**
(a tela avisa "Acordando o servidor…"). O banco da demo é recriado a cada reinício, então pode testar à vontade.

![Dashboard](docs/img/dashboard.png)

*English summary at the end.*

## O problema

Em uma loja pequena o estoque costuma viver numa planilha: alguém digita o saldo, outra pessoa corrige "na mão",
ninguém sabe por que o número mudou, o custo da mercadoria é o da última nota e a compra é feita no olho, quando a
prateleira já está vazia. O resultado é ruptura nos itens que mais vendem e dinheiro parado nos que não giram.

## O que o sistema faz

| Recurso | Como funciona |
|---|---|
| Razão de estoque | Toda alteração é um movimento: **entrada, saída, ajuste por contagem e transferência** entre locais (depósito central e loja). O saldo é a soma do razão, por local |
| Sem saldo negativo | Validado dentro da transação com trava de linha (`SELECT … FOR UPDATE`) no PostgreSQL. Testado com 8 saídas simultâneas |
| Custo médio ponderado | Recalculado a cada entrada; saídas valorizadas pelo custo médio do momento (CMV) |
| Auditoria | Cada movimento guarda usuário, data, motivo obrigatório e referência (pedido, PDV, inventário). Alterações de cadastro, usuários e pedidos vão para a trilha de auditoria |
| Cadastros | Produtos (SKU único, unidade, custo, preço, estoque mínimo, prazo de entrega, ativo), categorias, fornecedores e locais, com busca, filtros e paginação |
| Pedidos de compra | Rascunho → enviado → recebido (parcial ou total) ou cancelado. O recebimento gera as entradas e atualiza o custo médio |
| Reposição inteligente | Previsão semanal por produto, estoque de segurança, ponto de pedido e quantidade sugerida considerando o que já está pedido. **"Gerar pedido de compra"** cria um rascunho por fornecedor |
| Backtest da previsão | WAPE, MAPE e viés de 5 modelos nas últimas 12 semanas, visível na tela e no README |
| Curva ABC e alertas | ABC por valor de consumo; alertas de sem estoque, abaixo do mínimo e sem movimento há N dias |
| Dashboard | Valor do estoque, itens abaixo do mínimo, rupturas, giro, dias de cobertura, entradas × saídas por mês, top 10 e ABC |
| Exportação | Posição de estoque em CSV pronto para Excel em português (`;`, vírgula decimal, UTF-8 com BOM) |
| Acesso | Login JWT (token de acesso + renovação), perfis **admin** e **operador**, gestão de usuários pelo admin, limite de tentativas de login |

## Telas

| Reposição inteligente (com backtest) | Previsão de um produto |
|---|---|
| ![Reposição](docs/img/reposicao.png) | ![Previsão](docs/img/produto-previsao.png) |

| Recebimento parcial de pedido | Novo movimento |
|---|---|
| ![Pedido](docs/img/pedido-recebimento.png) | ![Movimento](docs/img/novo-movimento.png) |

| Posição de estoque por local | Alertas e curva ABC |
|---|---|
| ![Estoque](docs/img/estoque.png) | ![Alertas](docs/img/alertas-abc.png) |

| Login com acesso de demonstração | Servidor acordando (cold start do Render, observado na demo) |
|---|---|
| ![Login](docs/img/login.png) | ![Cold start](docs/img/cold-start.png) |

| Celular | API (Swagger) |
|---|---|
| ![Celular](docs/img/mobile.png) | ![Swagger](docs/img/swagger.png) |

## Arquitetura

```mermaid
flowchart LR
    subgraph GH[GitHub Pages]
        SPA[React + Vite + TypeScript<br>TanStack Query · Recharts]
    end
    subgraph RD[Render]
        API[FastAPI<br>routers → serviços]
        ST[stock: razão, trava, custo médio]
        RP[forecasting + replenishment]
        AN[analytics: ABC, alertas, dashboard]
        API --> ST & RP & AN
    end
    SPA -->|HTTPS · Authorization: Bearer<br>CORS só para o Pages| API
    ST & RP & AN --> DB[(PostgreSQL 16<br>SQLite na demo)]
```

Modelo de dados, fluxo de concorrência, máquina de estados do pedido, política de reposição e decisões em
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

**Stack:** Python 3.12 · FastAPI · SQLAlchemy 2 · Alembic · Pydantic v2 · PostgreSQL 16 (SQLite na demo) · JWT ·
bcrypt · pytest · Ruff · React 19 · TypeScript · Vite · React Router · TanStack Query · Recharts · Vitest ·
Testing Library · ESLint · Prettier · Docker · GitHub Actions · GitHub Pages · Render.

## A previsão de demanda (números honestos)

**Como foi medido.** Demanda = saídas por semana. Backtest de origem móvel nas **últimas 12 semanas** dos dados de
demonstração (34 produtos com histórico suficiente): para cada semana, cada modelo é ajustado **só com o passado**
e prevê a semana seguinte. Também se mede o erro da demanda acumulada no prazo de entrega de cada produto, que é o
que a reposição usa. Reproduza com `python -m scripts.backtest` (seed com data fixa: 31/12/2026).

| Modelo | WAPE semana seguinte | MAPE | Viés | WAPE no prazo de entrega |
|---|---|---|---|---|
| **Holt com tendência amortecida** (em uso) | **18,1%** | 27,5% | −1,3% | **17,6%** |
| Suavização exponencial simples | 18,1% | 25,6% | −5,4% | 17,7% |
| Média móvel de 4 semanas | 19,2% | 26,2% | −5,1% | 19,0% |
| Média móvel de 8 semanas | 20,7% | 27,0% | −9,1% | 21,3% |
| Ingênuo: repete a última semana (linha de base) | 21,4% | 31,0% | −1,0% | 21,0% |

WAPE = soma dos erros absolutos ÷ demanda total. Viés negativo = previsão abaixo do real.

**Leitura honesta:**

- O modelo em uso erra **3,3 pontos percentuais a menos** que a linha de base ingênua (18,1% × 21,4% de WAPE),
  uma redução relativa de cerca de 15%. No prazo de entrega a diferença é 17,6% × 21,0%.
- Holt e suavização simples **empatam** no WAPE (18,07% × 18,09%). Escolhi o Holt porque tem viés bem menor
  (−1,3% × −5,4%; subestimar a demanda causa ruptura) e erro um pouco menor no prazo de entrega. A suavização
  simples tem MAPE melhor. Com outro período de teste a ordem pode mudar.
- **Sazonalidade anual não é modelada**: com 12 meses de histórico existe uma observação de cada mês, pouco para
  estimar um índice sazonal. Em vez de fingir, o sistema detecta quando a previsão passa de 2× a média do ano
  (panetone em dezembro, protetor solar no verão) e **marca a sugestão para revisão** do comprador.
- Os números medem dados **simulados** com padrões conhecidos (sazonalidade por mês e dia da semana + ruído).
  Com vendas reais, o erro tende a ser diferente; o endpoint `/api/replenishment/backtest` recalcula com os dados
  que estiverem no banco.

**Política de reposição:** estoque de segurança = 1,65 × σ × √(prazo em semanas) (nível de serviço de ~95%),
com σ = erro da previsão nas últimas 13 semanas; ponto de pedido = previsão × prazo + estoque de segurança;
compra-se até cobrir o prazo + 1 semana (revisão semanal), descontando o que já está pedido.

## Segurança

- Senhas com **bcrypt**; **JWT** com token de acesso curto (30 min) e de renovação (7 dias). O front-end renova
  sozinho quando recebe 401 (uma única renovação para requisições simultâneas) e, se não der, volta ao login
  avisando que a sessão expirou.
- Trocar senha, perfil ou desativar um usuário **revoga** os tokens já emitidos (`token_version`).
- **Limite de tentativas** de login por IP + usuário (5 em 5 minutos).
- **CORS restrito** ao GitHub Pages do projeto e aos servidores locais; autenticação só por cabeçalho (sem cookies).
- Perfis: o **operador** movimenta estoque, cadastra e compra; o **admin** também gerencia usuários e locais,
  exclui cadastros e vê a auditoria. Ninguém consegue se desativar ou se rebaixar. Na demo, os usuários de
  demonstração não podem ser desativados nem ter perfil ou senha alterados.
- Validação com Pydantic (campos extras recusados, limites de tamanho e casas decimais) e no banco
  (`CHECK`, chaves estrangeiras, únicos). Erros internos não vazam detalhes.
- Cabeçalhos `nosniff`, `X-Frame-Options`, `Referrer-Policy`, CSP na API. Nenhum segredo no repositório
  (`.env` ignorado; no Render a `SECRET_KEY` é gerada pela plataforma).

## Como rodar

### Opção 1: Docker (PostgreSQL + API + front-end)

```bash
git clone https://github.com/FelipeBarboza1990/smart-stock.git
cd smart-stock
docker compose up --build
```

Front-end em <http://localhost:8080>, API em <http://localhost:8000/docs>. Usuários `admin` e `operador`,
senha `demo1234`. O primeiro start aplica as migrações e gera os dados de demonstração (alguns segundos).

### Opção 2: local, sem Docker (SQLite)

Requisitos: Python 3.12 e Node.js 22 ou mais recente.

```bash
# API
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate    Linux/macOS: source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env                 # Windows: copy .env.example .env
# no .env: DEMO_MODE=true
alembic upgrade head
uvicorn app.main:app --reload        # http://localhost:8000/docs
```

```bash
# front-end (outro terminal)
cd frontend
npm install
npm run dev                          # http://localhost:5173/smart-stock/
```

O front-end usa `VITE_API_URL` (padrão `http://localhost:8000`; ver `frontend/.env.example`).

### Variáveis de ambiente da API

| Variável | Padrão | Uso |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./smart_stock.db` | PostgreSQL: `postgresql+psycopg://usuario:senha@host:5432/banco` |
| `SECRET_KEY` | chave de desenvolvimento | Assina os tokens. **Obrigatório trocar** fora da sua máquina |
| `ACCESS_TOKEN_MINUTES` / `REFRESH_TOKEN_DAYS` | `30` / `7` | Validade dos tokens |
| `DEMO_MODE` / `DEMO_PASSWORD` | `false` / `demo1234` | Gera dados fictícios se o banco estiver vazio e mostra as credenciais no login |
| `CORS_ORIGINS` | Pages + localhost | Origens autorizadas (separadas por vírgula) |
| `LOGIN_MAX_ATTEMPTS` | `5` | Tentativas de login com falha a cada 5 minutos |

## Testes e qualidade

```bash
cd backend
pytest                                    # SQLite
TEST_DATABASE_URL=postgresql+psycopg://usuario:senha@localhost:5432/smartstock_test pytest   # PostgreSQL
ruff check . && ruff format --check .
python -m scripts.backtest                # tabela de erro da previsão

cd ../frontend
npm run lint && npm run format:check && npm test && npm run build
```

- **Back-end: 53 testes** (51 rodam no SQLite; os 2 de concorrência só no PostgreSQL). Cobrem autenticação,
  renovação e revogação de token, limite de tentativas, perfis, proteção dos usuários da demo, CORS, validação,
  SKU único, filtros e paginação, custo médio, saldo negativo, ajuste por contagem, transferência, fluxo completo
  do pedido com recebimento parcial, recebimento inválido sem efeito colateral, modelos de previsão em séries
  conhecidas, ponto de pedido, geração de pedidos por fornecedor, ABC, alertas, dashboard, CSV, seed
  (determinística, sem saldo negativo em nenhum momento, valor do razão coerente com o custo médio) e
  migrações (`alembic check` falha se um modelo mudar sem migração).
- **Concorrência no PostgreSQL:** 8 threads tentam tirar 3 unidades de um saldo de 10 ao mesmo tempo:
  3 passam, 5 recebem 409, saldo final 1. Rodando o mesmo teste com a trava desligada, as 8 passaram (saldo −14).
- **Front-end: 21 testes** (Vitest + Testing Library): renovação de token e sessão expirada, aviso de cold start,
  mensagens de erro da API, login com credenciais de demonstração, formulário de movimento (validação e envio),
  tela de reposição (seleção, edição de quantidade, itens com alerta desmarcados, geração dos pedidos).
- **CI (GitHub Actions):** Ruff, pytest em SQLite e PostgreSQL 16 (com `alembic upgrade/check/downgrade`),
  ESLint, Prettier, Vitest, build, `docker compose up` com teste de saúde/login/dashboard e deploy no GitHub Pages.

## Exemplos de uso da API

```bash
TOKEN=$(curl -s -X POST http://localhost:8000/api/auth/login -H "Content-Type: application/json" \
  -d '{"username":"operador","password":"demo1234"}' | python -c "import json,sys; print(json.load(sys.stdin)['access_token'])")

# saída de 5 unidades do produto 7 na loja (local 2); 409 se o saldo não cobrir
curl -X POST http://localhost:8000/api/movements -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"type":"saida","product_id":7,"location_id":2,"quantity":5,"reason":"Venda balcão"}'

# transferência do depósito para a loja
curl -X POST http://localhost:8000/api/movements -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"type":"transferencia","product_id":7,"from_location_id":1,"to_location_id":2,"quantity":10,"reason":"Reposição da loja"}'

# sugestões de compra e geração dos pedidos (um rascunho por fornecedor)
curl http://localhost:8000/api/replenishment/suggestions -H "Authorization: Bearer $TOKEN"
curl -X POST http://localhost:8000/api/replenishment/purchase-orders -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" -d '{"items":[{"product_id":7,"quantity":120}]}'

# posição de estoque em CSV
curl -o posicao.csv "http://localhost:8000/api/stock/export.csv" -H "Authorization: Bearer $TOKEN"
```

## Estrutura

```
backend/
  app/
    main.py            aplicação, CORS, cabeçalhos, tratamento de erros, seed da demo
    models.py          tabelas e restrições        schemas.py   contratos da API (Pydantic)
    security.py        bcrypt, JWT (acesso/renovação), perfis, limite de tentativas
    routers/           auth, catalog, stock, purchase_orders, insights
    services/          stock (razão), purchasing, forecasting, replenishment, analytics
    seed.py            simulação de 12 meses (dados fictícios, determinística)
  alembic/             migrações
  scripts/             start.sh (produção) e backtest.py
  tests/               pytest
frontend/
  src/api/             cliente HTTP (Bearer, renovação, cold start) e tipos
  src/pages/           telas          src/components/   layout e componentes
  src/lib/             formatação pt-BR, validação, agrupamento por fornecedor
docs/                  ARCHITECTURE.md e capturas de tela
render.yaml            blueprint da API no Render
docker-compose.yml     PostgreSQL + API + front-end
```

## Limitações conhecidas

- Sazonalidade anual não é prevista (12 meses de histórico); picos são sinalizados para revisão humana.
- A demo pública usa SQLite descartável e uma única instância; a trava do SQLite é por processo. Em produção,
  PostgreSQL (testado no CI e no Docker).
- O saldo é calculado somando o razão a cada consulta. Para milhões de movimentos, o próximo passo é um saldo
  materializado (snapshot mensal + movimentos do mês).
- Limite de tentativas de login em memória (uma instância). Com várias, Redis.
- Não há integração com nota fiscal, PDV ou e-mail ao fornecedor; o envio do pedido é um registro de status.

---

## English summary

**Smart Stock** is a full-stack inventory management system for a small business, built with **FastAPI,
SQLAlchemy 2, PostgreSQL, React, TypeScript and Vite**. Stock balances are never stored or edited: they are derived
from an append-only **movement ledger** (receipts, issues, count adjustments and transfers between two locations),
with **moving-average costing** and a full audit trail. Negative stock is prevented inside the transaction with
**row-level locks** (`SELECT … FOR UPDATE`), verified by a concurrency test on PostgreSQL (8 simultaneous issues,
exactly 3 succeed). **Purchase orders** follow a draft → sent → partially received/received or cancelled flow, and
receipts post stock and update average cost atomically. **Smart replenishment** forecasts weekly demand per product
with a damped-trend Holt model, chosen by a rolling-origin backtest (WAPE 18.1% vs 21.4% for the naive baseline on
the simulated demo data; it ties with simple exponential smoothing but has lower bias), computes safety stock and
reorder points from lead time, and turns suggestions into **one draft purchase order per supplier**; seasonal peaks
it cannot anticipate are flagged for human review. It also provides ABC analysis, stock alerts, a KPI dashboard
(stock value, turnover, days of coverage), CSV export, JWT auth with refresh tokens and roles, login rate limiting,
74 automated tests (53 backend on SQLite and PostgreSQL, 21 frontend), Alembic migrations, Docker Compose, and
CI/CD to **GitHub Pages** (frontend) and **Render** (API). All company, supplier and product data is fictitious demo data.

## Autor

**Felipe Barboza** · [LinkedIn](https://www.linkedin.com/in/felipe-barboza) · [GitHub](https://github.com/FelipeBarboza1990)

Licença [MIT](LICENSE).
