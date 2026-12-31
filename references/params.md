# 参数与字段说明 · wave-filled-lettering

## 固定输出规格

- **画幅与分辨率**：`900 × 1200`（3:4 竖屏）
- **帧率与时长**：`30 fps`，共 `82` 帧，`2.733` 秒
- **波浪灌色时序**：
  - `f = 0..19`：低液面镂空态（透出底层照片）
  - `f = 20..66`：液面自下而上平滑灌入（逻辑水位 `58 → -8`），叠加贯穿 900px 全幅的双正弦行波 `4·sin(0.071x + 0.153f) + 2·sin(0.11x - 0.10f)`
  - `f = 67..81`：满字柔粉填充态
- **视频编码**：H.264（`libx264`）、`yuv420p`、`+faststart`、默认 `crf=18`
- **默认音频**：无声（`audio_mode: "mute"`）；可选 `"synth"` 或本地配乐
- **质检产物**：`<out>/work/qa_keyframes.png`（6 帧 2×3 联系表，仅内部质检，严禁对外发布）

## JSON 配置字段

| 字段 | 类型 | 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `source` | `string` | 必填 | 用户照片沙箱相对路径（兼容别名 `photo` / `image` / `photos[0]`） |
| `text` | `string[4]` | `["Straw", "berry", "WINTER", "BEGINS"]` | 4 槽文案：`[左大字, 右大字, 右下手写行1, 右下手写行2]`；默认纯英文（仅用户明确要求时支持中文兜底） |
| `words` | `string[2]` | 同 `text[0:2]` | 可选单独覆盖左右两组灌色大字 |
| `phrase` | `string[2]` | 同 `text[2:4]` | 可选单独覆盖右下角两行手写短句 |
| `focus` | `[number, number]` | `[0.5, 0.5]` | 满幅 3:4 裁切焦点归一化坐标 `[fx, fy]` |
| `subject_box` | `[x0, y0, x1, y1]` | 自动检测 | 可选居中主体归一化包围框（省略时使用 `assets/seg_model.npz` 自动估测水平留白） |
| `fill_color` | `string` | `"#f3c6db"` | 灌入液面柔粉 HEX 颜色 |
| `edge_color` | `string` | `"#c3f0ef"` | 镂空字外描边青白 HEX 颜色 |
| `amplitude` | `number` | `1.0` | 波浪起伏振幅倍率（0.3–2.0） |
| `speed` | `number` | `1.0` | 动画速率倍率（0.5–2.0） |
| `audio_mode` | `string` | `"mute"` | `"mute"`（无声）或 `"synth"`（离线合成冬日轻风铃音轨） |
| `bgm` | `string` | 无 | 可选本地音频相对路径 |
| `crf` | `integer` | `18` | H.264 压缩质量（14–28） |

## stdout 返回结构

```json
{
  "status": "success",
  "artifact": {
    "relative_path": "outputs/wave_lettering/final.mp4",
    "format": "mp4",
    "width": 900,
    "height": 1200,
    "fps": 30,
    "duration": 2.733,
    "audio": "mute"
  },
  "qa": {
    "keyframes_relative_path": "outputs/wave_lettering/work/qa_keyframes.png"
  },
  "checks": {
    "glyph_coverage": "ok",
    "external_network_urls": 0,
    "subject_span_px": [306.0, 594.0]
  },
  "visual_review": "not_performed"
}
```

## 常见错误码与处置

- `INVALID_CONFIG`：检查 `--config-json` 是否为完整合法 JSON 且撇号已正确转义。
- `SOURCE_NOT_FOUND` / `INVALID_IMAGE`：核对照片相对路径与文件可读性。
- `MISSING_FFMPEG` / `FFMPEG_FAILED`：环境缺少 `ffmpeg` 时立即停止并如实回复。
