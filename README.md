# TicketTrail

College support ticket routing with n8n and a local Ollama model. A student sends a ticket, the model classifies it, and fixed rules either route it to a team or hold it for a person.

A student sends a ticket and sees its route:

![New ticket page with the form and the ticket route](docs/new-ticket.jpg)

Staff see the tickets that need a person:

![Staff queue with one waiting ticket and two routed tickets](docs/staff-queue.jpg)

## Run it

New to this? Download the project and open `START_HERE.html` for every step with copy buttons.

Install these once:

- [Python](https://www.python.org/downloads/) 3.9 or newer
- [Node.js](https://nodejs.org) 24
- [Ollama](https://ollama.com/download)

Then:

```
python run.py
```

This downloads the model and n8n (first run only), installs the workflow, and opens the website at http://127.0.0.1:8000. Press Ctrl+C to stop.

No Ollama? `python run.py --mock` runs everything with fixed fake answers.

To see the workflow, open http://127.0.0.1:5678. n8n asks you to create a local account the first time.

## How it works

![n8n workflow](docs/workflow.png)

1. **Webhook** receives the ticket as JSON.
2. **Validate Input** checks the fields and runs the keyword rules.
3. **Ollama** returns category, confidence, summary, priority and a sensitive flag.
4. **Parse and Validate** checks every field of the model's answer.
5. **Escalate?** (IF) sends risky tickets to a person.
6. **Route by Category** (Switch) picks one of five teams for the rest.
7. **Respond Result** returns JSON.

A ticket is escalated if any of these is true:

| Reason | Condition |
|---|---|
| `sensitive_content` | Sensitive keyword found, or the model marks it sensitive |
| `human_requested` | Student asks for a person |
| `too_little_detail` | Message has fewer than 5 words |
| `low_confidence` | Model confidence is below 0.7 |
| `invalid_model_output` | Model answer is not JSON or has wrong fields |
| `model_unavailable` | Ollama is off, too slow, or returns an error |

The keyword rules do not use the model, so a ragging complaint reaches a person even if the model gets it wrong.

## API

`POST http://127.0.0.1:5678/webhook/support-ticket`

```json
{"ticket_id": "TEST-001", "subject": "Portal login failed", "message": "I cannot login to the student portal since this morning."}
```

```json
{
  "status": "routed",
  "ticket_id": "TEST-001",
  "category": "technical",
  "confidence": 0.92,
  "summary": "Student cannot log in to the portal.",
  "priority": "medium",
  "assigned_team": "IT Support",
  "message": "Your ticket is routed to IT Support."
}
```

Invalid input returns HTTP 400 with a list of errors.

## Tests

Keep the project running and use a second terminal:

```
python tests/test_workflow.py
```

This sends 11 fictional tickets: normal, uncertain, malformed and escalation. If you started with `python run.py --mock`, add `--mock` here too for 3 more tests that cover low confidence and broken model output.

## Files

| Path | Purpose |
|---|---|
| `START_HERE.html` | Step-by-step setup guide |
| `run.py` | Starts Ollama, n8n and the website |
| `workflow/` | The n8n workflow, also importable by hand |
| `site/` | Student form and staff queue |
| `tests/` | Webhook tests and the mock model |

## Limits

- It runs on one computer and has no login. Use fictional data only.
- Teams are not emailed. Escalated tickets wait in the staff queue.
- Confidence is the model's own estimate, so it can be wrong.
- The keyword rules cover English only.

## Credits

Icons: [Lucide](https://lucide.dev). Font: [Figtree](https://github.com/erikdkennedy/figtree). Licences are in `site/LICENSES.txt`.
