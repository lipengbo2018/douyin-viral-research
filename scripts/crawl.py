# -*- coding: utf-8 -*-
"""调用 MediaCrawler 按关键词抓抖音搜索结果，并把结果归一到一个 contents.json。

用法：
  python crawl.py --core "AI落地" --intent 教程          # 自动扩词后抓
  python crawl.py --keywords "AI落地教程,AI落地 案例"      # 直接指定词
  python crawl.py --core "AI落地" --max 10 --dry-run       # 只打印命令

产物：
  <output_root>/<日期-时间>_<核心词>/
      meta.json        本次参数
      raw/             原样落盘的 crawler 输出
      contents.json    归一后的条目列表
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
CFG = json.loads((HERE / "config.json").read_text(encoding="utf-8"))
sys.path.insert(0, str(HERE))
from kw import expand  # noqa: E402


def make_batch_dir(core: str) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    safe = re.sub(r'[\\/:*?"<>|\s]+', "_", core)[:24] or "batch"
    d = (HERE / CFG["output_root"]).resolve() / f"{stamp}_{safe}"
    for sub in ("raw", "asr", "frames"):
        (d / sub).mkdir(parents=True, exist_ok=True)
    return d


def build_cmd(keywords: list[str], batch: Path, max_notes: int, headless: bool, get_comment: bool) -> list[str]:
    c = CFG["crawl"]
    return [
        str((HERE / CFG["mediacrawler_python"]).resolve()),
        "main.py",
        "--platform", c.get("platform", "dy"),
        "--lt", "qrcode",
        "--type", "search",
        "--keywords", ",".join(keywords),
        "--start", str(c.get("start_page", 1)),
        "--crawler_max_notes_count", str(max_notes),
        "--get_comment", "yes" if get_comment else "no",
        "--get_media", "no",
        "--headless", "yes" if headless else "no",
        "--save_data_option", "json",
        "--save_data_path", str(batch / "raw"),
    ]


def run_crawler(cmd: list[str], timeout: int = 900) -> tuple[int, str]:
    root = (HERE / CFG["mediacrawler_root"]).resolve()
    t0 = time.time()
    p = subprocess.run(cmd, cwd=root, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=timeout)
    log = (p.stdout or "") + "\n" + (p.stderr or "")
    print(f"[crawl] exit={p.returncode} 用时 {time.time()-t0:.0f}s")
    tail = [ln for ln in log.splitlines() if ln.strip()][-15:]
    for ln in tail:
        print("  | " + ln[:200])
    return p.returncode, log


def collect_raw(batch: Path) -> list[dict]:
    """把 raw 目录下所有 json 里的条目拉平成 list。"""
    items, seen = [], set()
    for f in sorted((batch / "raw").rglob("*.json")):
        if f.name.startswith("_"):
            continue
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        if isinstance(data, dict):
            data = [data]
        for it in data:
            if not isinstance(it, dict):
                continue
            aid = str(it.get("aweme_id") or "")
            if not aid or aid in seen:
                continue
            seen.add(aid)
            items.append(it)
    return items


def num(v) -> int:
    try:
        return int(str(v).replace(",", "").strip() or 0)
    except Exception:
        return 0


def normalize(items: list[dict]) -> list[dict]:
    out = []
    for it in items:
        ct = it.get("create_time") or 0
        try:
            ct = int(ct)
        except Exception:
            ct = 0
        out.append({
            "aweme_id": str(it.get("aweme_id")),
            "title": (it.get("title") or it.get("desc") or "").strip(),
            "nickname": it.get("nickname") or "",
            "create_time": ct,
            "create_date": datetime.fromtimestamp(ct).strftime("%Y-%m-%d") if ct else "",
            "liked": num(it.get("liked_count")),
            "comment": num(it.get("comment_count")),
            "collect": num(it.get("collected_count")),
            "share": num(it.get("share_count")),
            "url": it.get("aweme_url") or f"https://www.douyin.com/video/{it.get('aweme_id')}",
            "video_url": it.get("video_download_url") or "",
            "cover": it.get("cover_url") or "",
            "keyword": it.get("source_keyword") or "",
        })
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--core", default="")
    ap.add_argument("--intent", default="通用")
    ap.add_argument("--limit", type=int, default=4, help="扩词上限")
    ap.add_argument("--keywords", default="", help="逗号分隔，给了就忽略 --core")
    ap.add_argument("--max", type=int, default=0, help="每词抓多少条，默认读 config")
    ap.add_argument("--headless", action="store_true")
    ap.add_argument("--get-comment", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--timeout", type=int, default=900)
    a = ap.parse_args()

    if a.keywords:
        keywords = [k.strip() for k in a.keywords.split(",") if k.strip()]
    elif a.core:
        keywords = expand(a.core, a.intent, a.limit)
    else:
        print("需要 --core 或 --keywords", file=sys.stderr)
        return 2

    core = a.core or keywords[0]
    max_notes = a.max or CFG["crawl"].get("max_notes_per_keyword", 20)
    batch = make_batch_dir(core)
    cmd = build_cmd(keywords, batch, max_notes, a.headless, a.get_comment)

    print("[crawl] 关键词：", " / ".join(keywords))
    print("[crawl] 批次目录：", batch)
    print("[crawl] 命令：", " ".join(cmd))

    meta = {
        "core": core, "keywords": keywords, "max_notes": max_notes,
        "started_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "cmd": cmd,
    }
    (batch / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    if a.dry_run:
        print("[crawl] dry-run，不执行")
        return 0

    code, log = run_crawler(cmd, a.timeout)
    (batch / "crawl.log").write_text(log, encoding="utf-8")

    raw = collect_raw(batch)
    contents = normalize(raw)
    (batch / "contents.json").write_text(json.dumps(contents, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[crawl] 抓到 {len(contents)} 条唯一视频")
    if not contents:
        print("[crawl] 空结果：多半是未登录或二维码过期，请在浏览器中完成扫码后再试", file=sys.stderr)
        return 1
    print("[crawl] 批次目录：", batch)
    print(f"BATCH_DIR={batch.resolve()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
