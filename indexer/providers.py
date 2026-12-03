"""One entry point for every AI model: describe_frames(job, images, prompt, schema).

Which provider runs is set in config/providers.yaml. Adding or switching a model
means editing that file (and, for a brand-new vendor, one small function here).
API keys come from .env (never committed).
"""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path

from dotenv import load_dotenv

from .config import REPO, load_yaml

load_dotenv(REPO / ".env")
PROVIDERS = load_yaml("providers.yaml")

CLOUD = {"anthropic", "openai", "google", "xai"}

# OpenAI, Grok (xAI) and Gemini all accept OpenAI-style chat requests.
OPENAI_COMPATIBLE = {
    "openai": (None, "OPENAI_API_KEY"),
    "xai": ("https://api.x.ai/v1", "XAI_API_KEY"),
    "google": ("https://generativelanguage.googleapis.com/v1beta/openai/", "GOOGLE_API_KEY"),
}


class ProviderUnavailable(Exception):
    """The configured provider cannot run here (no key, not installed, not built yet)."""


def provider_for(job: str, private: bool) -> str:
    cfg = PROVIDERS[job]
    return cfg.get("local", "local") if private else cfg["default"]


def is_cloud(name: str) -> bool:
    return name in CLOUD


USAGE_LOG = REPO / "db" / "usage.csv"


def _log_usage(job: str, model: str, n_images: int, usage) -> None:
    """One line per model call: which step (the indexer module that asked), tokens in/out, cache.
    `python -m indexer.usage` totals it. Never fails the call."""
    try:
        import csv
        import inspect
        from datetime import datetime
        step = next((Path(f.filename).stem for f in inspect.stack()[2:]
                     if "indexer" in f.filename and Path(f.filename).stem not in ("providers", "__main__")), "?")
        new = not USAGE_LOG.exists()
        with USAGE_LOG.open("a", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            if new:
                w.writerow(["time", "step", "job", "model", "images", "input", "output", "cache_read", "cache_write"])
            w.writerow([datetime.now().isoformat(timespec="seconds"), step, job, model, n_images,
                        getattr(usage, "input_tokens", 0), getattr(usage, "output_tokens", 0),
                        getattr(usage, "cache_read_input_tokens", 0) or 0,
                        getattr(usage, "cache_creation_input_tokens", 0) or 0])
    except Exception:  # noqa: BLE001 - logging must never break a model call
        pass


def _b64(path: str) -> str:
    return base64.standard_b64encode(Path(path).read_bytes()).decode("ascii")


CACHE_MIN_CHARS = 3000  # ~750 tokens; below the cache minimum caching does nothing


def _anthropic_params(job: str, images: list[str], prompt: str, system: str, schema: dict,
                      fix: str = "") -> dict:
    """Request body. A long text prompt is marked cacheable, so a fix-up retry (same prompt + a short
    `fix` note after it) re-reads it at ~5% of the price instead of paying for it again."""
    cfg = PROVIDERS[job]
    content = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                            "data": _b64(p)}} for p in images]
    block = {"type": "text", "text": prompt}
    if not images and len(system) + len(prompt) >= CACHE_MIN_CHARS:
        block["cache_control"] = {"type": "ephemeral"}
    content.append(block)
    if fix:
        content.append({"type": "text", "text": fix})
    return dict(
        model=cfg["models"]["anthropic"],
        max_tokens=cfg.get("max_tokens", 4000),
        system=system,
        messages=[{"role": "user", "content": content}],
        output_config={"effort": cfg.get("effort", "low"),
                       "format": {"type": "json_schema", "schema": schema}},
    )


def _anthropic(job: str, images: list[str], prompt: str, system: str, schema: dict,
               fix: str = "") -> dict:
    import anthropic
    if not os.getenv("ANTHROPIC_API_KEY"):
        raise ProviderUnavailable("ANTHROPIC_API_KEY missing from .env")
    cfg = PROVIDERS[job]
    client = anthropic.Anthropic()
    kwargs = _anthropic_params(job, images, prompt, system, schema, fix)
    if cfg.get("refusal_fallback", True):
        # if the model declines, the API retries on a fallback model in the same call
        resp = client.beta.messages.create(betas=["server-side-fallback-2026-07-01"],
                                           fallbacks="default", **kwargs)
    else:
        resp = client.messages.create(**kwargs)
    _log_usage(job, kwargs["model"], len(images), resp.usage)
    if resp.stop_reason == "refusal":
        raise RuntimeError(f"model declined: {getattr(resp, 'stop_details', None)}")
    text = next(b.text for b in resp.content if b.type == "text")
    return json.loads(text)


def _openai_compatible(name: str, job: str, images: list[str], prompt: str, system: str,
                       schema: dict, fix: str = "") -> dict:
    try:
        from openai import OpenAI
    except ImportError:
        raise ProviderUnavailable(f"{name} needs the 'openai' package: "
                                  r".venv\Scripts\python -m pip install openai")
    base_url, key_env = OPENAI_COMPATIBLE[name]
    if not os.getenv(key_env):
        raise ProviderUnavailable(f"{key_env} missing from .env")
    client = OpenAI(api_key=os.getenv(key_env), base_url=base_url)
    content = [{"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{_b64(p)}"}}
               for p in images]
    content.append({"type": "text", "text": prompt + (chr(10) * 2 + fix if fix else "")})
    resp = client.chat.completions.create(
        model=PROVIDERS[job]["models"][name],
        messages=[{"role": "system", "content": system}, {"role": "user", "content": content}],
        response_format={"type": "json_schema",
                         "json_schema": {"name": job, "schema": schema, "strict": True}},
    )
    return json.loads(resp.choices[0].message.content)


def describe_frames(name: str, job: str, images: list[str], prompt: str, system: str,
                    schema: dict, fix: str = "") -> dict:
    """`fix`: for a retry, the note about what to correct. Sent after the unchanged prompt (cheap)."""
    if name == "anthropic":
        return _anthropic(job, images, prompt, system, schema, fix)
    if name in OPENAI_COMPATIBLE:
        return _openai_compatible(name, job, images, prompt, system, schema, fix)
    raise ProviderUnavailable(f"provider '{name}' is not set up yet (local models come later)")


BATCH_PENDING = REPO / "db" / "batch_pending.json"


def batch_describe(job: str, requests: dict[str, tuple[list[str], str]], system: str, schema: dict,
                   on_result, chunk: int = 200, poll: int = 60) -> None:
    """Anthropic Message Batches: same requests at half price, answered within minutes to (rarely)
    24 h. `requests` = {custom_id: (images, prompt)}. `on_result(custom_id, dict | Exception)` is called
    per answer. Batch ids are kept in db/batch_pending.json until collected, so an interrupted run
    picks them up next time (`resume_batches`). Anthropic only."""
    import anthropic
    if not os.getenv("ANTHROPIC_API_KEY"):
        raise ProviderUnavailable("ANTHROPIC_API_KEY missing from .env")
    client = anthropic.Anthropic()
    ids = list(requests)
    for i in range(0, len(ids), chunk):  # chunks keep each batch well under the 256 MB limit
        reqs = [{"custom_id": cid, "params": _anthropic_params(job, *requests[cid], system, schema)}
                for cid in ids[i:i + chunk]]
        b = client.messages.batches.create(requests=reqs)
        pend = json.loads(BATCH_PENDING.read_text()) if BATCH_PENDING.exists() else []
        BATCH_PENDING.write_text(json.dumps(pend + [{"id": b.id, "job": job}]))
        print(f"  batch {b.id}: {len(reqs)} requests sent (half price; waiting for answers)")
    resume_batches(on_result, poll)


def resume_batches(on_result, poll: int = 60) -> int:
    """Wait for and collect every pending batch. Returns how many answers came back."""
    import time
    import anthropic
    if not BATCH_PENDING.exists():
        return 0
    client = anthropic.Anthropic()
    n = 0
    for entry in json.loads(BATCH_PENDING.read_text()):
        while True:
            b = client.messages.batches.retrieve(entry["id"])
            if b.processing_status == "ended":
                break
            c = b.request_counts
            print(f"  batch {b.id}: {c.processing} still processing, {c.succeeded} done", flush=True)
            time.sleep(poll)
        for r in client.messages.batches.results(entry["id"]):
            if r.result.type == "succeeded":
                msg = r.result.message
                _log_usage(entry["job"] + ":batch", msg.model, 0, msg.usage)
                try:
                    if msg.stop_reason == "refusal":
                        raise RuntimeError("model declined")
                    on_result(r.custom_id, json.loads(next(x.text for x in msg.content if x.type == "text")))
                except Exception as e:  # noqa: BLE001
                    on_result(r.custom_id, e)
            else:
                on_result(r.custom_id, RuntimeError(f"batch request {r.result.type}"))
            n += 1
        rest = [e for e in json.loads(BATCH_PENDING.read_text()) if e["id"] != entry["id"]]
        BATCH_PENDING.write_text(json.dumps(rest)) if rest else BATCH_PENDING.unlink()
    return n
