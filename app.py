"""Flask JSON API untuk hasil pengolahan data CleanQ."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from flask import Flask, jsonify, request

from src.models import ALLOWED_STATUS_FLOW
from src.services import run_cli_pipeline
from src.storage import read_csv_rows, read_json

BASE_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = BASE_DIR / "output"

app = Flask(__name__)


def _ensure_outputs() -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, Any]]:
    """Muat output; jalankan pipeline otomatis jika file belum ada."""
    clean_path = OUTPUT_DIR / "clean_orders.csv"
    summary_path = OUTPUT_DIR / "import_summary.json"
    report_path = OUTPUT_DIR / "revenue_report.json"
    if not (clean_path.exists() and summary_path.exists() and report_path.exists()):
        run_cli_pipeline(BASE_DIR)
    return read_csv_rows(clean_path), read_json(summary_path), read_json(report_path)


@app.get("/api/health")
def health() -> Any:
    """Endpoint cek status layanan."""
    return jsonify({"status": "ok", "service": "CleanQ JSON API"}), 200


@app.get("/api/import-summary")
def import_summary() -> Any:
    """Ringkasan import data bersih dan data ditolak."""
    _, summary, _ = _ensure_outputs()
    rejected = read_csv_rows(OUTPUT_DIR / "rejected_orders.csv")
    return jsonify({"summary": summary, "rejected_sample": rejected[:20]}), 200


@app.get("/api/orders")
def list_orders() -> Any:
    """Daftar order bersih dengan filter opsional ?status=."""
    orders, _, _ = _ensure_outputs()
    status_filter = request.args.get("status")
    if status_filter:
        normalized = status_filter.strip().upper().replace(" ", "_")
        if normalized not in ALLOWED_STATUS_FLOW:
            return jsonify({
                "error": "INVALID_STATUS",
                "message": f"Status '{status_filter}' tidak valid.",
                "allowed_statuses": list(ALLOWED_STATUS_FLOW),
            }), 400
        orders = [o for o in orders if (o.get("status") or "").upper() == normalized]
    return jsonify({"count": len(orders), "orders": orders}), 200


@app.get("/api/orders/<string:order_id>")
def get_order_detail(order_id: str) -> Any:
    """Nota/detail satu order berdasarkan order_id."""
    orders, _, _ = _ensure_outputs()
    target = order_id.strip().upper()
    for order in orders:
        if (order.get("order_id") or "").strip().upper() == target:
            return jsonify({"order": order}), 200
    return jsonify({
        "error": "ORDER_NOT_FOUND",
        "message": f"Order dengan ID '{target}' tidak ditemukan.",
    }), 404


@app.get("/api/reports/revenue")
def revenue_report() -> Any:
    """Laporan pendapatan harian, per layanan, dan denda penyimpanan."""
    _, _, report = _ensure_outputs()
    return jsonify({"report": report}), 200


@app.post("/api/pipeline/run")
def trigger_pipeline() -> Any:
    """Jalankan ulang pipeline cleaning dan pengolahan."""
    result = run_cli_pipeline(BASE_DIR)
    return jsonify({"status": "completed", "summary": result["summary"]}), 200


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)
