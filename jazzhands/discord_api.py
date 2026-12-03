"""
Minimal Discord REST client (bot token). No gateway connection, so nothing
needs to stay online: each GitHub Actions run makes a few HTTPS calls and exits.
"""

from __future__ import annotations

import base64
import json
import time

import requests

API = "https://discord.com/api/v10"


class DiscordError(RuntimeError):
    pass


class Discord:
    def __init__(self, token: str):
        self.s = requests.Session()
        self.s.headers.update({
            "Authorization": f"Bot {token}",
            "User-Agent": "DiscordBot (https://github.com/waluigisforkball/jazz-discord-bot, 1.0)",
        })
        self._app_id: str | None = None

    def _req(self, method: str, path: str, **kw) -> dict | list | None:
        for _ in range(5):
            r = self.s.request(method, f"{API}{path}", timeout=30, **kw)
            if r.status_code == 429:  # rate limited: wait as told, then retry
                time.sleep(float(r.json().get("retry_after", 1)) + 0.25)
                continue
            if r.status_code >= 400:
                # Never echo headers (token); body is Discord's error JSON.
                raise DiscordError(f"{method} {path} -> {r.status_code}: {r.text[:500]}")
            return r.json() if r.content else None
        raise DiscordError(f"{method} {path} kept hitting rate limits")

    # --- channels / forum ---------------------------------------------------
    def get_channel(self, channel_id: str) -> dict:
        return self._req("GET", f"/channels/{channel_id}")

    def forum_tag_ids(self, forum_id: str) -> dict[str, str]:
        """{lowercased tag name: tag id} for a forum channel."""
        ch = self.get_channel(forum_id)
        return {t["name"].strip().lower(): t["id"] for t in ch.get("available_tags", [])}

    def create_forum_post(self, forum_id: str, name: str, message: dict,
                          tag_ids: list[str] | None = None) -> dict:
        body = {"name": name[:100], "message": message,
                "auto_archive_duration": 4320}  # 3 days
        if tag_ids:
            body["applied_tags"] = tag_ids[:5]
        return self._req("POST", f"/channels/{forum_id}/threads", json=body)

    def edit_channel(self, channel_id: str, **fields) -> dict:
        if "name" in fields:
            fields["name"] = fields["name"][:100]
        return self._req("PATCH", f"/channels/{channel_id}", json=fields)

    def send(self, channel_id: str, payload: dict,
             files: dict[str, bytes] | None = None) -> dict:
        if not files:
            return self._req("POST", f"/channels/{channel_id}/messages", json=payload)
        payload = dict(payload)
        payload["attachments"] = [{"id": i, "filename": fn} for i, fn in enumerate(files)]
        multipart = {f"files[{i}]": (fn, data, "image/png")
                     for i, (fn, data) in enumerate(files.items())}
        return self._req("POST", f"/channels/{channel_id}/messages",
                         data={"payload_json": json.dumps(payload)}, files=multipart)

    # --- application emojis -------------------------------------------------
    def app_id(self) -> str:
        if not self._app_id:
            self._app_id = self._req("GET", "/applications/@me")["id"]
        return self._app_id

    def app_emojis(self) -> dict[str, str]:
        """{name: '<:name:id>'} for emojis owned by the bot application."""
        data = self._req("GET", f"/applications/{self.app_id()}/emojis") or {}
        items = data.get("items", []) if isinstance(data, dict) else data
        return {e["name"]: f"<{'a' if e.get('animated') else ''}:{e['name']}:{e['id']}>"
                for e in items}

    def upload_app_emoji(self, name: str, png: bytes) -> dict:
        uri = "data:image/png;base64," + base64.b64encode(png).decode()
        return self._req("POST", f"/applications/{self.app_id()}/emojis",
                         json={"name": name, "image": uri})
