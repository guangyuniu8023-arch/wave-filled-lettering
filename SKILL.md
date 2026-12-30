---
name: wave-filled-lettering
description: 将用户上传的 1 张照片（雪景路牌、居中人像、静物、宠物或风景）离线渲染为 3:4 竖版「波浪灌字」动态短视频（900×1200、30fps、2.73 秒 H.264 MP4）。内置离线主体检测模型自动避让居中主体，根据画面内容定制左右粗体全透明镂空大字，并按上传照片主色调与局部背景亮度自动匹配高对比轮廓色与和谐液面填充色（绝不千篇一律只填粉色或与背景混色），第 20–66 帧双正弦液面贯穿全幅流畅灌满字腔，叠加环状暖黄六角星芒、旋转雪花与右下角手写短句。适用于单图转波浪动效文字短视频，不用于纯静态海报。
license: "MIT"
---

# 波浪灌字 · Wave-Filled Lettering

**看图定主体与词槽 → 投放原图与完整 Skill 包 → 执行包内唯一固定脚本 → 私下验收 6 帧质检图 → 仅发布唯一最终 `.mp4`。**

本 Skill 100% 离线运行（仅依赖 Python 标准库、`Pillow`、`NumPy`、随包小模型 `assets/seg_model.npz` 与本地 `ffmpeg`，零联网、零额外装包），将单张照片渲染为 900×1200、30fps、2.73 秒的高清 H.264 `yuv420p` MP4 短视频（默认优先复用随包原片配乐或本地 `bgm`，无配乐时输出干净无声 MP4，不添加程序合成音效）。

---

## 执行流程

1. **确认素材与文案规划**：
   - 需要用户提供 1 张照片（JPG/PNG/WebP），建议主体偏居中（如路牌、人物、饮品或建筑）；任意构图均可直接处理，不要要求用户换图。
   - 若仅安装 Skill 或用户未提供照片，不执行渲染，先请用户上传照片。
   - **看图定制 4 组直觉氛围文案（必做，严禁照搬模板词、严禁胡编图中没有的天气/元素、严禁直白贴标签）**：
     - 必须在 `text: [左大字, 右大字, 右下第一行, 右下第二行]` 中**严格忠实于照片里真实可见的场景、光线、季节与直觉氛围拟词**（左右大字每侧 2～6 字母或 1～3 汉字；右下两行各 1～2 短词），**绝对不要胡编照片里根本没有的东西**（比如干爽阴天城市不要编 `After Rain`，白天不要编 `At Night`），也不要贴幼稚标签（如 `Good Boy`）：
       - 窗框俯瞰城市楼群 → `["Sky", "line", "WINDOW", "VIEW"]` 或 `["City", "Block", "HIGH", "RISE"]`
       - 温柔暗调人像自拍 → `["Soft", "Glow", "QUIET", "HOURS"]`
       - 户外秋日黄昏人宠 → `["Quiet", "Dusk", "LATE", "AUTUMN"]`
       - 冬日雪景路牌 → `["First", "Frost", "WINTER", "BEGINS"]`
       - 手持草莓饮品甜点 → `["Straw", "berry", "SWEET", "NOON"]`
     - 若用户明确指定了文案，严格原样填入 `text`。
   - 仅当自动避让需要精调时，可显式传入归一化 `subject_box: [x0, y0, x1, y1]` 锁定居中主体保护宽度；常规照片省略该字段即可由随包 `assets/seg_model.npz` 自动识别。详见[参数与字段说明](references/params.md)。

2. **投放素材与完整 Skill 包**：
   - 使用宿主文件投放能力，将用户照片与本 Skill 完整目录（含 `scripts/render.py`、`assets/seg_model.npz` 与 `assets/fonts/`）投放到沙箱工作区，取得真实相对路径。
   - 严禁传入素材代号、远端 URL、外部绝对路径或 `..` 路径。

3. **执行唯一固定渲染命令**：
   - 在工作区根目录（工作目录 `.`）执行唯一固定命令，仅替换相对路径与 JSON 参数：

```text
python3 '<包相对路径>/scripts/render.py' --out '<工作区内本次输出目录>' --config-json '<本次任务的 JSON 对象>'
```

   - **单引号转义规则**：Bash 外层使用单引号包裹路径和 JSON，JSON 内统一双引号；若文案含英文撇号 `'`，在 Shell 层必须写成 `'\''`。
   - **硬性执行边界**：
     - 严禁端内现场编写或修改 Python/Shell/HTML 代码、另写临时 `.json` 文件、运行 `pip install`、联网下载模型或额外调用 `ffmpeg` 转码。
     - 本 Skill 只交付唯一 `.mp4` 视频，严禁交付交互 HTML 页面或网页卡片。

4. **按 stdout JSON 状态推进与私下视觉质检**：
   - 脚本退出码 `0` 时，`stdout` 输出单个 JSON，包含 `artifact.relative_path`（最终 MP4）、`qa.keyframes_relative_path`（`work/qa_keyframes.png` 6 帧 2×3 联系表）以及自动检测到的 `checks.subject_span_px`。
   - **私下质检与发布严格隔离**：先用宿主文件查看能力**仅私下读取** `qa.keyframes_relative_path` 核验画面，严禁把质检图发布给用户。
   - **视觉验收门槛**：
     - 左右两组大字清晰分列在居中主体两侧，与核心主体（路牌/人脸等）无碰撞，不贴边截断；
     - 首段（f0–18）字腔呈 100% 通透镂空态直透底层照片，自动匹配的高对比外轮廓（暗底高亮配极细暗外晕，亮底深墨色配微亮外衬）清晰锐利、绝不融入背景；
     - 中段（f20–66）与当前照片主色调和谐撞色的波浪液面自下而上顺滑起伏、左右双词波峰相位连贯，末段（f67–81）完全灌满；
     - 9 枚暖黄六角星芒、3 朵青蓝双线雪花与右下角手写短句清晰雅致、无缺字乱码。
   - 若主体偏移导致文字靠近中心主体，全任务最多进行 **1 次**有明确依据的 JSON 修正（例如补充 `subject_box` 或调整 `focus`）并重跑同一命令，重新私下验收。

5. **仅发布唯一最终 `.mp4` 并收尾**：
   - 验收通过后，通过宿主媒体发布通道**仅发布唯一最终**的 `.mp4` 视频成品（`artifact.relative_path`）。
   - 若宿主工具将**读取列表与发布列表分开**，将最终 `.mp4` 相对路径同时原样填入两者，**严禁**将 `work/qa_keyframes.png` 或其他 `work/` 文件混入发布列表。
   - 确认发布成功后用简洁自然的中文简短收尾，绝不暴露沙箱路径、错误码、内部工具名或脚本文件名。

---

## 常用配置示例

```text
# 1. 城市窗景照：看图定制城市场景词组（自动避让居中主体）
python3 '<包相对路径>/scripts/render.py' --out 'outputs/wave_lettering' --config-json '{"source": "inputs/city.jpg", "text": ["City", "Light", "URBAN", "WINDOW"]}'

# 2. 人像照：看图定制温柔氛围词组（省略 fill_color/edge_color 即自动按照片配色与保障轮廓反差）
python3 '<包相对路径>/scripts/render.py' --out 'outputs/wave_lettering' --config-json '{"source": "inputs/portrait.jpg", "text": ["Soft", "Glow", "QUIET", "MOMENT"], "subject_box": [0.34, 0.20, 0.66, 0.85]}'
```

---

## 随包资源

- `scripts/render.py`：离线主体避让、镂空波浪灌色逐帧合成与 `ffmpeg` 编码脚本。
- `references/params.md`：完整 JSON 参数表、波浪时序说明与错误码指南。
- `assets/seg_model.npz`：轻量离线前景感知权重（用于自动估测居中主体宽度）。
- `assets/fonts/MPLUSRounded1c-ExtraBold.ttf`：左右圆角粗体镂空灌色主字形字体（还原参考原片圆体轮廓）。
- `assets/fonts/IndieFlower-Regular.ttf`：右下角双线手写短句字体。
- `assets/fonts/NotoSansSC-Bold.ttf`：简体中文离线兜底字体。
- `assets/fonts/OFL.txt`：随包字体 SIL Open Font License 授权文本。

---

## 常见场景调优

- **居中主体较宽（如近景人像或宽建筑）**：默认 `assets/seg_model.npz` 会自动估测主体宽度并缩小字号避让；若需更精准保护面部或主体边缘，可补充 `subject_box: [x0, y0, x1, y1]`。
- **自定义中英文混排或较长词组**：左右大字自动按可用左右槽位等比缩放并保持同一基线，绝不裁边或遮挡中心主体。
- **自动按图配色与轮廓清晰度**：`fill_color` 与 `edge_color` 默认均为 `"auto"`——脚本实时分析上传照片主色相与文字落点处的局部明暗方差，暗底自动输出高亮互补轮廓+暗外晕、亮底/灰白天景自动切换高对比深墨轮廓，并按色相自动匹配奶油金、冰川青、柔粉、珊瑚杏或海沫绿等和谐液面色（仅当用户明确点名颜色时才传手动 HEX）。

---

## 停止准则

- 修正达到 1 次上限后仍不满足视觉验收，或环境缺少 `ffmpeg`、发布受阻时立即停止并如实告知用户，**绝不发布缺陷视频**。
