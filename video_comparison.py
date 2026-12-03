"""Side-by-side playback of retained source and generated output."""
import html
import json
from pathlib import Path
from urllib.parse import quote


def build(batch, reference, generated):
    batch=Path(batch)
    def relative(path):
        return html.escape(quote(Path(path).relative_to(batch).as_posix()),quote=True)
    original=relative(reference)
    output=relative(generated)
    page='''<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<title>原片与生成片对比</title><style>
body{background:#101719;color:#eaf0ef;font:16px system-ui;max-width:1100px;margin:36px auto;padding:0 24px}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:20px}video{width:100%;height:65vh;background:black}
button{padding:10px 18px;margin:12px 8px 12px 0;border:0;border-radius:8px;background:#b1ffcb;color:#10271f;cursor:pointer}
p{color:#b9c8c3;line-height:1.7}@media(max-width:650px){.grid{grid-template-columns:1fr}video{height:55vh}}
</style><h1>原片与生成片对比</h1>
<div class="grid"><section><h2>原视频</h2><video id="source" controls muted src="SOURCE"></video></section>
<section><h2>生成视频</h2><video id="result" controls src="OUTPUT"></video></section></div>
<button id="play">同步播放 / 暂停</button><button id="restart">从头播放</button>
<button id="soundSource">听原片</button><button id="soundResult">听生成片</button>
<p>同步按两片相对进度对齐，便于查看镜头和动作。可分别拖动播放器查看细节。音画一致性、剪断先后和 Logo 清晰度需要观看连续片段复核。</p>
<p>自动抽帧相似度报告仅作辅助。该页面不会将抽帧分数认定为完整动作验收。</p>
<script>
const a=document.getElementById('source'),b=document.getElementById('result');
function sync(){if(a.duration&&b.duration)b.currentTime=a.currentTime/a.duration*b.duration}
document.getElementById('play').onclick=()=>{if(a.paused){sync();a.play();b.play()}else{a.pause();b.pause()}};
document.getElementById('restart').onclick=()=>{a.currentTime=0;b.currentTime=0;a.play();b.play()};
document.getElementById('soundSource').onclick=()=>{a.muted=false;b.muted=true};
document.getElementById('soundResult').onclick=()=>{a.muted=true;b.muted=false};
a.addEventListener('seeked',sync);a.addEventListener('ended',()=>b.pause());
</script></html>'''
    review=batch/'RunningHub复核.json'
    if review.is_file():
        data=json.loads(review.read_text('utf-8'))
        name=data.get('复核批次','')
        if name and (batch.parent/name/'报告.html').is_file():
            href='../'+quote(name)+'/报告.html'
            page=page.replace('<script>',f'<p><a style="color:#96ddb9" href="{html.escape(href,quote=True)}">查看分段相似度辅助报告</a></p><script>')
    path=batch/'原片生成片对比.html'
    path.write_text(page.replace('SOURCE',original).replace('OUTPUT',output),encoding='utf-8')
    return path
