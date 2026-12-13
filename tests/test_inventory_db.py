"""Tests for the SQLite inventory layer (no Streamlit runtime needed)."""

import pytest

from inventory_db import (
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
