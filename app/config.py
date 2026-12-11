"""Shared configuration and read-only master data loaders for KiranaPay Guard."""

from __future__ import annotations

import json
import os
from pathlib import Path

from dotenv import load_dotenv

from app.models import PurchaseOrder, Supplier

load_dotenv()

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"


def has_llm_credentials() -> bool:
    """Return True only when Gemini API Studio or Vertex/Enterprise credentials are configured."""
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    if gemini_key and "your-" not in gemini_key and "xxxx" not in gemini_key:
        return True

    use_vertex = os.getenv("GOOGLE_GENAI_USE_VERTEXAI", "").strip().lower() in ("true", "1")
    use_enterprise = os.getenv("GOOGLE_GENAI_USE_ENTERPRISE", "").strip().lower() in ("true", "1")
    project = os.getenv("GOOGLE_CLOUD_PROJECT", "").strip()
    return bool((use_vertex or use_enterprise) and project)


def load_suppliers_map(data_dir: Path = DATA_DIR) -> dict[str, Supplier]:
    """Load the read-only verified supplier master keyed by supplier_id."""
    path = data_dir / "supplier_master.json"
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as f:
        raw = json.load(f)
    return {item["supplier_id"]: Supplier(**item) for item in raw}


def load_purchase_orders_map(data_dir: Path = DATA_DIR) -> dict[str, PurchaseOrder]:
    """Load the purchase order ledger keyed by po_id."""
    path = data_dir / "purchase_orders.json"
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as f:
        raw = json.load(f)
    return {item["po_id"]: PurchaseOrder(**item) for item in raw}
