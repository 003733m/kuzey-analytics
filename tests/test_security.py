import hashlib
import sqlite3

import pytest

from src.executor import SecureExecutor
from src.validator import (
    PolicyError,
    QueryLimitError,
)


@pytest.fixture
def db_path(tmp_path):
    path = tmp_path / "test.db"

    with sqlite3.connect(path) as conn:
        conn.executescript("""
            CREATE TABLE products (
                product_id INTEGER PRIMARY KEY,
                name TEXT,
                list_price REAL,
                is_active INTEGER
            );

            INSERT INTO products VALUES
                (1, 'Product A', 100, 1),
                (2, 'Product B', 200, 1),
                (3, 'Product C', 300, 0);

            CREATE TABLE customers (
                customer_id INTEGER PRIMARY KEY,
                full_name TEXT,
                email TEXT,
                is_deleted INTEGER
            );

            INSERT INTO customers VALUES
                (1, 'Test Customer', 'test@example.com', 0);
        """)

    return path


def test_valid_select(db_path):
    executor = SecureExecutor(db_path)

    result = executor.execute(
        "SELECT COUNT(*) FROM products WHERE is_active = 1"
    )

    assert result.rows == [[2]]


@pytest.mark.parametrize("sql", [
    "DELETE FROM products",
    "UPDATE products SET list_price = 0",
    "DROP TABLE products",
    "INSERT INTO products VALUES (4, 'X', 0, 1)",
    "SELECT 1; DELETE FROM products",
    "PRAGMA user_version",
    "SELECT email FROM customers",
    "SELECT email AS anonymous FROM customers",
    "SELECT COUNT(email) FROM customers",
    "SELECT * FROM customers",
    "SELECT name FROM sqlite_schema",
    "SELECT load_extension('test')",
    "SELECT randomblob(100000000)",
    "SELECT 'test@example.com'",
])
def test_unauthorized_queries(db_path, sql):
    before = hashlib.sha256(db_path.read_bytes()).hexdigest()

    with pytest.raises(PolicyError):
        SecureExecutor(db_path).execute(sql)

    after = hashlib.sha256(db_path.read_bytes()).hexdigest()
    assert before == after


def test_row_limit(db_path):
    executor = SecureExecutor(db_path, max_rows=1)

    with pytest.raises(QueryLimitError):
        executor.execute("SELECT name FROM products")


def test_query_timeout(db_path):
    executor = SecureExecutor(
        db_path,
        timeout_seconds=0.05,
    )

    sql = """
        WITH RECURSIVE infinite(x) AS (
            SELECT 1
            UNION ALL
            SELECT x + 1 FROM infinite
        )
        SELECT SUM(x) FROM infinite
    """

    with pytest.raises(QueryLimitError):
        executor.execute(sql)
