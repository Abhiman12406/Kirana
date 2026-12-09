"""Idempotent seed script for loading supplier_master.json and purchase_orders.json into Supabase."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"


def load_seed_data(data_dir: Path = DATA_DIR) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Load and validate suppliers and purchase orders from local JSON files."""
    suppliers_path = data_dir / "supplier_master.json"
    pos_path = data_dir / "purchase_orders.json"

    with suppliers_path.open("r", encoding="utf-8") as f:
        suppliers = json.load(f)
    with pos_path.open("r", encoding="utf-8") as f:
        purchase_orders = json.load(f)

    if not isinstance(suppliers, list) or not isinstance(purchase_orders, list):
        raise ValueError("Seed JSON files must contain top-level arrays.")

    return suppliers, purchase_orders


def seed_supabase(suppliers: list[dict[str, Any]], purchase_orders: list[dict[str, Any]]) -> None:
    """Upsert suppliers and purchase orders into Supabase."""
    supabase_url = os.getenv("SUPABASE_URL", "").strip()
    supabase_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()

    if not supabase_url or not supabase_key:
        raise RuntimeError(
            "SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY must be set (or run with --dry-run)."
        )

    try:
        from supabase import create_client
    except ImportError as exc:
        raise RuntimeError("supabase package is not installed. Run: pip install supabase") from exc

    client = create_client(supabase_url, supabase_key)

    supplier_rows = [
        {
            "supplier_id": s["supplier_id"],
            "name": s["name"],
            "language": s["language"],
            "bank_account": s["bank_account"],
            "upi_id": s["upi_id"],
            "status": s.get("status", "verified"),
        }
        for s in suppliers
    ]
    po_rows = [
        {
            "po_id": po["po_id"],
            "supplier_id": po["supplier_id"],
            "expected_amount": po["expected_amount"],
            "items": po.get("items", []),
            "po_date": po["date"],
        }
        for po in purchase_orders
    ]

    client.table("suppliers").upsert(supplier_rows, on_conflict="supplier_id").execute()
    client.table("purchase_orders").upsert(po_rows, on_conflict="po_id").execute()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Seed KiranaPay Guard data into Supabase.")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Parse and validate local JSON seed files without connecting to Supabase.",
    )
    args = parser.parse_args(argv)

    suppliers, purchase_orders = load_seed_data()

    if args.dry_run:
        print(
            f"[DRY RUN] Parsed {len(suppliers)} suppliers and {len(purchase_orders)} purchase orders."
        )
        for s in suppliers:
            print(f"  - Supplier {s['supplier_id']}: {s['name']} ({s['language']})")
        for po in purchase_orders:
            print(
                f"  - PO {po['po_id']} -> {po['supplier_id']} | ₹{po['expected_amount']:,.2f}"
            )
        return 0

    try:
        seed_supabase(suppliers, purchase_orders)
    except RuntimeError as exc:
        print(f"[FALLBACK/SKIP] {exc}", file=sys.stderr)
        print(
            f"Local JSON fallback remains ready ({len(suppliers)} suppliers, {len(purchase_orders)} POs)."
        )
        return 1

    print(
        f"Successfully seeded {len(suppliers)} suppliers and {len(purchase_orders)} purchase orders into Supabase."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
