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
   set `INVENTORY_DB_PATH=/path/to/inventory.db` to store it elsewhere
   (operator setting only). The database file is created owner-only
   (`chmod 600`, best effort).

### Optional login (OIDC)

The app is open by default. Set `INVENTORY_OIDC_ENABLED=1` to require an OIDC
login before the inventory is rendered (Streamlit `st.login` / `st.user`).

This needs an identity provider, so the flag alone is not enough:

1. `pip install "streamlit[auth]"` (Authlib is an optional dependency).
2. Create `.streamlit/secrets.toml` (git-ignored) with an `[auth]` section --
   see `.streamlit/secrets.toml.example` for the key names. Fill
   `redirect_uri`, `cookie_secret`, `client_id`, `client_secret` and
   `server_metadata_url` with your provider's values. Do not commit it.
3. On a hosted deployment, put the same values in the platform's secrets
   manager instead of a file.

Without a session the app redirects to the provider; with a session it
renders normally. With the flag unset nothing changes.

### Dependencies

`requirements.in` lists the direct dependencies. `requirements.txt` is a
fully pinned, hash-checked lock generated from it:

```
$ uv pip compile requirements.in --python-version 3.12 --generate-hashes -o requirements.txt
```

`pip install -r requirements.txt` enforces the hashes automatically.

### Development

The SQLite logic lives in `inventory_db.py` (separate from the Streamlit page in
`streamlit_app.py`) so it can be tested without the UI runtime:

```
$ pip install pytest
$ python -m pytest
```
