"""Headless smoke test: the Streamlit page runs end-to-end (AppTest).

The unit tests in test_inventory_db.py cover the SQLite layer directly;
this test proves the page itself executes without exceptions, renders
the data_editor with the seeded inventory, and shows the low-stock
alert for seeded items below their reorder point.

Running the app creates inventory.db next to inventory_db.py, so any
pre-existing developer database is backed up in memory and restored.
"""

from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
APP_PATH = REPO_ROOT / "streamlit_app.py"
DB_PATH = REPO_ROOT / "inventory.db"


@pytest.fixture()
def preserved_inventory_db():
    original = DB_PATH.read_bytes() if DB_PATH.exists() else None
    if DB_PATH.exists():
        DB_PATH.unlink(missing_ok=True)
    yield
    if DB_PATH.exists():
        DB_PATH.unlink(missing_ok=True)
    if original is not None:
        DB_PATH.write_bytes(original)


def _run_app():
    from streamlit.testing.v1 import AppTest

    return AppTest.from_file(str(APP_PATH), default_timeout=60).run()


def test_app_runs_without_exception_and_shows_seed_data(preserved_inventory_db):
    at = _run_app()

    assert list(at.exception) == []
    assert len(at.data_editor) == 1
    df = at.data_editor[0].value
    assert df.shape == (22, 8)
    assert list(df.columns) == [
        "id",
        "item_name",
        "price",
        "units_sold",
        "units_left",
        "cost_price",
        "reorder_point",
        "description",
    ]
    assert df.iloc[0]["item_name"] == "Bottled Water (500ml)"


def test_app_shows_low_stock_alert_for_seeded_items(preserved_inventory_db):
    at = _run_app()

    alerts = "\n".join(str(e.value) for e in at.error)
    # Seeded: Bottled Water units_left 15 < reorder_point 16;
    # Soda (355ml) units_left 8 < reorder_point 10.
    assert "Bottled Water (500ml)" in alerts
    assert "Soda (355ml)" in alerts
