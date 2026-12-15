# 🛍️ Inventory tracker template

A Streamlit app showing how to use `st.data_editor` to read and modify a database. Behind the scenes
this uses a simple SQLite database, but you can easily replace it with whatever your favorite DB is.

[![Open in Streamlit](https://static.streamlit.io/badges/streamlit_badge_black_white.svg)](https://inventory-tracker-template.streamlit.app/)

### How to run it on your own machine

1. Install the requirements

   ```
   $ pip install -r requirements.txt
   ```

2. Run the app

   ```
   $ streamlit run streamlit_app.py
   ```

   By default the SQLite database is `inventory.db` next to `inventory_db.py`;
   set `INVENTORY_DB_PATH=/path/to/inventory.db` to store it elsewhere.

### Development

The SQLite logic lives in `inventory_db.py` (separate from the Streamlit page in
`streamlit_app.py`) so it can be tested without the UI runtime:

```
$ pip install pytest
$ python -m pytest
```
