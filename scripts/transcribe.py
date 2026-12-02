# -*- coding: utf-8 -*-
"""对榜单里的视频做本机转写（faster-whisper，不上传、不花钱）。

流程：下载 mp4 → ffmpeg 抽 16k 单声道 wav → faster-whisper 转写 → asr/<aweme_id>.json

用法：
  python transcribe.py --batch <批次目录> --top 5
  python transcribe.py --batch <批次目录> --ids 7525...,7525...   # 指定视频
"""
import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
CFG = json.loads((HERE / "config.json").read_text(encoding="utf-8"))
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")


def download(url: str, dest: Path, timeout=120) -> bool:
    import requests
    if dest.exists() and dest.stat().st_size > 50_000:
        return True
    headers = {"User-Agent": UA, "Referer": "https://www.douyin.com/"}
    try:
        with requests.get(url, headers=headers, stream=True, timeout=timeout) as r:
            r.raise_for_status()
            dest.parent.mkdir(parents=True, exist_ok=True)
            with open(dest, "wb") as f:
                for chunk in r.iter_content(1 << 20):
                    if chunk:
                        f.write(chunk)
        return dest.stat().st_size > 20_000
    except Exception as e:
        print(f"    ! 下载失败 {e}")
        return False


def probe_duration(src: Path) -> float:
    """读原片真实时长（秒）。转写会被 max_seconds 截断，得把原长记下来，否则报告里的时长是假的。"""
    try:
        p = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=nw=1:nk=1", str(src)],
            capture_output=True, text=True, timeout=30)
        return round(float((p.stdout or "0").strip() or 0), 2)
    except Exception:
        return 0.0


def to_wav(src: Path, dst: Path, max_seconds: int) -> bool:
    cmd = [CFG["ffmpeg"], "-y", "-i", str(src), "-vn", "-ac", "1", "-ar", "16000",
           "-t", str(max_seconds), str(dst)]
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       )
    return p.returncode == 0 and dst.exists() and dst.stat().st_size > 1000


def load_model():
    from faster_whisper import WhisperModel
    model_dir = str((HERE / CFG["whisper_model"]).resolve())
    if not Path(model_dir).exists():
        raise SystemExit(f"本地 whisper 模型不存在：{model_dir}\n先在 ~/.cache/huggingface 下好，或改 config.json")
    return WhisperModel(model_dir, device="cpu", compute_type="int8", local_files_only=True)


def transcribe_one(model, wav: Path) -> dict:
    segs, info = model.transcribe(str(wav), language="zh", vad_filter=True,
                                  vad_parameters={"min_silence_duration_ms": 400},
                                  beam_size=5, initial_prompt="以下是普通话短视频口播内容。")
    out = []
    for s in segs:
        out.append({"start": round(s.start, 2), "end": round(s.end, 2), "text": s.text.strip()})
    text = "".join(x["text"] for x in out).strip()
    return {"duration": round(info.duration, 2), "segments": out, "text": text}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--batch", required=True)
    ap.add_argument("--top", type=int, default=0)
    ap.add_argument("--ids", default="")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--keep-media", action="store_true", help="保留 mp4（默认转写完删掉，一条 30~60MB）")
    a = ap.parse_args()

    batch = Path(a.batch)
    rk = batch / "ranking.json"
    if not rk.exists():
        print("先跑 rank.py", file=sys.stderr)
        return 2
    items = json.loads(rk.read_text(encoding="utf-8"))["items"]
    if a.ids:
        want = {x.strip() for x in a.ids.split(",") if x.strip()}
        items = [it for it in items if it["aweme_id"] in want]
    elif a.top:
        items = items[: a.top]

    max_sec = CFG["transcribe"].get("max_seconds", 240)
    model = None
    done = 0
    for n, it in enumerate(items, 1):
        aid = it["aweme_id"]
        asr_path = batch / "asr" / f"{aid}.json"
        if asr_path.exists() and not a.force:
            print(f"[{n}/{len(items)}] {aid} 已有转写，跳过")
            done += 1
            continue
        if not it.get("video_url"):
            print(f"[{n}/{len(items)}] {aid} 无视频地址，跳过")
            continue
        print(f"[{n}/{len(items)}] {aid}  {it['title'][:30]}")
        mp4 = batch / "media" / f"{aid}.mp4"
        if not download(it["video_url"], mp4):
            continue
        wav = batch / "media" / f"{aid}.wav"
        if not to_wav(mp4, wav, max_sec):
            print("    ! 抽音轨失败")
            continue
        src_dur = probe_duration(mp4)
        if model is None:
            print("    加载 whisper 模型…")
            model = load_model()
        t0 = time.time()
        try:
            res = transcribe_one(model, wav)
        except Exception as e:
            print("    ! 转写失败", e)
            continue
        res.update({"aweme_id": aid, "title": it["title"], "url": it["url"]})
        res["source_duration"] = src_dur
        res["truncated"] = bool(src_dur and src_dur > res["duration"] + 1.5)
        asr_path.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"    {res['duration']}s / {len(res['text'])} 字 / {time.time()-t0:.0f}s → {asr_path.name}"
              + (f"（原片 {src_dur}s，已截断）" if res["truncated"] else ""))
        wav.unlink(missing_ok=True)
        if not a.keep_media:
            mp4.unlink(missing_ok=True)
        done += 1

    print(f"[transcribe] 完成 {done} 条，产物在 {batch/'asr'}")
    return 0 if done else 1


if __name__ == "__main__":
    sys.exit(main())
