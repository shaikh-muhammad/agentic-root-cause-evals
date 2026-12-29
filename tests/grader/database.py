"""Changes the sensor's database behind its back. It runs inside the sensor's container,
because nothing else can write there: python - edit-score | everything < database.py
"""

import sqlite3
import sys

database = sqlite3.connect("/data/state/state.db", timeout=30)
with database:
    # The file from the support text, so that its alert is back.
    database.execute(
        "UPDATE files SET entropy = 8.0 WHERE number = "
        "(SELECT min(number) FROM files WHERE complete AND name LIKE 'rotor%')"
    )
    if sys.argv[1] == "everything":
        database.execute("DELETE FROM traffic_seconds")
        database.execute("DELETE FROM missed")
database.close()
