"""Granola MCP. Credentials travel only between memory and Secret Service."""
import base64
import hashlib
import http.server
import json
import secrets
import subprocess as sp
import time
from urllib.parse import parse_qs, urlencode, urlparse

import requests

RESOURCE = "https://mcp.granola.ai/mcp"
ISSUER = "https://mcp-auth.granola.ai"
ATTRS = ["application", "com.zgray.oats", "resource", RESOURCE]


class LoginRequired(Exception):
    pass


def credentials():
    result = sp.run(["secret-tool", "lookup", *ATTRS], capture_output=True, timeout=8)
    if result.returncode:
        raise LoginRequired
    return json.loads(result.stdout)


def exchange(client, grant):
    response = requests.post(ISSUER+"/oauth2/token", data=dict(
        grant, client_id=client, resource=RESOURCE), timeout=15, allow_redirects=False)
    if response.status_code in (400, 401):
        raise LoginRequired
    response.raise_for_status()
    auth = response.json()
    auth.update(client=client, expires=time.time()+auth.get("expires_in", 3600))
    if "refresh_token" in grant:
        auth.setdefault("refresh_token", grant["refresh_token"])
    sp.run(["secret-tool", "store", "--label=Oats · Granola", *ATTRS],
           input=json.dumps(auth).encode(), check=True, capture_output=True, timeout=30)
    return auth


def login():
    state = secrets.token_urlsafe()
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    codes = []

    class Callback(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            url = urlparse(self.path)
            query = parse_qs(url.query)
            if url.path != "/callback" or query.get("state") != [state] or query.get("iss", [ISSUER]) != [ISSUER]:
                self.send_error(400)
                return
            codes.append(query.get("code", [None])[0])
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"Return to Oats to check your connection. You can close this tab.")

    metadata = requests.get(ISSUER+"/.well-known/oauth-authorization-server", timeout=10).json()
    with http.server.HTTPServer(("127.0.0.1", 0), Callback) as server:
        redirect = f"http://127.0.0.1:{server.server_port}/callback"
        registration = requests.post(metadata["registration_endpoint"], json={
            "client_name": "Oats", "redirect_uris": [redirect], "token_endpoint_auth_method": "none",
            "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"]
        }, timeout=15)
        registration.raise_for_status()
        client = registration.json()["client_id"]
        query = urlencode(dict(client_id=client, redirect_uri=redirect, response_type="code",
                               state=state, resource=RESOURCE, code_challenge=challenge,
                               code_challenge_method="S256", scope="mcp offline_access"))
        sp.Popen(["xdg-open", metadata["authorization_endpoint"]+"?"+query],
                 stdout=sp.DEVNULL, stderr=sp.DEVNULL)
        server.timeout = 1
        deadline = time.monotonic()+180
        while not codes and time.monotonic() < deadline:
            server.handle_request()
    if not codes or not codes[0]:
        raise LoginRequired
    return exchange(client, dict(grant_type="authorization_code", code=codes[0],
                                 code_verifier=verifier, redirect_uri=redirect))


def refresh(auth):
    if not auth.get("refresh_token"):
        raise LoginRequired
    return exchange(auth["client"], dict(grant_type="refresh_token", refresh_token=auth["refresh_token"]))


class MCP:
    def __init__(self, auth):
        self.auth = auth
        self.seq = 0
        self.headers = {"Accept": "application/json, text/event-stream"}
        result = self.rpc("initialize", dict(protocolVersion="2025-06-18", capabilities={},
                                             clientInfo=dict(name="Oats", version="0.1.0")))
        self.headers["MCP-Protocol-Version"] = result["protocolVersion"]
        self.rpc("notifications/initialized", {})
        self.schemas = {}
        params = {}
        while True:
            result = self.rpc("tools/list", params)
            self.schemas.update((t["name"], t["inputSchema"]) for t in result["tools"])
            if not result.get("nextCursor"):
                break
            params = {"cursor": result["nextCursor"]}

    def rpc(self, method, params):
        body = dict(jsonrpc="2.0", method=method, params=params)
        if not method.startswith("notifications/"):
            self.seq += 1
            body["id"] = self.seq
        for attempt in range(2):
            if attempt or self.auth["expires"] < time.time()+60:
                self.auth = refresh(self.auth)
            self.headers["Authorization"] = "Bearer "+self.auth["access_token"]
            with requests.post(RESOURCE, headers=self.headers, json=body, timeout=(8, 80),
                               stream=True, allow_redirects=False) as r:
                if r.status_code == 401:
                    continue
                r.raise_for_status()
                if "Mcp-Session-Id" in r.headers:
                    self.headers["Mcp-Session-Id"] = r.headers["Mcp-Session-Id"]
                if "id" not in body:
                    return
                if "text/event-stream" in r.headers.get("Content-Type", ""):
                    for line in r.iter_lines(chunk_size=1):
                        if line.startswith(b"data:"):
                            reply = json.loads(line[5:])
                            if reply.get("id") == self.seq:
                                break
                    else:
                        raise ValueError("Incomplete MCP reply")
                else:
                    reply = r.json()
                return reply["result"]
        raise LoginRequired

    def call(self, name, **args):
        schema = self.schemas[name]
        if args.keys()-schema["properties"].keys() or set(schema.get("required", []))-args.keys():
            raise ValueError("Granola schema changed")
        result = self.rpc("tools/call", dict(name=name, arguments=args))
        if result.get("isError"):
            raise ValueError("Granola rejected this request")
        if result.get("structuredContent"):
            return result["structuredContent"]
        return json.loads(result["content"][0]["text"])

    def folders(self):
        folders = []
        params = {}
        while True:
            result = self.call("list_meeting_folders", **params)
            folders.extend(dict(id=f["id"], name=f["title"], visibility=f["visibility"], audience=f["audience"])
                           for f in result["folders"] if f["role"] in ("owner", "collaborator"))
            if result.get("next_offset") is None:
                return folders
            params = {"offset": result["next_offset"]}


def stamp(seconds):
    mins, secs = divmod(int(seconds), 60)
    return (f"{mins//60}:{mins%60:02}" if mins >= 60 else f"{mins:02}") + f":{secs:02}"


def parts(lines):
    groups = {}
    for t, who, text in sorted(lines):
        groups.setdefault(int(t), []).append(f"{who} [{stamp(t)}]: {text.strip()}")
    part = ""
    for group in groups.values():
        block = "\n".join(group)
        if len(block) > 100000:
            raise ValueError("Too much text at one timestamp")
        if part and len(part)+len(block)+1 > 100000:
            yield part
            part = ""
        part = part+"\n"+block if part else block
    if part:
        yield part


def sync(api, m, save):
    if not m.get("note"):
        chunks = list(parts(m["lines"]))
        for i in range(m.get("next", 0), len(chunks)):
            args = dict(transcript=chunks[i])
            if i:
                args.update(upload_id=m["upload"])
            else:
                args.update(title=m["title"], transcript_type="meeting", meeting_started_at=m["started"],
                            source=dict(app="oats", meeting_id=m["id"]))
            if i+1 < len(chunks):
                args.update(more_parts=True)
            else:
                args.update(meeting_ended_at=m["ended"])
            result = api.call("create_meeting_note_from_transcript", **args)
            if i+1 < len(chunks):
                m.update(upload=result["upload_id"], next=i+1)
            else:
                m.update(note=result["meeting_id"], url=result["url"])
            save(m)
    if m["notes"].strip() and not m.get("notes_sent"):
        if m.get("verify_notes"):
            raise ValueError("Check private notes before retry")
        m["verify_notes"] = True
        save(m)
        api.call("update_private_notes", meeting_id=m["note"], purpose="notes",
                 operations=[dict(op="append", text=m["notes"])])
        m.update(notes_sent=True, verify_notes=False)
        save(m)
    if m.get("folder"):
        api.call("add_note_to_folder", note_id=m["note"], folder_id=m["folder"])
    m["status"] = "Synced"
    save(m)
