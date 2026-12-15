"""SQLite inventory storage.

Extracted from ``streamlit_app.py`` so the database logic can be unit
tested without launching the Streamlit UI (importing the app module
executed page-config and widget code at import time).
"""

from collections import defaultdict
import math
import os
from pathlib import Path
import sqlite3

import pandas as pd


def connect_db(db_path=None):
    """Connects to the sqlite database.

    Path resolution, highest priority first: an explicit ``db_path``
    argument, the ``INVENTORY_DB_PATH`` environment variable, then
    ``inventory.db`` next to this module. The environment variable is
    read at call time (not import time) so deployments and tests can
    set it without re-importing the module.
    """

    if db_path is not None:
        db_filename = Path(db_path)
    elif os.environ.get("INVENTORY_DB_PATH"):
        db_filename = Path(os.environ["INVENTORY_DB_PATH"])
    else:
        db_filename = Path(__file__).parent / "inventory.db"
    db_already_exists = db_filename.exists()

    conn = sqlite3.connect(db_filename)
    db_was_just_created = not db_already_exists

    # The database holds the store's prices and stock: keep it owner-only.
    # Best effort -- chmod is unavailable on some platforms (Windows).
    try:
        os.chmod(db_filename, 0o600)
    except OSError:
        pass

    return conn, db_was_just_created


def oidc_enabled():
    """Whether the optional OIDC login gate is on.

    Read at call time so tests and deployments can toggle it without
    re-importing; default off keeps the app open as before.
    """
    return os.environ.get("INVENTORY_OIDC_ENABLED") == "1"


CREATE_INVENTORY_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS inventory (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_name TEXT,
    price REAL,
    units_sold INTEGER,
    units_left INTEGER,
    cost_price REAL,
    reorder_point INTEGER,
    description TEXT
)
"""


def _inventory_table_columns(conn):
    """Return the column names of the inventory table (empty if missing)."""
    return [row[1] for row in conn.execute("PRAGMA table_info(inventory)")]


def ensure_schema(conn):
    """Create the inventory table if it is missing (no seeding).

    Covers databases that already exist as files but have no table
    (e.g. a touched empty inventory.db, or a dropped table): without
    this, load_data returns an empty frame and the first INSERT
    fails with "no such table".

    A table that exists with the wrong shape (e.g. an older/partial
    schema) is rejected with a clear error instead of being used:
    CREATE TABLE IF NOT EXISTS is a no-op there, and reads/writes
    would otherwise fail later with confusing sqlite/pandas errors.
    """
    conn.execute(CREATE_INVENTORY_TABLE_SQL)
    columns = _inventory_table_columns(conn)
    missing = [column for column in INVENTORY_COLUMNS if column not in columns]
    if missing:
        raise sqlite3.DatabaseError(
            "inventory table is missing required columns: " + ", ".join(missing)
        )
    conn.commit()


def initialize_data(conn):
    """Initializes the inventory table with some data."""
    ensure_schema(conn)
    cursor = conn.cursor()

    # Idempotent: never seed a database that already has rows
    # (a second call previously duplicated all 22 seed items).
    cursor.execute("SELECT COUNT(*) FROM inventory")
    if cursor.fetchone()[0]:
        conn.commit()
        return

    cursor.execute(
        """
        INSERT INTO inventory
            (item_name, price, units_sold, units_left, cost_price, reorder_point, description)
        VALUES
            -- Beverages
            ('Bottled Water (500ml)', 1.50, 115, 15, 0.80, 16, 'Hydrating bottled water'),
            ('Soda (355ml)', 2.00, 93, 8, 1.20, 10, 'Carbonated soft drink'),
            ('Energy Drink (250ml)', 2.50, 12, 18, 1.50, 8, 'High-caffeine energy drink'),
            ('Coffee (hot, large)', 2.75, 11, 14, 1.80, 5, 'Freshly brewed hot coffee'),
            ('Juice (200ml)', 2.25, 11, 9, 1.30, 5, 'Fruit juice blend'),

            -- Snacks
            ('Potato Chips (small)', 2.00, 34, 16, 1.00, 10, 'Salted and crispy potato chips'),
            ('Candy Bar', 1.50, 6, 19, 0.80, 15, 'Chocolate and candy bar'),
            ('Granola Bar', 2.25, 3, 12, 1.30, 8, 'Healthy and nutritious granola bar'),
            ('Cookies (pack of 6)', 2.50, 8, 8, 1.50, 5, 'Soft and chewy cookies'),
            ('Fruit Snack Pack', 1.75, 5, 10, 1.00, 8, 'Assortment of dried fruits and nuts'),

            -- Personal Care
            ('Toothpaste', 3.50, 1, 9, 2.00, 5, 'Minty toothpaste for oral hygiene'),
            ('Hand Sanitizer (small)', 2.00, 2, 13, 1.20, 8, 'Small sanitizer bottle for on-the-go'),
            ('Pain Relievers (pack)', 5.00, 1, 5, 3.00, 3, 'Over-the-counter pain relief medication'),
            ('Bandages (box)', 3.00, 0, 10, 2.00, 5, 'Box of adhesive bandages for minor cuts'),
            ('Sunscreen (small)', 5.50, 6, 5, 3.50, 3, 'Small bottle of sunscreen for sun protection'),

            -- Household
            ('Batteries (AA, pack of 4)', 4.00, 1, 5, 2.50, 3, 'Pack of 4 AA batteries'),
            ('Light Bulbs (LED, 2-pack)', 6.00, 3, 3, 4.00, 2, 'Energy-efficient LED light bulbs'),
            ('Trash Bags (small, 10-pack)', 3.00, 5, 10, 2.00, 5, 'Small trash bags for everyday use'),
            ('Paper Towels (single roll)', 2.50, 3, 8, 1.50, 5, 'Single roll of paper towels'),
            ('Multi-Surface Cleaner', 4.50, 2, 5, 3.00, 3, 'All-purpose cleaning spray'),

            -- Others
            ('Lottery Tickets', 2.00, 17, 20, 1.50, 10, 'Assorted lottery tickets'),
            ('Newspaper', 1.50, 22, 20, 1.00, 5, 'Daily newspaper')
        """
    )
    conn.commit()


INVENTORY_COLUMNS = [
    "id",
    "item_name",
    "price",
    "units_sold",
    "units_left",
    "cost_price",
    "reorder_point",
    "description",
]


def load_data(conn):
    """Loads the inventory data from the database.

    Returns an empty DataFrame (with the inventory columns) when the
    table cannot be read, e.g. the database file exists but the table
    was dropped. Returning ``None`` here used to crash the page later
    at ``df[df["units_left"] < ...]`` with a misleading TypeError.
    """
    cursor = conn.cursor()

    try:
        cursor.execute(f"SELECT {', '.join(INVENTORY_COLUMNS)} FROM inventory")
        data = cursor.fetchall()
    except sqlite3.Error:
        return pd.DataFrame(columns=INVENTORY_COLUMNS)

    return pd.DataFrame(data, columns=INVENTORY_COLUMNS)


# SQLite REAL stores any finite double; these caps keep a typo (or a
# crafted request) from persisting absurd values.
MAX_MONEY = 1e9
MAX_COUNT = 1e9


def _validate_inventory_row(row):
    """Validate a row and return a normalized copy.

    Raises ValueError when a name is blank, a price is
    negative/non-numeric/non-finite, or a unit count is negative
    or fractional. Booleans are rejected explicitly: bool is an
    int subclass but never a valid amount or count here.

    Normalization: ``-0.0`` becomes ``0.0`` (``value + 0.0`` keeps the
    sign, a plain comparison does not fix it), so the stored value has
    no surprising negative zero.
    """
    # Keep the "missing key binds as NULL" behavior of added rows.
    normalized = defaultdict(lambda: None, row)

    name = row.get("item_name")
    if not isinstance(name, str) or not name.strip():
        raise ValueError("item_name must not be empty")

    for field in ("price", "cost_price"):
        value = row.get(field)
        if isinstance(value, bool):
            raise ValueError(f"{field} must be a non-negative number")
        try:
            number = float(value)
        except (TypeError, ValueError):
            raise ValueError(f"{field} must be a non-negative number") from None
        if not math.isfinite(number) or number < 0 or number > MAX_MONEY:
            raise ValueError(f"{field} must be a non-negative number")
        normalized[field] = 0.0 if number == 0 else value

    for field in ("units_sold", "units_left", "reorder_point"):
        value = row.get(field)
        if isinstance(value, bool):
            raise ValueError(f"{field} must be a non-negative integer")
        try:
            number = float(value)
        except (TypeError, ValueError):
            raise ValueError(f"{field} must be a non-negative integer") from None
        if (
            not math.isfinite(number)
            or number < 0
            or number > MAX_COUNT
            or not number.is_integer()
        ):
            raise ValueError(f"{field} must be a non-negative integer")
        normalized[field] = 0 if number == 0 else value

    return normalized


def update_data(conn, df, changes):
    """Updates the inventory data in the database.

    Edited and added rows are validated before anything is written,
    so an invalid row raises ValueError and leaves the database
    unchanged (no partial commits).
    """
    cursor = conn.cursor()

    edited_rows = []
    if changes.get("edited_rows"):
        for i, delta in changes["edited_rows"].items():
            row_dict = df.iloc[i].to_dict()
            row_dict.update(delta)
            edited_rows.append(row_dict)

    added_rows = [
        defaultdict(lambda: None, row) for row in changes.get("added_rows") or []
    ]

    edited_rows = [_validate_inventory_row(row) for row in edited_rows]
    added_rows = [_validate_inventory_row(row) for row in added_rows]

    if edited_rows:
        cursor.executemany(
            """
            UPDATE inventory
            SET
                item_name = :item_name,
                price = :price,
                units_sold = :units_sold,
                units_left = :units_left,
                cost_price = :cost_price,
                reorder_point = :reorder_point,
                description = :description
            WHERE id = :id
            """,
            edited_rows,
        )

    if added_rows:
        cursor.executemany(
            """
            INSERT INTO inventory
                (id, item_name, price, units_sold, units_left, cost_price, reorder_point, description)
            VALUES
                (:id, :item_name, :price, :units_sold, :units_left, :cost_price, :reorder_point, :description)
            """,
            added_rows,
        )

    if changes.get("deleted_rows"):
        cursor.executemany(
            "DELETE FROM inventory WHERE id = :id",
            ({"id": int(df.loc[i, "id"])} for i in changes["deleted_rows"]),
        )

    conn.commit()
