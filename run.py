#!/usr/bin/env python3
"""Start the local Farm to Table web app."""

from __future__ import annotations

from app import config
from app.web import create_app

app = create_app()


if __name__ == "__main__":
    print(f"Farm to Table running at http://{config.HOST}:{config.PORT}")
    print(f"Store: {config.SAFEWAY_STORE_URL}")
    print(f"Database: {config.DB_PATH}")
    app.run(host=config.HOST, port=config.PORT, debug=False, threaded=True)
