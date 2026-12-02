# -*- coding: utf-8 -*-
"""对 contents.json 排序，挑出真正「爆」的那批。

为什么不用绝对点赞排：不同关键词的池子热度差几个数量级，直接排会把
一个冷词里的 3 万赞顶到热词 80 万赞前面。所以：
  1. 热力分（加权互动）先按「同一关键词内」做分位归一 → 0~1
  2. 再加三个内容质量信号：评论率、收藏率、新鲜度
  3. 跨词合并后再排总榜

用法：
  python rank.py --batch <批次目录>
  python rank.py --batch <批次目录> --top 15 --min-like 3000
"""
import argparse
import json
import math
import re
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
CFG = json.loads((HERE / "config.json").read_text(encoding="utf-8"))
RCFG = CFG["rank"]


def pct_rank(values: list[float]) -> list[float]:
    """值 → 0~1 分位（同值取平均位次）。"""
    n = len(values)
    if n == 0:
        return []
    if n == 1:
        return [1.0]
    order = sorted(range(n), key=lambda i: values[i])
    ranks = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and values[order[j + 1]] == values[order[i]]:
            j += 1
        avg = (i + j) / 2 / (n - 1)
        for k in range(i, j + 1):
            ranks[order[k]] = avg
        i = j + 1
    return ranks


def norm_title(t: str) -> str:
    return re.sub(r"[\s#@,.!?，。！？、：:；;~\-—…·\"'（）()\[\]【】]+", "", t or "").lower()


def heat(item: dict) -> float:
    return (item["liked"] * RCFG["weight_like"]
            + item["comment"] * RCFG["weight_comment"]
            + item["collect"] * RCFG["weight_collect"]
            + item["share"] * RCFG["weight_share"])


def ratio(a: int, b: int) -> float:
    return round(a / b, 4) if b else 0.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--batch", required=True)
    ap.add_argument("--top", type=int, default=0, help="只输出前 N，默认全部")
    ap.add_argument("--min-like", type=int, default=1000)
    ap.add_argument("--per-keyword", type=int, default=0, help="每个关键词最多保留 N 条（0=不限）")
    a = ap.parse_args()

    batch = Path(a.batch)
    src = batch / "contents.json"
    if not src.exists():
        print("找不到 contents.json，先跑 crawl.py", file=sys.stderr)
        return 2
    items = json.loads(src.read_text(encoding="utf-8"))
    if not items:
        print("contents.json 为空", file=sys.stderr)
        return 1

    now = datetime.now().timestamp()
    # 1) 硬过滤
    kept = [it for it in items if it["liked"] >= a.min_like]
    dropped_lowlike = len(items) - len(kept)

    # 2) 标题去重（保留互动更高的那条）
    by_title: dict[str, dict] = {}
    for it in kept:
        k = norm_title(it["title"])[:60]
        if not k:
            continue
        if k not in by_title or heat(it) > heat(by_title[k]):
            by_title[k] = it
    deduped = list(by_title.values())
    dropped_dup = len(kept) - len(deduped)

    # 3) 分组分位归一
    groups: dict[str, list[int]] = {}
    for i, it in enumerate(deduped):
        groups.setdefault(it["keyword"] or "_", []).append(i)

    heat_pct = [0.0] * len(deduped)
    cmt_pct = [0.0] * len(deduped)
    col_pct = [0.0] * len(deduped)
    for kw, idxs in groups.items():
        hs = [heat(deduped[i]) for i in idxs]
        cs = [ratio(deduped[i]["comment"], deduped[i]["liked"]) for i in idxs]
        ls = [ratio(deduped[i]["collect"], deduped[i]["liked"]) for i in idxs]
        for i, v in zip(idxs, pct_rank(hs)):
            heat_pct[i] = v
        for i, v in zip(idxs, pct_rank(cs)):
            cmt_pct[i] = v
        for i, v in zip(idxs, pct_rank(ls)):
            col_pct[i] = v

    # 4) 合计得分
    for i, it in enumerate(deduped):
        if not it.get("create_date") and it.get("create_time"):
            it["create_date"] = datetime.fromtimestamp(it["create_time"]).strftime("%Y-%m-%d")
        it.setdefault("create_date", "")
        days = (now - it["create_time"]) / 86400 if it["create_time"] else 999
        fresh = 1.0 if days <= RCFG["fresh_days"] else math.exp(-(days - RCFG["fresh_days"]) / 90)
        it["heat"] = int(heat(it))
        it["comment_ratio"] = ratio(it["comment"], it["liked"])
        it["collect_ratio"] = ratio(it["collect"], it["liked"])
        it["share_ratio"] = ratio(it["share"], it["liked"])
        it["days_old"] = round(days, 1) if days < 999 else None
        it["fresh"] = round(fresh, 3)
        it["score"] = round(0.60 * heat_pct[i] + 0.15 * cmt_pct[i] + 0.10 * col_pct[i] + 0.15 * fresh, 4)

    deduped.sort(key=lambda x: -x["score"])

    if a.per_keyword:
        cnt: dict[str, int] = {}
        cut = []
        for it in deduped:
            k = it["keyword"] or "_"
            if cnt.get(k, 0) >= a.per_keyword:
                continue
            cnt[k] = cnt.get(k, 0) + 1
            cut.append(it)
        deduped = cut

    top = deduped[: a.top] if a.top else deduped

    out = {
        "batch": str(batch),
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "stats": {
            "total": len(items), "kept": len(deduped),
            "dropped_low_like": dropped_lowlike, "dropped_duplicate": dropped_dup,
            "keywords": {k: len(v) for k, v in groups.items()},
        },
        "items": top,
    }
    (batch / "ranking.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")

    # 5) 可读榜单
    lines = [f"# 爆款榜单  {len(top)} 条", "",
             f"批次：{batch.name}｜关键词：{' / '.join(groups.keys())}",
             f"原始 {len(items)} 条 → 去低赞 {dropped_lowlike} → 去重 {dropped_dup} → 保留 {len(deduped)}", "",
             "| # | 分数 | 点赞 | 评论 | 收藏 | 分享 | 评论率 | 收藏率 | 发布 | 标题 |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for i, it in enumerate(top, 1):
        t = it["title"].replace("|", "/").replace("\n", " ")[:38]
        lines.append(f"| {i} | {it['score']:.3f} | {it['liked']} | {it['comment']} | {it['collect']} | "
                     f"{it['share']} | {it['comment_ratio']:.1%} | {it['collect_ratio']:.1%} | "
                     f"{it['create_date']} | [{t}]({it['url']}) |")
    (batch / "ranking.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"[rank] {len(items)} → {len(deduped)} → 输出 {len(top)} 条")
    print(f"[rank] 榜单：{batch/'ranking.md'}")
    for i, it in enumerate(top[:8], 1):
        print(f"  {i}. {it['score']:.3f}  {it['liked']:>7}赞 {it['comment_ratio']:.1%}评  {it['title'][:34]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
