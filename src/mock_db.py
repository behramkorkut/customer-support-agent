"""
Mock database simulating an e-commerce backend.

This module provides in-memory data that our MCP tools will query.
In production, these would be real database calls or API requests.
The agent never interacts with this module directly — only through tools.
"""

from datetime import datetime, timedelta
from enum import Enum

from pydantic import BaseModel


# --- Enums ---

class OrderStatus(str, Enum):
    DELIVERED = "delivered"
    SHIPPED = "shipped"
    PROCESSING = "processing"
    CANCELLED = "cancelled"
    RETURNED = "returned"


class RefundStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


# --- Pydantic Models ---
# On utilise Pydantic pour valider et structurer nos données.
# L'exam guide mentionne explicitement Pydantic dans les technologies testées.
# Chaque modèle a des types stricts — c'est ce qui permet la validation automatique.

class Customer(BaseModel):
    customer_id: str
    name: str
    email: str
    phone: str
    verified: bool = False
    account_status: str = "active"
    loyalty_tier: str = "standard"  # standard, silver, gold, platinum


class OrderItem(BaseModel):
    product_name: str
    quantity: int
    unit_price: float


class Order(BaseModel):
    order_id: str
    customer_id: str
    items: list[OrderItem]
    total_amount: float
    status: OrderStatus
    order_date: datetime
    delivery_date: datetime | None = None
    has_photo_evidence: bool = False
    is_damaged: bool = False


class Refund(BaseModel):
    refund_id: str
    order_id: str
    customer_id: str
    amount: float
    reason: str
    status: RefundStatus
    processed_at: datetime


# --- Mock Data ---
# Données réalistes couvrant différents scénarios de support :
# - Client vérifié vs non vérifié
# - Commandes livrées, en cours, endommagées
# - Différents niveaux de fidélité (affecte les politiques de remboursement)

CUSTOMERS: dict[str, Customer] = {
    "CUST-001": Customer(
        customer_id="CUST-001",
        name="Alice Martin",
        email="alice.martin@email.com",
        phone="+33612345678",
        verified=True,
        account_status="active",
        loyalty_tier="gold",
    ),
    "CUST-002": Customer(
        customer_id="CUST-002",
        name="Bob Dupont",
        email="bob.dupont@email.com",
        phone="+33698765432",
        verified=True,
        account_status="active",
        loyalty_tier="standard",
    ),
    "CUST-003": Customer(
        customer_id="CUST-003",
        name="Charlie Moreau",
        email="charlie.m@email.com",
        phone="+33611223344",
        verified=False,
        account_status="suspended",
        loyalty_tier="silver",
    ),
}

# Index par email pour la recherche par email
CUSTOMERS_BY_EMAIL: dict[str, str] = {
    c.email: cid for cid, c in CUSTOMERS.items()
}

# Index par nom (lowercase) — peut retourner plusieurs résultats
CUSTOMERS_BY_NAME: dict[str, list[str]] = {}
for _cid, _c in CUSTOMERS.items():
    _key = _c.name.lower()
    CUSTOMERS_BY_NAME.setdefault(_key, []).append(_cid)


ORDERS: dict[str, Order] = {
    "ORD-1001": Order(
        order_id="ORD-1001",
        customer_id="CUST-001",
        items=[
            OrderItem(product_name="Wireless Headphones", quantity=1, unit_price=89.99),
            OrderItem(product_name="USB-C Cable", quantity=2, unit_price=12.99),
        ],
        total_amount=115.97,
        status=OrderStatus.DELIVERED,
        order_date=datetime.now() - timedelta(days=15),
        delivery_date=datetime.now() - timedelta(days=10),
        has_photo_evidence=True,
        is_damaged=True,
    ),
    "ORD-1002": Order(
        order_id="ORD-1002",
        customer_id="CUST-001",
        items=[
            OrderItem(product_name="Bluetooth Speaker", quantity=1, unit_price=149.99),
        ],
        total_amount=149.99,
        status=OrderStatus.SHIPPED,
        order_date=datetime.now() - timedelta(days=3),
    ),
    "ORD-1003": Order(
        order_id="ORD-1003",
        customer_id="CUST-002",
        items=[
            OrderItem(product_name="Laptop Stand", quantity=1, unit_price=45.00),
            OrderItem(product_name="Keyboard", quantity=1, unit_price=79.99),
            OrderItem(product_name="Mouse Pad XL", quantity=1, unit_price=25.00),
        ],
        total_amount=149.99,
        status=OrderStatus.DELIVERED,
        order_date=datetime.now() - timedelta(days=30),
        delivery_date=datetime.now() - timedelta(days=25),
    ),
    "ORD-1004": Order(
        order_id="ORD-1004",
        customer_id="CUST-002",
        items=[
            OrderItem(product_name="4K Monitor", quantity=1, unit_price=599.99),
        ],
        total_amount=599.99,
        status=OrderStatus.DELIVERED,
        order_date=datetime.now() - timedelta(days=7),
        delivery_date=datetime.now() - timedelta(days=2),
        has_photo_evidence=False,
        is_damaged=True,
    ),
    "ORD-1005": Order(
        order_id="ORD-1005",
        customer_id="CUST-003",
        items=[
            OrderItem(product_name="Webcam HD", quantity=1, unit_price=69.99),
        ],
        total_amount=69.99,
        status=OrderStatus.PROCESSING,
        order_date=datetime.now() - timedelta(days=1),
    ),
}

# Index : commandes par client
ORDERS_BY_CUSTOMER: dict[str, list[str]] = {}
for _oid, _o in ORDERS.items():
    ORDERS_BY_CUSTOMER.setdefault(_o.customer_id, []).append(_oid)


# Historique des remboursements (initialement vide, rempli par process_refund)
REFUNDS: dict[str, Refund] = {}


# --- Database Access Functions ---
# Ces fonctions simulent des appels à une vraie base de données.
# Nos outils MCP appelleront ces fonctions.

def find_customer_by_id(customer_id: str) -> Customer | None:
    """Lookup a customer by their unique ID."""
    return CUSTOMERS.get(customer_id)


def find_customer_by_email(email: str) -> Customer | None:
    """Lookup a customer by their email address."""
    cid = CUSTOMERS_BY_EMAIL.get(email)
    if cid:
        return CUSTOMERS.get(cid)
    return None


def find_customers_by_name(name: str) -> list[Customer]:
    """
    Search customers by name (case-insensitive).
    May return multiple matches — the agent must ask for clarification.
    This is a key exam concept: Domain 5, Task 5.2 — ambiguity resolution.
    """
    matches = CUSTOMERS_BY_NAME.get(name.lower(), [])
    return [CUSTOMERS[cid] for cid in matches]


def find_order_by_id(order_id: str) -> Order | None:
    """Lookup a single order by its ID."""
    return ORDERS.get(order_id)


def find_orders_by_customer(customer_id: str) -> list[Order]:
    """Get all orders for a given customer."""
    order_ids = ORDERS_BY_CUSTOMER.get(customer_id, [])
    return [ORDERS[oid] for oid in order_ids]


def process_refund_in_db(
    order_id: str,
    customer_id: str,
    amount: float,
    reason: str,
) -> Refund:
    """
    Process a refund and store it in the database.
    Returns the created Refund record.
    In production, this would call a payment provider API (Stripe, etc.)
    """
    refund_id = f"REF-{len(REFUNDS) + 3001}"
    refund = Refund(
        refund_id=refund_id,
        order_id=order_id,
        customer_id=customer_id,
        amount=amount,
        reason=reason,
        status=RefundStatus.PENDING,
        processed_at=datetime.now(),
    )
    REFUNDS[refund_id] = refund
    return refund
