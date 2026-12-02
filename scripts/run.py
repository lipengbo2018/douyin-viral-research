# -*- coding: utf-8 -*-
"""一键跑完整条链路：关键词 → 抓取 → 排序 → 转写 → 拆解。

  python run.py --core "AI落地" --intent 教程 --top 5
  python run.py --keywords "AI落地教程,AI落地 真实案例" --top 5

任一步失败会停下并说明卡在哪。产物在 output_root/<批次>/。
"""
import argparse
import os
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PY = json.loads((HERE / "config.json").read_text(encoding="utf-8"))["python"]


def step(name: str, args: list[str]) -> int:
    print(f"\n===== {name} =====")
    cmd = [PY, str(HERE / args[0])] + args[1:]
    p = subprocess.run(cmd, cwd=str(HERE))
    return p.returncode


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--core", default="")
    ap.add_argument("--keywords", default="")
    ap.add_argument("--intent", default="通用")
    ap.add_argument("--limit", type=int, default=4)
    ap.add_argument("--max", type=int, default=0)
    ap.add_argument("--top", type=int, default=5)
    ap.add_argument("--min-like", type=int, default=1000)
    ap.add_argument("--skip-crawl", action="store_true")
    ap.add_argument("--batch", default="", help="配合 --skip-crawl 用已有批次")
    a = ap.parse_args()

    if a.skip_crawl:
        if not a.batch:
            print("--skip-crawl 需要 --batch", file=sys.stderr)
            return 2
        batch = str(Path(a.batch).resolve())
    else:
        args = ["crawl.py"]
        args += ["--keywords", a.keywords] if a.keywords else ["--core", a.core, "--intent", a.intent, "--limit", str(a.limit)]
        if a.max:
            args += ["--max", str(a.max)]
        result = subprocess.run([PY, str(HERE / args[0]), *args[1:]], cwd=str(HERE),
                                capture_output=True, encoding="utf-8", errors="replace",
                                env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        print(result.stdout, end="")
        if result.stderr:
            print(result.stderr, file=sys.stderr, end="")
        paths = [line.removeprefix("BATCH_DIR=") for line in result.stdout.splitlines()
                 if line.startswith("BATCH_DIR=")]
        if result.returncode or len(paths) != 1:
            return 1
        batch = paths[0]

    if step("2/4 排序", ["rank.py", "--batch", batch, "--min-like", str(a.min_like)]) != 0:
        return 1
    if step("3/4 转写", ["transcribe.py", "--batch", batch, "--top", str(a.top)]) != 0:
        print("转写没有产出（可能视频地址失效），排序榜单仍然可用。", file=sys.stderr)
    if step("4/4 拆解", ["analyze.py", "--batch", batch]) != 0:
        return 1

    print(f"\n完成。批次目录：{batch}")
    for f in ("ranking.md", "拆解.md", "analysis.json"):
        p = Path(batch) / f
        if p.exists():
            print(f"  - {p}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
