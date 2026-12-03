"""Sampled sequence review, with explicit evidence limits and persisted costs."""
import base64
import html
import io
import json
import math
import os
import time
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.error import HTTPError,URLError
from PIL import Image,ImageOps,ImageDraw


def inspect(batch,key):
    import studio as s
    from costs import record_deepseek
    from studio_extensions import deepseek_http_message
    batch=Path(batch)
    info=s.read(batch/'记录.json')
    source=next(batch/name for name in info['原片'] if Path(name).parts[0]==s.REF)
    task=s.read(batch/'RunningHub任务.json')['taskId']
    generated=batch/s.CLIP/f'RunningHub_{task}.mp4'
    if not generated.is_file():raise ValueError('成片尚未下载完成。')
    folder=batch/'AI成片检查'/str(time.time_ns())
    folder.mkdir(parents=True)
    content=[]
    timelines=[]
    for role,video in [('原片',source),('生成片',generated)]:
        duration,audio=s.probe(video)
        _,shots=s.scan(video,duration)
        segments=[]
        for start,end in shots:
            edges=[start+i*(end-start)/max(1,math.ceil((end-start)/2)) for i in range(max(1,math.ceil((end-start)/2))+1)]
            segments.extend(zip(edges,edges[1:]))
        for index,(start,end) in enumerate(segments):
            sheet=Image.new('RGB',(768,480),'black')
            draw=ImageDraw.Draw(sheet)
            times=[]
            for i in range(12):
                at=start+(end-start)*(i+.5)/12
                path=folder/f'{role}_{index}_{i}.jpg'
                s.frame(video,at,path)
                with Image.open(path) as image:tile=ImageOps.contain(image,(192,138))
                x,y=(i%4)*192,(i//4)*160
                sheet.paste(tile,(x+(192-tile.width)//2,y))
                draw.text((x+4,y+141),f'{at:.2f}s',fill='white')
                times.append(round(at,3))
            output=io.BytesIO();sheet.save(output,format='JPEG',quality=80)
            sheet.save(folder/f'{role}_{index}.jpg')
            content.append({'type':'text','text':f'{role} {start:.2f}–{end:.2f}秒，按行顺序的12个连续采样画面。'})
            content.append({'type':'image_url','image_url':{'url':'data:image/jpeg;base64,'+base64.b64encode(output.getvalue()).decode()}})
            timelines.append({'视频':role,'开始':start,'结束':end,'采样秒':times})
    s.save(folder/'采样记录.json',timelines)
    for name,origin in info.get('原片',{}).items():
        if Path(name).parts[0]!=s.PRODUCT:continue
        with Image.open(batch/name) as image:
            image=ImageOps.contain(image.convert('RGB'),(960,960))
            data=io.BytesIO();image.save(data,format='JPEG')
        content.append({'type':'text','text':'产品身份参考图'})
        content.append({'type':'image_url','image_url':{'url':'data:image/jpeg;base64,'+base64.b64encode(data.getvalue()).decode()}})
    local=s.read(batch/'runninghub.local.json')
    from prompt_review import submitted_prompt
    content.append({'type':'text','text':'本轮提交提示词：'+submitted_prompt(batch)})
    body={'model':os.environ.get('DEEPSEEK_VISION_MODEL','deepseek-flash'),'thinking':{'type':'disabled'},
          'max_tokens':6000,'response_format':{'type':'json_object'},
          'messages':[{'role':'system','content':'比较原片和生成片的时间标记连续采样序列，检查产品变形、手指异常、食材提前掉落、未接触就剪断、重复剪、场景偏差和画面字幕。画面动作、产品形态和场景优先。其次报告Logo明显漂移、悬浮、位置错误或严重字形变化；轻微模糊不单独作为重做原因。建议只修具体食材与动作，不重写场景、镜头时间或口播。输入是采样图，不是完整视频或音频，不能宣称听过声音、确认口播正确或保证所有帧无问题。只报告有画面证据的具体问题，不确定标记低置信度。返回JSON，summary字符串，issues数组，每项包含start/end（生成片秒数）、problem、evidence、suggestion、confidence（high/medium/low）。末尾limitations数组列出抽样和未听音限制。没有明显问题则issues为空，不编造缺陷。'},
                      {'role':'user','content':content}]}
    request=Request('https://api.deepseek.com/chat/completions',json.dumps(body).encode(),{'Authorization':'Bearer '+key,'Content-Type':'application/json'})
    try:
        with urlopen(request,timeout=180) as response:result=json.load(response)
        record_deepseek(result,batch/'费用')
        choice=result['choices'][0]
        if choice['finish_reason']!='stop':raise ValueError('检查报告未完整返回。')
        report=json.loads(choice['message']['content'])
        duration,_=s.probe(generated)
        for issue in report['issues']:
            a,b=float(issue['start']),float(issue['end'])
            if not math.isfinite(a+b) or not 0<=a<=b<=duration+.1:raise ValueError('检查报告时间点超出视频范围。')
            for field in ['problem','evidence','suggestion','confidence']:
                if not isinstance(issue[field],str):raise ValueError('检查报告格式异常。')
        s.save(folder/'报告.json',report)
    except HTTPError as error:raise ValueError(deepseek_http_message(error.code)) from None
    except (URLError,TimeoutError):raise ValueError('AI检查网络失败，请稍后重试。') from None
    esc=html.escape
    rows=[]
    for issue in report['issues']:
        rows.append(f"<article><h2>{issue['start']}–{issue['end']}秒 · {esc(issue['problem'])}</h2><p>证据：{esc(issue['evidence'])}</p><p>建议：{esc(issue['suggestion'])}</p><small>置信度 {esc(issue['confidence'])}</small></article>")
    page='<meta charset="utf-8"><title>AI成片检查</title><style>body{background:#101719;color:#eef8f2;font:17px/1.8 system-ui;max-width:1000px;margin:40px auto;padding:24px}article{background:#18342a;padding:20px;margin:16px 0;border-radius:12px}h2{font-size:20px}p,small{color:#c2d6cb}</style><h1>AI成片检查</h1><p>'+esc(str(report['summary']))+'</p>'+''.join(rows)+'<h2>检查范围</h2><p>基于每段最多2秒、12帧的连续采样。未分析声音，仍需观看完整视频复核。</p>'
    target=folder/'报告.html';target.write_text(page,encoding='utf-8')
    s.save(batch/'AI检查最新.json',{'报告':str(target),'数据':str(folder/'报告.json')})
    return target
