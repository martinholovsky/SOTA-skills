"""Chat calls to a model server you run yourself (any OpenAI-compatible endpoint, e.g. oMLX, vLLM, llama.cpp).

Configured by the environment only, so no address or key reaches the repository:
  EVALS_LOCAL_URL  e.g. http://127.0.0.1:8000   (plain http is refused outside a private network)
  EVALS_LOCAL_KEY  the server's API key, if it has one
It never reads OPENROUTER_API_KEY, so a wrong URL cannot leak the paid key.
"""
import ipaddress
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import _http
import _rawlog

_LOCK = threading.Lock()


def base_url():
    u = os.environ.get("EVALS_LOCAL_URL", "").rstrip("/")
    if not u:
        sys.exit("EVALS_LOCAL_URL is not set (see evals/_local.py)")
    p = urllib.parse.urlsplit(u)
    if p.scheme == "https":
        return u
    host = p.hostname or ""
    try:
        private = ipaddress.ip_address(host).is_private
    except ValueError:
        private = host == "localhost"
    if p.scheme != "http" or not private:
        sys.exit("EVALS_LOCAL_URL must be https, or http to localhost or a private IP address: "
                 "the key and prompts would travel in clear text")
    return u


def chat(runner, model, prompt, max_tokens, temp, template_kwargs=None, timeout=1800, tries=3):
    """One answer as {text, finish, usage, secs}. Empty text is retried, then raised."""
    body = {"model": model, "messages": [{"role": "user", "content": prompt}],
            "temperature": temp, "max_tokens": max_tokens}
    if template_kwargs:
        body["chat_template_kwargs"] = template_kwargs
    headers = {"Content-Type": "application/json"}
    if os.environ.get("EVALS_LOCAL_KEY"):
        headers["Authorization"] = "Bearer " + os.environ["EVALS_LOCAL_KEY"]
    url, last = base_url() + "/v1/chat/completions", None
    for attempt in range(tries):
        t0 = time.time()
        try:
            req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers)
            with _http.urlopen(req, timeout=timeout) as r:
                d = json.load(r)
            with _LOCK:
                _rawlog.record(runner, req, d)
            c = d["choices"][0]
            if (c["message"].get("content") or "").strip():
                return {"text": c["message"]["content"], "finish": c.get("finish_reason"),
                        "usage": d.get("usage"), "secs": round(time.time() - t0, 1)}
            last = f"empty content (finish {c.get('finish_reason')})"
        except (urllib.error.URLError, OSError, ValueError, KeyError) as e:
            last = repr(e)
        time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"{model}: no answer after {tries} tries: {last}")
