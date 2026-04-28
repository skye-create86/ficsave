"""
scraper/faves.py — Faves WebSocket API client.

Faves uses a WebSocket for all data — no REST API.
Protocol: connect → send start-session (auth) → call methods → get responses.
"""

import asyncio
import json

try:
    import websockets
    _HAS_WS = True
except ImportError:
    _HAS_WS = False

WS_URL = "wss://api.joinfaves.com/ws"


# ---------------------------------------------------------------------------
# Async core
# ---------------------------------------------------------------------------

async def _run(jwt: str, install_uuid: str, action):
    """Open a Faves WebSocket session, run action(call_fn), return its result."""
    if not _HAS_WS:
        raise RuntimeError("websockets not installed — run: pip install websockets")

    async with websockets.connect(
        WS_URL,
        additional_headers={"Origin": "https://web.joinfaves.com"},
    ) as ws:
        msg_id = 0
        pending: dict = {}

        async def _listen():
            async for raw in ws:
                try:
                    msg = json.loads(raw)
                    if msg.get("type") == "response":
                        fut = pending.pop(msg.get("id"), None)
                        if fut and not fut.done():
                            if msg.get("error"):
                                fut.set_exception(Exception(str(msg["error"])))
                            else:
                                fut.set_result(msg.get("payload"))
                except Exception:
                    pass

        listener = asyncio.create_task(_listen())

        async def call(method: str, payload: dict = None):
            nonlocal msg_id
            msg_id += 1
            my_id = msg_id
            loop = asyncio.get_running_loop()
            fut = loop.create_future()
            pending[my_id] = fut
            await ws.send(json.dumps({"id": my_id, "type": method, "payload": payload or {}}))
            return await fut

        # Authenticate
        await call("start-session", {
            "installUUID": install_uuid,
            "inExtension": False,
            "platform":    "web",
            "version":     "16.10.2",
            "app":         "tv.faves.web",
            "jwt":         jwt,
        })

        try:
            result = await action(call)
        finally:
            listener.cancel()

        return result


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def get_folders(jwt: str, install_uuid: str) -> list[dict]:
    """
    Return a list of the user's Faves folders.
    Each dict: {uuid, name, count}
    """
    async def action(call):
        resp = await call("get-folders", {"folderUUID": None, "cursor": None})
        folders = resp if isinstance(resp, list) else (resp or {}).get("folders") or []
        result = []
        for f in folders:
            uuid = (f.get("uuid") or f.get("folderUUID") or f.get("stackUUID") or "").strip()
            if not uuid:
                continue
            result.append({
                "uuid":  uuid,
                "name":  f.get("name") or "Unnamed",
                "count": f.get("post_count") or f.get("postCount") or f.get("count") or 0,
            })
        return result

    return asyncio.run(_run(jwt, install_uuid, action))


def get_urls_for_folders(jwt: str, install_uuid: str, folder_uuids: list[str]) -> list[str]:
    """
    Fetch all video URLs from the given folder UUIDs.
    Returns a deduplicated list of URL strings.
    """
    async def action(call):
        all_urls = []
        for uuid in folder_uuids:
            cursor = None
            while True:
                resp = await call("get-feed-posts", {"stackUUID": uuid, "cursor": cursor})
                if not resp:
                    break
                posts  = resp if isinstance(resp, list) else (resp or {}).get("posts") or (resp or {}).get("items") or []
                cursor = None if isinstance(resp, list) else ((resp or {}).get("cursor") or (resp or {}).get("nextCursor"))

                for post in posts:
                    # URL lives inside post["source"]["url"]
                    source = post.get("source") or {}
                    url = (
                        source.get("url") or
                        post.get("url") or
                        post.get("sourceUrl") or
                        post.get("source_url") or ""
                    ).strip()
                    if url:
                        all_urls.append(url)

                if not cursor or not posts:
                    break
                await asyncio.sleep(0.2)

        # Deduplicate while preserving order
        seen = set()
        unique = []
        for u in all_urls:
            if u not in seen:
                seen.add(u)
                unique.append(u)
        return unique

    return asyncio.run(_run(jwt, install_uuid, action))
