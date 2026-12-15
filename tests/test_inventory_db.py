"""Tests for the SQLite inventory layer (no Streamlit runtime needed)."""

import sqlite3

import pytest

from inventory_db import (
    CREATE_INVENTORY_TABLE_SQL,
    INVENTORY_COLUMNS,
    connect_db,
    ensure_schema,
    initialize_data,
    load_data,
    update_data,
)


@pytest.fixture()
def db_path(tmp_path):
    return tmp_path / "inventory.db"


def test_connect_db_reports_creation_only_first_time(db_path):
    conn, created = connect_db(db_path)
    assert created is True
    conn.close()

    conn, created = connect_db(db_path)
    assert created is False
    conn.close()


def test_initialize_and_load_seed_data(db_path):
    conn, _ = connect_db(db_path)
    initialize_data(conn)
    df = load_data(conn)

    assert list(df.columns) == INVENTORY_COLUMNS
    assert len(df) == 22
    assert df.iloc[0]["item_name"] == "Bottled Water (500ml)"
    conn.close()


def test_load_data_missing_table_returns_empty_frame(db_path):
    conn, _ = connect_db(db_path)
    df = load_data(conn)

    assert df is not None
    assert list(df.columns) == INVENTORY_COLUMNS
    assert len(df) == 0
    conn.close()


def test_update_data_edits_adds_and_deletes(db_path):
    conn, _ = connect_db(db_path)
    initialize_data(conn)
    df = load_data(conn)

    update_data(
        conn,
        df,
        {
            "edited_rows": {0: {"price": 9.99}},
            "added_rows": [
                {
                    "item_name": "Test Item",
                    "price": 3.25,
                    "units_sold": 4,
                    "units_left": 6,
                    "cost_price": 1.25,
                    "reorder_point": 2,
                    "description": "Added by the test suite",
                }
            ],
            "deleted_rows": [1],
        },
    )

    after = load_data(conn)
    assert len(after) == 22  # 22 seeds + 1 added - 1 deleted
    assert after.iloc[0]["price"] == 9.99
    assert "Soda (355ml)" not in set(after["item_name"])  # row index 1 deleted
    assert "Test Item" in set(after["item_name"])
    conn.close()


def test_update_data_with_no_changes_is_noop(db_path):
    conn, _ = connect_db(db_path)
    initialize_data(conn)
    df = load_data(conn)

    update_data(conn, df, {})

    assert len(load_data(conn)) == 22
    conn.close()


@pytest.mark.parametrize(
    "delta",
    [
        {"price": -1},
        {"cost_price": -0.5},
        {"item_name": "   "},
        {"units_left": 1.5},
        {"units_sold": -2},
        {"reorder_point": "abc"},
    ],
)
def test_update_data_rejects_invalid_edited_rows(db_path, delta):
    conn, _ = connect_db(db_path)
    initialize_data(conn)
    df = load_data(conn)

    with pytest.raises(ValueError):
        update_data(conn, df, {"edited_rows": {0: delta}})

    # Nothing was written: seed row 0 is untouched.
    after = load_data(conn)
    assert after.iloc[0]["item_name"] == "Bottled Water (500ml)"
    assert after.iloc[0]["price"] == 1.5
    conn.close()


def test_update_data_rejects_invalid_added_rows(db_path):
    conn, _ = connect_db(db_path)
    initialize_data(conn)
    df = load_data(conn)

    with pytest.raises(ValueError):
        update_data(
            conn,
            df,
            {
                "added_rows": [
                    {
                        "item_name": "",
                        "price": 1.0,
                        "units_sold": 0,
                        "units_left": 1,
                        "cost_price": 0.5,
                        "reorder_point": 0,
                        "description": "blank name",
                    }
                ]
            },
        )

    assert len(load_data(conn)) == 22
    conn.close()


def test_ensure_schema_creates_table_for_preexisting_empty_file(db_path):
    # A pre-existing empty file: connect_db reports "not just created",
    # so initialize_data is skipped by the app; ensure_schema must
    # still create the table so reads/writes work.
    db_path.write_bytes(b"")
    conn, created = connect_db(db_path)
    assert created is False

    ensure_schema(conn)
    df = load_data(conn)
    assert list(df.columns) == INVENTORY_COLUMNS
    assert len(df) == 0

    update_data(
        conn,
        df,
        {
            "added_rows": [
                {
                    "item_name": "First Item",
                    "price": 2.0,
                    "units_sold": 0,
                    "units_left": 3,
                    "cost_price": 1.0,
                    "reorder_point": 1,
                    "description": "added after ensure_schema",
                }
            ]
        },
    )
    assert len(load_data(conn)) == 1
    conn.close()


def test_ensure_schema_is_idempotent_on_seeded_db(db_path):
    conn, _ = connect_db(db_path)
    initialize_data(conn)

    ensure_schema(conn)
    ensure_schema(conn)

    assert len(load_data(conn)) == 22
    conn.close()


def test_initialize_data_is_idempotent(db_path):
    conn, _ = connect_db(db_path)
    initialize_data(conn)
    initialize_data(conn)
    initialize_data(conn)

    assert len(load_data(conn)) == 22
    conn.close()


def test_initialize_data_does_not_seed_nonempty_table(db_path):
    conn, _ = connect_db(db_path)
    ensure_schema(conn)
    update_data(
        conn,
        load_data(conn),
        {
            "added_rows": [
                {
                    "item_name": "Only Item",
                    "price": 1.0,
                    "units_sold": 0,
                    "units_left": 1,
                    "cost_price": 0.5,
                    "reorder_point": 0,
                    "description": "pre-existing row",
                }
            ]
        },
    )

    initialize_data(conn)

    df = load_data(conn)
    assert len(df) == 1
    assert df.iloc[0]["item_name"] == "Only Item"
    conn.close()


# ---------------------------------------------------------------------------
# Database-state matrix: every case gets a fresh tmp_path SQLite file.


def _prepare_nonexistent(db_path):
    pass


def _prepare_zero_byte(db_path):
    db_path.write_bytes(b"")


def _prepare_schema_no_rows(db_path):
    conn = sqlite3.connect(db_path)
    conn.execute(CREATE_INVENTORY_TABLE_SQL)
    conn.commit()
    conn.close()


def _prepare_schema_with_rows(db_path):
    conn = sqlite3.connect(db_path)
    conn.execute(CREATE_INVENTORY_TABLE_SQL)
    conn.execute(
        "INSERT INTO inventory (item_name, price, units_sold, units_left, "
        "cost_price, reorder_point, description) "
        "VALUES ('Pre-existing item', 4.20, 1, 2, 2.00, 1, 'kept as-is')"
    )
    conn.commit()
    conn.close()


def _prepare_unrelated_table(db_path):
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE something_else (x INTEGER)")
    conn.commit()
    conn.close()


@pytest.mark.parametrize(
    "prepare, expected_rows, expected_first_name",
    [
        (_prepare_nonexistent, 22, "Bottled Water (500ml)"),
        (_prepare_zero_byte, 22, "Bottled Water (500ml)"),
        (_prepare_schema_no_rows, 22, "Bottled Water (500ml)"),
        (_prepare_schema_with_rows, 1, "Pre-existing item"),
        (_prepare_unrelated_table, 22, "Bottled Water (500ml)"),
    ],
    ids=[
        "nonexistent",
        "zero-byte",
        "schema-no-rows",
        "schema-with-rows",
        "unrelated-table-only",
    ],
)
def test_initialize_data_across_database_states(
    db_path, prepare, expected_rows, expected_first_name
):
    prepare(db_path)

    conn, _ = connect_db(db_path)
    ensure_schema(conn)
    initialize_data(conn)

    df = load_data(conn)
    assert list(df.columns) == INVENTORY_COLUMNS
    assert len(df) == expected_rows
    assert df.iloc[0]["item_name"] == expected_first_name
    conn.close()


def test_initialize_data_never_duplicates_seed_rows(db_path):
    conn, _ = connect_db(db_path)
    initialize_data(conn)
    initialize_data(conn)

    rows = list(conn.execute("SELECT id, item_name FROM inventory"))
    assert len(rows) == 22
    assert len({name for _, name in rows}) == 22
    assert len({row_id for row_id, _ in rows}) == 22
    conn.close()


def _create_partial_inventory(db_path, with_row):
    conn = sqlite3.connect(db_path)
    conn.execute(
        "CREATE TABLE inventory (id INTEGER PRIMARY KEY AUTOINCREMENT, item_name TEXT)"
    )
    if with_row:
        conn.execute("INSERT INTO inventory (item_name) VALUES ('Legacy item')")
    conn.commit()
    conn.close()


@pytest.mark.parametrize("with_row", [False, True], ids=["empty", "with-row"])
def test_ensure_schema_rejects_inventory_table_with_missing_columns(db_path, with_row):
    _create_partial_inventory(db_path, with_row=with_row)
    conn, _ = connect_db(db_path)

    with pytest.raises(sqlite3.DatabaseError, match="missing required columns"):
        ensure_schema(conn)

    conn.close()


@pytest.mark.parametrize("with_row", [False, True], ids=["empty", "with-row"])
def test_initialize_data_rejects_inventory_table_with_missing_columns(
    db_path, with_row
):
    _create_partial_inventory(db_path, with_row=with_row)
    conn, _ = connect_db(db_path)

    with pytest.raises(sqlite3.DatabaseError, match="missing required columns"):
        initialize_data(conn)

    conn.close()


def test_load_data_ignores_extra_table_columns(db_path):
    conn = sqlite3.connect(db_path)
    conn.execute(CREATE_INVENTORY_TABLE_SQL)
    conn.execute("ALTER TABLE inventory ADD COLUMN legacy_note TEXT")
    conn.execute(
        "INSERT INTO inventory (item_name, price, legacy_note) "
        "VALUES ('Legacy item', 2.50, 'note')"
    )
    conn.commit()

    df = load_data(conn)

    assert list(df.columns) == INVENTORY_COLUMNS
    assert len(df) == 1
    assert df.iloc[0]["item_name"] == "Legacy item"
    assert df.iloc[0]["price"] == 2.50
    conn.close()


def test_corrupt_database_file_raises_clear_error(db_path):
    db_path.write_bytes(b"this is definitely not a sqlite database" * 10)

    conn, created = connect_db(db_path)
    assert created is False

    with pytest.raises(sqlite3.DatabaseError, match="not a database"):
        ensure_schema(conn)

    conn.close()
