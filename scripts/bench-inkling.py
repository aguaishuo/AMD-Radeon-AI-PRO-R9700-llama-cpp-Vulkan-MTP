"""Repeat the repository's SSE and exact-depth fixtures on the Inkling llama.cpp route."""

import argparse
import base64
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import time
import uuid

import requests

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "depths", ROOT / "scripts/bench-native-depths.py"
)
depths = importlib.util.module_from_spec(spec)
spec.loader.exec_module(depths)
MODEL = "Inkling-2-Mini"


def save(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    tmp.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:30000")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--supplemental-code",
        action="store_true",
        help="Repeat only the code fixture with a 4096-token budget",
    )
    args = parser.parse_args()
    session = requests.Session()
    session.trust_env = False
    session.headers["Authorization"] = "Bearer " + os.environ["LLAMA_API_KEY"]
    options = {
        "chat_template_kwargs": {"reasoning_effort": "none"},
        "continue_final_message": "content",
        "add_generation_prompt": False,
    }

    def post(path, **kw):
        r = session.post(
            args.url + path, json={"model": MODEL, **kw}, timeout=(10, 2400)
        )
        r.raise_for_status()
        return r.json()

    def tokenize(text, special):
        return post("/tokenize", content=text, parse_special=True, add_special=special)[
            "tokens"
        ]

    def messages(nonce, text):
        return [
            {"role": "system", "content": "内部测试编号 " + nonce},
            {"role": "user", "content": text},
        ]

    def measure(msgs, budget):
        payload = dict(
            model=MODEL,
            messages=msgs + [{"role": "assistant", "content": " "}],
            temperature=0,
            max_tokens=budget,
            stream=True,
            stream_options={"include_usage": True},
            cache_prompt=False,
            stop=["<|end_message|>"],
            **options,
        )
        first = None
        chunks, reasons, done, timings, usage, finish = [], [], False, {}, None, None
        start = time.monotonic()
        with session.post(
            args.url + "/v1/chat/completions",
            json=payload,
            stream=True,
            timeout=(10, 2400),
        ) as r:
            r.raise_for_status()
            for raw in r.iter_lines(chunk_size=1024):
                if not raw.startswith(b"data:"):
                    continue
                data = raw[5:].strip()
                if data == b"[DONE]":
                    done = True
                    break
                row = json.loads(data)
                if row.get("error"):
                    raise RuntimeError(f"Backend SSE error: {row['error']}")
                if row.get("model", MODEL) != MODEL:
                    raise RuntimeError("Invalid SSE model or error")
                usage = row.get("usage") or usage
                timings = row.get("timings") or timings
                for c in row.get("choices", []):
                    delta = c.get("delta") or {}
                    answer = delta.get("content") or ""
                    reason = (
                        delta.get("reasoning_content") or delta.get("reasoning") or ""
                    )
                    if first is None and (answer or reason):
                        first = time.monotonic() - start
                    chunks.append(answer)
                    reasons.append(reason)
                    finish = c.get("finish_reason") or finish
        wall = time.monotonic() - start
        if first is None or not done or not usage:
            raise RuntimeError("Incomplete stream")
        return dict(
            ttft_s=round(first, 3),
            wall_s=round(wall, 3),
            decode_tps=round(usage["completion_tokens"] / (wall - first), 2),
            finish_reason=finish,
            usage=usage,
            max_tokens=budget,
            timings=timings,
            content="".join(chunks),
            reasoning_chars=sum(map(len, reasons)),
            stream_done=done,
            actual_model=row.get("model"),
        )

    rec = (
        json.loads(args.out.read_text())
        if args.out.exists()
        else dict(
            model=MODEL, started_at=datetime.now(timezone.utc).isoformat(), points=[]
        )
    )
    suite = "code-4096" if args.supplemental_code else "standard"
    if rec.setdefault("suite", suite) != suite:
        parser.error("Use a separate output file for each suite")
    for point in rec["points"]:
        recipe = point.get("recipe")
        if recipe and point["usage"]["prompt_tokens"] != recipe["target_input_tokens"]:
            raise ValueError(
                f"Stored trial {point['id']} missed its target. Preserve the evidence and retry with a new output file."
            )
    complete = {p["id"] for p in rec["points"]}

    def record(name, result):
        result["id"] = name
        rec["points"].append(result)
        save(args.out, rec)
        print(
            name,
            result.get("usage"),
            result.get("ttft_s"),
            result.get("decode_tps"),
            flush=True,
        )

    warmmsgs = messages(uuid.uuid4().hex, "只回复：READY")
    warm = measure(warmmsgs, 32)
    rec.setdefault("warmups", []).append(warm)
    save(args.out, rec)
    if warm["reasoning_chars"]:
        raise RuntimeError("Reasoning not disabled")
    rendered = post(
        "/apply-template",
        messages=warmmsgs + [{"role": "assistant", "content": " "}],
        **options,
    )["prompt"]
    offset = warm["usage"]["prompt_tokens"] - len(tokenize(rendered, False))
    rec["template_token_offset"] = offset
    if abs(offset) > 8:
        raise RuntimeError("token calibration mismatch")
    fixtures = json.loads(
        (ROOT / "results/2026-10-13-native-four-slots.json").read_text()
    )["prompt_fixtures"]
    if args.supplemental_code:
        for trial in (1, 2):
            tag = f"code-{trial}"
            if tag not in complete:
                record(tag, measure(messages(uuid.uuid4().hex, fixtures["code"]), 4096))
        rec["completed_at"] = datetime.now(timezone.utc).isoformat()
        save(args.out, rec)
        return
    for name, text in fixtures.items():
        for trial in (1, 2):
            tag = f"{name}-{trial}"
            if tag not in complete:
                record(tag, measure(messages(uuid.uuid4().hex, text), 1024))
    if "vision" not in complete:
        img = (ROOT / "results/2026-11-05-x99-27b-fixture.png").read_bytes()
        prompt = "按图片实际内容输出JSON字段order、amount、deposit、delivery、red_circles、blue_squares、green_triangles。"
        vis = measure(
            [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": "data:image/png;base64,"
                                + base64.b64encode(img).decode()
                            },
                        },
                    ],
                }
            ],
            512,
        )
        vis["image_sha256"] = hashlib.sha256(img).hexdigest()
        vis["prompt"] = prompt
        record("vision", vis)
    previous = json.loads((ROOT / "results/2026-11-16-x99-27b-depth.json").read_text())
    for original in previous["fixture_recipes"]:
        target = original["target_input_tokens"]
        name = f"{original['depth_kib_tokens']}k-{original['trial']}"
        if name in complete:
            continue
        recipe = original.copy()

        def count():
            msgs = messages(recipe["nonce"], depths.prompt(recipe))
            template = post(
                "/apply-template",
                messages=msgs + [{"role": "assistant", "content": " "}],
                **options,
            )["prompt"]
            return len(tokenize(template, False)) + offset

        recipe["padding_tokens"] = 0
        n = count()
        if n > target or target - n > 90:
            recipe["filler_lines"] = max(
                0, int(recipe["filler_lines"] * (target - 90) / n)
            )
        while count() > target:
            recipe["filler_lines"] -= 1
        for _ in range(6):
            n = count()
            if n == target:
                break
            recipe["padding_tokens"] += target - n
            if recipe["padding_tokens"] < 0:
                raise RuntimeError("Negative padding")
        if count() != target:
            raise RuntimeError("Could not establish exact length")
        text = depths.prompt(recipe)
        recipe["prompt_sha256"] = hashlib.sha256(text.encode()).hexdigest()
        try:
            p = measure(messages(recipe["nonce"], text), 1536)
        except (RuntimeError, requests.RequestException) as error:
            rec.setdefault("failed_trials", []).append(
                {
                    "id": name,
                    "recipe": recipe,
                    "error": str(error),
                    "time": datetime.now(timezone.utc).isoformat(),
                }
            )
            save(args.out, rec)
            raise
        p.update(
            recipe=recipe,
            original_prompt_sha256=original["prompt_sha256"],
            raw_json_valid=True,
        )
        try:
            parsed = json.loads(p["content"])
        except ValueError:
            p["raw_json_valid"] = False
            try:
                parsed = json.loads(
                    re.sub(
                        r"^\s*```(?:json)?\s*|\s*```\s*$", "", p["content"], flags=re.I
                    )
                )
            except ValueError:
                parsed = {}
        if not isinstance(parsed, dict):
            parsed = {}
        p["facts_correct"] = {
            k: parsed.get(k) == v for k, v in recipe["expected"].items()
        }
        p["summary_characters"] = len(str(parsed.get("summary", "")))
        record(name, p)
        if p["usage"]["prompt_tokens"] != target:
            raise RuntimeError("Actual usage differs from requested depth")
    rec["completed_at"] = datetime.now(timezone.utc).isoformat()
    save(args.out, rec)


if __name__ == "__main__":
    main()
