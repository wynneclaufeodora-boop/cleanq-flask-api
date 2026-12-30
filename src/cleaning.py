"""Modul pembersihan data dan validasi per baris untuk CleanQ."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from src.exceptions import BusinessRuleError, DataValidationError

DATE_FORMATS: tuple[str, ...] = (
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y-%m-%d",
    "%d/%m/%Y %H:%M",
    "%d/%m/%Y",
)


def parse_datetime_flexible(raw: str | None) -> datetime:
    """Parse tanggal/waktu dari beberapa format umum."""
    if raw is None:
        raise DataValidationError("Tanggal kosong", "MISSING_DATE")
    cleaned = " ".join(raw.strip().split())
    if not cleaned:
        raise DataValidationError("Tanggal kosong", "MISSING_DATE")
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(cleaned, fmt)
        except ValueError:
            continue
    raise DataValidationError(f"Format tanggal tidak valid: '{raw}'", "BAD_DATE_FORMAT")


def parse_bool_flexible(raw: str | None) -> bool:
    """Konversi flag express menjadi boolean."""
    if raw is None:
        return False
    val = raw.strip().lower()
    if val in {"1", "true", "yes", "ya", "y", "express"}:
        return True
    if val in {"0", "false", "no", "tidak", "n", "regular", ""}:
        return False
    raise DataValidationError(f"Nilai express tidak valid: '{raw}'", "BAD_BOOL")


def parse_positive_float(raw: str | None, field_name: str) -> float:
    """Parse angka positif (mendukung koma desimal)."""
    if raw is None or not raw.strip():
        raise DataValidationError(f"{field_name} kosong", "MISSING_NUMBER")
    normalized = raw.strip().replace(",", ".")
    try:
        value = float(normalized)
    except ValueError as exc:
        raise DataValidationError(f"{field_name} bukan angka: '{raw}'", "BAD_NUMBER") from exc
    if value <= 0:
        raise BusinessRuleError(f"{field_name} harus > 0", "NON_POSITIVE_VALUE")
    return value


def clean_order_row(
    row: dict[str, str],
    valid_customer_ids: set[str],
    valid_service_codes: set[str],
) -> dict[str, Any]:
    """Bersihkan dan validasi satu baris orders_seed.csv."""
    order_id = (row.get("order_id") or "").strip().upper()
    customer_id = (row.get("customer_id") or "").strip().upper()
    service_code = (row.get("service_code") or row.get("service") or "").strip().upper()
    status = (row.get("status") or "RECEIVED").strip().upper().replace(" ", "_")

    if not order_id:
        raise DataValidationError("order_id kosong", "MISSING_ORDER_ID")
    if customer_id not in valid_customer_ids:
        raise DataValidationError(f"customer_id tidak dikenal: '{customer_id}'", "UNKNOWN_CUSTOMER")
    if service_code not in valid_service_codes:
        raise DataValidationError(f"service_code tidak dikenal: '{service_code}'", "UNKNOWN_SERVICE")

    qty_raw = row.get("weight_kg") or row.get("qty") or row.get("weight")
    weight_or_qty = parse_positive_float(qty_raw, "weight_or_qty")
    is_express = parse_bool_flexible(row.get("is_express") or row.get("express"))
    created_at = parse_datetime_flexible(row.get("created_at") or row.get("order_date"))

    picked_up_raw = (row.get("picked_up_at") or row.get("pickup_date") or "").strip()
    picked_up_at = parse_datetime_flexible(picked_up_raw) if picked_up_raw else None

    if picked_up_at is not None and picked_up_at < created_at:
        raise BusinessRuleError(
            "picked_up_at lebih awal dari created_at",
            "INVALID_PICKUP_TIMESTAMP",
        )

    return {
        "order_id": order_id,
        "customer_id": customer_id,
        "service_code": service_code,
        "weight_or_qty": round(weight_or_qty, 2),
        "is_express": is_express,
        "status": status,
        "created_at": created_at.isoformat(sep=" "),
        "picked_up_at": picked_up_at.isoformat(sep=" ") if picked_up_at else "",
    }
