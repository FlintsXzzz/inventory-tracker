"""Tests for the SQLite inventory layer (no Streamlit runtime needed)."""

import sqlite3
import threading
from pathlib import Path

import pytest

import inventory_db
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


def test_connect_db_uses_env_var_when_no_path(tmp_path, monkeypatch):
    env_db = tmp_path / "env-inventory.db"
    monkeypatch.setenv("INVENTORY_DB_PATH", str(env_db))

    conn, created = connect_db()
    assert created is True
    conn.close()

    assert env_db.exists()


def test_connect_db_explicit_path_wins_over_env(tmp_path, monkeypatch):
    env_db = tmp_path / "env-inventory.db"
    explicit_db = tmp_path / "explicit-inventory.db"
    monkeypatch.setenv("INVENTORY_DB_PATH", str(env_db))

    conn, _ = connect_db(explicit_db)
    conn.close()

    assert explicit_db.exists()
    assert not env_db.exists()


def test_connect_db_defaults_to_module_dir_without_env(tmp_path, monkeypatch):
    monkeypatch.delenv("INVENTORY_DB_PATH", raising=False)
    fake_module_dir = tmp_path / "app"
    fake_module_dir.mkdir()
    monkeypatch.setattr(
        inventory_db, "__file__", str(fake_module_dir / "inventory_db.py")
    )

    conn, created = connect_db()
    try:
        ((_, _, db_file),) = conn.execute("PRAGMA database_list").fetchall()
        assert Path(db_file) == fake_module_dir / "inventory.db"
        assert created is True
    finally:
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


# ---------------------------------------------------------------------------
# Partial seed, interleaved connections and batch atomicity.


def test_partial_seed_is_preserved_and_not_topped_up(db_path):
    # A table holding only a SUBSET of the seed rows must be left alone:
    # initialize_data short-circuits on "any row exists" (documented
    # idempotency), so it neither duplicates nor re-seeds the missing rows.
    conn, _ = connect_db(db_path)
    initialize_data(conn)
    conn.execute("DELETE FROM inventory WHERE id > 3")
    conn.commit()
    kept = list(conn.execute("SELECT id, item_name FROM inventory"))

    initialize_data(conn)

    rows = list(conn.execute("SELECT id, item_name FROM inventory"))
    assert rows == kept
    assert len(rows) == 3
    assert len({name for _, name in rows}) == 3  # no duplicates
    assert len(load_data(conn)) == 3
    conn.close()


def test_single_row_table_is_not_seeded(db_path):
    # The minimal partial seed: one hand-inserted row into an empty schema.
    conn, _ = connect_db(db_path)
    ensure_schema(conn)
    conn.execute("INSERT INTO inventory (item_name) VALUES ('Partial seed row')")
    conn.commit()

    initialize_data(conn)

    df = load_data(conn)
    assert len(df) == 1
    assert df.iloc[0]["item_name"] == "Partial seed row"
    conn.close()


def test_two_connections_see_each_others_commits(db_path):
    conn_a, _ = connect_db(db_path)
    initialize_data(conn_a)
    conn_b, _ = connect_db(db_path)

    # A commits an insert; B (separate connection) must observe it.
    update_data(
        conn_a,
        load_data(conn_a),
        {
            "added_rows": [
                {
                    "item_name": "Interleaved item",
                    "price": 4.0,
                    "units_sold": 0,
                    "units_left": 5,
                    "cost_price": 2.0,
                    "reorder_point": 1,
                    "description": "written by conn A",
                }
            ]
        },
    )
    assert "Interleaved item" in set(load_data(conn_b)["item_name"])

    # B commits an update; A re-reads and must see it (no lost update).
    df_b = load_data(conn_b)
    position = df_b.index[df_b["item_name"] == "Interleaved item"][0]
    update_data(conn_b, df_b, {"edited_rows": {position: {"units_left": 42}}})

    after_a = load_data(conn_a)
    assert (
        after_a.loc[after_a["item_name"] == "Interleaved item", "units_left"].iloc[0]
        == 42
    )
    conn_a.close()
    conn_b.close()


def test_threaded_updates_do_not_lose_writes(db_path):
    # Real concurrency: two threads, one connection each, sequential
    # commits on different rows. SQLite serializes the writers; the
    # busy timeout makes lock contention wait instead of flaking.
    conn, _ = connect_db(db_path)
    initialize_data(conn)
    initial = dict(
        conn.execute("SELECT id, units_left FROM inventory WHERE id IN (1, 2)")
    )
    conn.close()

    rounds = 25
    start = threading.Barrier(2)
    errors = []

    def bump(row_id):
        try:
            worker, _ = connect_db(db_path)
            worker.execute("PRAGMA busy_timeout = 30000")
            start.wait(timeout=10)
            for _ in range(rounds):
                worker.execute(
                    "UPDATE inventory SET units_left = units_left + 1 WHERE id = ?",
                    (row_id,),
                )
                worker.commit()
            worker.close()
        except BaseException as exc:  # re-raised in the main thread below
            errors.append(exc)

    threads = [threading.Thread(target=bump, args=(row_id,)) for row_id in (1, 2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)

    assert not errors, errors
    assert not any(thread.is_alive() for thread in threads)

    conn, _ = connect_db(db_path)
    final = dict(
        conn.execute("SELECT id, units_left FROM inventory WHERE id IN (1, 2)")
    )
    assert final == {row_id: value + rounds for row_id, value in initial.items()}
    conn.close()


def test_update_data_edited_batch_is_atomic(db_path):
    # One invalid row aborts the whole batch: the valid edit before it
    # must not be written (validate-all, then execute).
    conn, _ = connect_db(db_path)
    initialize_data(conn)
    df = load_data(conn)

    with pytest.raises(ValueError):
        update_data(
            conn,
            df,
            {
                "edited_rows": {
                    0: {"price": 9.99},  # valid
                    1: {"units_left": -1},  # invalid
                }
            },
        )

    after = load_data(conn)
    assert len(after) == 22
    assert after.iloc[0]["price"] == 1.5
    assert after.iloc[1]["units_left"] == 8
    conn.close()


def test_update_data_added_batch_is_atomic(db_path):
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
                        "item_name": "Would be added",
                        "price": 1.0,
                        "units_sold": 0,
                        "units_left": 1,
                        "cost_price": 0.5,
                        "reorder_point": 0,
                        "description": "valid row",
                    },
                    {
                        "item_name": "   ",  # invalid: blank name
                        "price": 1.0,
                        "units_sold": 0,
                        "units_left": 1,
                        "cost_price": 0.5,
                        "reorder_point": 0,
                        "description": "invalid row",
                    },
                ]
            },
        )

    after = load_data(conn)
    assert len(after) == 22
    assert "Would be added" not in set(after["item_name"])
    conn.close()


# ---------------------------------------------------------------------------
# File permissions, numeric bounds, negative zero, OIDC flag


def test_connect_db_restricts_file_permissions(db_path):
    import stat
    import sys

    if sys.platform == "win32":
        pytest.skip("chmod is a no-op on Windows")
    conn, _ = connect_db(db_path)
    conn.close()

    mode = stat.S_IMODE(db_path.stat().st_mode)
    assert mode & 0o077 == 0


@pytest.mark.parametrize(
    "delta",
    [
        {"price": 1e308},
        {"cost_price": 1e9 + 1},
        {"price": -1e308},
        {"units_sold": 1e9 + 1},
        {"units_left": 1e308},
        {"reorder_point": float("inf")},
    ],
)
def test_update_data_rejects_out_of_bounds_rows(db_path, delta):
    conn, _ = connect_db(db_path)
    initialize_data(conn)
    df = load_data(conn)

    with pytest.raises(ValueError):
        update_data(conn, df, {"edited_rows": {0: delta}})

    after = load_data(conn)
    assert after.iloc[0]["price"] == 1.5
    conn.close()


def test_update_data_accepts_boundary_values(db_path):
    conn, _ = connect_db(db_path)
    initialize_data(conn)
    df = load_data(conn)

    update_data(
        conn,
        df,
        {"edited_rows": {0: {"price": 1e9, "units_left": 1e9}}},
    )

    row = conn.execute(
        "SELECT price, units_left FROM inventory WHERE id = ?", (int(df.iloc[0]["id"]),)
    ).fetchone()
    assert row == (1e9, 1e9)
    conn.close()


def test_update_data_normalizes_negative_zero(db_path):
    import math

    conn, _ = connect_db(db_path)
    initialize_data(conn)
    df = load_data(conn)

    update_data(
        conn,
        df,
        {
            "added_rows": [
                {
                    "item_name": "Negative zero",
                    "price": -0.0,
                    "cost_price": 0,
                    "units_sold": 0,
                    "units_left": 0,
                    "reorder_point": 0,
                    "description": "sign check",
                }
            ]
        },
    )

    price = conn.execute(
        "SELECT price FROM inventory WHERE item_name = 'Negative zero'"
    ).fetchone()[0]
    assert price == 0.0
    assert math.copysign(1.0, price) == 1.0
    conn.close()


def test_oidc_enabled_reads_env_at_call_time(monkeypatch):
    monkeypatch.delenv("INVENTORY_OIDC_ENABLED", raising=False)
    assert inventory_db.oidc_enabled() is False

    monkeypatch.setenv("INVENTORY_OIDC_ENABLED", "1")
    assert inventory_db.oidc_enabled() is True

    monkeypatch.setenv("INVENTORY_OIDC_ENABLED", "true")
    assert inventory_db.oidc_enabled() is False


# ---------------------------------------------------------------------------
# Validation edge types and OIDC flag parsing matrix.


@pytest.mark.parametrize(
    "delta",
    [
        {"price": True},
        {"units_left": False},
        {"price": float("nan")},
        {"units_sold": float("nan")},
        {"cost_price": "not-a-number"},
        {"reorder_point": None},
    ],
    ids=["bool-price", "bool-count", "nan-price", "nan-count", "garbage", "none"],
)
def test_update_data_rejects_bool_nan_and_missing_values(db_path, delta):
    conn, _ = connect_db(db_path)
    initialize_data(conn)
    df = load_data(conn)

    with pytest.raises(ValueError):
        update_data(conn, df, {"edited_rows": {0: delta}})

    after = load_data(conn)
    assert after.iloc[0]["item_name"] == "Bottled Water (500ml)"
    assert after.iloc[0]["price"] == 1.5
    conn.close()


@pytest.mark.parametrize(
    "value,expected",
    [("1", True), ("0", False), ("", False), ("true", False), ("yes", False)],
)
def test_oidc_enabled_flag_parsing(monkeypatch, value, expected):
    monkeypatch.setenv("INVENTORY_OIDC_ENABLED", value)
    assert inventory_db.oidc_enabled() is expected
