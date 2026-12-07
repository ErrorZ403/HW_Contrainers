from app.db import connect

with connect() as conn:
    conn.execute("SELECT pg_advisory_xact_lock(1)")
    conn.execute("CREATE TABLE IF NOT EXISTS trips (id SERIAL PRIMARY KEY, country TEXT NOT NULL, city TEXT NOT NULL)")

print("table trips is ready")
