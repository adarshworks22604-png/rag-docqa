"""Latency and LLM-call savings of the semantic cache.
Usage (from backend/, server running): python bench_cache.py "email" "password" """
import json
import sys
import time
import urllib.request

import redis

from app.config import settings

BASE = "http://127.0.0.1:8000"
PAIRS = [  # (question, same question reworded)
    ("What are the three types of meristematic tissues?", "What are the 3 types of meristematic tissue?"),
    ("Which tissue transports food in plants?", "Which plant tissue transports food?"),
    ("How long do red blood cells live?", "What is the lifespan of red blood cells?"),
    ("Which bacterium causes crown gall disease?", "Crown gall disease is caused by which bacterium?"),
    ("Where are cardiac muscles found?", "In which organ are cardiac muscles found?"),
]


def post(path, body, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(BASE + path, json.dumps(body).encode(), headers)
    with urllib.request.urlopen(request, timeout=300) as response:
        return response.read().decode()


def ask(token, question):
    started = time.perf_counter()
    text = post("/chat/stream", {"question": question}, token)
    seconds = time.perf_counter() - started
    if "event: error" in text:
        raise SystemExit("Server error (rate limit?), wait a minute and run again.")
    return seconds, 'event: cache\ndata: {"hit": true}' in text


def run_pass(name, token, questions, pause):
    times, hits = [], 0
    for question in questions:
        seconds, hit = ask(token, question)
        times.append(seconds)
        hits += hit
        print(f"{name:<9}{'HIT ' if hit else 'MISS'} {seconds:6.2f}s  {question}")
        if not hit:
            time.sleep(pause)  # free-tier rate limits
    return sum(times) / len(times), hits


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit('Usage: python bench_cache.py "email" "password"')
    token = json.loads(post("/auth/login", {"email": sys.argv[1], "password": sys.argv[2]}))["access_token"]
    store = redis.Redis.from_url(settings.redis_url)
    for key in store.scan_iter("semcache:*"):
        store.delete(key)  # start cold
    ask(token, "What is a tissue?")  # warm up the local models, not counted
    time.sleep(5)

    cold, _ = run_pass("cold", token, [q for q, _ in PAIRS], 10)
    same, same_hits = run_pass("repeat", token, [q for q, _ in PAIRS], 10)
    reworded, reworded_hits = run_pass("reworded", token, [p for _, p in PAIRS], 10)
    n = len(PAIRS)
    print(f"\nCold avg latency      {cold:.2f}s")
    print(f"Repeat avg latency    {same:.2f}s  ({(1 - same / cold) * 100:.0f}% faster), hits {same_hits}/{n}")
    print(f"Reworded avg latency  {reworded:.2f}s, hits {reworded_hits}/{n}")
    print(f"LLM calls avoided     {same_hits + reworded_hits}/{2 * n} repeat and reworded queries")