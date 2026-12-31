# Arquitetura

## Visão geral

Dois deploys independentes que conversam por HTTPS:

- **Front-end** (React + Vite + TypeScript) publicado como site estático no **GitHub Pages**.
- **API** (FastAPI + SQLAlchemy) no **Render**, com PostgreSQL em produção/Docker e SQLite na demo e no início rápido.

```mermaid
flowchart LR
    subgraph Navegador
        SPA[SPA React<br>HashRouter · TanStack Query · Recharts]
        LS[(localStorage<br>tokens)]
    end
    subgraph Pages[GitHub Pages]
        ST[HTML/JS/CSS estáticos<br>/smart-stock/]
    end
    subgraph Render[Render · plano gratuito]
        MW[Middleware<br>CORS restrito · cabeçalhos de segurança]
        RT[Routers<br>auth · catalog · stock · purchase_orders · insights]
        SV[Serviços<br>stock · purchasing · forecasting · replenishment · analytics]
    end
    DB[(PostgreSQL 16<br>ou SQLite)]
    ST -->|carrega| SPA
    SPA <--> LS
    SPA -->|Authorization: Bearer| MW --> RT --> SV --> DB
```

Camadas do back-end:

- **routers/**: HTTP. Validam entrada (Pydantic), checam perfil e chamam serviços. Sem regra de negócio.
- **services/**: regras. `stock.py` é o razão (trava, saldo, custo médio); `purchasing.py` o fluxo de pedidos;
  `forecasting.py` os modelos de previsão e o backtest; `replenishment.py` a política de reposição;
  `analytics.py` posição, ABC, alertas e dashboard.
- **models.py**: tabelas e restrições (`CHECK`, chaves estrangeiras, únicos). **alembic/**: migrações.
- **seed.py**: simulação determinística de 12 meses de operação de uma empresa fictícia.

## Modelo de dados

```mermaid
erDiagram
    CATEGORIES ||--o{ PRODUCTS : agrupa
    SUPPLIERS ||--o{ PRODUCTS : "fornecedor principal"
    PRODUCTS ||--o{ STOCK_MOVEMENTS : "razão"
    LOCATIONS ||--o{ STOCK_MOVEMENTS : "em"
    USERS ||--o{ STOCK_MOVEMENTS : "registrou"
    SUPPLIERS ||--o{ PURCHASE_ORDERS : recebe
    LOCATIONS ||--o{ PURCHASE_ORDERS : destino
    PURCHASE_ORDERS ||--|{ PURCHASE_ORDER_ITEMS : contém
    PRODUCTS ||--o{ PURCHASE_ORDER_ITEMS : "pedido de"
    PURCHASE_ORDERS ||--o{ STOCK_MOVEMENTS : "recebimento gera"
    USERS ||--o{ AUDIT_EVENTS : fez
    PRODUCTS {
        int id PK
        string sku UK
        string unit "CHECK: UN, CX, PCT, FD, KG, L, M"
        numeric cost "custo de referência"
        numeric price
        numeric min_stock
        int lead_time_days "0 a 365"
        numeric avg_cost "custo médio ponderado móvel"
        bool is_active
    }
    STOCK_MOVEMENTS {
        int id PK
        string type "entrada, saida, ajuste, transferencia"
        numeric quantity "com sinal, nunca zero"
        numeric unit_cost "custo da entrada ou custo médio"
        string reason "obrigatório"
        string transfer_group "liga as 2 pernas"
        int user_id FK
        datetime created_at
    }
    PURCHASE_ORDERS {
        int id PK
        string status "draft, sent, partially_received, received, cancelled"
        datetime sent_at
        datetime received_at
    }
    PURCHASE_ORDER_ITEMS {
        int id PK
        numeric quantity "maior que 0"
        numeric quantity_received "0 até quantity"
        numeric unit_cost
    }
    AUDIT_EVENTS {
        int id PK
        string action
        string entity
        json details
    }
```

Decisões do modelo:

- **Não existe coluna de saldo.** O saldo de um produto em um local é `SUM(quantity)` das linhas de
  `stock_movements`. Corrigir um erro é lançar outro movimento (ajuste), nunca editar o histórico.
- **Transferência** = duas linhas (saída da origem, entrada no destino) com o mesmo `transfer_group`,
  gravadas na mesma transação.
- **Valor do estoque reconstruível**: cada linha guarda `unit_cost` (o custo pago na entrada ou o custo médio
  do momento nas demais). `SUM(quantity × unit_cost)` até uma data dá o valor do estoque naquela data; o dashboard
  usa isso para o estoque médio do giro.
- Produtos com histórico não são excluídos (FK `RESTRICT`): são desativados.
- `users.token_version` invalida tokens já emitidos ao trocar senha, perfil ou desativar o usuário.

## Movimento de estoque sem saldo negativo

```mermaid
sequenceDiagram
    participant U as Usuário
    participant R as POST /api/movements
    participant S as services/stock.py
    participant DB as PostgreSQL
    U->>R: saída de 5 un. do CD
    R->>R: valida (Pydantic, união discriminada por "type")
    R->>S: register_exit(...)
    S->>DB: SELECT ... FROM products WHERE id IN (...) ORDER BY id FOR UPDATE
    Note over S,DB: outra transação no mesmo produto espera aqui
    S->>DB: SELECT SUM(quantity) GROUP BY produto, local
    alt saldo - 5 < 0
        S-->>R: BusinessRuleError 409 "Saldo insuficiente..."
        S->>DB: ROLLBACK
    else saldo suficiente
        S->>DB: INSERT stock_movements (custo médio atual, usuário, motivo)
        S->>DB: COMMIT (libera a trava)
        R-->>U: 201 com o movimento
    end
```

- A trava é na linha do **produto** (não do saldo, que não existe como linha). Todas as operações que mexem em
  estoque passam por `locked_products`, que trava em ordem de `id` (evita deadlock quando um recebimento
  envolve vários produtos).
- O teste `tests/test_concurrency_pg.py` dispara 8 saídas simultâneas de 3 unidades sobre saldo 10 no
  PostgreSQL: exatamente 3 passam e o saldo termina em 1. Sem o `FOR UPDATE`, as 8 passaram e o saldo ficou
  negativo (conferido rodando o teste com a trava desligada).
- No SQLite não há trava de linha; a seção crítica usa um lock do processo. Serve para a demo (um processo),
  não para várias instâncias.

## Custo médio ponderado móvel

A cada entrada: `novo_custo = (saldo_total × custo_atual + qtd_entrada × custo_entrada) / (saldo_total + qtd_entrada)`.
Saídas, ajustes e transferências não mudam o custo médio; a saída é valorizada pelo custo médio do momento (CMV).
O cálculo roda dentro da mesma trava do produto: entradas simultâneas não perdem atualização
(teste de concorrência com 4 entradas a custos diferentes chega à média exata).

## Pedido de compra

```mermaid
stateDiagram-v2
    [*] --> draft: criar (manual ou pela reposição)
    draft --> draft: editar itens
    draft --> sent: enviar
    draft --> cancelled: cancelar
    sent --> cancelled: cancelar
    sent --> partially_received: receber parte
    partially_received --> partially_received: receber mais
    sent --> received: receber tudo
    partially_received --> received: receber o restante
    received --> [*]
    cancelled --> [*]
```

- O recebimento trava os produtos **e** o pedido, valida que nada passa do pendente, gera as entradas no local de
  destino (com `purchase_order_id` e referência `PC-00042`) e atualiza o custo médio, tudo em uma transação.
  Um item inválido no meio do recebimento desfaz tudo (teste `test_failed_receipt_changes_nothing`).
- Pedido com recebimento parcial não pode ser cancelado: já existem entradas ligadas a ele.
- "Em pedido" (enviado ou parcial, quantidade pendente) entra na posição de estoque da reposição.

## Reposição inteligente

```mermaid
flowchart LR
    H[Saídas por semana<br>52 semanas] --> F[Holt amortecido<br>alfa/beta por produto]
    F --> P[Previsão semanal]
    F --> E[Erro 1 passo à frente<br>últimas 13 semanas → σ]
    P --> ROP[Ponto de pedido<br>previsão × L + SS]
    E --> SS[Estoque de segurança<br>1,65 × σ × √L]
    SS --> ROP
    P --> S[Nível máximo<br>cobre L + 1 semana]
    ROP --> D{saldo + em pedido<br>≤ max ponto, mínimo?}
    D -->|sim| Q[Sugere S − posição]
    D -->|não| N[Não compra]
    Q --> G[Gerar pedido:<br>1 rascunho por fornecedor]
```

- **Demanda** = saídas (`saida`), somadas por semana. Transferências e ajustes não são demanda.
- **Modelo escolhido pelo backtest** (ver README): Holt com tendência amortecida (φ = 0,9), alfa e beta escolhidos
  por produto minimizando o erro quadrático um passo à frente no próprio histórico.
- **Por que não sazonalidade explícita**: com 12 meses de histórico há uma única observação de cada mês; um índice
  sazonal seria ajustado em um ponto só. O sistema mede isso e avisa: quando a previsão passa de 2× a média do ano
  (ex.: panetone em dezembro), a sugestão vem marcada para revisão e começa desmarcada na tela.
- **σ em janela recente** (13 semanas): o erro da Páscoa não deve inflar o estoque de segurança de dezembro.
- **Revisão periódica semanal** (R = 1 semana): o nível máximo cobre o prazo de entrega mais uma semana.

## Autenticação entre domínios

```mermaid
sequenceDiagram
    participant B as SPA (github.io)
    participant A as API (onrender.com)
    B->>A: POST /api/auth/login
    A-->>B: access (30 min) + refresh (7 dias)
    B->>A: GET /api/dashboard (Bearer access)
    A-->>B: 401 (access vencido)
    B->>A: POST /api/auth/refresh (refresh)
    A-->>B: novo par
    B->>A: repete GET /api/dashboard
    Note over B: requisições simultâneas compartilham uma única renovação
    Note over B: refresh recusado → limpa a sessão e volta ao login com "sessão expirada"
```

- Front-end e API estão em domínios diferentes; cookies de terceiros são bloqueados pelos navegadores. Por isso
  o token vai no cabeçalho `Authorization: Bearer` e a API não usa cookies (`allow_credentials` desligado).
- CORS aceita só `https://felipebarboza1990.github.io` e os servidores locais (Vite e Docker).
- Os tokens ficam no `localStorage`. Troca aceita: um XSS conseguiria lê-los. Mitigações: React escapa o HTML,
  nenhum `dangerouslySetInnerHTML`, nenhum script de terceiros, token de acesso curto, `token_version` para revogar.

## Cold start do Render

O plano gratuito hiberna após inatividade e leva cerca de 50 s para voltar. O front-end chama `/health` assim
que abre (antes do login) e, se uma requisição passa de 2,5 s, mostra o aviso "Acordando o servidor…". Na demo o
banco é SQLite efêmero: cada reinício recria os dados com datas relativas ao dia.

## Deploy e CI

```mermaid
flowchart LR
    PUSH[push na main] --> L[ruff]
    PUSH --> T1[pytest SQLite]
    PUSH --> T2[pytest PostgreSQL 16<br>+ alembic check<br>+ concorrência]
    PUSH --> FE[ESLint · Prettier · Vitest · build]
    L & T1 & T2 & FE --> DK[docker compose<br>PG + API + web]
    DK --> PG[deploy GitHub Pages]
    PUSH -.Render observa o repositório.-> RD[deploy da API]
```

| Decisão | Motivo | Custo aceito |
|---|---|---|
| Saldo derivado do razão | Uma fonte da verdade, auditoria completa, nada a sincronizar | `SUM` por consulta; com milhões de linhas, criar saldo materializado/snapshot mensal |
| Trava na linha do produto | Simples, correta no PostgreSQL, sem nível de isolamento especial | Serializa movimentos do mesmo produto (ok para o volume de uma empresa pequena) |
| Holt amortecido em vez de sazonal | Escolhido pelo backtest; sazonalidade não é estimável com 12 meses | Não antecipa picos; mitigado com o alerta de pico para revisão humana |
| SPA no Pages + API no Render | Front-end estático gratuito e rápido; API isolada | CORS, Bearer e cold start precisam de tratamento (feito) |
| HashRouter | O Pages não reescreve rotas; `/#/pedidos/7` funciona em recarga e link direto | URLs com `#` |
| Métricas mensais em Python | `date_trunc` (PG) e `strftime` (SQLite) diferem; testes rodam nos dois | Para volumes grandes, mover para SQL/visão materializada |
| Rate limit em memória | Suficiente para uma instância | Com réplicas, usar Redis |
