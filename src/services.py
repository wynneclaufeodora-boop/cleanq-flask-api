"""Aturan bisnis dan pipeline pengolahan data CleanQ."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from src.cleaning import clean_order_row
from src.exceptions import CleanQError
from src.models import ALLOWED_STATUS_FLOW, LaundryOrder, ServiceRule
from src.storage import read_csv_rows, read_json, write_csv_rows, write_json


class CleanQProcessor:
    """Service utama untuk import, cleaning, perhitungan tagihan, denda, dan laporan."""

    EXPRESS_MULTIPLIER: float = 1.5
    STORAGE_GRACE_DAYS: int = 7
    STORAGE_FEE_PER_DAY: float = 5000.0

    def __init__(self, services_config: dict[str, Any]) -> None:
        self.services: dict[str, ServiceRule] = {}

        layanan_list = services_config.get("layanan")
        if isinstance(layanan_list, list):
            for item in layanan_list:
                if not isinstance(item, dict):
                    continue
                code = str(item.get("kode") or item.get("code") or "").strip().upper()
                if not code:
                    continue
                unit = str(item.get("satuan") or item.get("unit") or "kg").strip().lower()
                self.services[code] = ServiceRule(
                    code=code,
                    name=str(item.get("nama") or item.get("name") or code),
                    unit=unit,
                    price_per_unit=float(item.get("harga") or item.get("price_per_unit") or 0),
                    min_weight_kg=float(
                        item.get("min_weight_kg", 3.0 if unit == "kg" else 0.0)
                    ),
                    turnaround_hours=int(
                        item.get("durasi_jam") or item.get("turnaround_hours") or 48
                    ),
                )

        rules_raw = services_config.get("services")
        if isinstance(rules_raw, dict):
            for code, cfg in rules_raw.items():
                key = code.strip().upper()
                unit = str(cfg.get("unit") or "kg").strip().lower()
                self.services[key] = ServiceRule(
                    code=key,
                    name=str(cfg.get("name") or key),
                    unit=unit,
                    price_per_unit=float(cfg.get("price_per_unit", cfg.get("price", 0))),
                    min_weight_kg=float(cfg.get("min_weight_kg", 3.0 if unit == "kg" else 0.0)),
                    turnaround_hours=int(cfg.get("turnaround_hours", 48)),
                )

        rules_meta = services_config.get("rules", {})
        self.storage_grace_days = int(rules_meta.get("storage_grace_days", self.STORAGE_GRACE_DAYS))
        self.storage_fee_per_day = float(
            rules_meta.get("storage_fee_per_day", self.STORAGE_FEE_PER_DAY)
        )

    def calculate_order_billing(
        self,
        service_code: str,
        weight_or_qty: float,
        is_express: bool,
        created_at: datetime,
        picked_up_at: datetime | None,
        reference_time: datetime | None = None,
    ) -> tuple[float, float, float, datetime]:
        """Hitung subtotal, denda penyimpanan, total tagihan, dan estimasi selesai."""
        rule = self.services[service_code]
        billable_qty = weight_or_qty
        if rule.unit == "kg" and rule.min_weight_kg > 0:
            billable_qty = max(weight_or_qty, rule.min_weight_kg)

        subtotal = billable_qty * rule.price_per_unit
        if is_express:
            subtotal *= self.EXPRESS_MULTIPLIER

        end_ref = picked_up_at or reference_time or datetime.now()
        elapsed_days = (end_ref - created_at).days
        overdue_days = max(0, elapsed_days - self.storage_grace_days)
        storage_fee = overdue_days * self.storage_fee_per_day

        total_bill = round(subtotal + storage_fee, 2)
        turnaround = max(1, rule.turnaround_hours // 2 if is_express else rule.turnaround_hours)
        estimated_ready_at = created_at + timedelta(hours=turnaround)
        return round(subtotal, 2), round(storage_fee, 2), total_bill, estimated_ready_at

    @staticmethod
    def is_valid_status_transition(current_status: str, next_status: str) -> bool:
        """Cek apakah perpindahan status hanya maju sesuai alur."""
        curr = current_status.strip().upper()
        nxt = next_status.strip().upper()
        if curr not in ALLOWED_STATUS_FLOW or nxt not in ALLOWED_STATUS_FLOW:
            return False
        return ALLOWED_STATUS_FLOW.index(nxt) == ALLOWED_STATUS_FLOW.index(curr) + 1

    def run_pipeline(
        self,
        data_dir: Path,
        output_dir: Path,
        reference_time: datetime | None = None,
    ) -> dict[str, Any]:
        """Jalankan import, deduplikasi, cleaning, billing, dan penyimpanan output."""
        customers_rows = read_csv_rows(data_dir / "customers.csv")
        customer_ids: set[str] = {
            (r.get("customer_id") or "").strip().upper()
            for r in customers_rows
            if (r.get("customer_id") or "").strip()
        }

        raw_orders = read_csv_rows(data_dir / "orders_seed.csv")
        seen_order_ids: set[str] = set()
        clean_records: list[dict[str, Any]] = []
        rejected_records: list[dict[str, str]] = []
        rejection_reasons: dict[str, int] = defaultdict(int)

        for idx, row in enumerate(raw_orders, start=2):
            try:
                cleaned = clean_order_row(row, customer_ids, set(self.services.keys()))
                oid = cleaned["order_id"]
                if oid in seen_order_ids:
                    rejected_records.append({
                        "row_number": str(idx),
                        "order_id": oid,
                        "reason_code": "DUPLICATE_ORDER_ID",
                        "reason": f"Duplikat order_id '{oid}'",
                    })
                    rejection_reasons["DUPLICATE_ORDER_ID"] += 1
                    continue

                seen_order_ids.add(oid)
                created_dt = datetime.fromisoformat(cleaned["created_at"])
                picked_dt = (
                    datetime.fromisoformat(cleaned["picked_up_at"])
                    if cleaned["picked_up_at"]
                    else None
                )

                subtotal, storage_fee, total_bill, est_ready = self.calculate_order_billing(
                    service_code=cleaned["service_code"],
                    weight_or_qty=cleaned["weight_or_qty"],
                    is_express=cleaned["is_express"],
                    created_at=created_dt,
                    picked_up_at=picked_dt,
                    reference_time=reference_time,
                )

                order_obj = LaundryOrder(
                    order_id=oid,
                    customer_id=cleaned["customer_id"],
                    service_code=cleaned["service_code"],
                    weight_or_qty=cleaned["weight_or_qty"],
                    is_express=cleaned["is_express"],
                    status=cleaned["status"],
                    created_at=created_dt,
                    picked_up_at=picked_dt,
                    subtotal=subtotal,
                    storage_fee=storage_fee,
                    total_bill=total_bill,
                    estimated_ready_at=est_ready,
                )

                clean_records.append({
                    "order_id": order_obj.order_id,
                    "customer_id": order_obj.customer_id,
                    "service_code": order_obj.service_code,
                    "weight_or_qty": order_obj.weight_or_qty,
                    "is_express": order_obj.is_express,
                    "status": order_obj.status,
                    "created_at": order_obj.created_at.isoformat(sep=" "),
                    "picked_up_at": (
                        order_obj.picked_up_at.isoformat(sep=" ") if order_obj.picked_up_at else ""
                    ),
                    "estimated_ready_at": (
                        order_obj.estimated_ready_at.isoformat(sep=" ")
                        if order_obj.estimated_ready_at
                        else ""
                    ),
                    "subtotal": order_obj.subtotal,
                    "storage_fee": order_obj.storage_fee,
                    "total_bill": order_obj.total_bill,
                })
            except CleanQError as exc:
                code = getattr(exc, "reason_code", "CLEANQ_ERROR")
                rejected_records.append({
                    "row_number": str(idx),
                    "order_id": (row.get("order_id") or "").strip().upper(),
                    "reason_code": code,
                    "reason": str(exc),
                })
                rejection_reasons[code] += 1

        daily_revenue: dict[str, float] = defaultdict(float)
        service_revenue: dict[str, float] = defaultdict(float)
        overdue_orders: list[dict[str, Any]] = []

        for rec in clean_records:
            day_key = rec["created_at"][:10]
            daily_revenue[day_key] = round(daily_revenue[day_key] + float(rec["total_bill"]), 2)
            svc_key = rec["service_code"]
            service_revenue[svc_key] = round(service_revenue[svc_key] + float(rec["total_bill"]), 2)
            if float(rec["storage_fee"]) > 0 and rec["status"] != "PICKED_UP":
                overdue_orders.append(rec)

        report = {
            "total_orders_clean": len(clean_records),
            "total_revenue": round(sum(float(r["total_bill"]) for r in clean_records), 2),
            "total_storage_fee": round(sum(float(r["storage_fee"]) for r in clean_records), 2),
            "daily_revenue": dict(sorted(daily_revenue.items())),
            "service_revenue": dict(sorted(service_revenue.items())),
            "overdue_unpicked_count": len(overdue_orders),
            "overdue_unpicked_orders": overdue_orders,
        }

        summary = {
            "total_rows_read": len(raw_orders),
            "accepted_count": len(clean_records),
            "rejected_count": len(rejected_records),
            "rejection_reasons": dict(rejection_reasons),
        }

        clean_fields = [
            "order_id",
            "customer_id",
            "service_code",
            "weight_or_qty",
            "is_express",
            "status",
            "created_at",
            "picked_up_at",
            "estimated_ready_at",
            "subtotal",
            "storage_fee",
            "total_bill",
        ]
        write_csv_rows(output_dir / "clean_orders.csv", clean_fields, clean_records)
        write_csv_rows(
            output_dir / "rejected_orders.csv",
            ["row_number", "order_id", "reason_code", "reason"],
            rejected_records,
        )
        write_json(output_dir / "import_summary.json", summary)
        write_json(output_dir / "revenue_report.json", report)

        return {"summary": summary, "report": report, "orders": clean_records}


def run_cli_pipeline(base_dir: Path | None = None) -> dict[str, Any]:
    """Entry point menjalankan pipeline dari CLI."""
    root = base_dir or Path(__file__).resolve().parent.parent
    data_dir = root / "data"
    output_dir = root / "output"
    services_cfg = read_json(data_dir / "services.json")
    processor = CleanQProcessor(services_cfg)
    return processor.run_pipeline(data_dir=data_dir, output_dir=output_dir)


if __name__ == "__main__":
    result = run_cli_pipeline()
    print("Import summary:", result["summary"])
