"""Start the whole project: Ollama model, n8n workflow and website.

  python run.py                 use the real local model
  python run.py --mock          use fixed fake answers (no Ollama needed)
  python run.py --model NAME    use another Ollama model
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from http.server import HTTPServer, SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / ".data"
DB = DATA / "tickets.db"
WORKFLOW_ID = "ticketTrail00001"
N8N_VERSION = "2.50.21"
N8N_URL = "http://127.0.0.1:5678"
WEBHOOK = f"{N8N_URL}/webhook/support-ticket"
OLLAMA = "http://127.0.0.1:11434"
SITE_PORT = 8000
WINDOWS = os.name == "nt"

# Local calls must not go through a college or office proxy
http = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def say(text):
    print(f"[ticket-trail] {text}", flush=True)


def call(url, body=None, timeout=5):
    """Return (status, text). Raises OSError if the server is not reachable."""
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(url, data, {"Content-Type": "application/json"})
    try:
        with http.open(request, timeout=timeout) as response:
            return response.status, response.read().decode()
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode()


def port_in_use(port):
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", port)) == 0


# ---------- Ollama ----------

def ollama_running():
    try:
        return call(f"{OLLAMA}/api/tags")[0] == 200
    except OSError:
        return False


def start_ollama(model):
    if not ollama_running():
        if not shutil.which("ollama"):
            sys.exit("Ollama is not installed. Get it from https://ollama.com/download, open a new "
                     "terminal and run this again.\nTo try the project without it: python run.py --mock")
        say("Starting Ollama")
        subprocess.Popen(["ollama", "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(30):
            if ollama_running():
                break
            time.sleep(1)
        else:
            sys.exit("Ollama did not start. Open the Ollama app, then run this again.")

    installed = [m["name"] for m in json.loads(call(f"{OLLAMA}/api/tags")[1])["models"]]
    if model not in installed and f"{model}:latest" not in installed:
        say(f"Downloading the model {model} (first run only)")
        if not shutil.which("ollama") or subprocess.run(["ollama", "pull", model]).returncode:
            sys.exit(f"Could not download the model. Try: ollama pull {model}")


def start_mock():
    sys.path.insert(0, str(ROOT / "tests"))
    import mock_ollama
    server = HTTPServer(("127.0.0.1", mock_ollama.PORT), mock_ollama.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    say("MOCK MODE: answers are fixed test data, not AI")
    return f"http://127.0.0.1:{mock_ollama.PORT}"


# ---------- n8n ----------

def find_n8n():
    """Use an installed n8n 2.x if there is one, otherwise run it through npx."""
    installed = shutil.which("n8n")
    if installed:
        result = subprocess.run([installed, "--version"], capture_output=True, text=True)
        if result.stdout.strip().startswith("2."):
            return [installed]

    node, npx = shutil.which("node"), shutil.which("npx")
    if not node or not npx:
        sys.exit("Node.js is not installed. Get version 24 from https://nodejs.org, open a new "
                 "terminal and run this again.")
    version = subprocess.run([node, "--version"], capture_output=True, text=True).stdout.strip()
    match = re.match(r"v(\d+)", version)
    if not match or int(match.group(1)) < 24:
        sys.exit(f"Node.js {version} is too old. Install version 24 from https://nodejs.org.")
    return [npx, "--yes", f"n8n@{N8N_VERSION}"]


def n8n_env():
    return {
        **os.environ,
        "N8N_USER_FOLDER": str(DATA),  # keeps this project apart from any other n8n
        "N8N_LISTEN_ADDRESS": "127.0.0.1",
        "N8N_DIAGNOSTICS_ENABLED": "false",
    }


def install_workflow(n8n, model, ollama_url):
    """Import and publish the workflow. Skipped if nothing changed, so edits in n8n are kept."""
    workflow = json.loads((ROOT / "workflow" / "support_ticket_routing.json").read_text(encoding="utf-8"))
    workflow["id"] = WORKFLOW_ID
    config = next(node for node in workflow["nodes"] if node["name"] == "Config")
    for item in config["parameters"]["assignments"]["assignments"]:
        if item["name"] == "model":
            item["value"] = model
        if item["name"] == "ollama_url":
            item["value"] = f"{ollama_url}/api/chat"

    text = json.dumps(workflow)
    digest = hashlib.sha256(text.encode()).hexdigest()
    marker = DATA / "installed.txt"
    if marker.exists() and marker.read_text() == digest:
        return

    say("Setting up n8n (the first run downloads it, which can take several minutes)")
    ready = DATA / "workflow.json"
    ready.write_text(text, encoding="utf-8")
    for command in (["import:workflow", f"--input={ready}"], ["publish:workflow", f"--id={WORKFLOW_ID}"]):
        result = subprocess.run(n8n + command, env=n8n_env(), capture_output=True,
                                text=True, encoding="utf-8", errors="replace")
        if result.returncode:
            sys.exit(f"n8n setup failed:\n{result.stdout[-1500:]}\n{result.stderr[-1500:]}")
    marker.write_text(digest)


def start_n8n(n8n):
    say("Starting n8n")
    log = open(DATA / "n8n.log", "w", encoding="utf-8")
    process = subprocess.Popen(n8n + ["start"], env=n8n_env(), stdout=log, stderr=log,
                               start_new_session=not WINDOWS)
    for _ in range(180):
        if process.poll() is not None:
            break
        try:
            if call(WEBHOOK, {})[0] == 400:  # an empty ticket is rejected once the workflow is live
                return process
        except OSError:
            pass
        time.sleep(1)
    stop(process)
    sys.exit(f"n8n did not start. See {DATA / 'n8n.log'}")


def stop(process):
    if process.poll() is not None:
        return
    if WINDOWS:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True)
    else:
        os.killpg(process.pid, signal.SIGTERM)
        process.wait(timeout=30)


# ---------- Website ----------

def query(sql, values=()):
    connection = sqlite3.connect(DB)
    try:
        connection.row_factory = sqlite3.Row
        with connection:
            cursor = connection.execute(sql, values)
            return [dict(row) for row in cursor.fetchall()], cursor.lastrowid
    finally:
        connection.close()


def create_ticket(subject, message):
    _, number = query("INSERT INTO tickets (subject, message, created) VALUES (?, ?, ?)",
                      (subject, message, time.strftime("%Y-%m-%d %H:%M")))
    try:
        status, text = call(WEBHOOK, {"ticket_id": f"TT-{number:04}", "subject": subject,
                                      "message": message}, timeout=180)
        reply = json.loads(text)
    except (OSError, ValueError):
        status, reply = 502, {"status": "error", "errors": ["The n8n workflow did not answer"]}
    if status == 200:
        query("UPDATE tickets SET result = ?, state = ? WHERE id = ?",
              (json.dumps(reply), "waiting" if reply["status"] == "escalated" else "routed", number))
    else:
        query("DELETE FROM tickets WHERE id = ?", (number,))
    return status, reply


def list_tickets():
    rows, _ = query("SELECT * FROM tickets WHERE result IS NOT NULL ORDER BY id DESC LIMIT 200")
    return [{**row, "result": json.loads(row["result"])} for row in rows]


class Site(SimpleHTTPRequestHandler):
    mock = False
    # Windows can report wrong types for these, so set them here
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".js": "text/javascript",
                      ".svg": "image/svg+xml", ".woff2": "font/woff2"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT / "site"), **kwargs)

    def log_message(self, *args):
        pass

    def reply(self, status, data):
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/api/tickets":
            return self.reply(200, {"mock": self.mock, "tickets": list_tickets()})
        super().do_GET()

    def do_POST(self):
        # Requiring JSON stops other websites from posting here through the browser
        if self.headers.get("Content-Type") != "application/json":
            return self.reply(415, {"errors": ["Send JSON"]})
        try:
            size = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(size)) if size <= 20000 else None
        except ValueError:
            body = None
        if not isinstance(body, dict):
            return self.reply(400, {"errors": ["Invalid JSON"]})

        if self.path == "/api/tickets":
            subject, message = body.get("subject"), body.get("message")
            if not isinstance(subject, str) or not isinstance(message, str):
                return self.reply(400, {"errors": ["subject and message must be text"]})
            return self.reply(*create_ticket(subject, message))
        done = re.fullmatch(r"/api/tickets/(\d+)/done", self.path)
        if done:
            query("UPDATE tickets SET state = 'done' WHERE id = ? AND state = 'waiting'", (int(done[1]),))
            return self.reply(200, {"ok": True})
        self.reply(404, {"errors": ["Not found"]})


def main():
    parser = argparse.ArgumentParser(description="Start TicketTrail")
    parser.add_argument("--mock", action="store_true", help="fixed fake answers, no Ollama needed")
    parser.add_argument("--model", default="llama3.2", help="Ollama model name")
    parser.add_argument("--no-browser", action="store_true", help="do not open the browser")
    args = parser.parse_args()

    for port in (5678, SITE_PORT):
        if port_in_use(port):
            sys.exit(f"Port {port} is already in use. Close the program using it "
                     "(maybe another n8n or an earlier run), then try again.")

    DATA.mkdir(exist_ok=True)
    query("""CREATE TABLE IF NOT EXISTS tickets (id INTEGER PRIMARY KEY AUTOINCREMENT,
             subject TEXT, message TEXT, created TEXT, result TEXT, state TEXT)""")

    n8n = find_n8n()
    if args.mock:
        ollama_url = start_mock()
    else:
        start_ollama(args.model)
        ollama_url = OLLAMA
    install_workflow(n8n, args.model, ollama_url)
    process = start_n8n(n8n)

    try:
        Site.mock = args.mock
        server = ThreadingHTTPServer(("127.0.0.1", SITE_PORT), Site)
        say(f"Website:    http://127.0.0.1:{SITE_PORT}")
        say(f"n8n editor: {N8N_URL}")
        say("Press Ctrl+C to stop")
        if not args.no_browser:
            webbrowser.open(f"http://127.0.0.1:{SITE_PORT}")
        server.serve_forever()
    except KeyboardInterrupt:
        say("Stopping")
    finally:
        stop(process)


if __name__ == "__main__":
    main()
