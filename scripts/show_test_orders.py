from decimal import Decimal

from sqlalchemy import select

from backend.db.database import SessionLocal
from backend.db.models import Customer, Order


STATUSES = ("delivered", "shipped", "processing")
ORDERS_PER_STATUS = 3


def main() -> None:
    print("ORDER_NUMBER | STATUS | CUSTOMER_EMAIL | TOTAL_GBP")
    with SessionLocal() as db:
        for status in STATUSES:
            orders = db.scalars(
                select(Order)
                .join(Customer, Customer.id == Order.customer_id)
                .where(Order.status == status)
                .order_by(Order.order_number)
                .limit(ORDERS_PER_STATUS)
            )
            found = False
            for order in orders:
                found = True
                total = Decimal(order.subtotal_minor + order.shipping_minor) / 100
                print(
                    f"{order.order_number} | {order.status} | "
                    f"{order.customer.email or '(no email)'} | £{total:.2f}"
                )
            if not found:
                print(f"(no {status} orders found)")


if __name__ == "__main__":
    main()
