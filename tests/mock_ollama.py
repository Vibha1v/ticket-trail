"""Fake Ollama server, for testing only. It is NOT an AI model.

`python run.py --mock` starts it for you. It gives fixed answers, and it can
return bad output on demand, which a real model rarely does.
"""
import json
import re
from http.server import BaseHTTPRequestHandler, HTTPServer

PORT = 11435
KEYWORDS = {
    "technical": ["portal", "login", "wifi", "password"],
    "fees": ["fee", "receipt", "payment", "refund"],
    "academic": ["attendance", "exam", "marks", "timetable"],
    "hostel": ["hostel", "mess", "room"],
}


def fake_reply(ticket):
    text = ticket.lower()
    if "mock-bad-json" in text:
        return "Sure! The category is technical."
    if "mock-bad-fields" in text:
        return json.dumps({"category": "pizza", "confidence": 7})
    body = text.replace("subject:", "").replace("message:", "")
    category = next((c for c, words in KEYWORDS.items() if re.search(r"\b(" + "|".join(words) + r")", body)), None)
    return json.dumps({
        "category": category or "general",
        "confidence": 0.92 if category else 0.35,
        "summary": "Mock summary of the ticket.",
        "priority": "medium",
        "sensitive": False,
    })


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        content = fake_reply(request["messages"][-1]["content"])
        body = json.dumps({"message": {"role": "assistant", "content": content}, "done": True}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    print(f"Mock Ollama on http://127.0.0.1:{PORT}/api/chat")
    HTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
