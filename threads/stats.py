"""Reads view counts of one Threads account. Posts and changes nothing.

Run by .github/workflows/stats.yml, whose log is public: the result is encrypted to the one-time key of the caller.
"""
import base64
import json
import os
import subprocess
import tempfile
import urllib.error
import urllib.parse
import urllib.request

BASE = "https://graph.threads.net/v1.0"
METRICS = "views,likes,replies,reposts,quotes"


def get(path, **params):
    token = os.environ.get("THREADS_TOKEN", "from-network-secret").strip()
    req = urllib.request.Request(f"{BASE}/{path}?{urllib.parse.urlencode(params)}", headers={"Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Threads {e.code}") from None
    except (OSError, ValueError) as e:
        raise RuntimeError(type(e).__name__) from None


def values(rows):
    return {r["name"]: (r.get("total_value") or r["values"][-1])["value"] for r in rows}


def collect():
    posts = []
    for m in get("me/threads", fields="id,permalink", limit=100)["data"]:
        try:
            numbers = values(get(f"{m['id']}/insights", metric=METRICS)["data"])
        except RuntimeError:
            numbers = {}
        posts.append({"media_id": m["id"], "url": m.get("permalink"), **{k: numbers.get(k) for k in METRICS.split(",")}})
    followers = values(get("me/threads_insights", metric="followers_count")["data"]).get("followers_count")
    return {"ok": True, "followers": followers, "posts": posts}


def seal(text, key):
    with tempfile.TemporaryDirectory() as tmp:
        cert = os.path.join(tmp, "key.pem")
        with open(cert, "wb") as f:
            f.write(base64.b64decode(key))
        out = subprocess.run(["openssl", "cms", "-encrypt", "-aes-256-cbc", "-binary", "-outform", "DER", cert], input=text.encode(),
                             capture_output=True, check=True).stdout
    return base64.b64encode(out).decode()


if __name__ == "__main__":
    try:
        result = collect()
    except RuntimeError as e:
        result = {"ok": False, "error": str(e)}
    print("SEALED " + seal(json.dumps(result), os.environ["REPLY_KEY"]))
