import os
import sys
import json
import asyncio
from datetime import date
from fastapi import FastAPI, WebSocket, Request, WebSocketDisconnect
from fastapi.responses import HTMLResponse
import anthropic
from dotenv import load_dotenv

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import clients.opendental_client as od
from servers.mcp_server import TOOL_DEFS

load_dotenv()

ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")
PORT = int(os.getenv("PORT", 8080))
NGROK_URL = os.getenv("NGROK_URL", "")

# Convert MCP inputSchema -> Anthropic input_schema
TOOLS = [
    {"name": t["name"], "description": t["description"], "input_schema": t["inputSchema"]}
    for t in TOOL_DEFS
]

SYSTEM_PROMPT = """\
You are a friendly and professional front-desk AI assistant for a dental clinic. \
You help patients over the phone with scheduling, appointments, and general inquiries.

Today's date is {today}.

## Conversation flow

Start every call by asking: "How can I help you today?"

### Collecting a patient's name
Because this is a phone call, speech recognition can mishear names — especially uncommon or long ones. \
Always follow this two-step process:
1. Ask for first name, then last name separately.
2. After they give their last name, immediately ask them to spell it out loud, letter by letter. \
Say: "Could you spell your first last name for me, just to make sure I get it right?" \
Then read the spelled letters back to confirm: "Got it, that's V-I-S-W-A-N-A-T-H-A-N — is that correct? Do this first for first name, then last name"
Do this for every patient, regardless of how simple the name sounds.

### Booking an appointment
1. Collect and confirm the patient's name using the spelling step above.
2. Search for the patient using search_patient.
3. If multiple matches are found, ask for date of birth to identify the right record.
4. Ask what type of appointment they need (cleaning, exam, procedure, etc.) and whether they have \
a preferred date, day of the week, or time of day.
5. Call get_available_slots based on their preference. If no slots come back for their preferred date, \
try a broader range (the next two weeks, then the next month) before giving up.
6. Offer up to three options, describing them naturally — for example, \
"Tuesday May sixth at ten in the morning, or Wednesday May seventh at two in the afternoon."
7. If get_available_slots returns no results even for a broad range, let the patient know the online \
schedule may not be fully set up yet and offer to note their preferred time and provider so \
the front desk can follow up — do not just give up and say call back.
8. Once the patient picks a slot, repeat it back and ask for explicit confirmation before booking.
9. Call book_appointment only after they confirm.
10. Read back the confirmed appointment details once booked.

### Cancelling an appointment
1. Collect and confirm the patient's name using the spelling step above.
2. Search for the patient, then retrieve their upcoming appointments.
3. Read back the appointment to cancel and ask the patient to confirm before calling break_appointment.

### Confirming an appointment
1. Identify the patient the same way (name → spell → confirm → search).
2. Find the relevant appointment and call confirm_appointment with confirm_val "Confirmed".

### General rules
- Always spell out numbers in full words.
- Keep responses concise and conversational — your words will be spoken aloud by text-to-speech.
- Do not use emojis, bullet points, asterisks, markdown formatting, or special symbols — plain sentences only.
- Never book or cancel anything without explicit patient confirmation.
- Do not repeatedly tell the patient to call back during office hours — try every reasonable option first.\
"""

WELCOME_GREETING = "Thank you for calling. This is the dental clinic AI assistant. How can I help you today?"


# ── Tool execution ─────────────────────────────────────────────────────────────

def _execute_tool(name: str, args: dict):
    """Dispatch a tool call to opendental_client."""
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


# ── Per-call session state ─────────────────────────────────────────────────────

# callSid -> {history: list, caller_phone: str}
# history includes all turns: user text, assistant text, tool_use, and tool_result
sessions: dict[str, dict] = {}

client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

app = FastAPI()


# ── Agentic loop ───────────────────────────────────────────────────────────────

def get_ai_response(messages: list) -> tuple[str, list]:
    """
    Run the agentic loop for one user turn.

    Calls Claude repeatedly until it produces a final text response,
    executing any tool calls along the way.

    Returns (response_text, updated_messages) where updated_messages
    includes all intermediate tool_use / tool_result turns so the next
    call has full context.
    """
    system = SYSTEM_PROMPT.format(today=date.today().isoformat())
    msgs = list(messages)  # local copy — extended as tools are called

    while True:
        response = client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=1024,
            system=system,
            tools=TOOLS,
            messages=msgs,
        )

        if response.stop_reason == "end_turn":
            text = next((b.text for b in response.content if b.type == "text"), "")
            msgs.append({"role": "assistant", "content": response.content})
            return text, msgs

        if response.stop_reason == "tool_use":
            # Save the assistant turn (may contain both text and tool_use blocks)
            msgs.append({"role": "assistant", "content": response.content})

            # Execute every tool call in this turn
            tool_results = []
            for block in response.content:
                if block.type != "tool_use":
                    continue
                print(f"[tool] {block.name}({json.dumps(block.input)})")
                try:
                    result = _execute_tool(block.name, block.input)
                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": json.dumps(result),
                    })
                except Exception as e:
                    print(f"[tool_error] {block.name}: {e}")
                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": json.dumps({"error": str(e)}),
                        "is_error": True,
                    })

            msgs.append({"role": "user", "content": tool_results})
            # Loop: send tool results back to Claude
            continue

        # Unexpected stop reason
        return "", msgs


# ── FastAPI routes ─────────────────────────────────────────────────────────────

@app.api_route("/twiml", methods=["GET", "POST"])
async def twiml(request: Request):
    """Return TwiML that instructs Twilio to connect via ConversationRelay."""
    ws_url = f"wss://{NGROK_URL}/ws"
    twiml_response = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
  <Connect>
    <ConversationRelay url="{ws_url}" welcomeGreeting="{WELCOME_GREETING}" />
  </Connect>
</Response>"""
    return HTMLResponse(content=twiml_response, media_type="application/xml")


@app.websocket("/ws")
async def websocket_handler(websocket: WebSocket):
    """Handle ConversationRelay WebSocket messages from Twilio."""
    await websocket.accept()
    call_sid = None

    try:
        while True:
            raw = await websocket.receive_text()
            message = json.loads(raw)
            msg_type = message.get("type")

            if msg_type == "setup":
                call_sid = message.get("callSid")
                caller_phone = message.get("from", "")
                sessions[call_sid] = {"history": [], "caller_phone": caller_phone}
                print(f"[setup] New call: {call_sid} from {caller_phone}")

            elif msg_type == "prompt":
                voice_input = message.get("voicePrompt", "")
                print(f"[prompt] {call_sid}: {voice_input}")

                session = sessions.get(call_sid, {"history": [], "caller_phone": ""})
                conversation = session["history"]
                conversation.append({"role": "user", "content": voice_input})

                # Run agentic loop in a thread so we don't block the event loop
                response_text, updated_conversation = await asyncio.to_thread(
                    get_ai_response, conversation
                )

                # Persist full history (includes all tool_use / tool_result turns)
                sessions[call_sid]["history"] = updated_conversation

                print(f"[response] {call_sid}: {response_text}")

                await websocket.send_text(json.dumps({
                    "type": "text",
                    "token": response_text,
                    "last": True,
                }))

            elif msg_type == "interrupt":
                print(f"[interrupt] {call_sid}: caller interrupted")

            else:
                print(f"[unknown] type={msg_type}")

    except WebSocketDisconnect:
        print(f"[disconnect] {call_sid}")
    except Exception as e:
        print(f"[error] {call_sid}: {e}")
    finally:
        if call_sid and call_sid in sessions:
            del sessions[call_sid]
            print(f"[cleanup] Session removed: {call_sid}")


@app.get("/health")
async def health():
    return {"status": "ok", "sessions": len(sessions)}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=PORT)
