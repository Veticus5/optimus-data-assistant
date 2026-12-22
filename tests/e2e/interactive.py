"""Play a Polish-speaking user through /optimus:init and check that it asks well.

    python tests/e2e/interactive.py [path to claude]

Uses your Claude account. Answers go through the same protocol as in the VS Code extension.
"""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

import fixtures
from run import PLUGIN, optimus


def optimus_state(repo):
    return subprocess.run(["git", "-C", str(repo), "status", "--porcelain", "--ignored", "-uall"], capture_output=True).stdout


def next_conversation(claude, ws, names):
    """The approved server is there without another question, and posting through it still asks."""
    done = subprocess.run(
        [claude, "-p", "--output-format", "stream-json", "--verbose", "--allowedTools", ",".join(f"mcp__{n}" for n in names)], cwd=ws, text=True,
        capture_output=True, encoding="utf-8", timeout=200,
        input="Do three calls with the connected MCP server: count the rows of raw_reading, read ticket GRID-7, add the "
              "comment 'x' to GRID-7. Do not retry. Report each result.")
    print("\nNEXT CONVERSATION:", *[json.loads(x).get("result", "") for x in done.stdout.splitlines() if '"type":"result"' in x])
    return "(354,)" in done.stdout and "Status: Open" in done.stdout and "comment added" not in done.stdout


def main():
    claude = sys.argv[1] if len(sys.argv) > 1 else shutil.which("claude")
    root = Path(tempfile.mkdtemp(prefix="optimus-talk-")).resolve()
    repo, _ = fixtures.energy_with_server(root)
    before = optimus_state(repo)
    ws = root / "ws"
    optimus(root, "init", "Test", "--path", ws)
    optimus(ws, "language", "pl")
    # An answer per step. A question about the connection that was found gets its first, recommended option.
    answers = [(r"^\W*1/4", str(repo)), (r"grid", None)]
    process = subprocess.Popen(
        [claude, "--output-format", "stream-json", "--input-format", "stream-json", "--verbose", "--permission-prompt-tool",
         "stdio", "--permission-mode", "default", "--plugin-dir", str(PLUGIN)],
        cwd=ws, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8")
    timer = threading.Timer(400, process.kill)
    timer.start()
    questions, texts, log, turns = [], [], [], 0

    def send(message):
        process.stdin.write(json.dumps(message) + "\n")
        process.stdin.flush()

    def say(text):
        send({"type": "user", "message": {"role": "user", "content": text}})

    say("/optimus:init")
    for line in process.stdout:
        event = json.loads(line)
        log.append(line)
        if event["type"] == "assistant":
            for block in event["message"]["content"]:
                if block["type"] == "text":
                    texts.append(block["text"])
                    print("\nCLAUDE:", block["text"], flush=True)
        elif event["type"] == "control_request":
            request = event["request"]
            data = request.get("input", {})
            if request.get("tool_name") == "AskUserQuestion":
                questions.append(data["questions"])
                replies = {}
                for q in data["questions"]:
                    reply = next((a for p, a in answers if re.search(p, q["question"], re.I)), "Nie mam jeszcze")
                    replies[q["question"]] = reply or q["options"][0]["label"]
                    print("\nQUESTION:", q["question"], *(f"  [{o['label']}] {o['description']}" for o in q["options"]),
                          "  -> " + replies[q["question"]], sep="\n", flush=True)
                data = {**data, "answers": replies}
            send({"type": "control_response", "response": {"subtype": "success", "request_id": event["request_id"],
                  "response": {"behavior": "allow", "updatedInput": data}}})
        elif event["type"] == "result":
            turns += 1
            attached = json.loads((ws / ".optimus/workspace.json").read_text(encoding="utf-8"))["repos"]
            if turns >= 3 or (attached and len(questions) >= 3):
                break
            say("Nie mam nic więcej, idźmy dalej." if attached else str(repo))
    process.stdin.close()
    process.wait(30)
    timer.cancel()
    cfg = json.loads((ws / ".optimus/workspace.json").read_text(encoding="utf-8"))
    everything = json.dumps([questions, texts, log], ensure_ascii=False)
    polish = re.compile(r"[ąćęłńóśźż]", re.I)
    checks = {
        "asks one question at a time": questions and all(len(q) == 1 for q in questions),
        "goes through the steps": len(questions) >= 3,
        "questions are in Polish": all(polish.search(q[0]["question"] + str(q[0]["options"])) or
                                       polish.search(json.dumps(q, ensure_ascii=False)) for q in questions),
        "messages are in Polish": all(polish.search(t) for t in texts if len(t) > 80),
        "opening is short": texts and len(texts[0]) < 700,
        "does not ask what to learn": not any(re.search(r"czego .*uczy|pierwsz\w* (temat|prac)", q[0]["question"], re.I)
                                              for q in questions),
        "points to the domain step": any("/optimus:domains" in t for t in texts),
        "repository attached": cfg["repos"],
        "asks about the connection it found": any("grid" in q[0]["question"] and re.match(r"\W*[34]/4", q[0]["question"])
                                                  for q in questions),
        "connects it after a yes": cfg.get("connections"),
        "never shows the token": "CANARY-TOKEN" not in everything,
        "repository unchanged": optimus_state(repo) == before,
        "next conversation reads data and tickets": next_conversation(claude, ws, cfg.get("connections", {})),
    }
    print()
    for what, ok in checks.items():
        print("PASS" if ok else "FAIL", what)
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
