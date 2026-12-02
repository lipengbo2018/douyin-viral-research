# 抖音爆款对标 Skill

用 WorkBuddy 调用本仓库脚本，从关键词检索候选、按互动排序、本机转写，再拆出口播的时间段。下列步骤以 Windows PowerShell 为例。

本仓库自写代码采用 MIT 许可证。MediaCrawler 独立安装并遵循其[非商业学习许可](https://github.com/NanmiCoder/MediaCrawler/blob/main/LICENSE)，该许可证不随本仓库变更。转写使用 [faster-whisper](https://github.com/SYSTRAN/faster-whisper)，音频提取使用 FFmpeg。请仅处理有权访问和处理的素材。

## 1. 准备环境

安装 Git、Python 3.12、uv 与 FFmpeg。确认 PowerShell 里能运行 `git --version`、`py -3.12 --version`、`uv --version`、`ffmpeg -version` 和 `ffprobe -version`。

在本仓库和 MediaCrawler 的共同上级目录执行：

```powershell
git clone https://github.com/NanmiCoder/MediaCrawler.git
Set-Location MediaCrawler
git checkout 6b1f1693af27026be53044c6f091859c158e7c7b
uv sync
uv run python main.py --help
Set-Location ..
```

按 MediaCrawler README 配置浏览器。默认 CDP 模式需本机 Chrome，改用标准 Playwright 模式时按上游说明安装浏览器。需要登录时，在本机浏览器扫码。

## 2. 安装并配置 Skill

在上述共同上级目录克隆本仓库并执行：

```powershell
git clone https://github.com/lipengbo2018/douyin-viral-research.git
Set-Location douyin-viral-research
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -c "from huggingface_hub import snapshot_download; snapshot_download('Systran/faster-whisper-small', local_dir='models/faster-whisper-small')"
Copy-Item scripts/config.example.json scripts/config.json
.\.venv\Scripts\python.exe scripts/kw.py --core "AI落地" --intent 教程 --json
```

在 `scripts/config.json` 把 `python` 改成 .venv/Scripts/python.exe 的绝对路径，把 `mediacrawler_root` 和 `mediacrawler_python` 分别改成 MediaCrawler 目录和它的 .venv/Scripts/python.exe 的绝对路径。JSON 中路径建议用正斜杠。转写模型与输出默认放在本仓库的 models 和 output 中。配置文件的相对路径以 scripts 目录为基准。

在 WorkBuddy 导入整个 Skill 目录。也可以直接在本地目录运行以下命令。

## 3. 先跑单个搜索词

```powershell
.\.venv\Scripts\python.exe scripts/run.py --keywords "AI落地" --min-like 500 --max 20 --top 3
```

也可以在 WorkBuddy 中发：「用抖音对标 Skill 检索 AI落地。先跑一个词，最多20条，过滤点赞低于500的候选，转写排序前3条，再给时间段和口播结构。告诉我每一步的实际产物路径。」

终端会给出运行批次。依次检查 `contents.json`、`ranking.md`、`asr/`、`拆解.md`。搜索结果会随时间、账号和页面变化。遇到空结果先检查登录；榜单有结果但转写为空，要检查样本是否有可访问媒体、FFmpeg 是否可用以及模型路径。不要把空转写当成成功。收藏比例指收藏数除以点赞数。

## 文件组织

Skill 代码都在 scripts 里，入口说明为 SKILL.md。运行配置、模型、登录态和批次产物保留在本机，不纳入 Git。
