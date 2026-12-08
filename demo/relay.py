"""Message relay for the two-user Live Lab: real people chat (Chatter) and email (Mailbox) each other.

Each browser window signs in with a display name and gets an address ``first.last@aurora.mail``. Chat
messages and emails go through this relay to the other person's window. There, that person's own ScreenGuard
session analyses the screen exactly as it analyses everything else: pixels and OCR text, with no knowledge of
the relay. ScreenGuard never sees message objects, only what is on screen.

Protocol (JSON over ``/ws/net``)::

    client -> server   {"type": "join", "name": "Alex Morgan"}
                       {"type": "chat", "to": "sam.lee", "text": "...", "attachment": {"name": "...", "size": "..."}}
                       {"type": "mail", "to": "sam.lee@aurora.mail", "subject": "...", "body": "...", "attachment": {...}}
                       {"type": "typing", "to": "sam.lee"}
    server -> client   {"type": "welcome", "me": user, "users": [user], "history": [message]}
                       {"type": "presence", "users": [user]}
                       {"type": "chat" | "mail", "msg": message}      (to the sender and the recipient)
                       {"type": "typing", "from": handle}
                       {"type": "error", "message": "..."}

Everything lives in memory for the lifetime of the server process and is never written to disk. Attachments
are file *names* only (the lab never transfers files). There is no authentication: run it on your own machine
or a trusted network.
"""
from __future__ import annotations

import itertools
import json
import re
import time
import unicodedata
from collections import deque
from typing import Deque, Dict, List, Optional, Set

DOMAIN = "aurora.mail"
MAX_NAME, MAX_TEXT, MAX_SUBJECT, MAX_FILE = 40, 4000, 200, 120
MAX_HISTORY, MAX_USERS = 2000, 64
RATE_N, RATE_S = 30, 10.0  # at most 30 sends per 10 s per connection


def clean(value, limit: int, multiline: bool = False) -> str:
    """Drop control characters (keeping newlines in bodies), trim and cap the length."""
    keep = "\n\t" if multiline else ""
    s = "".join(ch for ch in str(value or "") if ch in keep or unicodedata.category(ch)[0] != "C")
    s = s.replace("\t", " ")
    return (s.strip() if multiline else " ".join(s.split()))[:limit]


def handle_of(name: str) -> str:
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", ".", ascii_name.lower()).strip(".")[:32]


def attachment_of(a) -> Optional[Dict[str, str]]:
    if not isinstance(a, dict) or not clean(a.get("name"), MAX_FILE):
        return None
    return {"name": clean(a.get("name"), MAX_FILE), "size": clean(a.get("size"), 20) or "1.2 MB"}


class Relay:
    def __init__(self):
        self.users: Dict[str, Dict] = {}        # handle -> public profile
        self.socks: Dict[str, Set] = {}          # handle -> open sockets (one person may have several windows)
        self.history: Deque[Dict] = deque(maxlen=MAX_HISTORY)
        self.ids = itertools.count(1)

    # ------------------------------------------------------------------ state
    def public_users(self) -> List[Dict]:
        return sorted(({**u, "online": bool(self.socks.get(h))} for h, u in self.users.items()), key=lambda u: u["name"].lower())

    def resolve(self, to) -> Optional[str]:
        t = str(to or "").strip().lower()
        if t.endswith("@" + DOMAIN):
            t = t[: -len(DOMAIN) - 1]
        return t if t in self.users else None

    def join(self, name) -> Dict:
        name = clean(name, MAX_NAME)
        handle = handle_of(name)
        if not handle:
            raise ValueError("Pick a name with at least one letter or digit.")
        if handle not in self.users:
            if len(self.users) >= MAX_USERS:
                raise ValueError("This lab is full.")
            self.users[handle] = {"handle": handle, "name": name, "email": f"{handle}@{DOMAIN}", "since": time.time()}
        return self.users[handle]

    def post(self, kind: str, sender: str, msg: Dict) -> Dict:
        to = self.resolve(msg.get("to"))
        if to is None:
            raise ValueError(f"No one called {clean(msg.get('to'), 60)!r} has signed in to this lab.")
        item = {"id": next(self.ids), "kind": kind, "from": sender, "to": to, "ts": time.time(),
                "attachment": attachment_of(msg.get("attachment"))}
        if kind == "chat":
            item["text"] = clean(msg.get("text"), MAX_TEXT, multiline=True)
            if not item["text"] and not item["attachment"]:
                raise ValueError("Empty message.")
        else:
            item["subject"] = clean(msg.get("subject"), MAX_SUBJECT) or "(no subject)"
            item["body"] = clean(msg.get("body"), MAX_TEXT, multiline=True)
        self.history.append(item)
        return item

    def history_for(self, handle: str) -> List[Dict]:
        return [m for m in self.history if handle in (m["from"], m["to"])]

    # ------------------------------------------------------------------ transport
    async def _send(self, sock, payload: Dict) -> None:
        try:
            await sock.send_text(json.dumps(payload))
        except Exception:  # a closing socket; its own handler cleans up
            pass

    async def _to(self, handle: str, payload: Dict) -> None:
        for s in list(self.socks.get(handle, ())):
            await self._send(s, payload)

    async def _presence(self) -> None:
        payload = {"type": "presence", "users": self.public_users()}
        for h in list(self.socks):
            await self._to(h, payload)

    async def serve(self, sock) -> None:
        """Run one ``/ws/net`` connection until it closes (the socket is already accepted)."""
        from fastapi import WebSocketDisconnect

        me: Optional[str] = None
        sent: Deque[float] = deque()
        try:
            while True:
                try:
                    msg = json.loads(await sock.receive_text())
                    if not isinstance(msg, dict):
                        raise ValueError("Expected a JSON object.")
                    kind = msg.get("type")
                    if kind == "join":
                        if me is not None:
                            raise ValueError("Already signed in on this connection.")
                        user = self.join(msg.get("name"))
                        me = user["handle"]
                        self.socks.setdefault(me, set()).add(sock)
                        await self._send(sock, {"type": "welcome", "me": user, "users": self.public_users(), "history": self.history_for(me)})
                        await self._presence()
                    elif me is None:
                        raise ValueError("Sign in first.")
                    elif kind in ("chat", "mail"):
                        now = time.monotonic()
                        while sent and now - sent[0] > RATE_S:
                            sent.popleft()
                        if len(sent) >= RATE_N:
                            raise ValueError("Slow down: too many messages.")
                        sent.append(now)
                        item = self.post(kind, me, msg)
                        payload = {"type": kind, "msg": item}
                        await self._to(item["to"], payload)
                        if item["to"] != me:
                            await self._to(me, payload)
                    elif kind == "typing":
                        to = self.resolve(msg.get("to"))
                        if to and to != me:
                            await self._to(to, {"type": "typing", "from": me})
                except (ValueError, json.JSONDecodeError) as exc:
                    await self._send(sock, {"type": "error", "message": str(exc)})
        except WebSocketDisconnect:
            pass
        finally:
            if me is not None:
                self.socks.get(me, set()).discard(sock)
                if not self.socks.get(me):
                    self.socks.pop(me, None)
                    if me in self.users:
                        self.users[me]["last_seen"] = time.time()
                await self._presence()
