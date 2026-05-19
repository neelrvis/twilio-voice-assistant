import os
import httpx
from typing import Optional
from dotenv import load_dotenv

load_dotenv()

BASE_URL = "https://api.opendental.com/api/v1"


#Set to default public test OpenDental keys if no Open Dental Developer/Customer keys are provided. 
DEVELOPER_KEY = os.getenv("OPENDENTAL_DEVELOPER_KEY", "NFF6i0KrXrxDkZHt")
CUSTOMER_KEY = os.getenv("OPENDENTAL_CUSTOMER_KEY", "VzkmZEaUWOjnQX2z")


def _headers() -> dict:
    return {
        "Authorization": f"ODFHIR {DEVELOPER_KEY}/{CUSTOMER_KEY}",
        "Content-Type": "application/json",
    }


def _get(path: str, params: Optional[dict] = None) -> list | dict:
    params = {k: v for k, v in (params or {}).items() if v is not None}
    response = httpx.get(f"{BASE_URL}{path}", headers=_headers(), params=params, timeout=15)
    response.raise_for_status()
    return response.json()


def _post(path: str, body: dict) -> dict:
    body = {k: v for k, v in body.items() if v is not None}
    response = httpx.post(f"{BASE_URL}{path}", headers=_headers(), json=body, timeout=15)
    response.raise_for_status()
    return response.json()


def _put(path: str, body: dict) -> dict:
    body = {k: v for k, v in body.items() if v is not None}
    response = httpx.put(f"{BASE_URL}{path}", headers=_headers(), json=body, timeout=15)
    response.raise_for_status()
    return response.json()


# ── Patients ──────────────────────────────────────────────────────────────────

def search_patients(
    lname: Optional[str] = None,
    fname: Optional[str] = None,
    phone: Optional[str] = None,
    birthdate: Optional[str] = None,
    email: Optional[str] = None,
) -> list:
    """Search patients by name, phone, birthdate, or email. Returns reduced field set."""
    return _get("/patients", {
        "LName": lname,
        "FName": fname,
        "Phone": phone,
        "Birthdate": birthdate,
        "Email": email,
        "hideInactive": "true",
    })


def get_patient(pat_num: int) -> dict:
    """Get full patient record including balance, insurance, contact preferences."""
    return _get(f"/patients/{pat_num}")


# ── Appointments ──────────────────────────────────────────────────────────────

def get_appointments(
    pat_num: Optional[int] = None,
    date: Optional[str] = None,
    date_start: Optional[str] = None,
    date_end: Optional[str] = None,
    apt_status: Optional[str] = None,
) -> list:
    """Get appointments. Filter by patient, date, or status."""
    return _get("/appointments", {
        "PatNum": pat_num,
        "date": date,
        "dateStart": date_start,
        "dateEnd": date_end,
        "AptStatus": apt_status,
    })


def get_available_slots(
    date: Optional[str] = None,
    date_start: Optional[str] = None,
    date_end: Optional[str] = None,
    length_minutes: Optional[int] = None,
    prov_num: Optional[int] = None,
    op_num: Optional[int] = None,
) -> list:
    """Get available appointment slots. Returns DateTimeStart, DateTimeEnd, ProvNum, OpNum."""
    return _get("/appointments/Slots", {
        "date": date,
        "dateStart": date_start,
        "dateEnd": date_end,
        "lengthMinutes": length_minutes,
        "ProvNum": prov_num,
        "OpNum": op_num,
    })


def book_appointment(
    pat_num: int,
    apt_datetime: str,
    op: int,
    prov_num: Optional[int] = None,
    prov_hyg: Optional[int] = None,
    pattern: Optional[str] = None,
    note: Optional[str] = None,
    is_hygiene: Optional[bool] = None,
    is_new_patient: Optional[bool] = None,
) -> dict:
    """
    Create a new appointment.
    apt_datetime: "yyyy-MM-dd HH:mm:ss"
    op: operatory number
    pattern: X=10min block, /=buffer (e.g. "/XX/" = 20min, "//XXXX//" = 30min)
    """
    body = {
        "PatNum": pat_num,
        "AptDateTime": apt_datetime,
        "Op": op,
        "ProvNum": prov_num,
        "ProvHyg": prov_hyg,
        "Pattern": pattern,
        "Note": note,
        "IsHygiene": is_hygiene,
        "IsNewPatient": is_new_patient,
    }
    return _post("/appointments", body)


def break_appointment(apt_num: int, send_to_unscheduled: bool = True, break_type: Optional[str] = None) -> dict:
    """
    Break/cancel an appointment.
    send_to_unscheduled: typically True to keep on unscheduled list
    break_type: "Missed" or "Cancelled" (adds procedure code); omit for >24hr cancellations
    """
    body = {"sendToUnscheduledList": send_to_unscheduled}
    if break_type:
        body["breakType"] = break_type
    return _put(f"/appointments/{apt_num}/Break", body)


def confirm_appointment(apt_num: int, confirm_val: str) -> dict:
    """
    Update appointment confirmation status.
    confirm_val: "None", "Sent", "Confirmed", "Not Accepted", "Failed"
    """
    return _put(f"/appointments/{apt_num}/Confirm", {"confirmVal": confirm_val})


# ── Providers ─────────────────────────────────────────────────────────────────

def get_providers() -> list:
    """Get all active providers (dentists and hygienists)."""
    return _get("/providers")


# ── Operatories ───────────────────────────────────────────────────────────────

def get_operatories() -> list:
    """Get all operatories (chairs). Filter out hidden ones before presenting to patients."""
    operatories = _get("/operatories")
    return [op for op in operatories if op.get("IsHidden") == "false"]


# ── Recalls ───────────────────────────────────────────────────────────────────

def get_recalls(pat_num: Optional[int] = None) -> list:
    """Get recall records (hygiene due dates). Filter by patient if PatNum provided."""
    params = {"PatNum": pat_num} if pat_num else {}
    return _get("/recalls", params)
