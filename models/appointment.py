from typing import Optional
from pydantic import BaseModel


class BookAppointmentRequest(BaseModel):
    pat_num: int
    apt_datetime: str
    op: int
    prov_num: Optional[int] = None
    prov_hyg: Optional[int] = None
    pattern: Optional[str] = None
    note: Optional[str] = None
    is_hygiene: Optional[bool] = None
    is_new_patient: Optional[bool] = None


class BreakAppointmentRequest(BaseModel):
    send_to_unscheduled: bool = True
    break_type: Optional[str] = None


class ConfirmAppointmentRequest(BaseModel):
    confirm_val: str
