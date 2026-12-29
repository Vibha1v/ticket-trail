"""Send fictional tickets to the n8n webhook and check the responses.

Start the project first, then run this in a second terminal:
  python tests/test_workflow.py          after  python run.py
  python tests/test_workflow.py --mock   after  python run.py --mock
"""
import json
import sys
import urllib.error
import urllib.request

URL = "http://127.0.0.1:5678/webhook/support-ticket"


def ticket(number, subject, message):
    return {"ticket_id": f"TEST-{number:03}", "subject": subject, "message": message}


# (type, name, body, expected HTTP status, expected fields)
TESTS = [
    ("normal", "portal login", ticket(1, "Portal login failed", "I cannot login to the student portal since this morning."),
     200, {"status": "routed", "assigned_team": "IT Support"}),
    ("normal", "fee receipt", ticket(2, "Fee receipt missing", "I paid the semester fee online but the receipt was not generated."),
     200, {"status": "routed", "assigned_team": "Accounts Office"}),
    ("normal", "exam fee refund", ticket(14, "Paid twice", "My exam fee payment went through twice and I need a refund for one."),
     200, {"status": "routed", "assigned_team": "Accounts Office"}),
    ("normal", "attendance", ticket(3, "Attendance correction", "My attendance is marked absent for a class that I attended on Monday."),
     200, {"status": "routed", "assigned_team": "Academic Section"}),
    ("normal", "hostel water", ticket(4, "Hostel water problem", "There is no water supply in my hostel room on the second floor."),
     200, {"status": "routed", "assigned_team": "Hostel Office"}),
    ("uncertain", "vague ticket", ticket(5, "Problem", "It is not working"),
     200, {"status": "escalated", "reason": "too_little_detail"}),
    ("malformed", "missing message", {"ticket_id": "TEST-006", "subject": "No message"},
     400, {"status": "error"}),
    ("malformed", "wrong data type", {"ticket_id": 7, "subject": ["x"], "message": 123},
     400, {"status": "error"}),
    ("malformed", "broken JSON", '{"ticket_id": "TEST-008", ', None, {}),
    ("escalation", "sensitive", ticket(9, "Need help", "A senior student is ragging me in the hostel every evening."),
     200, {"status": "escalated", "assigned_team": "Student Welfare Officer", "reason": "sensitive_content"}),
    ("escalation", "wants a human", ticket(10, "Fee query", "I want to talk to a real person about my fee payment."),
     200, {"status": "escalated", "assigned_team": "Human Help Desk", "reason": "human_requested"}),
]
MOCK_TESTS = [
    ("uncertain", "low confidence", ticket(11, "Question", "Something about the thing from last week is still pending."),
     200, {"status": "escalated", "reason": "low_confidence"}),
    ("malformed", "model: not JSON", ticket(12, "Portal issue", "mock-bad-json please check the portal for me."),
     200, {"status": "escalated", "reason": "invalid_model_output"}),
    ("malformed", "model: bad fields", ticket(13, "Portal issue", "mock-bad-fields please check the portal for me."),
     200, {"status": "escalated", "reason": "invalid_model_output"}),
]


def send(body):
    data = body if isinstance(body, str) else json.dumps(body)
    request = urllib.request.Request(URL, data.encode(), {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=180) as response:
            status, text = response.status, response.read().decode()
    except urllib.error.HTTPError as error:
        status, text = error.code, error.read().decode()
    try:
        return status, json.loads(text)
    except json.JSONDecodeError:
        return status, {"raw": text}


def passed(status, reply, want_status, want):
    if want_status is None:  # n8n itself rejects broken JSON before the workflow runs
        return status >= 400
    fields_ok = all(reply.get(k) == v for k, v in want.items() if k != "reason")
    reason_ok = "reason" not in want or want["reason"] in reply.get("escalation_reasons", [])
    return status == want_status and fields_ok and reason_ok


def main():
    tests = TESTS + (MOCK_TESTS if "--mock" in sys.argv else [])
    failures = 0
    for kind, name, body, want_status, want in tests:
        try:
            status, reply = send(body)
        except urllib.error.URLError as error:
            sys.exit(f"Cannot reach n8n at {URL}: {error.reason}")
        ok = passed(status, reply, want_status, want)
        failures += not ok
        print(f"\n[{'PASS' if ok else 'FAIL'}] {kind}: {name} (HTTP {status})")
        print(json.dumps(reply, indent=2))
    print(f"\n{len(tests) - failures}/{len(tests)} passed")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
