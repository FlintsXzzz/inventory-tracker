import streamlit as st
import altair as alt

from inventory_db import (
    connect_db,
    ensure_schema,
    initialize_data,
    load_data,
    oidc_enabled,
    update_data,
)


# Set the title and favicon that appear in the Browser's tab bar.
st.set_page_config(
    page_title="Inventory tracker",
    page_icon=":shopping_bags:",  # This is an emoji shortcode. Could be a URL too.
)


# -----------------------------------------------------------------------------
# Draw the actual page, starting with the inventory table.

# Set the title that appears at the top of the page.
"""
# :shopping_bags: Inventory tracker

**Welcome to Alice's Corner Store's inventory tracker!**
This page reads and writes directly from/to our inventory database.
"""

st.info(
    """
    Use the table below to add, remove, and edit items.
    And don't forget to commit your changes when you're done.
    """
)

# Optional OIDC gate (INVENTORY_OIDC_ENABLED=1). Off by default, so the
# app behaves exactly as before; when on, an anonymous visitor is sent to
# the configured provider before any inventory data is rendered.
# See README for the Streamlit [auth] secrets this requires.
if oidc_enabled() and not st.user.is_logged_in:
    st.login()
    st.stop()

# Connect to database and create table if needed
conn, db_was_just_created = connect_db()
ensure_schema(conn)

# Initialize data.
if db_was_just_created:
    initialize_data(conn)
    st.toast("Database initialized with some sample data.")

# Load data from database
df = load_data(conn)

# Display data with editable table
edited_df = st.data_editor(
    df,
    disabled=["id"],  # Don't allow editing the 'id' column.
    num_rows="dynamic",  # Allow appending/deleting rows.
    column_config={
        # Show dollar sign before price columns; amounts/counts are
        # non-negative (also enforced in inventory_db.update_data).
        "price": st.column_config.NumberColumn(format="$%.2f", min_value=0),
        "cost_price": st.column_config.NumberColumn(format="$%.2f", min_value=0),
        "units_sold": st.column_config.NumberColumn(format="%d", step=1, min_value=0),
        "units_left": st.column_config.NumberColumn(format="%d", step=1, min_value=0),
        "reorder_point": st.column_config.NumberColumn(
            format="%d", step=1, min_value=0
        ),
    },
    key="inventory_table",
)

has_uncommitted_changes = any(len(v) for v in st.session_state.inventory_table.values())

st.button(
    "Commit changes",
    type="primary",
    disabled=not has_uncommitted_changes,
    # Update data in database
    on_click=update_data,
    args=(conn, df, st.session_state.inventory_table),
)


# -----------------------------------------------------------------------------
# Now some cool charts

# Add some space
""
""
""

st.subheader("Units left", divider="red")

need_to_reorder = df[df["units_left"] < df["reorder_point"]].loc[:, "item_name"]

if len(need_to_reorder) > 0:
    items = "\n".join(f"* {name}" for name in need_to_reorder)

    st.error(f"We're running dangerously low on the items below:\n {items}")

""
""

st.altair_chart(
    # Layer 1: Bar chart.
    alt.Chart(df)
    .mark_bar(
        orient="horizontal",
    )
    .encode(
        x="units_left",
        y="item_name",
    )
    # Layer 2: Chart showing the reorder point.
    + alt.Chart(df)
    .mark_point(
        shape="diamond",
        filled=True,
        size=50,
        color="salmon",
        opacity=1,
    )
    .encode(
        x="reorder_point",
        y="item_name",
    ),
    width="stretch",
)

st.caption("NOTE: The :diamonds: location shows the reorder point.")

""
""
""

# -----------------------------------------------------------------------------

st.subheader("Best sellers", divider="orange")

""
""

st.altair_chart(
    alt.Chart(df)
    .mark_bar(orient="horizontal")
    .encode(
        x="units_sold",
        y=alt.Y("item_name").sort("-x"),
    ),
    width="stretch",
)
