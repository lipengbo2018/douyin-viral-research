# -*- coding: utf-8 -*-
"""关键词扩展：把你的需求/核心词扩成 3~8 个可搜索词（含长尾）。

用法：
  python kw.py --core "AI落地"
  python kw.py --core "AI落地" --intent 教程
  python kw.py --demand "我想看别人怎么说服老板上AI"   # 只打印提示，靠人工/大模型补核心词

设计原则：
  1. 抖音搜索是「字面匹配 + 语义泛化」，太长搜不到量，太短全是无关。
  2. 一个核心词配 2~4 个后缀即可，多了会被限流页数浪费。
  3. 保留一个「原词」不加上后缀，用来抓大盘基准。
"""
import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CFG = json.loads((HERE / "config.json").read_text(encoding="utf-8"))

# 意图 → 后缀模板。默认只取通用型，避免关键词太泛。
SUFFIX = {
    "通用": ["", "怎么做", "真实案例"],
    "教程": ["教程", "怎么做的", "完整流程", "保姆级"],
    "避坑": ["踩坑", "别踩坑", "血泪教训", "反常识"],
    "测评": ["实测", "对比", "哪个好用", "测评"],
    "观点": ["为什么", "真相", "说句实话", "行业观察"],
    "变现": ["怎么赚钱", "变现", "副业"],
    "招聘/求职": ["面试", "岗位", "薪资"],
}

# 泛词黑名单：单独搜会返回大量无关内容
STOP_ONLY = {"AI", "人工智能", "大模型", "智能体"}


def expand(core: str, intent: str = "通用", limit: int = 6) -> list[str]:
    core = core.strip()
    if not core:
        return []
    suffixes = SUFFIX.get(intent) or SUFFIX["通用"]
    out, seen = [], set()
    for s in suffixes:
        kw = (core + s).strip()
        if kw and kw not in seen:
            seen.add(kw)
            out.append(kw)
        if len(out) >= limit:
            break
    return out


def warn(core: str, keywords: list[str]) -> list[str]:
    msgs = []
    if core in STOP_ONLY:
        msgs.append(f"「{core}」过于宽泛，建议加限定词（如行业/角色/场景）后再搜。")
    if len(core) > 12:
        msgs.append("核心词超过 12 字，抖音搜索命中率会明显下降，建议压到 4~8 字。")
    for kw in keywords:
        if len(kw) > 16:
            msgs.append(f"关键词「{kw}」偏长（{len(kw)} 字），可能搜不到足量结果。")
    return msgs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--core", default="", help="核心词，如「AI落地」")
    ap.add_argument("--demand", default="", help="自然语言需求（仅打印拆分建议）")
    ap.add_argument("--intent", default="通用", choices=list(SUFFIX.keys()))
    ap.add_argument("--limit", type=int, default=6)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()

    if a.demand and not a.core:
        print("需求原文：", a.demand)
        print("请先定「核心词」——从需求里挑一个别人会写进标题的短词，再用 --core 跑。")
        print("可参考意图：", "、".join(SUFFIX.keys()))
        return 0

    kws = expand(a.core, a.intent, a.limit)
    if not kws:
        print("缺少 --core", file=sys.stderr)
        return 2
    if a.json:
        print(json.dumps({"core": a.core, "intent": a.intent, "keywords": kws}, ensure_ascii=False, indent=2))
    else:
        print(f"核心词：{a.core}    意图：{a.intent}")
        for i, k in enumerate(kws, 1):
            print(f"  {i}. {k}")
        for m in warn(a.core, kws):
            print("  ! " + m)
    return 0


if __name__ == "__main__":
    sys.exit(main())
