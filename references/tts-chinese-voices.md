# TTS中文语音配置

## 推荐语音（edge-tts）
```bash
pip install edge-tts
edge-tts --voice zh-CN-XiaoxiaoNeural --text "中文文本" --write-media output.mp3
```

## 可用中文语音
| 语音 | 风格 | 适合场景 |
|------|------|---------|
| zh-CN-XiaoxiaoNeural | 女声，温柔亲切 | 书籍解读、知识分享 |
| zh-CN-YunxiNeural | 男声，沉稳 | 新闻、商业内容 |
| zh-CN-YunjianNeural | 男声，活力 | 短视频、快节奏 |

## 注意
- 默认 text_to_speech 工具可能使用英文语音配中文文本
- 显式指定中文语音避免发音问题
- 长文本建议分段生成（每段不超过500字）
