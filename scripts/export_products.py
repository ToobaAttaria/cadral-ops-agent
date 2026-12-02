import csv
import sys
from datetime import date, datetime
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))

from sqlalchemy import select

from backend.db.database import SessionLocal
from backend.db.models import Product


OUTPUT_FILE = ROOT_DIR / "data" / "csv" / "products.csv"
FIELDS = (
    "id",
    "sku",
    "name",
    "category",
    "description",
    "price_minor",
    "currency",
    "stock_quantity",
    "is_active",
    "created_at",
    "updated_at",
)


def csv_value(value: object) -> str:
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, bool):
        return str(value).lower()
    return "" if value is None else str(value)


def main() -> None:
    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    with SessionLocal() as db:
        products = db.scalars(select(Product).order_by(Product.sku)).all()

    with OUTPUT_FILE.open("w", encoding="utf-8-sig", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=FIELDS)
        writer.writeheader()
        for product in products:
            writer.writerow(
                {field: csv_value(getattr(product, field)) for field in FIELDS}
            )

    print(f"Exported {len(products)} product(s) to {OUTPUT_FILE.relative_to(ROOT_DIR)}.")


if __name__ == "__main__":
    main()
