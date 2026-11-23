"""Validate reviewed amount-parser answers inside isolated CPU containers."""

import argparse, ast, json, re, subprocess, uuid
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("benchmark", type=Path)
parser.add_argument("output", type=Path)
parser.add_argument(
    "--image", required=True, help="Locally available image with a python entry point"
)
args = parser.parse_args()
data = json.loads(args.benchmark.read_text())
valid = [
    ("￥1,234.56", "1234.56"),
    ("¥100元", "100"),
    ("  -￥1,000.00  ", "-1000"),
    ("￥1000.50", "1000.50"),
    ("1,234", "1234"),
    ("0.50元", "0.50"),
    ("-12", "-12"),
    ("0", "0"),
    ("1,234,567.89", "1234567.89"),
]
invalid = ["", "   ", "abc", "12.3.4", "1a2", None, 123, [], {}]
assert len(valid) + len(invalid) == 18
driver = """
from decimal import Decimal
failures=[]
for x,correct in VALID:
 try:
  v=parse_amount(x)
  if not isinstance(v,Decimal) or v!=Decimal(correct): failures.append(repr(x))
 except Exception: failures.append(repr(x))
for x in INVALID:
 try: parse_amount(x)
 except ValueError: continue
 except Exception: pass
 else:
  failures.append(repr(x));continue
 failures.append(repr(x))
print('BENCH_CHECKS',repr(failures))
""".replace("VALID:", repr(valid) + ":", 1).replace("INVALID:", repr(invalid) + ":")
results = []
for p in data["points"]:
    if not p["id"].startswith("code-"):
        continue
    result = {"id": p["id"], "finish": p["finish_reason"], "passed": False}
    results.append(result)
    if p["finish_reason"] == "length":
        result["reason"] = "truncated"
        continue
    s = re.sub(r"^\s*```(?:python)?\s*|\s*```\s*$", "", p["content"], flags=re.I)
    try:
        tree = ast.parse(s)
    except SyntaxError:
        result["reason"] = "syntax"
        continue
    deps = {
        x.names[0].name.split(".")[0]
        if isinstance(x, ast.Import)
        else (x.module or "").split(".")[0]
        for x in ast.walk(tree)
        if isinstance(x, (ast.Import, ast.ImportFrom))
    }
    if not deps <= {"decimal", "re", "typing", "unicodedata", "sys", "__future__"}:
        result["reason"] = "review extra imports"
        continue
    name = "inkling-code-check-" + uuid.uuid4().hex[:10]
    try:
        r = subprocess.run(
            [
                "docker",
                "run",
                "--name",
                name,
                "--rm",
                "-i",
                "--network",
                "none",
                "--read-only",
                "--cap-drop",
                "ALL",
                "--security-opt",
                "no-new-privileges",
                "--user",
                "65534:65534",
                "--pids-limit",
                "18",
                "--memory",
                "96m",
                "--cpus",
                "0.3",
                "--entrypoint",
                "python",
                args.image,
                "-I",
                "-B",
                "-",
            ],
            input=s + "\n" + driver,
            text=True,
            capture_output=True,
            timeout=15,
        )
        result.update(
            passed=r.returncode == 0 and "BENCH_CHECKS []" in r.stdout,
            code=r.returncode,
            detail=(r.stdout + r.stderr)[-900:],
        )
    except subprocess.TimeoutExpired:
        subprocess.run(["docker", "rm", "-f", name], capture_output=True)
        result["reason"] = "timeout"
args.output.write_text(
    json.dumps(
        {"valid_inputs": valid, "invalid_inputs": invalid, "results": results},
        ensure_ascii=False,
        indent=2,
    )
)
