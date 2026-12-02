# -*- coding: utf-8 -*-
"""把转写稿拆成可复用的结构：钩子句 / 语速 / 段落 / 结尾动作 / 话题标签。

不做「内容好坏」判断——那要人看。这里只抽可量化、可复刻的部分。

用法：
  python analyze.py --batch <批次目录>
"""
import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CFG = json.loads((HERE / "config.json").read_text(encoding="utf-8"))

HOOK_PATTERNS = [
    ("疑问", r"[？?]|为什么|怎么|是不是|有没有|难道"),
    ("数字", r"\d"),
    ("冲突", r"但是|其实|真相|错了|别再|千万别|劝你|不是.*而是|反而"),
    ("身份", r"我(是|做了|见过)|作为|从业|干了\s*\d+\s*年"),
    ("结果前置", r"我(赚|省|多|少|涨|跌)了|三天|一个月|从.*到"),
]
CTA_WORDS = ["关注", "点赞", "收藏", "评论区", "评论", "私信", "主页", "链接", "领取", "扣1", "留言", "转发"]


def split_paragraphs(segments: list[dict], gap: float = 0.55) -> list[dict]:
    paras, cur = [], []
    for s in segments:
        if cur and s["start"] - cur[-1]["end"] >= gap:
            paras.append(cur)
            cur = []
        cur.append(s)
    if cur:
        paras.append(cur)
    out = []
    for p in paras:
        txt = "".join(x["text"] for x in p).strip()
        if not txt:
            continue
        out.append({
            "start": p[0]["start"], "end": p[-1]["end"],
            "seconds": round(p[-1]["end"] - p[0]["start"], 1),
            "chars": len(txt), "text": txt,
        })
    # 抖音口播几乎没有停顿，静音切不出段落时退回按句号切（只切文本，不做时间对齐）
    if len(out) == 1 and out[0]["chars"] > 70:
        full = out[0]
        sents = [s for s in re.split(r"(?<=[。！？!?])", full["text"]) if s.strip()]
        if len(sents) < 2:
            # whisper 中文输出常常没有标点，最后按字数硬切，时间戳按字数比例摊
            step = 70
            sents = [full["text"][i:i + step] for i in range(0, len(full["text"]), step)]
        if len(sents) >= 2:
            total = sum(len(s) for s in sents)
            acc, rebuilt = 0, []
            for s in sents:
                span = full["seconds"] * len(s) / total if total else 0
                rebuilt.append({
                    "start": round(full["start"] + acc, 1),
                    "end": round(full["start"] + acc + span, 1),
                    "seconds": round(span, 1), "chars": len(s), "text": s.strip(),
                })
                acc += span
            return rebuilt
    return out


def classify_hook(hook: str) -> list[str]:
    return [name for name, pat in HOOK_PATTERNS if re.search(pat, hook)]


def analyze(asr: dict, title: str) -> dict:
    segs = asr.get("segments") or []
    text = asr.get("text") or ""
    dur = asr.get("duration") or 0
    # 钩子：前 3 秒；不足则取前两句
    hook_segs = [s for s in segs if s["start"] < 3.0] or segs[:2]
    hook = "".join(s["text"] for s in hook_segs).strip()
    paras = split_paragraphs(segs)
    speed = round(len(text) / dur, 2) if dur else 0
    tail = text[-int(len(text) * 0.2):] if len(text) > 20 else text
    cta = [w for w in CTA_WORDS if w in tail]
    tags = re.findall(r"#([^\s#]{1,20})", title or "")
    return {
        "duration": dur,
        "chars": len(text),
        "speed_cps": speed,
        "hook": hook,
        "hook_types": classify_hook(hook),
        "paragraphs": paras,
        "para_count": len(paras),
        "cta": cta,
        "tags": tags,
        "text": text,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--batch", required=True)
    a = ap.parse_args()
    batch = Path(a.batch)
    asr_dir = batch / "asr"
    files = sorted(asr_dir.glob("*.json"))
    if not files:
        print("asr 目录为空，先跑 transcribe.py", file=sys.stderr)
        return 1

    rk = {}
    rkf = batch / "ranking.json"
    if rkf.exists():
        for it in json.loads(rkf.read_text(encoding="utf-8"))["items"]:
            rk[it["aweme_id"]] = it

    results = []
    for f in files:
        asr = json.loads(f.read_text(encoding="utf-8"))
        aid = asr.get("aweme_id") or f.stem
        base = rk.get(aid, {})
        res = analyze(asr, base.get("title") or asr.get("title", ""))
        res.update({
            "aweme_id": aid,
            "title": base.get("title") or asr.get("title", ""),
            "url": base.get("url") or asr.get("url", ""),
            "liked": base.get("liked"), "comment_ratio": base.get("comment_ratio"),
            "score": base.get("score"),
            "source_duration": asr.get("source_duration") or res["duration"],
            "truncated": bool(asr.get("truncated")),
        })
        results.append(res)

    results.sort(key=lambda x: -(x.get("score") or 0))
    (batch / "analysis.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")

    # 可读拆解
    md = [f"# 爆款口播拆解（{len(results)} 条）", ""]
    for i, r in enumerate(results, 1):
        md.append(f"## {i}. {r['title'][:50] or r['aweme_id']}")
        md.append(f"- 链接：{r['url']}")
        md.append(f"- 数据：点赞 {r.get('liked')}｜评论率 {(r.get('comment_ratio') or 0):.1%}｜榜单分 {r.get('score')}")
        dur_line = f"- 时长 {r['duration']}s"
        if r["truncated"]:
            sd = r.get("source_duration") or 0
            if sd > r["duration"] + 1:
                dur_line += f"（**原片 {sd}s，只转写了前 {r['duration']}s，结尾未覆盖**）"
            else:
                dur_line += f"（**触到转写上限 {r['duration']}s，原片更长，结尾未覆盖**）"
        md.append(f"{dur_line}｜正文 {r['chars']} 字｜语速 {r['speed_cps']} 字/秒｜{r['para_count']} 个语段")
        md.append(f"- 钩子句：**{r['hook']}**")
        md.append(f"- 钩子手法：{'、'.join(r['hook_types']) or '无明显套路'}")
        if r["tags"]:
            md.append(f"- 话题标签：{' '.join('#' + t for t in r['tags'])}")
        if r["cta"]:
            md.append(f"- 结尾动作：{'、'.join(r['cta'])}")
        md.append("- 语段结构：")
        for p in r["paragraphs"]:
            md.append(f"  - [{p['start']:.1f}-{p['end']:.1f}s｜{p['chars']}字] {p['text'][:80]}")
        md.append("")
    (batch / "拆解.md").write_text("\n".join(md), encoding="utf-8")

    print(f"[analyze] 拆解 {len(results)} 条 → {batch/'拆解.md'}")
    print(f"[analyze] 平均语速 {sum(r['speed_cps'] for r in results)/len(results):.2f} 字/秒")
    return 0


if __name__ == "__main__":
    sys.exit(main())
