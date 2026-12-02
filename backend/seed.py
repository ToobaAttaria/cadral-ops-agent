import random
import uuid
from datetime import datetime, timedelta, timezone

import bcrypt
from faker import Faker
from sqlalchemy.orm import Session

from backend.config import settings
from backend.db.database import SessionLocal, engine
from backend.db.models import Base, Customer, Order, OrderItem, Product, User


faker = Faker("en_GB")
faker.seed_instance(20261203)
random.seed(20261203)


def hash_password(password: str) -> str:
    encoded = password.encode("utf-8")
    if len(encoded) > 72:
        encoded = encoded[:72]
    return bcrypt.hashpw(encoded, bcrypt.gensalt()).decode("utf-8")


def clear_and_create_schema() -> None:
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)


def seed_users(db: Session) -> None:
    now = datetime.now(timezone.utc)
    users = (
        (settings.admin_email, settings.admin_password, "admin", "Cadral Admin"),
        (settings.agent_email, settings.agent_password, "agent", "Cadral Agent"),
    )
    for email, password, role, display_name in users:
        db.add(
            User(
                id=str(uuid.uuid4()),
                email=email,
                password_hash=hash_password(password),
                role=role,
                display_name=display_name,
                is_active=True,
                created_at=now,
                updated_at=now,
            )
        )


def seed_customers(db: Session) -> list[Customer]:
    customers: list[Customer] = []
    now = datetime.now(timezone.utc)
    for index in range(1, 51):
        customers.append(
            Customer(
                id=str(uuid.uuid4()),
                external_reference=f"CUS-UK-{index:04d}",
                email=f"customer{index:03d}@example.co.uk",
                phone=faker.phone_number(),
                display_name=faker.name(),
                address_line1=faker.street_address(),
                address_line2=None,
                city=faker.city(),
                county=faker.county(),
                postcode=faker.postcode(),
                country_code="GB",
                risk_tier=random.choice(("normal", "normal", "normal", "review")),
                created_at=now,
                updated_at=now,
            )
        )
    db.add_all(customers)
    db.flush()
    return customers


def seed_products(db: Session) -> list[Product]:
    catalogue = [
        ("Electronics", "Wireless Headphones", 5999),
        ("Electronics", "Bluetooth Speaker", 4499),
        ("Electronics", "USB-C Hub", 3299),
        ("Electronics", "Portable Charger", 2899),
        ("Electronics", "Smart Desk Lamp", 3999),
        ("Electronics", "Mechanical Keyboard", 7499),
        ("Electronics", "Wireless Mouse", 2499),
        ("Electronics", "Action Camera", 12999),
        ("Home & Kitchen", "Ceramic Mug Set", 2499),
        ("Home & Kitchen", "Non-Slip Cutting Board", 1899),
        ("Home & Kitchen", "Electric Kettle", 3499),
        ("Home & Kitchen", "Stainless Steel Pan", 6999),
        ("Home & Kitchen", "Cotton Table Runner", 1499),
        ("Home & Kitchen", "Storage Basket", 2299),
        ("Home & Kitchen", "Coffee Grinder", 4999),
        ("Home & Kitchen", "Bedside Alarm Clock", 2799),
        ("Clothing & Footwear", "Classic Crew T-Shirt", 1999),
        ("Clothing & Footwear", "Waterproof Rain Jacket", 6499),
        ("Clothing & Footwear", "Cotton Hoodie", 3999),
        ("Clothing & Footwear", "Running Trainers", 7999),
        ("Clothing & Footwear", "Wool Blend Scarf", 2499),
        ("Beauty", "Hand Cream Trio", 1899),
        ("Beauty", "Hydrating Face Serum", 2499),
        ("Beauty", "Natural Soap Set", 1599),
        ("Beauty", "Rechargeable Face Brush", 4999),
        ("Books", "UK Weekend Walking Guide", 1299),
        ("Books", "Modern British Cookbook", 2499),
        ("Books", "Mindfulness Journal", 1499),
        ("Books", "Children's Adventure Book", 899),
        ("Books", "History of London", 1899),
        ("Toys", "Wooden Puzzle", 1499),
        ("Toys", "Building Blocks Set", 2999),
        ("Toys", "Remote-Control Car", 3999),
        ("Sports", "Yoga Mat", 2499),
        ("Sports", "Resistance Band Set", 1799),
        ("Sports", "Insulated Water Bottle", 2199),
        ("Pet Supplies", "Calming Pet Bed", 3499),
        ("Pet Supplies", "Interactive Cat Toy", 1299),
        ("Pet Supplies", "Dog Lead", 1899),
        ("Pet Supplies", "Automatic Pet Feeder", 5999),
    ]

    products: list[Product] = []
    now = datetime.now(timezone.utc)
    for index, (category, name, price) in enumerate(catalogue, start=1):
        products.append(
            Product(
                id=str(uuid.uuid4()),
                sku=f"SKU-{index:04d}",
                name=name,
                category=category,
                description=f"{name} for everyday use.",
                price_minor=price,
                currency="GBP",
                stock_quantity=random.randint(0, 150),
                is_active=random.random() > 0.08,
                created_at=now,
                updated_at=now,
            )
        )
    db.add_all(products)
    db.flush()
    return products


def seed_orders(
    db: Session,
    customers: list[Customer],
    products: list[Product],
) -> None:
    status_list = (
        ["processing"] * 15
        + ["shipped"] * 25
        + ["delivered"] * 30
        + ["cancelled"] * 15
        + ["returned"] * 15
    )
    random.shuffle(status_list)
    now = datetime.now(timezone.utc)

    for index in range(1, 101):
        status = status_list[index - 1]
        customer = customers[(index - 1) % len(customers)]
        created_at = now - timedelta(
            days=random.randint(0, 59),
            hours=random.randint(0, 23),
        )

        if status == "processing":
            payment_status = "paid"
            carrier = None
            tracking_number = None
            estimated_delivery_at = created_at + timedelta(days=random.randint(3, 7))
            delivered_at = None
        elif status == "shipped":
            payment_status = "paid"
            carrier = random.choice(("Royal Mail", "Evri", "DPD"))
            tracking_number = f"GB{random.randint(100000000, 999999999)}"
            estimated_delivery_at = created_at + timedelta(days=random.randint(2, 5))
            delivered_at = None
        elif status == "delivered":
            payment_status = "paid"
            carrier = random.choice(("Royal Mail", "Evri", "DPD"))
            tracking_number = f"GB{random.randint(100000000, 999999999)}"
            delivered_at = created_at + timedelta(days=random.randint(2, 7))
            estimated_delivery_at = delivered_at
        elif status == "cancelled":
            payment_status = random.choice(("failed", "refunded"))
            carrier = None
            tracking_number = None
            estimated_delivery_at = None
            delivered_at = None
        else:
            payment_status = random.choice(("refunded", "partially_refunded"))
            carrier = random.choice(("Royal Mail", "Evri", "DPD"))
            tracking_number = f"GB{random.randint(100000000, 999999999)}"
            delivered_at = created_at + timedelta(days=random.randint(2, 6))
            estimated_delivery_at = delivered_at

        order = Order(
            id=str(uuid.uuid4()),
            order_number=f"CAD-UK-{100000 + index:06d}",
            customer_id=customer.id,
            status=status,
            subtotal_minor=0,
            shipping_minor=random.choice((0, 399, 499)),
            refund_minor=0,
            currency="GBP",
            payment_status=payment_status,
            tracking_number=tracking_number,
            carrier=carrier,
            estimated_delivery_at=estimated_delivery_at,
            delivered_at=delivered_at,
            created_at=created_at,
            updated_at=max(created_at, now - timedelta(days=random.randint(0, 3))),
        )

        subtotal = 0
        chosen_products = random.sample(products, random.randint(1, 4))
        for product in chosen_products:
            quantity = random.randint(1, 3)
            line_total = product.price_minor * quantity
            subtotal += line_total
            db.add(
                OrderItem(
                    id=str(uuid.uuid4()),
                    order=order,
                    product_id=product.id,
                    quantity=quantity,
                    unit_price_minor=product.price_minor,
                    line_total_minor=line_total,
                    created_at=created_at,
                )
            )

        order.subtotal_minor = subtotal
        if status == "returned":
            order.refund_minor = subtotal
        elif status == "cancelled" and payment_status == "refunded":
            order.refund_minor = subtotal
        db.add(order)


def seed() -> None:
    clear_and_create_schema()
    db = SessionLocal()
    try:
        seed_users(db)
        customers = seed_customers(db)
        products = seed_products(db)
        seed_orders(db, customers, products)
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()

    print("Seed complete")
    print("Users: 2")
    print("Customers: 50")
    print("Products: 40")
    print("Orders: 100")


if __name__ == "__main__":
    seed()
