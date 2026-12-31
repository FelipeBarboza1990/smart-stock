"""Dados de demonstração FICTÍCIOS e determinísticos.

Empresa fictícia "Empório Vila Serena": um depósito central (CD) e uma loja (LOJA). O script simula 12 meses
de operação, dia a dia, e grava o resultado pelo mesmo modelo de dados da aplicação:
- vendas diárias na loja com sazonalidade por mês (verão, inverno, volta às aulas, Páscoa, Natal) e por dia da semana;
- transferências CD -> loja duas vezes por semana;
- revisão semanal de compras com pedidos ao fornecedor, prazo de entrega e custo que sobe ao longo do ano;
- inventários mensais com pequenas perdas (ajustes).

Mesma semente + mesma data de referência = mesmos dados. Nenhum dado aqui é de empresa ou pessoa real.
"""

import math
import random
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import insert, select
from sqlalchemy.orm import Session

from app.models import (
    AuditEvent,
    Category,
    Location,
    MovementType,
    Product,
    PurchaseOrder,
    PurchaseOrderItem,
    PurchaseOrderStatus,
    Role,
    StockMovement,
    Supplier,
    User,
)
from app.security import hash_password
from app.services.stock import next_average_cost

SEED = 2026
DAYS = 365
# A revisão de compras desta semana fica para o usuário fazer na tela de reposição.
REVIEW_GAP_DAYS = 8


@dataclass(frozen=True)
class DemoUser:
    username: str
    full_name: str
    role: Role


# Usuários exibidos na tela de login da demo (protegidos contra desativação e troca de perfil/senha).
DEMO_USERS = (
    DemoUser("admin", "Administradora Demo", Role.ADMIN),
    DemoUser("operador", "Operador Demo", Role.OPERATOR),
)
EXTRA_USERS = (DemoUser("marina", "Marina Estoque (fictícia)", Role.OPERATOR),)

CATEGORIES = (
    ("Bebidas", "Águas, refrigerantes e sucos"),
    ("Mercearia", "Alimentos básicos e matinais"),
    ("Limpeza", "Produtos de limpeza doméstica"),
    ("Higiene", "Higiene pessoal"),
    ("Papelaria", "Material escolar e de escritório"),
    ("Sazonais", "Itens de datas comemorativas e de estação"),
)

# (nome, contato, e-mail, telefone, prazo de entrega em dias). Domínios .example são reservados (RFC 2606).
SUPPLIERS = (
    ("Atlântico Bebidas Distribuidora", "Rafael Lima", "vendas@atlantico-bebidas.example", "(21) 3333-0101", 5),
    ("Serra Alimentos Atacado", "Paula Nunes", "pedidos@serra-alimentos.example", "(21) 3333-0202", 7),
    ("Limpa Mais Atacadista", "Jorge Prado", "comercial@limpamais.example", "(21) 3333-0303", 6),
    ("Bem-Estar Higiene e Casa", "Lúcia Reis", "vendas@bemestar-higiene.example", "(21) 3333-0404", 10),
    ("Horizonte Papelaria Atacado", "Davi Rocha", "atendimento@horizonte-papelaria.example", "(21) 3333-0505", 12),
)

LOCATIONS = (("CD", "Depósito Central"), ("LOJA", "Loja Centro"))

# Fator de demanda por mês (jan..dez).
FLAT = (1.0,) * 12
MILD = (1.0, 0.95, 1.0, 1.0, 1.0, 0.95, 0.95, 1.0, 1.0, 1.05, 1.1, 1.3)
SUMMER = (1.45, 1.35, 1.15, 0.95, 0.8, 0.7, 0.7, 0.75, 0.9, 1.05, 1.2, 1.5)
STRONG_SUMMER = (2.2, 1.8, 1.2, 0.6, 0.4, 0.3, 0.3, 0.4, 0.7, 1.1, 1.6, 2.4)
WINTER = (0.5, 0.5, 0.7, 0.9, 1.3, 1.8, 1.9, 1.5, 1.0, 0.7, 0.5, 0.5)
SCHOOL = (2.2, 2.0, 1.1, 0.8, 0.7, 0.7, 1.0, 1.1, 0.8, 0.7, 0.7, 1.0)
CHRISTMAS = (0.15, 0.05, 0.05, 0.05, 0.05, 0.05, 0.05, 0.05, 0.15, 0.6, 2.5, 5.0)
EASTER = (0.0, 0.4, 3.0, 2.5, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
AGENDA = (2.5, 1.5, 0.6, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
WEEKDAY = (0.85, 0.9, 0.95, 1.0, 1.15, 1.35, 0.8)  # segunda..domingo


@dataclass(frozen=True)
class ProductSpec:
    sku: str
    name: str
    category: int
    supplier: int
    unit: str
    cost: str
    price: str
    weekly: float  # demanda semanal média no ano
    profile: tuple[float, ...]
    lead_time: int | None = None  # padrão: prazo do fornecedor
    created_days_ago: int = DAYS
    seasonal_only: bool = False  # vende só na estação: sem estoque mínimo fixo
    active: bool = True


PRODUCTS = (
    ProductSpec("BEB-001", "Água mineral 500 ml (fardo 12 un.)", 0, 0, "FD", "9.80", "16.90", 40, SUMMER),
    ProductSpec("BEB-002", "Refrigerante cola 2 L", 0, 0, "UN", "6.20", "9.99", 90, SUMMER),
    ProductSpec("BEB-003", "Suco de uva integral 1 L", 0, 0, "UN", "9.50", "15.90", 25, MILD),
    ProductSpec("BEB-004", "Água de coco 1 L", 0, 0, "UN", "7.80", "12.90", 20, SUMMER),
    ProductSpec("BEB-005", "Chá mate 1,5 L", 0, 0, "UN", "4.10", "6.99", 30, SUMMER),
    ProductSpec("BEB-006", "Refrigerante guaraná lata 350 ml", 0, 0, "UN", "2.40", "4.49", 0, FLAT, active=False),
    ProductSpec("MER-001", "Arroz tipo 1 (5 kg)", 1, 1, "PCT", "21.50", "29.90", 45, MILD),
    ProductSpec("MER-002", "Feijão carioca (1 kg)", 1, 1, "PCT", "6.40", "8.99", 50, MILD),
    ProductSpec("MER-003", "Café torrado e moído (500 g)", 1, 1, "PCT", "14.90", "22.90", 35, MILD),
    ProductSpec("MER-004", "Açúcar refinado (1 kg)", 1, 1, "PCT", "3.90", "5.49", 40, MILD),
    ProductSpec("MER-005", "Óleo de soja 900 ml", 1, 1, "UN", "6.10", "8.49", 38, MILD),
    ProductSpec("MER-006", "Macarrão espaguete (500 g)", 1, 1, "PCT", "3.20", "4.99", 55, FLAT),
    ProductSpec("MER-007", "Leite UHT integral (caixa 12 x 1 L)", 1, 1, "CX", "50.40", "69.90", 18, FLAT),
    ProductSpec("MER-008", "Chocolate em pó (400 g)", 1, 1, "UN", "8.70", "13.90", 12, WINTER),
    ProductSpec(
        "SAZ-001",
        "Panetone tradicional (400 g)",
        5,
        1,
        "UN",
        "12.50",
        "24.90",
        25,
        CHRISTMAS,
        lead_time=14,
        seasonal_only=True,
    ),
    ProductSpec(
        "SAZ-002",
        "Ovo de Páscoa ao leite (200 g)",
        5,
        1,
        "UN",
        "18.00",
        "34.90",
        30,
        EASTER,
        lead_time=14,
        seasonal_only=True,
    ),
    ProductSpec("SAZ-003", "Cobertor casal microfibra", 5, 3, "UN", "45.00", "89.90", 6, WINTER),
    ProductSpec("LIM-001", "Detergente líquido 500 ml", 2, 2, "UN", "1.85", "2.99", 70, FLAT),
    ProductSpec("LIM-002", "Sabão em pó (1,6 kg)", 2, 2, "UN", "14.20", "21.90", 22, FLAT),
    ProductSpec("LIM-003", "Água sanitária 2 L", 2, 2, "UN", "4.30", "6.99", 30, FLAT),
    ProductSpec("LIM-004", "Desinfetante 2 L", 2, 2, "UN", "6.90", "10.99", 20, FLAT),
    ProductSpec("LIM-005", "Esponja dupla face (pacote 4 un.)", 2, 2, "PCT", "3.10", "5.49", 25, FLAT),
    ProductSpec("LIM-006", "Saco de lixo 50 L (rolo 30 un.)", 2, 2, "UN", "7.40", "11.90", 18, FLAT),
    ProductSpec("HIG-001", "Papel higiênico folha dupla (12 rolos)", 3, 3, "PCT", "17.80", "26.90", 40, FLAT),
    ProductSpec("HIG-002", "Sabonete em barra 85 g", 3, 3, "UN", "1.60", "2.79", 60, FLAT),
    ProductSpec("HIG-003", "Creme dental 90 g", 3, 3, "UN", "3.40", "5.99", 45, FLAT),
    ProductSpec("HIG-004", "Shampoo 350 ml", 3, 3, "UN", "11.20", "18.90", 14, FLAT),
    ProductSpec("HIG-005", "Protetor solar FPS 50 (200 ml)", 3, 3, "UN", "29.00", "54.90", 10, STRONG_SUMMER),
    ProductSpec(
        "HIG-006", "Desodorante aerossol 150 ml", 3, 3, "UN", "9.80", "16.90", 20, SUMMER, created_days_ago=150
    ),
    ProductSpec("PAP-001", "Caderno universitário 10 matérias", 4, 4, "UN", "16.50", "29.90", 8, SCHOOL),
    ProductSpec("PAP-002", "Caneta esferográfica azul (caixa 50 un.)", 4, 4, "CX", "32.00", "54.90", 3, SCHOOL),
    ProductSpec("PAP-003", "Lápis preto nº 2 (caixa 12 un.)", 4, 4, "CX", "7.20", "12.90", 6, SCHOOL),
    ProductSpec("PAP-004", "Cola branca 90 g", 4, 4, "UN", "2.10", "3.99", 12, SCHOOL),
    ProductSpec("PAP-005", "Papel sulfite A4 (resma 500 folhas)", 4, 4, "PCT", "24.00", "34.90", 9, FLAT),
    ProductSpec(
        "PAP-006", "Agenda executiva (ano corrente)", 4, 4, "UN", "19.00", "39.90", 10, AGENDA, seasonal_only=True
    ),
)

# Produtos cujo fornecedor atrasa as entregas no último mês: terminam sem estoque, com pedido em aberto.
DELAYED_SKUS = {"MER-003", "HIG-004"}


@dataclass
class _State:
    spec: ProductSpec
    product_id: int
    lead: int
    cd: int = 0
    loja: int = 0
    avg: Decimal = Decimal("0")
    pipeline: list[tuple[int, int, Decimal, int]] = field(default_factory=list)  # (dia chegada, qtd, custo, item)


def _poisson(rng: random.Random, lam: float) -> int:
    if lam <= 0:
        return 0
    if lam > 30:
        return max(0, round(rng.gauss(lam, math.sqrt(lam))))
    limit, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= rng.random()
        if p <= limit:
            return k
        k += 1


def _season(spec: ProductSpec, day: datetime) -> float:
    return spec.profile[day.month - 1]


def seed(db: Session, password: str, now: datetime | None = None) -> bool:
    """Popula o banco se ele estiver vazio. Devolve True se criou os dados."""
    if db.scalar(select(User.id).limit(1)) is not None:
        return False
    rng = random.Random(SEED)
    now = now or datetime.now(UTC)
    start = datetime.combine((now - timedelta(days=DAYS)).date(), time(), tzinfo=UTC)

    pwd = hash_password(password)
    users = {
        u.username: User(username=u.username, full_name=u.full_name, role=u.role.value, password_hash=pwd)
        for u in (*DEMO_USERS, *EXTRA_USERS)
    }
    db.add_all(users.values())
    categories = [Category(name=n, description=d, created_at=start) for n, d in CATEGORIES]
    suppliers = [Supplier(name=n, contact_name=c, email=e, phone=p, created_at=start) for n, c, e, p, _ in SUPPLIERS]
    locations = [Location(code=c, name=n) for c, n in LOCATIONS]
    db.add_all([*categories, *suppliers, *locations])
    db.flush()
    cd, loja = locations[0].id, locations[1].id

    states: list[_State] = []
    for spec in PRODUCTS:
        lead = spec.lead_time or SUPPLIERS[spec.supplier][4]
        product = Product(
            sku=spec.sku,
            name=spec.name,
            category_id=categories[spec.category].id,
            supplier_id=suppliers[spec.supplier].id,
            unit=spec.unit,
            cost=Decimal(spec.cost),
            price=Decimal(spec.price),
            min_stock=Decimal(0 if spec.seasonal_only or not spec.weekly else max(1, round(spec.weekly))),
            lead_time_days=lead,
            is_active=spec.active,
            created_at=now - timedelta(days=spec.created_days_ago),
        )
        db.add(product)
        db.flush()
        states.append(_State(spec, product.id, lead))

    movements: list[dict] = []
    orders: list[PurchaseOrder] = []
    admin, operador, marina = users["admin"].id, users["operador"].id, users["marina"].id

    def move(state: _State, loc: int, qty: int, mtype: MovementType, at: datetime, reason: str, **extra) -> None:
        movements.append(
            {
                "product_id": state.product_id,
                "location_id": loc,
                "type": mtype.value,
                "quantity": Decimal(qty),
                "unit_cost": extra.pop("unit_cost", state.avg),
                "reason": reason,
                "created_at": at,
                **extra,
            }
        )

    def receive(state: _State, qty: int, cost: Decimal, at: datetime, reason: str, user: int, **extra) -> None:
        state.avg = next_average_cost(Decimal(state.cd + state.loja), state.avg, Decimal(qty), cost)
        state.cd += qty
        move(state, cd, qty, MovementType.IN, at, reason, unit_cost=cost, user_id=user, **extra)

    first_day = {s.product_id: max(0, DAYS - s.spec.created_days_ago) for s in states}
    pending_items: dict[int, PurchaseOrderItem] = {}
    received_at: dict[int, datetime] = {}
    partial_done = False

    for d in range(DAYS):
        day = start + timedelta(days=d)
        month_index = d // 30
        for s in states:
            if not s.spec.active or d < first_day[s.product_id]:
                continue
            weekly_now = s.spec.weekly * _season(s.spec, day)
            if d == first_day[s.product_id]:
                ahead = s.spec.weekly * _season(s.spec, day + timedelta(days=14))
                receive(
                    s,
                    math.ceil(max(ahead, s.spec.weekly * 0.3) * 4),
                    Decimal(s.spec.cost),
                    day + timedelta(hours=8),
                    "Saldo inicial (implantação do sistema)",
                    admin,
                    reference="Implantação",
                )
            # 1) chegadas de pedidos no CD
            for arrival in [p for p in s.pipeline if p[0] == d]:
                s.pipeline.remove(arrival)
                _, qty, cost, item_key = arrival
                item = pending_items[item_key]
                order = item.order
                number = f"PC-{order.id:05d}"
                reason = f"Recebimento do pedido {number}"
                if not partial_done and d >= DAYS - 10 and len(order.items) > 1 and item is order.items[0]:
                    # Recebimento parcial: o fornecedor entregou 60% deste item; o restante segue pendente.
                    qty, reason, partial_done = math.ceil(qty * 0.6), f"Recebimento parcial do pedido {number}", True
                at = day + timedelta(hours=12)
                receive(s, qty, cost, at, reason, operador, reference=number, purchase_order_id=order.id)
                item.quantity_received += qty
                received_at[order.id] = at
            # 2) transferência CD -> loja (segunda e quinta)
            if day.weekday() in (0, 3):
                target = math.ceil(weekly_now * 0.75)
                qty = min(s.cd, max(0, target - s.loja))
                if qty > 0:
                    group = str(uuid.UUID(int=rng.getrandbits(128)))
                    at = day + timedelta(hours=13)
                    reason = "Reposição da loja"
                    move(s, cd, -qty, MovementType.TRANSFER, at, reason, user_id=marina, transfer_group=group)
                    move(s, loja, qty, MovementType.TRANSFER, at, reason, user_id=marina, transfer_group=group)
                    s.cd -= qty
                    s.loja += qty
            # 3) vendas do dia na loja
            noise = rng.uniform(0.8, 1.2)
            demand = _poisson(rng, weekly_now / 7 * WEEKDAY[day.weekday()] * noise)
            sold = min(demand, s.loja)
            if sold > 0:
                s.loja -= sold
                move(
                    s,
                    loja,
                    -sold,
                    MovementType.OUT,
                    day + timedelta(hours=22),
                    "Vendas do dia (PDV)",
                    user_id=operador,
                    reference=f"PDV-{day:%Y%m%d}",
                )
            # 4) inventário mensal da loja com pequenas perdas
            if day.day == 28 and weekly_now > 0 and s.loja > 5 and rng.random() < 0.25:
                lost = rng.randint(1, 3)
                s.loja -= lost
                move(
                    s,
                    loja,
                    -lost,
                    MovementType.ADJUSTMENT,
                    day + timedelta(hours=23),
                    "Inventário mensal: avaria ou vencimento",
                    user_id=marina,
                    reference="Inventário",
                )

        # 5) revisão semanal de compras (segunda), um pedido por fornecedor
        if day.weekday() == 0 and d < DAYS - REVIEW_GAP_DAYS:
            needs: dict[tuple[int, int], list[tuple[_State, int]]] = {}
            for s in states:
                if not s.spec.active or d < first_day[s.product_id]:
                    continue
                ahead = s.spec.weekly * _season(s.spec, day + timedelta(days=s.lead + 7))
                position = s.cd + s.loja + sum(p[1] for p in s.pipeline)
                reorder = ahead * (s.lead / 7 + 0.75)
                if position <= reorder and ahead > 0:
                    qty = math.ceil(ahead * (s.lead / 7 + 2.5) - position)
                    if qty > 0:
                        needs.setdefault((s.spec.supplier, s.lead), []).append((s, qty))
            for (supplier_idx, lead), items in sorted(needs.items(), key=lambda kv: kv[0]):
                created = day + timedelta(hours=10)
                order = PurchaseOrder(
                    supplier_id=suppliers[supplier_idx].id,
                    location_id=cd,
                    status=PurchaseOrderStatus.SENT.value,
                    created_by_id=marina,
                    created_at=created,
                    sent_at=created + timedelta(hours=1),
                    notes="Revisão semanal de compras",
                )
                db.add(order)
                late = d >= DAYS - 35
                arrival = d + lead + rng.randint(-1, 2)
                for s, qty in items:
                    cost = (
                        Decimal(s.spec.cost) * Decimal(1 + 0.005 * month_index) * Decimal(str(rng.uniform(0.97, 1.04)))
                    ).quantize(Decimal("0.01"))
                    item = PurchaseOrderItem(product_id=s.product_id, quantity=Decimal(qty), unit_cost=cost)
                    order.items.append(item)
                    key = len(pending_items)
                    pending_items[key] = item
                    item_arrival = arrival + (40 if late and s.spec.sku in DELAYED_SKUS else 0)
                    s.pipeline.append((item_arrival, qty, cost, key))
                db.flush()
                orders.append(order)

    # Status final: pedidos com chegada prevista para hoje ou depois continuam "enviados".
    for order in orders:
        if all(i.quantity_received >= i.quantity for i in order.items):
            order.status = PurchaseOrderStatus.RECEIVED.value
            order.received_at = received_at[order.id]
        elif any(i.quantity_received > 0 for i in order.items):
            order.status = PurchaseOrderStatus.PARTIALLY_RECEIVED.value

    # Um pedido cancelado e um rascunho aguardando revisão.
    papelaria = suppliers[4].id
    caneta = next(s for s in states if s.spec.sku == "PAP-002")
    cancelled = PurchaseOrder(
        supplier_id=papelaria,
        location_id=cd,
        status=PurchaseOrderStatus.CANCELLED.value,
        created_by_id=marina,
        created_at=now - timedelta(days=70),
        sent_at=now - timedelta(days=70),
        cancelled_at=now - timedelta(days=66),
        notes="Fornecedor sem estoque do item; pedido cancelado",
        items=[PurchaseOrderItem(product_id=caneta.product_id, quantity=Decimal(10), unit_cost=Decimal("32.50"))],
    )
    limpeza = [s for s in states if s.spec.supplier == 2][:2]
    draft = PurchaseOrder(
        supplier_id=suppliers[2].id,
        location_id=cd,
        status=PurchaseOrderStatus.DRAFT.value,
        created_by_id=users["operador"].id,
        created_at=now - timedelta(hours=20),
        notes="Rascunho: conferir preço com o fornecedor antes de enviar",
        items=[
            PurchaseOrderItem(product_id=s.product_id, quantity=Decimal(24), unit_cost=Decimal(s.spec.cost))
            for s in limpeza
        ],
    )
    db.add_all([cancelled, draft])
    db.flush()

    # Trilha de auditoria coerente com o histórico simulado.
    audit = [
        AuditEvent(
            user_id=admin,
            action="create",
            entity="product",
            entity_id=s.product_id,
            details={"sku": s.spec.sku},
            created_at=now - timedelta(days=s.spec.created_days_ago),
        )
        for s in states
    ]
    audit += [
        AuditEvent(
            user_id=marina,
            action="create",
            entity="purchase_order",
            entity_id=cancelled.id,
            details={"itens": 1},
            created_at=cancelled.created_at,
        ),
        AuditEvent(
            user_id=marina, action="send", entity="purchase_order", entity_id=cancelled.id, created_at=cancelled.sent_at
        ),
        AuditEvent(
            user_id=marina,
            action="cancel",
            entity="purchase_order",
            entity_id=cancelled.id,
            details={"motivo": "Fornecedor sem estoque"},
            created_at=cancelled.cancelled_at,
        ),
        AuditEvent(
            user_id=operador,
            action="create",
            entity="purchase_order",
            entity_id=draft.id,
            details={"itens": len(limpeza)},
            created_at=draft.created_at,
        ),
    ]
    db.add_all(audit)

    for s in states:
        product = db.get(Product, s.product_id)
        product.avg_cost = s.avg
    db.flush()
    movements.sort(key=lambda m: m["created_at"])
    for m in movements:
        m.setdefault("user_id", None)
        m.setdefault("reference", None)
        m.setdefault("purchase_order_id", None)
        m.setdefault("transfer_group", None)
    db.execute(insert(StockMovement), movements)
    db.commit()
    return True
