"""Tests for the SQLite inventory layer (no Streamlit runtime needed)."""

import pytest

from inventory_db import (
    INVENTORY_COLUMNS,
    connect_db,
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
