"""Unit test untuk cleaning, aturan bisnis, dan Flask JSON endpoints."""

from __future__ import annotations

from datetime import datetime, timedelta
import pytest

from app import app
from src.cleaning import clean_order_row
from src.exceptions import BusinessRuleError, DataValidationError
from src.services import CleanQProcessor


@pytest.fixture()
def processor() -> CleanQProcessor:
    """Fixture CleanQProcessor dengan aturan uji."""
    config = {
        "rules": {"storage_grace_days": 7, "storage_fee_per_day": 5000},
        "services": {
            "KILOAN": {
                "name": "Cuci Kiloan",
                "unit": "kg",
                "price_per_unit": 8000,
                "min_weight_kg": 3.0,
                "turnaround_hours": 48,
            },
            "BEDCOVER": {
                "name": "Bed Cover",
                "unit": "pcs",
                "price_per_unit": 25000,
                "min_weight_kg": 0.0,
                "turnaround_hours": 72,
            },
        },
    }
    return CleanQProcessor(config)


def test_clean_order_row_rejects_unknown_customer() -> None:
    """Data tidak valid (customer tidak dikenal) harus ditolak."""
    row = {
        "order_id": "ORD-1",
        "customer_id": "CUST-999",
        "service_code": "KILOAN",
        "weight_kg": "4",
        "created_at": "2026-12-01 09:00:00",
    }
    with pytest.raises(DataValidationError):
        clean_order_row(row, {"CUST-1"}, {"KILOAN"})


def test_clean_order_row_rejects_non_positive_weight() -> None:
    """Berat <= 0 harus memicu BusinessRuleError."""
    row = {
        "order_id": "ORD-2",
        "customer_id": "CUST-1",
        "service_code": "KILOAN",
        "weight_kg": "0",
        "created_at": "2026-12-01 09:00:00",
    }
    with pytest.raises(BusinessRuleError):
        clean_order_row(row, {"CUST-1"}, {"KILOAN"})


def test_minimum_weight_and_express_multiplier(processor: CleanQProcessor) -> None:
    """Kiloan minimum 3 kg dan express x1.5 harus dihitung benar."""
    created = datetime(2026, 12, 10, 10, 0)
    picked = datetime(2026, 12, 12, 10, 0)
    subtotal, fee, total, _ = processor.calculate_order_billing(
        "KILOAN", 1.5, True, created, picked
    )
    assert subtotal == 36000.0
    assert fee == 0.0
    assert total == 36000.0


def test_storage_fee_after_grace_period(processor: CleanQProcessor) -> None:
    """Denda penyimpanan dihitung setelah lewat masa tenggang 7 hari."""
    created = datetime(2026, 12, 1, 10, 0)
    ref = created + timedelta(days=10)
    _, fee, _, _ = processor.calculate_order_billing("KILOAN", 3.0, False, created, None, ref)
    assert fee == 15000.0


def test_flask_invalid_status_returns_400_json() -> None:
    """Endpoint /api/orders dengan status salah mengembalikan 400 JSON."""
    client = app.test_client()
    resp = client.get("/api/orders?status=NGASAL")
    assert resp.status_code == 400
    assert resp.get_json()["error"] == "INVALID_STATUS"
