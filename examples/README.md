# 合成演示会话

本目录仅用于单元测试与冒烟验证：

- `demo_tone.wav`：1 秒 16 kHz 单声道正弦波（纯合成，不含任何人声或真实课堂内容）。
- `meta.json`：标准会话元数据，声明为纯音频模式。

测试会 mock 转写结果，不依赖本机 whisper 模型即可验证 `src/common` 与
`src/preprocess` 的编排、缓存与报告契约。

若要在本机跑真实提取（需要已配置 FFmpeg / whisper.cpp / 模型）：

```powershell
python -m src.preprocess extract examples/demo_session --work-root work --audio-only
```

合成音没有语音内容，真实 ASR 可能返回空结果并如实报错；这是预期行为，
演示目录的价值在于格式与编排验证，而非产出笔记。
