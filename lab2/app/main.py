from fastapi import FastAPI
from pydantic import BaseModel

from app.db import connect

app = FastAPI()


class Trip(BaseModel):
    country: str
    city: str


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/trips")
def add_trip(trip: Trip):
    with connect() as conn:
        conn.execute("INSERT INTO trips (country, city) VALUES (%s, %s)", (trip.country, trip.city))
    return trip


@app.get("/trips")
def list_trips():
    with connect() as conn:
        rows = conn.execute("SELECT id, country, city FROM trips ORDER BY id").fetchall()
    return [{"id": r[0], "country": r[1], "city": r[2]} for r in rows]
