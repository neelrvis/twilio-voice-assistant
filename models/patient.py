from typing import Optional
from pydantic import BaseModel


class PatientSearchParams(BaseModel):
    lname: Optional[str] = None
    fname: Optional[str] = None
    phone: Optional[str] = None
    birthdate: Optional[str] = None
    email: Optional[str] = None
