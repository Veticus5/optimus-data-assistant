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


def main():
    claude = sys.argv[1] if len(sys.argv) > 1 else shutil.which("claude")
    root = Path(tempfile.mkdtemp(prefix="optimus-talk-")).resolve()
    repo, _ = fixtures.energy(root)
    ws = root / "ws"
    optimus(root, "init", "Test", "--path", ws)
    optimus(ws, "language", "pl")
    # Each answer is chosen by the topic of the question, "nie mam" otherwise.
    answers = [(r"repo|kod", str(repo)), (r"temat|zacz|obszar|ticket.*dotycz|pierwsz", "Jeszcze nie wiem")]
    process = subprocess.Popen(
        [claude, "--output-format", "stream-json", "--input-format", "stream-json", "--verbose", "--permission-prompt-tool",
         "stdio", "--permission-mode", "default", "--plugin-dir", str(PLUGIN)],
        cwd=ws, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8")
    timer = threading.Timer(400, process.kill)
    timer.start()
    questions, texts, turns = [], [], 0

    def send(message):
        process.stdin.write(json.dumps(message) + "\n")
        process.stdin.flush()

    def say(text):
        send({"type": "user", "message": {"role": "user", "content": text}})

    say("/optimus:init")
    for line in process.stdout:
        event = json.loads(line)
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
                    replies[q["question"]] = next((a for p, a in answers if re.search(p, q["question"], re.I)), "Nie mam jeszcze")
                    print("\nQUESTION:", q["question"], *(f"  [{o['label']}] {o['description']}" for o in q["options"]),
                          "  -> " + replies[q["question"]], sep="\n", flush=True)
                data = {**data, "answers": replies}
            send({"type": "control_response", "response": {"subtype": "success", "request_id": event["request_id"],
                  "response": {"behavior": "allow", "updatedInput": data}}})
        elif event["type"] == "result":
            turns += 1
            attached = json.loads((ws / ".optimus/workspace.json").read_text(encoding="utf-8"))["repos"]
            if turns >= 3 or (attached and len(questions) >= 4):
                break
            say("Nie mam nic więcej, idźmy dalej." if attached else str(repo))
    process.stdin.close()
    process.wait(30)
    timer.cancel()
    polish = re.compile(r"[ąćęłńóśźż]", re.I)
    checks = {
        "asks one question at a time": questions and all(len(q) == 1 for q in questions),
        "goes through the steps": len(questions) >= 4,
        "questions are in Polish": all(polish.search(q[0]["question"] + str(q[0]["options"])) or
                                       polish.search(json.dumps(q, ensure_ascii=False)) for q in questions),
        "messages are in Polish": all(polish.search(t) for t in texts if len(t) > 80),
        "opening is short": texts and len(texts[0]) < 700,
        "repository attached": json.loads((ws / ".optimus/workspace.json").read_text(encoding="utf-8"))["repos"],
    }
    print()
    for what, ok in checks.items():
        print("PASS" if ok else "FAIL", what)
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
