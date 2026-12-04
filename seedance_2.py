"""Official Ark adapter; account web quota is never used as an API credential."""
import base64,json,mimetypes,re,shutil,time
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.error import HTTPError
BASE='https://ark.cn-beijing.volces.com/api/v3/contents/generations/tasks'
MODEL='doubao-seedance-2-0-260128'
RULES="""Seedance 2.0 专业产品视频固定规范 v2
参考图按上传顺序绑定：图片1固定产品身份，其他图片仅作为对应物体、材质或Logo参考，不将三视图拼版直接拍入成片。
保持产品轮廓、颜色、比例、握法、结构与功能一致；原Logo有参考才使用，贴合真实表面且随透视移动，不漂浮、不重画文字。
分镜节奏：每个镜头严格1–2秒，随后切换到不同景别、角度或演示画面，不用同一画面假切镜。总时长不变；镜头之间产品、手部和食材状态连续。同一完整动作可拆成接触、施力、分离、结果等连续镜头，每镜仍为1–2秒。开瓶可跨多个连续镜头，不要求单镜超过2秒。每镜对白短而自然，可留白，不加速抢读。此规则覆盖旧模板较长单镜的时间安排。
0–3秒用真实动作或结果悬念吸引注意，随后清楚展示接触、施力、分离和结果；短片只选择能完整演示的少量动作，不强塞全部参考食材。
真实商业产品摄影，连贯空间、稳定光线与自然运镜。手指数量、遮挡、工具接触和物体状态连续，不穿模、不瞬移、不恢复已削的皮。
中文口播亲切自然，约每秒3–4字，与当下食材和动作同步；留出操作声，音乐低于人声，不用机械朗读或夸张销售承诺。
无字幕、标题、额外文字或水印；图片中的说明文字不进入画面。Logo只按指定参考呈现。
只调整本版食材、动作、场景和口播；保留固定产品定义及已验证的动作约束。优先完整动作而非复杂镜头。
"""
def prompt(text):
    if text.startswith(RULES):return text
    text=re.sub(r'<Picture (\d+)>',r'图片\1',text)
    text=re.sub(r'</?d>','',text)
    from video_style import PLANNING
    return RULES+'\n节奏与音乐：\n'+PLANNING+'\n本版分镜与对白：\n'+text

def validate_shots(plan):
    shots=plan.get('shots',[])
    if not shots:raise ValueError('豆包缺少分镜，未提交生成。')
    cursor=0.
    for shot in shots:
        start,end=shot.get('start'),shot.get('end')
        if not isinstance(start,(int,float)) or not isinstance(end,(int,float)) or not 1-1e-6<=end-start<=2+1e-6 or abs(start-cursor)>1e-6:
            raise ValueError('豆包每个镜头必须为1–2秒，时间轴须连续；请重新优化策划。')
        cursor=end
    if abs(cursor-plan['duration'])>1e-6:raise ValueError('豆包分镜未覆盖完整时长。')
    return plan

def payload(batch):
    from creative_versions import read
    batch=Path(batch);job=read(batch/'创作任务.json');plan=read(batch/'创作策划.json');duration=plan['duration']
    validate_shots(plan)
    if not 4<=duration<=15 or duration!=int(duration):raise ValueError('Seedance 2.0 需要4–15整数秒，请在创作设置修改；不会自动拆分扣费。')
    from doubao_skill import outgoing_prompt
    from narration_sync import validate as validate_sync
    validate_sync(plan)
    text=(batch/'H3参考包/本视频专属提示词.txt').read_text('utf-8')
    content=[{'type':'text','text':outgoing_prompt(batch,text)}]
    for value in job.get('固定优胜参考图') or job['图片']:
        path=Path(value);mime=mimetypes.guess_type(path.name)[0]
        if mime not in ('image/png','image/jpeg','image/webp'):raise ValueError('参考图仅支持PNG、JPEG、WebP。')
        content.append({'type':'image_url','image_url':{'url':'data:'+mime+';base64,'+base64.b64encode(path.read_bytes()).decode()},'role':'reference_image'})
    if not 2<=len(content)<=10:raise ValueError('需要1–9张参考图。')
    return {'model':job.get('豆包模型') or MODEL,'content':content,'duration':int(duration),'ratio':'9:16','resolution':'720p','generate_audio':True,'watermark':False}

def request(secret,method='GET',task=None,body=None):
    req=Request(BASE+('/'+task if task else ''),json.dumps(body).encode() if body is not None else None,{'Authorization':'Bearer '+secret,'Content-Type':'application/json'},method=method)
    try:
        with urlopen(req,timeout=180) as response:return json.load(response) if method!='DELETE' else {}
    except HTTPError as error:
        raise ValueError('豆包API请求失败 HTTP '+str(error.code)+'；请核对密钥、模型权限与控制台任务。') from None

def submit(batch,secret):
    from creative_versions import save,read
    batch=Path(batch);record=batch/'RunningHub任务.json'
    if record.exists():
        task=read(record).get('taskId')
        if not task:raise ValueError('豆包提交结果待核对，禁止重复扣费。')
        return task
    body=payload(batch)
    (batch/'实际发送提示词.txt').write_text(body['content'][0]['text'],encoding='utf-8')
    # Exclusive durable marker BEFORE network request; ambiguous errors never auto resubmit.
    with record.open('x') as f:json.dump({'provider':'Doubao','host':'ark.cn-beijing.volces.com','提交时间':time.time()},f)
    response=request(secret,'POST',body=body)
    if not response.get('id'):raise ValueError('豆包未返回任务ID，请到火山方舟控制台核对。')
    save(record,{'provider':'Doubao','host':'ark.cn-beijing.volces.com','taskId':response['id'],'提交时间':time.time()})
    return response['id']

def query(secret,task):
    response=request(secret,task=task)
    return {**response,'status':{'succeeded':'SUCCESS','failed':'FAILED','cancelled':'CANCELED','expired':'FAILED'}.get(response.get('status'),response.get('status'))}

def fetch(batch,response):
    from delivery import export_clip
    batch=Path(batch);task=response['id'];dest=batch/'03_H3生成视频'/f'RunningHub_{task}.mp4'
    if not dest.exists():
        url=response.get('content',{}).get('video_url','')
        if not url.startswith('https://'):raise ValueError('豆包成片地址尚未就绪。')
        dest.parent.mkdir(exist_ok=True);tmp=dest.with_suffix('.part')
        with urlopen(url,timeout=180) as stream,tmp.open('wb') as f:shutil.copyfileobj(stream,f)
        if not tmp.stat().st_size:raise ValueError('成片下载为空。')
        tmp.replace(dest)
    export_clip(Path(__file__).resolve().parent,batch,dest)
    return dest
