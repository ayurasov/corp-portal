import os

from app import bootstrap_database, create_app
from app.extensions import db as _db
from sqlalchemy import inspect

app = create_app()

if __name__ == "__main__":
    # Dev-режим на SQLite: если схема пуста — создаём и сидируем.
    if not os.environ.get("DATABASE_URL"):
        with app.app_context():
            if not inspect(_db.engine).get_table_names():
                bootstrap_database(app)
    app.run(host="127.0.0.1", port=5001, debug=True)
