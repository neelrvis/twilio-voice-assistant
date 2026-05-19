"""
Open Dental FastAPI Wrapper

Exposes all Open Dental operations as REST endpoints for direct HTTP testing.

Run with:
    python opendental_api.py

Docs at: http://localhost:8001/docs
"""

import os
import sys
from typing import Optional
from fastapi import FastAPI, HTTPException
import uvicorn
from dotenv import load_dotenv

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import clients.opendental_client as od
from models.appointment import BookAppointmentRequest, BreakAppointmentRequest, ConfirmAppointmentRequest

load_dotenv()

PORT = int(os.getenv("OD_API_PORT", 8001))

app = FastAPI(title="Open Dental API Wrapper", version="1.0.0")


# ── Patients ──────────────────────────────────────────────────────────────────

@app.get("/patients")
def search_patients(
    lname: Optional[str] = None,
    fname: Optional[str] = None,
    phone: Optional[str] = None,
    birthdate: Optional[str] = None,
    email: Optional[str] = None,
):
    try:
        return od.search_patients(lname=lname, fname=fname, phone=phone, birthdate=birthdate, email=email)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/patients/{pat_num}")
def get_patient(pat_num: int):
    try:
        return od.get_patient(pat_num=pat_num)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ── Appointments ──────────────────────────────────────────────────────────────

@app.get("/appointments")
def get_appointments(
    pat_num: Optional[int] = None,
    date: Optional[str] = None,
    date_start: Optional[str] = None,
    date_end: Optional[str] = None,
    apt_status: Optional[str] = None,
):
    try:
        return od.get_appointments(
            pat_num=pat_num,
            date=date,
            date_start=date_start,
            date_end=date_end,
            apt_status=apt_status,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/appointments/slots")
def get_available_slots(
    date: Optional[str] = None,
    date_start: Optional[str] = None,
    date_end: Optional[str] = None,
    length_minutes: Optional[int] = None,
    prov_num: Optional[int] = None,
    op_num: Optional[int] = None,
):
    try:
        return od.get_available_slots(
            date=date,
            date_start=date_start,
            date_end=date_end,
            length_minutes=length_minutes,
            prov_num=prov_num,
            op_num=op_num,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/appointments")
def book_appointment(body: BookAppointmentRequest):
    try:
        return od.book_appointment(**body.model_dump())
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.put("/appointments/{apt_num}/break")
def break_appointment(apt_num: int, body: BreakAppointmentRequest):
    try:
        return od.break_appointment(apt_num=apt_num, **body.model_dump())
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.put("/appointments/{apt_num}/confirm")
def confirm_appointment(apt_num: int, body: ConfirmAppointmentRequest):
    try:
        return od.confirm_appointment(apt_num=apt_num, confirm_val=body.confirm_val)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ── Providers & Operatories ───────────────────────────────────────────────────

@app.get("/providers")
def get_providers():
    try:
        return od.get_providers()
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/operatories")
def get_operatories():
    try:
        return od.get_operatories()
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ── Recalls ───────────────────────────────────────────────────────────────────

@app.get("/recalls")
def get_recalls(pat_num: Optional[int] = None):
    try:
        return od.get_recalls(pat_num=pat_num)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ── Health ────────────────────────────────────────────────────────────────────

@app.get("/health")
def health():
    return {"status": "ok"}


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=PORT)
