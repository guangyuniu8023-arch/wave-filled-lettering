# wave-filled-lettering (波浪灌字)

In-app Agent skill: hollow rounded bold lettering filled by dual-sine liquid waves (波浪灌字, 30fps 2.73s MP4) with photo-adaptive outline and fill palette

- **Effect ID**: `b5-v15`
- **Output**: MP4 900×1200 · 2.73s
- **In-App Compliant**: 100% offline deterministic rendering (Python stdlib + Pillow + NumPy + ffmpeg), bundled OFL fonts, zero external APIs or runtime downloads, validated with `creation-skill-creator` 7-gate strict preflight (`0 errors, 0 warnings`).

## Quick Usage

See [SKILL.md](SKILL.md) for the full in-app execution contract and [references/params.md](references/params.md) for all JSON parameters.

```bash
python3 scripts/render.py --out outputs --config-json '{"source": "input.jpg"}'
```

## License

MIT (see [LICENSE](LICENSE); bundled fonts licensed under SIL OFL 1.1 in `assets/fonts/OFL.txt`).
