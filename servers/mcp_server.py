"""
OpenDental MCP Server

Exposes OpenDental practice management data as tools for Claude to call
during voice assistant conversations. Connects to the OpenDental REST API.

Run with:
    python mcp_server.py

Claude connects to this server via stdio (default MCP transport).
"""

import json
import sys
import os
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import Tool, TextContent
import mcp.types as types

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import clients.opendental_client as od

server = Server("opendental")


# ── Tool Definitions ──────────────────────────────────────────────────────────
# Defined once as plain dicts and shared with websocket_server.py.
# websocket_server imports TOOL_DEFS and renames inputSchema -> input_schema
# to match the Anthropic API format.

TOOL_DEFS = [
    {
        "name": "search_patient",
        "description": (
            "Search for a patient by name, phone number, birthdate, or email. "
            "Use this first to find a patient's PatNum before calling other tools. "
            "Returns a list of matching patients with basic info."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "lname": {"type": "string", "description": "Last name (partial match)"},
                "fname": {"type": "string", "description": "First name (partial match)"},
                "phone": {"type": "string", "description": "Any phone number"},
                "birthdate": {"type": "string", "description": "Date of birth in yyyy-MM-dd format"},
                "email": {"type": "string", "description": "Email address"},
            },
        },
    },
    {
        "name": "get_patient",
        "description": (
            "Get full details for a specific patient including balance, insurance info, "
            "and contact preferences. Requires PatNum from search_patient."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "pat_num": {"type": "integer", "description": "Patient number (PatNum)"},
            },
            "required": ["pat_num"],
        },
    },
    {
        "name": "get_appointments",
        "description": (
            "Get appointments for a patient or for a date range. "
            "Use pat_num to see a specific patient's appointments. "
            "Use date_start and date_end to see all appointments in a window. "
            "AptStatus values: Scheduled, Complete, UnschedList, ASAP, Broken, Planned."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "pat_num": {"type": "integer", "description": "Filter by patient PatNum"},
                "date": {"type": "string", "description": "Single date yyyy-MM-dd"},
                "date_start": {"type": "string", "description": "Start of date range yyyy-MM-dd"},
                "date_end": {"type": "string", "description": "End of date range yyyy-MM-dd"},
                "apt_status": {
                    "type": "string",
                    "description": "Filter by status: Scheduled, Complete, UnschedList, ASAP, Broken, Planned",
                },
            },
        },
    },
    {
        "name": "get_available_slots",
        "description": (
            "Find available appointment slots. Returns open time slots with provider and operatory info. "
            "Use this before booking to show the patient their options. "
            "If no date given, defaults to the next 14 days."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "date": {"type": "string", "description": "Single date yyyy-MM-dd"},
                "date_start": {"type": "string", "description": "Start of range yyyy-MM-dd"},
                "date_end": {"type": "string", "description": "End of range yyyy-MM-dd"},
                "length_minutes": {
                    "type": "integer",
                    "description": "Minimum slot length in minutes (e.g. 30, 60)",
                },
                "prov_num": {"type": "integer", "description": "Filter by specific provider ProvNum"},
                "op_num": {"type": "integer", "description": "Filter by specific operatory"},
            },
        },
    },
    {
        "name": "book_appointment",
        "description": (
            "Book a new appointment for a patient. "
            "Requires PatNum, the exact datetime, and operatory number from get_available_slots. "
            "Pattern uses X (10-min blocks) and / (buffer): '/XX/' = 20min, '//XXXX//' = 30min, '//XXXXXXXX//' = 40min."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "pat_num": {"type": "integer", "description": "Patient number (PatNum)"},
                "apt_datetime": {
                    "type": "string",
                    "description": "Appointment date and time in yyyy-MM-dd HH:mm:ss format",
                },
                "op": {"type": "integer", "description": "Operatory (chair) number"},
                "prov_num": {"type": "integer", "description": "Provider ProvNum (optional, defaults to patient's primary provider)"},
                "prov_hyg": {"type": "integer", "description": "Hygienist ProvNum if hygiene appointment"},
                "pattern": {
                    "type": "string",
                    "description": "Time pattern e.g. '/XX/' for 20 min. Each char = 5 min.",
                },
                "note": {"type": "string", "description": "Appointment note"},
                "is_hygiene": {"type": "boolean", "description": "True if this is a hygiene appointment"},
                "is_new_patient": {"type": "boolean", "description": "True if this is the patient's first visit"},
            },
            "required": ["pat_num", "apt_datetime", "op"],
        },
    },
    {
        "name": "break_appointment",
        "description": (
            "Cancel or mark as missed an existing appointment. "
            "Use break_type='Cancelled' for cancellations within 24 hours, "
            "'Missed' for no-shows. Omit break_type for standard cancellations."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "apt_num": {"type": "integer", "description": "Appointment number (AptNum)"},
                "send_to_unscheduled": {
                    "type": "boolean",
                    "description": "Add to unscheduled list for rebooking (default true)",
                },
                "break_type": {
                    "type": "string",
                    "description": "Optional: 'Missed' or 'Cancelled'",
                },
            },
            "required": ["apt_num"],
        },
    },
    {
        "name": "confirm_appointment",
        "description": "Update the confirmation status of an appointment.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "apt_num": {"type": "integer", "description": "Appointment number (AptNum)"},
                "confirm_val": {
                    "type": "string",
                    "description": "One of: None, Sent, Confirmed, Not Accepted, Failed",
                },
            },
            "required": ["apt_num", "confirm_val"],
        },
    },
    {
        "name": "get_providers",
        "description": (
            "Get all active providers at the practice (dentists and hygienists). "
            "Use this to find ProvNum values for booking, or to tell a patient "
            "which doctors are available."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "name": "get_operatories",
        "description": (
            "Get all active operatories (treatment chairs/rooms). "
            "Use this to find Op numbers required for booking appointments. "
            "Hidden operatories are excluded automatically."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "name": "get_recalls",
        "description": (
            "Get recall (hygiene due) records for a patient. "
            "Shows when they are due for their next cleaning or exam. "
            "RecallInterval is typically '6m' (every 6 months)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "pat_num": {"type": "integer", "description": "Patient number (PatNum)"},
            },
            "required": ["pat_num"],
        },
    },
]


@server.list_tools()
async def list_tools() -> list[Tool]:
    return [Tool(name=t["name"], description=t["description"], inputSchema=t["inputSchema"]) for t in TOOL_DEFS]


# ── Tool Handlers ─────────────────────────────────────────────────────────────

@server.call_tool()
async def call_tool(name: str, arguments: dict) -> list[TextContent]:
    try:
        result = _dispatch(name, arguments)
        return [TextContent(type="text", text=json.dumps(result, indent=2))]
    except Exception as e:
        return [TextContent(type="text", text=json.dumps({"error": str(e)}))]


def _dispatch(name: str, args: dict):
    if name == "search_patient":
        return od.search_patients(
            lname=args.get("lname"),
            fname=args.get("fname"),
            phone=args.get("phone"),
            birthdate=args.get("birthdate"),
            email=args.get("email"),
        )

    elif name == "get_patient":
        return od.get_patient(pat_num=args["pat_num"])

    elif name == "get_appointments":
        return od.get_appointments(
            pat_num=args.get("pat_num"),
            date=args.get("date"),
            date_start=args.get("date_start"),
            date_end=args.get("date_end"),
            apt_status=args.get("apt_status"),
        )

    elif name == "get_available_slots":
        return od.get_available_slots(
            date=args.get("date"),
            date_start=args.get("date_start"),
            date_end=args.get("date_end"),
            length_minutes=args.get("length_minutes"),
            prov_num=args.get("prov_num"),
            op_num=args.get("op_num"),
        )

    elif name == "book_appointment":
        return od.book_appointment(
            pat_num=args["pat_num"],
            apt_datetime=args["apt_datetime"],
            op=args["op"],
            prov_num=args.get("prov_num"),
            prov_hyg=args.get("prov_hyg"),
            pattern=args.get("pattern"),
            note=args.get("note"),
            is_hygiene=args.get("is_hygiene"),
            is_new_patient=args.get("is_new_patient"),
        )

    elif name == "break_appointment":
        return od.break_appointment(
            apt_num=args["apt_num"],
            send_to_unscheduled=args.get("send_to_unscheduled", True),
            break_type=args.get("break_type"),
        )

    elif name == "confirm_appointment":
        return od.confirm_appointment(
            apt_num=args["apt_num"],
            confirm_val=args["confirm_val"],
        )

    elif name == "get_providers":
        return od.get_providers()

    elif name == "get_operatories":
        return od.get_operatories()

    elif name == "get_recalls":
        return od.get_recalls(pat_num=args["pat_num"])

    else:
        raise ValueError(f"Unknown tool: {name}")


# ── Entry Point ───────────────────────────────────────────────────────────────

async def main():
    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())


if __name__ == "__main__":
    import asyncio
    asyncio.run(main())
