import os
import sqlite3

from fastapi import FastAPI
from pydantic import BaseModel

DB_PATH = os.path.join(os.getenv("DATA_DIR", "/data"), "travel.db")

db = sqlite3.connect(DB_PATH, check_same_thread=False)
db.execute("CREATE TABLE IF NOT EXISTS trips (id INTEGER PRIMARY KEY, country TEXT, city TEXT)")

app = FastAPI()


class Trip(BaseModel):
    country: str
    city: str


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/trips")
def add_trip(trip: Trip):
    db.execute("INSERT INTO trips (country, city) VALUES (?, ?)", (trip.country, trip.city))
    db.commit()
    return trip


@app.get("/trips")
def list_trips():
    rows = db.execute("SELECT id, country, city FROM trips").fetchall()
    return [{"id": r[0], "country": r[1], "city": r[2]} for r in rows]
