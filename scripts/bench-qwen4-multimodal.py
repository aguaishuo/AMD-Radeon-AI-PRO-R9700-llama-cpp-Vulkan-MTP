#!/usr/bin/env python3
"""Cross-host Qwen4 text/image benchmark; stdlib only, no service changes.

Run on the host with a known test endpoint. The script never downloads models,
stops production services, executes generated code or includes API keys/endpoints
in the result. Use a new --out path for each configuration.
"""
import argparse
import base64
import hashlib
import json
import os
import platform
import statistics
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "results/2026-11-05-x99-27b-fixture.png"
FIXTURE_SHA256 = "b88c7e85b8074148dbe24cda128a9ae52abe5c519ed1e10726e5082733357955"
EXPECTED = {"order": "YOJO-20261012", "amount": 180000, "deposit": 60000,
            "delivery": "2026-11-18", "red_circles": 3, "blue_squares": 2,
            "green_triangles": 1}
TEXT = ("请以中文写一份约800字的说明，主题是如何把家庭厨房规划得便于清洁、"
        "拿取和多人协作。分六段，每段给出具体可执行的建议和理由，不要列未经验证的具体商品参数。")
OCR = ("只根据这张合成测试图，返回严格JSON对象（无Markdown），键名:"
       "order, amount, deposit, delivery, red_circles, blue_squares, green_triangles。"
       "金额和数量用整数，日期用YYYY-MM-DD。不要猜测图中没有的内容。")
VISION = ("先逐一读出图片中可见的订单号、金额、日期和图形计数，再用中文约500字说明"
          "如何核验此类订单图像记录、防止OCR数字识别错误，以及哪些字段需要人工复核。"
          "不得补造图像中的信息。")


def utcnow():
    return datetime.now(timezone.utc).isoformat()


def make_request(opener, base, path, key, payload=None, timeout=60):
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = "Bearer " + key
    req = urllib.request.Request(base + path,
        data=None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers=headers)
    return opener.open(req, timeout=timeout)


def measure(opener, base, key, model, prompt, image, limit, timeout, thinking_control):
    message = prompt if image is None else [
        {"type":"text","text":prompt},
        {"type":"image_url","image_url":{"url":"data:image/png;base64,"+image}},
    ]
    payload = {"model":model, "messages":[
        {"role":"system","content":"Independent benchmark run: "+uuid.uuid4().hex},
        {"role":"user","content":message}],
        "max_tokens":limit, "temperature":0, "stream":True,
        "stream_options":{"include_usage":True}}
    if thinking_control == "template":
        payload["chat_template_kwargs"] = {"enable_thinking":False}
    start = time.monotonic()
    first = None
    actual = None
    usage = None
    finish = None
    timings = None
    content, reasoning = [], []
    done = False
    with make_request(opener, base, "/chat/completions", key, payload, timeout) as res:
        for line in res:
            if not line.startswith(b"data:"):
                continue
            raw = line[5:].strip()
            if not raw:
                continue
            if raw == b"[DONE]":
                done = True
                break
            event = json.loads(raw)
            if "error" in event:
                raise RuntimeError("server returned an SSE error")
            actual = event.get("model") or actual
            usage = event.get("usage") or usage
            timings = event.get("timings") or timings
            for choice in event.get("choices", []):
                delta = choice.get("delta") or {}
                text = delta.get("content") or ""
                reason = delta.get("reasoning_content") or delta.get("reasoning") or ""
                if first is None and (text or reason):
                    first = time.monotonic() - start
                content.append(text)
                reasoning.append(reason)
                finish = choice.get("finish_reason") or finish
    wall = time.monotonic() - start
    if actual != model:
        raise RuntimeError("response model missing or differs from requested canonical ID")
    if first is None or not (done or finish):
        raise RuntimeError("incomplete SSE stream or no generated content")
    usage = usage or {}
    n = usage.get("completion_tokens")
    p = usage.get("prompt_tokens")
    valid_count = type(n) is int and n > 0
    # Client estimates, not engine PP/TG; the first token's time and stream
    # overhead are handled consistently with the existing native SSE runner.
    decode = n / max(wall - first, .001) if valid_count else None
    return {"status":"ok", "actual_model":actual, "ttft_s":round(first,3),
            "wall_s":round(wall,3), "prompt_tokens":p,
            "completion_tokens":n, "decode_tps_client":round(decode,2) if decode else None,
            "end_to_end_tps":round(n/wall,2) if valid_count else None,
            "speed_sample_sufficient":bool(valid_count and n >= 256),
            "finish_reason":finish, "stream_done":done,
            "reasoning_present":any(reasoning), "usage_available":valid_count,
            "engine_timings":timings, "content":"".join(content)}


def check_ocr(text):
    try:
        obj = json.loads(text)
    except (ValueError, TypeError):
        obj = None
    obj = obj if isinstance(obj, dict) else {}
    matches = {k: type(obj.get(k)) is type(v) and obj.get(k) == v for k,v in EXPECTED.items()}
    return {"strict_json":set(obj)==set(EXPECTED), "matching_fields":matches,
            "score":sum(matches.values()), "total":len(EXPECTED),
            "all_fields_correct":all(matches.values()) and set(obj)==set(EXPECTED)}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--base-url", required=True, help="OpenAI-compatible URL ending in /v1")
    p.add_argument("--model", required=True, help="Exact model ID advertised by /v1/models")
    p.add_argument("--host", required=True, choices=["x99-r9700","m1-max"])
    p.add_argument("--backend", required=True, help="Engine and version")
    p.add_argument("--quant", required=True, help="Exact quantization label")
    p.add_argument("--revision", default="unknown", help="Model revision/hash, never a secret")
    p.add_argument("--settings", default="unknown", help="MTP/DFlash, context, offload, driver; no secrets")
    p.add_argument("--runs", type=int, default=3)
    p.add_argument("--timeout", type=float, default=600)
    p.add_argument("--max-tokens", type=int, default=1024)
    p.add_argument("--thinking-control", choices=["template","server"], default="template",
                   help="server: omit chat_template_kwargs; set thinking off in server separately")
    p.add_argument("--case", choices=["all","text","image-ocr","image-long"], default="all")
    p.add_argument("--fixture", type=Path, default=FIXTURE)
    p.add_argument("--out", required=True, type=Path)
    args = p.parse_args()
    if args.runs < 1 or args.timeout <= 0 or args.max_tokens < 1:
        p.error("runs, timeout and token budget must be positive")
    base = args.base_url.rstrip("/")
    if not base.endswith("/v1"):
        p.error("base URL must end in /v1")
    fixture_bytes = args.fixture.read_bytes() if args.case != "text" else None
    if fixture_bytes is not None and hashlib.sha256(fixture_bytes).hexdigest() != FIXTURE_SHA256:
        p.error("fixture hash mismatch; use the original synthetic PNG")
    image = base64.b64encode(fixture_bytes).decode("ascii") if fixture_bytes is not None else None
    key = os.environ.get("QWEN_BENCH_API_KEY", "")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    cases = [("text",TEXT,None),("image-ocr",OCR,image),("image-long",VISION,image)]
    cases = [x for x in cases if args.case=="all" or x[0]==args.case]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    record = {"schema_version":1,"started_at_utc":utcnow(),"host":args.host,
              "platform":platform.system()+" "+platform.release()+" "+platform.machine(),
              "model":args.model,"backend":args.backend,"quant":args.quant,
              "revision":args.revision,"settings":args.settings,"runs":args.runs,
              "thinking_control":args.thinking_control,"temperature":0,
              "max_tokens":args.max_tokens,"fixture_sha256":FIXTURE_SHA256 if image else None,
              "method":"client SSE; distinct nonce; warmup excluded; no model code execution",
              "status":"started","samples":[],"summary":{}}
    os.umask(0o077)
    # Exclusive create: old evidence cannot be overwritten by a new run.
    with args.out.open("x", encoding="utf-8") as out:
        def persist():
            out.seek(0)
            json.dump(record,out,ensure_ascii=False,indent=2)
            out.truncate()
            out.flush()
        def safe_measure(name,prompt,img,trial,limit):
            try:
                sample=measure(opener,base,key,args.model,prompt,img,limit,args.timeout,args.thinking_control)
            except urllib.error.HTTPError as e:
                sample={"status":"error","error":"HTTP "+str(e.code)}
            except Exception as e:
                sample={"status":"error","error":type(e).__name__}
            sample.update(case=name,trial=trial)
            if name=="image-ocr" and sample["status"]=="ok":
                sample["ocr_validation"]=check_ocr(sample["content"])
            return sample
        persist()
        try:
            with make_request(opener,base,"/models",key,timeout=30) as res:
                ids={x["id"] for x in json.load(res)["data"]}
            if args.model not in ids:
                raise RuntimeError("model not in advertised catalog")
        except Exception as e:
            record.update(status="blocked",catalog_error=type(e).__name__)
            persist()
            raise SystemExit("Model catalog unavailable or exact model ID not advertised")
        record["warmup"]=safe_measure("warmup","只回复READY",None,0,16)
        if record["warmup"]["status"]!="ok":
            record["status"]="blocked"
            persist()
            raise SystemExit("Warmup failed; see result")
        for name,prompt,img in cases:
            for i in range(1,args.runs+1):
                sample=safe_measure(name,prompt,img,i,args.max_tokens)
                record["samples"].append(sample)
                persist()
                print(json.dumps({k:v for k,v in sample.items() if k!="content"},ensure_ascii=False),flush=True)
        for name,_,_ in cases:
            all_samples=[s for s in record["samples"] if s["case"]==name]
            ok=[s for s in all_samples if s["status"]=="ok"]
            comparable=[s for s in ok if s["speed_sample_sufficient"] and not s["reasoning_present"]]
            summary={"ok":len(ok),"attempted":len(all_samples),"comparable_decode_samples":len(comparable)}
            for metric in ("ttft_s","wall_s"):
                summary["median_"+metric]=statistics.median(s[metric] for s in ok) if ok else None
            summary["median_decode_tps_client"]=statistics.median(s["decode_tps_client"] for s in comparable) if comparable else None
            if name=="image-ocr":
                summary["all_fields_correct"]=sum(s["ocr_validation"]["all_fields_correct"] for s in ok)
            record["summary"][name]=summary
        record["status"]="finished" if all(s["status"]=="ok" for s in record["samples"]) else "finished_with_errors"
        record["finished_at_utc"]=utcnow()
        persist()

if __name__ == "__main__":
    main()
