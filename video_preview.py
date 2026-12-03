"""Standalone local playback page for an already downloaded result."""
import html
import json
from pathlib import Path
from urllib.parse import quote


def build(batch, inspect):
    batch=Path(batch)
    record=batch/'RunningHub任务.json'
    if not record.is_file():
        raise ValueError('这条任务尚未提交生成。')
    task=str(json.loads(record.read_text('utf-8')).get('taskId',''))
    if not task.isdigit():
        raise ValueError('任务提交结果待核对，暂时没有可预览的成片。')
    video=batch/'03_H3生成视频'/f'RunningHub_{task}.mp4'
    if not video.is_file():
        raise ValueError('成片还未下载完成，请稍后预览。')
    metadata=json.loads(inspect('ffprobe','-show_entries','format=duration:stream=codec_type,width,height','-of','json',video))
    duration=float(metadata['format']['duration'])
    stream=next(s for s in metadata['streams'] if s.get('codec_type')=='video')
    info=f"{duration:.2f} 秒 · {stream['width']} × {stream['height']}"
    url=quote(video.relative_to(batch).as_posix())
    page='''<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<title>成片预览</title><style>
body{margin:0;background:#0b1512;color:#eef8f2;font:16px system-ui;display:flex;min-height:100vh;flex-direction:column}
header{max-width:1100px;width:calc(100% - 48px);margin:24px auto}
h1{font-size:24px;margin:0 0 8px}p{margin:0;color:#b1c8bc}
video{width:calc(100% - 48px);max-width:1100px;height:calc(100vh - 150px);min-height:300px;margin:0 auto 24px;background:#000;object-fit:contain}
</style><header><h1>成片预览</h1><p>INFO</p></header>
<video controls playsinline preload="metadata" src="VIDEO"></video></html>'''
    path=batch/'成片预览.html'
    path.write_text(page.replace('INFO',html.escape(info)).replace('VIDEO',html.escape(url,quote=True)),encoding='utf-8')
    return path,info
