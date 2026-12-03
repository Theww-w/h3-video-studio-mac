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


def open_review(batch, inspect, on_accept, on_revise):
    """Loopback-only preview. Token-protected actions dispatch back to the UI."""
    import secrets
    import threading
    import webbrowser
    from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
    from urllib.parse import urlsplit
    batch=Path(batch).resolve()
    page,info=build(batch,inspect)
    token=secrets.token_urlsafe(24)
    actions='''<div style="position:sticky;bottom:0;background:#0b1512;padding:16px 24px;display:flex;gap:12px;align-items:center;flex-wrap:wrap">
<button onclick="act('accept')" style="padding:14px 24px;font-size:17px;background:#b1ffcb;color:#10271f;border:0;border-radius:8px">满意 · 固定此版</button>
<button onclick="act('revise')" style="padding:14px 24px;font-size:17px;background:#294d40;color:white;border:0;border-radius:8px">不满意 · 继续优化</button>
<span id="feedback"></span></div><script>
async function act(action){
 const response=await fetch('/action/TOKEN/'+action,{method:'POST'});
 document.getElementById('feedback').textContent=response.ok?'已交给工作台处理，请查看工作台窗口':'请求失败，请重试';
}
</script>'''.replace('TOKEN',token)
    document=page.read_text().replace('height:calc(100vh - 150px)','height:calc(100vh - 245px)').replace('</html>',actions+'</html>')
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_POST(self):
            if self.headers.get('Origin') not in (None,f'http://127.0.0.1:{self.server.server_port}'):
                self.send_error(403);return
            action=self.path.removeprefix('/action/'+token+'/')
            if self.path not in ('/action/'+token+'/accept','/action/'+token+'/revise'):
                self.send_error(403);return
            (on_accept if action=='accept' else on_revise)()
            self.send_response(204);self.end_headers()
        def do_GET(self):
            if self.path=='/':
                data=document.encode()
                self.send_response(200);self.send_header('Content-Type','text/html; charset=utf-8');self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data);return
            from urllib.parse import unquote
            path=(batch/unquote(urlsplit(self.path).path.lstrip('/'))).resolve()
            if not path.is_relative_to(batch) or not path.is_file() or path.suffix.lower()!='.mp4':
                self.send_error(404);return
            size=path.stat().st_size
            start,end=0,size-1
            value=self.headers.get('Range','')
            if value.startswith('bytes='):
                try:
                    lo,hi=value[6:].split('-',1);start=int(lo);end=min(int(hi) if hi else end,end)
                    if start<0 or start>end:raise ValueError()
                except ValueError:self.send_error(416);return
            self.send_response(206 if value else 200)
            self.send_header('Content-Type','video/mp4');self.send_header('Accept-Ranges','bytes')
            self.send_header('Content-Length',str(end-start+1))
            if value:self.send_header('Content-Range',f'bytes {start}-{end}/{size}')
            self.end_headers()
            try:
                with path.open('rb') as stream:
                    stream.seek(start);remaining=end-start+1
                    while remaining:
                        data=stream.read(min(1024*1024,remaining))
                        if not data:break
                        self.wfile.write(data);remaining-=len(data)
            except (BrokenPipeError,ConnectionResetError):pass
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    webbrowser.open(f'http://127.0.0.1:{server.server_port}/')
    return server,info
