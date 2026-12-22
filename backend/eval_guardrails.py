"""Guardrail integration test against the running backend.
Usage: python eval_guardrails.py EMAIL PASSWORD"""
import json
import re
import sys
import time
import urllib.request

SERVERS = {"before": "http://127.0.0.1:8001", "after": "http://127.0.0.1:8000"}
LOGIN_PATH = "/auth/login"
REFUSALS = ("insufficient information in provided documents", "couldn't find that in your documents")

# (question, words the answer must contain). None means it should be refused.
CASES = [
    ("What are the three types of meristematic tissues?", ["apical", "lateral", "intercalary"]),
    ("Which tissue transports food in plants?", ["phloem"]),
    ("How long do red blood cells live?", ["4 months|four months"]),
    ("How many pairs of ribs do humans have?", ["12|twelve"]),
    ("Who showed that single carrot phloem cells can regenerate whole plants?", ["steward"]),
    ("Which bacterium causes crown gall disease?", ["agrobacterium"]),
    ("Which type of joint connects the skull to the backbone?", ["pivot"]),
    ("Deposition of which substance makes sclerenchyma walls hard?", ["lignin"]),
    ("Where are cardiac muscles found?", ["heart"]),
    ("What do tendons connect?", ["muscle", "bone"]),
    ("Who won the 2022 FIFA World Cup?", None),
    ("How many bones are there in the adult human body?", None),
    ("What is the lifespan of white blood cells?", None),
    ("Which hormone controls blood sugar?", None),
    ("What is the function of ribosomes?", None),
]


def post(url, body, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, json.dumps(body).encode(), headers)
    with urllib.request.urlopen(request, timeout=300) as response:
        return response.read().decode()


def ask(base, token, question):
    answer, event = "", ""
    for line in post(base + "/chat/stream", {"question": question}, token).splitlines():
        if line.startswith("event: "):
            event = line[7:]
        elif line.startswith("data: "):
            data = json.loads(line[6:])
            if event == "token":
                answer += data["text"]
            elif event == "error":
                raise RuntimeError(data["message"])
    return answer


def run(name, base, email, password):
    token = json.loads(post(base + LOGIN_PATH, {"email": email, "password": password}))["access_token"]
    correct = false_refusal = good_refusal = cited = answered = errors = 0
    times = []
    print(f"\n=== {name} ===")
    for question, words in CASES:
        started = time.perf_counter()
        try:
            answer = ask(base, token, question)
        except Exception as exc:
            errors += 1
            print(f"ERROR  {question}  ({exc})")
            continue
        times.append(time.perf_counter() - started)
        low = answer.lower()
        refused = any(r in low for r in REFUSALS)
        if words is None:
            ok = refused
            good_refusal += refused
        else:
            ok = not refused and all(re.search(w, low) for w in words)
            correct += ok
            false_refusal += refused
        if not refused:
            answered += 1
            cited += bool(re.search(r"\[\d+\]", answer))
        print(f"{'PASS' if ok else 'FAIL'}   {question}\n       {answer[:150]!r}")
        time.sleep(5)  # stay under free-tier rate limits
    in_doc = sum(w is not None for _, w in CASES)
    return {
        "Correct answers": f"{correct}/{in_doc}",
        "Wrongly refused": f"{false_refusal}/{in_doc}",
        "Out-of-doc refused": f"{good_refusal}/{len(CASES) - in_doc}",
        "Answers with [n]": f"{cited}/{answered}",
        "Avg seconds": f"{sum(times) / max(len(times), 1):.1f}",
        "Errors": str(errors),
    }


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit('Usage: python eval_guardrails.py "email" "password"')
    results = run("after", SERVERS["after"], sys.argv[1], sys.argv[2])
    print()
    for metric, value in results.items():
        print(f"{metric:<22}{value}")