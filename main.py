from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, field_validator
from datetime import datetime
import json
import os
from filelock import FileLock

app = FastAPI(title="Event Registration System")

EVENTS_FILE = "events.json"
REGISTRATIONS_FILE = "registrations.json"


def load_data(filename):
    if not os.path.exists(filename):
        with open(filename, "w") as f:
            json.dump([], f)
    with open(filename, "r") as f:
        try:
            return json.load(f)
        except json.JSONDecodeError:
            return []


def save_data(filename, data):
    with open(filename, "w") as f:
        json.dump(data, f, indent=4)


def next_id(records):
    if not records:
        return 1
    return max(r["id"] for r in records) + 1


class EventCreate(BaseModel):
    name: str
    total_seats: int
    event_date: str

    # bonus: input validation
    @field_validator("name")
    @classmethod
    def name_must_not_be_blank(cls, v):
        if not v.strip():
            raise ValueError("Event name cannot be blank")
        return v.strip()

    @field_validator("total_seats")
    @classmethod
    def seats_must_be_positive(cls, v):
        if v <= 0:
            raise ValueError("Total seats must be greater than 0")
        return v


class RegistrationCreate(BaseModel):
    user_name: str
    event_id: int

    # bonus: input validation
    @field_validator("user_name")
    @classmethod
    def username_must_not_be_blank(cls, v):
        if not v.strip():
            raise ValueError("User name cannot be blank")
        return v.strip()


@app.post("/events")
def create_event(event: EventCreate):
    events = load_data(EVENTS_FILE)

    if any(e["name"].lower() == event.name.lower() for e in events):
        raise HTTPException(
            status_code=400, detail="Event name already exists")

    try:
        event_date = datetime.fromisoformat(event.event_date)
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail="Invalid date format. Use YYYY-MM-DDTHH:MM:SS"
        )

    if event_date <= datetime.now():
        raise HTTPException(
            status_code=400, detail="Event date must be in the future")

    new_event = {
        "id": next_id(events),
        "name": event.name,
        "total_seats": event.total_seats,
        "event_date": event.event_date
    }

    events.append(new_event)
    save_data(EVENTS_FILE, events)

    return {"message": "Event created successfully", "event": new_event}


@app.post("/register")
def register_user(data: RegistrationCreate):
    lock_path = REGISTRATIONS_FILE + ".lock"
    lock = FileLock(lock_path, timeout=10)

    with lock:
        events = load_data(EVENTS_FILE)
        registrations = load_data(REGISTRATIONS_FILE)

        # does the event exists?
        event = next((e for e in events if e["id"] == data.event_id), None)
        if not event:
            raise HTTPException(status_code=404, detail="Event not found")

        # check if user is already registered
        already_registered = any(
            r["user_name"].lower() == data.user_name.lower()
            and r["event_id"] == data.event_id
            and r["status"] == "active"
            for r in registrations
        )
        if already_registered:
            raise HTTPException(
                status_code=400,
                detail="User already registered for this event"
            )

        # check if seats are available
        active_count = sum(
            1 for r in registrations
            if r["event_id"] == data.event_id and r["status"] == "active"
        )
        if active_count >= event["total_seats"]:
            raise HTTPException(status_code=400, detail="Event is full")

        registration = {
            "id": next_id(registrations),
            "user_name": data.user_name,
            "event_id": data.event_id,
            "timestamp": datetime.now().isoformat(),
            "status": "active"
        }

        registrations.append(registration)
        save_data(REGISTRATIONS_FILE, registrations)

        return {"message": "Registration successful", "registration": registration}


@app.get("/events")
def view_events(
    upcoming: bool = False,
    sort_by_date: bool = False,
    # bonus: filtering
    from_date: str = Query(
        default=None, description="Filter events from this date (YYYY-MM-DDTHH:MM:SS)"),
    to_date: str = Query(
        default=None, description="Filter events up to this date (YYYY-MM-DDTHH:MM:SS)")
):
    parsed_from = None
    parsed_to = None

    if from_date:
        try:
            parsed_from = datetime.fromisoformat(from_date)
        except ValueError:
            raise HTTPException(
                status_code=400,
                detail="Invalid from_date format. Use YYYY-MM-DDTHH:MM:SS"
            )

    if to_date:
        try:
            parsed_to = datetime.fromisoformat(to_date)
        except ValueError:
            raise HTTPException(
                status_code=400,
                detail="Invalid to_date format. Use YYYY-MM-DDTHH:MM:SS"
            )

    events = load_data(EVENTS_FILE)
    registrations = load_data(REGISTRATIONS_FILE)

    if upcoming:
        events = [
            e for e in events
            if datetime.fromisoformat(e["event_date"]) > datetime.now()
        ]

    if parsed_from:
        events = [e for e in events if datetime.fromisoformat(
            e["event_date"]) >= parsed_from]

    if parsed_to:
        events = [e for e in events if datetime.fromisoformat(
            e["event_date"]) <= parsed_to]

    if sort_by_date:
        events.sort(key=lambda e: datetime.fromisoformat(e["event_date"]))

    result = []
    for event in events:
        active_count = sum(
            1 for r in registrations
            if r["event_id"] == event["id"] and r["status"] == "active"
        )
        result.append({
            "id": event["id"],
            "name": event["name"],
            "event_date": event["event_date"],
            "total_seats": event["total_seats"],
            "available_seats": event["total_seats"] - active_count,
            "total_registrations": active_count
        })

    return result


@app.delete("/registrations/{registration_id}")
def cancel_registration(registration_id: int):
    registrations = load_data(REGISTRATIONS_FILE)

    registration = next(
        (r for r in registrations if r["id"] == registration_id), None)
    if not registration:
        raise HTTPException(status_code=404, detail="Registration not found")

    if registration["status"] == "cancelled":
        raise HTTPException(
            status_code=400, detail="Registration already cancelled")

    registration["status"] = "cancelled"
    save_data(REGISTRATIONS_FILE, registrations)

    return {"message": "Registration cancelled successfully"}


@app.get("/")
def home():
    return {"message": "Event Registration System API"}
