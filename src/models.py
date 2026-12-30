"""Model domain untuk CleanQ Laundry."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

ALLOWED_STATUS_FLOW: tuple[str, ...] = (
    "RECEIVED",
    "WASHING",
    "DRYING",
    "IRONING",
    "READY",
    "PICKED_UP",
)


@dataclass(frozen=True)
class ServiceRule:
    """Aturan layanan laundry dari services.json."""

    code: str
    name: str
    unit: str
    price_per_unit: float
    min_weight_kg: float = 0.0
    turnaround_hours: int = 48


@dataclass
class LaundryOrder:
    """Representasi order laundry yang sudah tervalidasi."""

    order_id: str
    customer_id: str
    service_code: str
    weight_or_qty: float
    is_express: bool
    status: str
    created_at: datetime
    picked_up_at: datetime | None = None
    subtotal: float = 0.0
    storage_fee: float = 0.0
    total_bill: float = 0.0
    estimated_ready_at: datetime | None = None
    flags: list[str] = field(default_factory=list)
