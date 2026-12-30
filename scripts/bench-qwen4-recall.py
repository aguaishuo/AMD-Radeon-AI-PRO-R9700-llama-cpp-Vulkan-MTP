"""Single-request three-marker recall probe. Use a verified local test server."""
import argparse
import importlib.util
import json
import os
import random
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

spec = importlib.util.spec_from_file_location(
    "bench", Path(__file__).with_name("bench-qwen4-multimodal.py"))
bench = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bench)


def make_probe(n):
    rng = random.Random(n)
    marks = ["".join(rng.choices("ABCDEFGHJKLMNPQRSTUVWXYZ", k=6)) for _ in range(3)]

    def fill():
        words = [" book", " desk", " wall", " door", " room", " lamp", " tile", " window"]
        return "".join(rng.choices(words, k=n // 2))

    prompt = ("开头校验码=" + marks[0] + fill() + "\n中间校验码=" + marks[1] + fill()
              + "\n结尾校验码=" + marks[2]
              + "\n只按开头、中间、结尾顺序用英文逗号连接三个校验码。不要解释。")
    return prompt, ",".join(marks)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--tier", choices=["8k", "32k", "64k", "120k"], required=True)
    args = parser.parse_args()
    base = args.base_url.rstrip("/")
    url = urlsplit(base)
    if (url.hostname not in {"127.0.0.1", "::1"} or url.scheme not in {"http", "https"}
            or url.path != "/v1" or url.username or url.query or url.fragment):
        parser.error("Use a loopback /v1 endpoint")
    n = {"8k": 8100, "32k": 32660, "64k": 65430, "120k": 122780}[args.tier]
    prompt, expected = make_probe(n)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    key = os.getenv("QWEN_BENCH_API_KEY", "")
    with bench.make_request(opener, base, "/models", key, timeout=30) as res:
        if args.model not in {x["id"] for x in json.load(res)["data"]}:
            parser.error("Model ID missing from catalog")
    sample = bench.measure(opener, base, key, args.model, prompt, None, 64, 1200, "template")
    sample.update(expected=expected, correct=sample["content"].strip() == expected, seed=n)
    print(json.dumps(sample, ensure_ascii=False))


if __name__ == "__main__":
    main()
