import sqlite3
from pathlib import Path
from contextlib import closing


def make_database(path):
    path = Path(path)

    with closing(sqlite3.connect(path)) as conn:
        conn.executescript("""
            PRAGMA foreign_keys = ON;

            CREATE TABLE categories (
                category_id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                parent_id INTEGER REFERENCES categories(category_id)
            );

            CREATE TABLE customers (
                customer_id INTEGER PRIMARY KEY,
                full_name TEXT NOT NULL,
                email TEXT NOT NULL,
                city TEXT,
                signup_date TEXT NOT NULL,
                is_deleted INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE products (
                product_id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                category_id INTEGER NOT NULL
                    REFERENCES categories(category_id),
                list_price REAL NOT NULL,
                is_active INTEGER NOT NULL DEFAULT 1,
                description TEXT
            );

            CREATE TABLE orders (
                order_id INTEGER PRIMARY KEY,
                customer_id INTEGER NOT NULL
                    REFERENCES customers(customer_id),
                order_ts TEXT NOT NULL,
                status TEXT NOT NULL,
                coupon_code TEXT,
                shipping_fee REAL NOT NULL
            );

            CREATE TABLE order_items (
                order_item_id INTEGER PRIMARY KEY,
                order_id INTEGER NOT NULL
                    REFERENCES orders(order_id),
                product_id INTEGER NOT NULL
                    REFERENCES products(product_id),
                quantity INTEGER NOT NULL,
                unit_price REAL NOT NULL,
                discount_amount REAL NOT NULL DEFAULT 0
            );

            CREATE TABLE returns (
                return_id INTEGER PRIMARY KEY,
                order_item_id INTEGER NOT NULL
                    REFERENCES order_items(order_item_id),
                return_date TEXT NOT NULL,
                quantity INTEGER NOT NULL,
                reason TEXT NOT NULL,
                refund_amount REAL NOT NULL
            );

            INSERT INTO categories VALUES
                (1, 'Atölye', NULL),
                (2, 'Kesim', 1),
                (3, 'El Aleti', 2),
                (4, 'Ofis', NULL);

            INSERT INTO customers VALUES
                (1, 'Test Müşteri 1', 'c1@example.invalid',
                    'Ankara', '2026-01-01', 0),
                (2, 'Test Müşteri 2', 'c2@example.invalid',
                    'İzmir', '2026-01-01', 1),
                (3, 'Test Müşteri 3', 'c3@example.invalid',
                    'Ankara', '2026-01-01', 0),
                (4, 'Test Müşteri 4', 'c4@example.invalid',
                    'Antalya', '2027-01-01', 0),
                (5, 'Test Müşteri 5', 'c5@example.invalid',
                    'Ankara', '2027-01-01', 1);

            INSERT INTO products VALUES
                (1, 'Masa', 1, 1000, 1, 'Test ürünü'),
                (2, 'Testere', 3, 1000, 0, 'Test ürünü'),
                (3, 'Kalem', 4, 200, 1, 'Test ürünü');

            INSERT INTO orders VALUES
                (1, 1, '2026-12-31 20:59:59', 'delivered', NULL, 5),
                (2, 2, '2026-12-31 21:00:00', 'delivered', NULL, 10),
                (3, 3, '2027-03-31 20:59:59', 'cancelled', NULL, 20),
                (4, 3, '2027-03-31 21:00:00', 'cancelled', NULL, 30),
                (5, 1, '2027-12-31 20:59:59', 'delivered', NULL, 40),
                (6, 1, '2027-12-31 21:00:00', 'delivered', NULL, 60);

            INSERT INTO order_items VALUES
                (1, 1, 1, 1, 100, 0),
                (2, 2, 2, 4, 75, 10),
                (3, 3, 1, 1, 99, 0),
                (4, 4, 1, 1, 100, 0),
                (5, 5, 1, 2, 50, 0),
                (6, 5, 2, 1, 30, 0),
                (7, 6, 3, 1, 1000, 0);

            INSERT INTO returns VALUES
                (1, 2, '2027-01-04', 2, 'Test', 60),
                (2, 2, '2027-01-05', 1, 'Test', 70),
                (3, 1, '2027-02-02', 1, 'Test', 20),
                (4, 2, '2028-01-01', 1, 'Test', 30);
        """)

        conn.commit()

    return path
