#!/usr/bin/env python3
"""What the setup of Phoenix needs to know, and proof that calls really arrive there.

    phoenix.py facts                      what this computer has: Docker, uv, free ports, a Phoenix that already runs
    phoenix.py up [--url U] [--wait 90]   exit 0 once Phoenix answers and accepts requests without a login error
    phoenix.py trace --project P [--needs input,output,model] [--lacks input] [--minutes 15] [--url U]
                                          exit 0 if an AI call recorded in the last minutes has these fields

Fields: input, output, model, version, cost, time, error, request_id. `error` needs a call that failed.
`trace` prints which fields are there, never what they contain. With a login, set PHOENIX_API_KEY.
"""
import argparse
import datetime
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

HOME = "http://127.0.0.1:6006"
HIDDEN = "__REDACTED__"
KINDS = {"LLM", "EMBEDDING", "RERANKER"}  # the calls that reach a model
FIELDS = {
    "input": ("input.value", "llm.input_messages.", "embedding.embeddings."), "output": ("output.value", "llm.output_messages.", "embedding.vector"),
    "model": ("llm.model_name", "embedding.model_name", "reranker.model_name"), "version": ("llm.prompt_template.version", "metadata.prompt_version", "prompt.version"),
    "cost": ("llm.token_count.", "llm.cost."), "request_id": ("metadata.request_id", "request_id", "request.id", "session.id")}


def get(url: str, timeout: float = 5):
    """The answer of Phoenix as status, version and JSON. Never through a proxy when it runs on this computer."""
    key = os.environ.get("PHOENIX_API_KEY")
    request = urllib.request.Request(url, headers={"Authorization": f"Bearer {key}"} if key else {})
    local = urllib.parse.urlsplit(url).hostname in ("127.0.0.1", "localhost", "::1")
    opener = urllib.request.build_opener(*([urllib.request.ProxyHandler({})] if local else []))
    try:
        with opener.open(request, timeout=timeout) as reply:
            status, version, body = reply.status, reply.headers.get("x-phoenix-server-version"), reply.read()
    except urllib.error.HTTPError as error:
        status, version, body = error.code, error.headers.get("x-phoenix-server-version"), error.read()
    except (urllib.error.URLError, OSError):
        return 0, None, None
    try:
        return status, version, json.loads(body)
    except ValueError:
        return status, version, None


def free(port: int) -> bool:
    for family, host in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")):
        try:
            with socket.socket(family) as probe:
                probe.settimeout(0.5)
                if probe.connect_ex((host, port)) == 0:
                    return False
        except OSError:
            continue
    return True


def tool(*command: str) -> str | None:
    if not shutil.which(command[0]):
        return None
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout.strip() or None if done.returncode == 0 else None


def facts() -> dict:
    running = []
    for url in dict.fromkeys([os.environ.get("PHOENIX_ENDPOINT"), os.environ.get("PHOENIX_COLLECTOR_ENDPOINT"), HOME]):
        if not url:
            continue
        parts = urllib.parse.urlsplit(url)
        base = f"{parts.scheme}://{parts.netloc}"
        status, version, _ = get(f"{base}/healthz")
        if status and version:
            running.append({"url": base, "version": version, "asks for a login": get(f"{base}/v1/projects?limit=1")[0] == 401})
    pick = lambda start: next(p for p in range(start, start + 200) if free(p))  # noqa: E731
    return {"docker": tool("docker", "info", "--format", "{{.ServerVersion}}"), "docker installed": bool(shutil.which("docker")),
            "uv": tool("uv", "--version"), "python": sys.version.split()[0], "a Phoenix that already runs": running,
            "free ports": {"page and traces": pick(6006), "gRPC": pick(4317)}}


def up(url: str, wait: float) -> int:
    end = time.time() + wait
    while True:
        status, version, _ = get(f"{url}/v1/projects?limit=1")
        if status == 200:
            print(f"Phoenix {version or ''} answers at {url} and accepts requests.")
            return 0
        if status in (401, 403):
            print(f"Phoenix answers at {url} but asks for a login, so it would refuse the app's traces. Set PHOENIX_API_KEY, or start it with "
                  "PHOENIX_ENABLE_AUTH=false when only this computer can reach it.")
            return 1
        if time.time() >= end:
            print(f"Nothing answers like Phoenix at {url}" + (f" (status {status})" if status else "") + ".")
            return 1
        time.sleep(1)


def present(span: dict) -> set:
    have = {name for name, keys in FIELDS.items() for key, value in (span.get("attributes") or {}).items()
            if key.startswith(keys) and value not in (None, "", HIDDEN) and not key.endswith((".mime_type", ".role", ".type"))}
    if span.get("start_time") and span.get("end_time"):
        have.add("time")
    if span.get("status_code") == "ERROR" and (span.get("status_message") or span.get("events")):
        have.add("error")
    return have


def trace(url: str, project: str, needs: set, lacks: set, minutes: float) -> int:
    since = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=minutes)).isoformat()
    query = urllib.parse.urlencode({"limit": 200, "start_time": since})
    status, _, body = get(f"{url}/v1/projects/{urllib.parse.quote(project, safe='')}/spans?{query}", 20)
    if status != 200:
        print({0: f"Nothing answers at {url}.", 401: "Phoenix asks for a login; set PHOENIX_API_KEY.",
               404: f"Phoenix has no project {project!r}, so nothing has arrived yet."}.get(status, f"Phoenix answered with status {status}."))
        return 1
    calls = [s for s in body["data"] if s.get("span_kind") in KINDS]
    if not calls:
        print(f"{len(body['data'])} records arrived in {project!r} in the last {minutes:g} minutes, but none is an AI call.")
        return 1
    seen = [present(s) for s in calls]
    print(f"{len(calls)} AI calls arrived in {project!r} in the last {minutes:g} minutes.")
    for name in [*FIELDS, "time", "error"]:
        print(f"  {name}: in {sum(name in s for s in seen)} of {len(seen)}")
    # What must be there has to be in one and the same call; what must not be there, in none.
    missing = min((needs - s for s in seen), key=len)
    leaked = lacks & set().union(*seen)
    if missing:
        print(f"Missing: {', '.join(sorted(missing))}")
    if leaked:
        print(f"Recorded although it should not be: {', '.join(sorted(leaked))}")
    return 1 if missing or leaked else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=["facts", "up", "trace"])
    parser.add_argument("--url", default=HOME)
    parser.add_argument("--project")
    parser.add_argument("--needs", default="input,output,model,time")
    parser.add_argument("--lacks", default="")
    parser.add_argument("--minutes", type=float, default=15)
    parser.add_argument("--wait", type=float, default=90)
    args = parser.parse_args()
    url = args.url.rstrip("/")
    if args.action == "facts":
        print(json.dumps(facts(), indent=1))
        return 0
    if args.action == "up":
        return up(url, args.wait)
    needs, lacks = ({x.strip() for x in text.split(",") if x.strip()} for text in (args.needs, args.lacks))
    if not args.project or (needs | lacks) - {*FIELDS, "time", "error"}:
        parser.error(f"trace needs --project, and fields out of {', '.join([*FIELDS, 'time', 'error'])}")
    return trace(url, args.project, needs, lacks, args.minutes)


if __name__ == "__main__":
    sys.exit(main())
