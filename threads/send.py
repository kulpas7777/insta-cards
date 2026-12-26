"""Publishes one post to Threads through the official API. Run by .github/workflows/threads.yml.

The request file names the account, and "mode": "check" only reads the account without posting.
The last output line is RESULT followed by JSON. It never contains the token.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

BASE = os.environ.get("THREADS_BASE", "https://graph.threads.net/v1.0")
WAIT = float(os.environ.get("THREADS_WAIT", "30"))


class Failed(Exception):
    pass


def call(method, path, **params):
    data = urllib.parse.urlencode(params)
    url = f"{BASE}/{path}" + (f"?{data}" if method == "GET" and data else "")
    req = urllib.request.Request(url, method=method, data=data.encode() if method == "POST" else None,
                                 headers={"Authorization": f"Bearer {os.environ['THREADS_TOKEN'].strip()}"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        try:
            message = json.load(e)["error"]["message"]
        except (ValueError, KeyError, TypeError):
            message = ""
        raise Failed(f"{e.code} {message}") from None
    except (OSError, ValueError) as e:
        raise Failed(type(e).__name__) from None


def ready(container):
    for _ in range(12):
        status = call("GET", container, fields="status")["status"]
        if status == "FINISHED":
            return
        if status in ("ERROR", "EXPIRED"):
            raise Failed(f"media {status}")
        time.sleep(WAIT)
    raise Failed("media not ready in time")


def create(user, job):
    extra = {k: v for k, v in job.get("params", {}).items()}
    media = job.get("media", [])
    if not media:
        return call("POST", f"{user}/threads", media_type="TEXT", **extra)["id"]
    if media[0].endswith(".mp4"):
        return call("POST", f"{user}/threads", media_type="VIDEO", video_url=media[0], **extra)["id"]
    items = [call("POST", f"{user}/threads", media_type="IMAGE", image_url=u, is_carousel_item="true")["id"] for u in media]
    for i in items:
        ready(i)
    return call("POST", f"{user}/threads", media_type="CAROUSEL", children=",".join(items), **extra)["id"]


def run(job):
    if not os.environ.get("THREADS_TOKEN", "").strip():
        raise Failed("no token saved for this account")
    me = call("GET", "me", fields="id,username")
    if me["username"].lower() != job["username"].lower():
        raise Failed("the token belongs to a different account")
    if job["mode"] != "post":
        quota = call("GET", "me/threads_publishing_limit", fields="quota_usage")
        return {"ok": True, "username": me["username"], "quota_usage": quota["data"][0]["quota_usage"]}
    text = job["params"]["text"]
    recent = call("GET", "me/threads", fields="id,text", limit=25)["data"]
    if any(p.get("text", "").strip() == text.strip() for p in recent):
        raise Failed("already posted")
    container = create(me["id"], job)
    ready(container)
    return {"ok": True, "id": call("POST", f"{me['id']}/threads_publish", creation_id=container)["id"]}


if __name__ == "__main__":
    try:
        result = run(json.load(open(sys.argv[1], encoding="utf-8")))
    except Failed as e:
        result = {"ok": False, "error": str(e)}
    print("RESULT " + json.dumps(result, ensure_ascii=False))
    raise SystemExit(0 if result["ok"] else 1)
