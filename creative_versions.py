"""Versioned video+image creative workflow. Original references inform planning only."""
import argparse
import base64
import fcntl
import hashlib
import html
import io
import json
import math
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import Request,urlopen


def read(path,default=None):
    path=Path(path)
    return json.loads(path.read_text('utf-8')) if path.exists() else default


def save(path,data):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    temporary=path.with_name(path.name+'.'+secrets.token_hex(5)+'.tmp')
    temporary.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8');temporary.replace(path)


def key(service):
    value=os.environ.get(service.upper()+'_API_KEY','')
    if not value:
        result=subprocess.run(['/usr/bin/security','find-generic-password','-s','H3Studio.'+service,'-a',os.environ.get('USER','user'),'-w'],capture_output=True,text=True)
        value=result.stdout.strip() if result.returncode==0 else ''
    if not value:raise ValueError('请先在生成设置配置 '+service+' 密钥。')
    return value


def project(home):
    config=read(Path(home)/'自动工作.local.json',{})
    root=Path(config.get('素材目录',str(home)))
    root.mkdir(parents=True,exist_ok=True)
    return root,config


def update_queue(root,identity,**fields):
    root=Path(root)
    with (root/'创作队列.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        path=root/'创作队列.json';state=read(path,{})
        row=state.setdefault(identity,{})
        if fields.get('状态') in ('DeepSeek策划','上传并提交中','已提交'):
            row.pop('完成时间',None)
            row.pop('错误',None)
        row.update(fields);save(path,state)


def video(batch):
    batch=Path(batch);task=read(batch/'RunningHub任务.json',{}).get('taskId')
    path=batch/'03_H3生成视频'/f'RunningHub_{task}.mp4'
    if task and path.is_file():return path
    retained=read(batch/'成片保存.json',{})
    saved=Path(retained.get('单条视频',''))
    return saved if task and saved.is_file() else None


def duration_setting(config):
    from channel_settings import duration_value
    value=duration_value(config)
    if value in (None,'','自动'):return None
    try:seconds=float(value)
    except (TypeError,ValueError):raise ValueError('视频时长请填写1–30秒，或选择AI自动。') from None
    if not math.isfinite(seconds) or not 1<=seconds<=30:raise ValueError('视频时长须为1–30秒。')
    return round(seconds*24)/24


def create(home,reference,images,brief,parent=None,feedback='',unlock=False):
    home=Path(home).resolve();root,config=project(home)
    requested=duration_setting(config)
    provider=config.get('视频生成渠道','RunningHub')
    random_duration=bool(config.get('H3随机时长',config.get('随机20到30秒'))) and provider=='RunningHub'
    model_duration=provider=='RunningHub' and config.get('H3时长策略')=='DeepSeek随机20–30秒'
    if model_duration:requested=None
    elif random_duration:requested=20+secrets.randbelow(11)
    if provider=='豆包网页登录' and requested is None:requested=10
    if provider in ('豆包API','豆包网页登录'):
        if requested is None:requested=10
        if not 4<=requested<=15 or requested!=int(requested):raise ValueError('Seedance 2.0单次支持4–15整数秒，请修改创作时长。')
        if provider=='豆包API':key('Doubao')
    if provider=='RunningHub' and config.get('创作功能规则')=='多瓜削皮与笑脸开瓶' and requested is not None and requested<16:
        raise ValueError('多种瓜各削几下再开瓶，需要至少16秒；建议20–30秒，或选AI自动安排。')
    reference=Path(reference).resolve() if reference else None
    if reference and (not reference.is_file() or reference.suffix.lower() not in ('.mp4','.mov','.mkv','.webm','.m4v')):
        raise ValueError('选填的对标视频无效，请更换或清空；只有图片也可以创作。')
    doubao_fixed=read(config.get('豆包固定方案',''),{}) if provider in ('豆包API','豆包网页登录') and not config.get('AI自由策划') else {}
    if doubao_fixed:images=[x['文件'] for x in doubao_fixed['参考图']]
    selected=None
    if config.get('九图模式') and provider=='RunningHub':
        from reference_nine import select
        selected=select(config);images=[x['文件'] for x in selected]
    if not selected and config.get('随机产品颜色') and images:
        from reference_nine import choose_product
        images=list(images);images[0]=choose_product(config)['文件']
    images=[Path(p).resolve() for p in images]
    if not 1<=len(images)<=9 or any(not p.is_file() for p in images):raise ValueError('请选择1–9张产品/食材参考图，第一张必须是产品身份图。')
    with (root/'创作版本.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        index=read(root/'创作版本索引.json',[])
        # Seed the version history with already finished direct image tests for this product.
        if not index:
            for old in sorted((home/'固定基线').glob('*/记录.json'),key=lambda p:p.stat().st_mtime):
                if read(old,{}).get('产品')==config.get('产品') and video(old.parent):index.append(str(old.parent.resolve()))
        baseline=str(Path(parent).resolve()) if parent and video(parent) else next((p for p in reversed(index) if video(p)),None)
        number=len(index)+1
        batch=home/'创作版本'/hashlib.sha256(config.get('产品','产品').encode()).hexdigest()[:12]/f'V{number:03}_{time.time_ns()}'
        batch.mkdir(parents=True)
        source=None
        if reference:
            refdir=batch/'01_对标视频';refdir.mkdir();source=refdir/('参考视频'+reference.suffix.lower());shutil.copy2(reference,source)
        folder=batch/'02_产品三视图';folder.mkdir();assets=[]
        for i,p in enumerate(images,1):
            target=folder/f'参考图_{i:02}{p.suffix.lower()}';shutil.copy2(p,target);assets.append(str(target))
        template=Path(config['固定模板配置']);data=read(template);guide=(template.parent/data['文件']).read_text('utf-8')
        if hashlib.sha256(guide.encode()).hexdigest()!=data['SHA256']:raise ValueError('固定模板校验失败。')
        if selected:
            from reference_nine import identity
            guide=identity(guide,selected)+'\n\nsummary:'+guide.split('summary:',1)[1]
            save(batch/'九图映射.json',selected)
        if config.get('随机产品颜色'):
            guide=re.sub(r'blue-green|blue-handled|blue handle|blue grip', 'reference-colored',guide,flags=re.I)
            guide+='\nProduct handle color comes only from actual Picture 1; keep it unchanged throughout.\n'
        from h3_product_rules import applies,RULES,VERSION
        h3_guard=provider=='RunningHub' and applies(guide)
        if h3_guard:guide+='\n'+RULES
        (batch/'固定产品动作基线.txt').write_text(guide,encoding='utf-8')
        cloud={}
        if provider=='RunningHub':
            graph_source=Path(config.get('固定图文批次',''))/'固定工作流.json'
            if not graph_source.is_file():
                cloud=read(Path(config['云端配置']));graph_source=Path(cloud['graphFile'])
            shutil.copy2(graph_source,batch/'基础工作流.json')
            cloud=read(Path(config['云端配置']))
        pinned={}  # Each new version calls DeepSeek against the immutable scene skeleton.
        if pinned and read(Path(pinned['批次'])/'创作任务.json',{}).get('视频生成渠道','RunningHub')!=provider:pinned={}
        if pinned and h3_guard and read(Path(pinned['批次'])/'创作任务.json',{}).get('H3结构约束版本')!=VERSION:pinned={}
        if pinned and read(Path(pinned['批次'])/'创作任务.json',{}).get('口播同步规范')!='v1':pinned={}
        if pinned and requested is not None:
            fixed_plan=read(pinned.get('策划',''),{})
            if abs(float(fixed_plan.get('duration',-100))-requested)>.05:pinned={}
        if pinned and provider in ('豆包API','豆包网页登录'):
            from seedance_2 import validate_shots
            try:validate_shots(read(pinned.get('策划',''),{}))
            except (ValueError,KeyError,TypeError):pinned={}
        if pinned and not Path(pinned.get('提示词','')).is_file():raise ValueError('固定优胜版原文缺失，请恢复固定文件或勾选重新设计。')
        job={'节奏音乐版本':__import__('video_style').VERSION,'口播表达方向':secrets.choice(['亲切厨房分享，短句有起伏','实用演示带货，先结果再讲功能','轻松好奇提问，功能转折后自然收尾','利落生活好物推荐，少形容词多可见结果']),'随机20到30秒':random_duration,'固定分镜指定文件':config.get('固定分镜指定文件'),'口播同步规范':'v1','H3结构约束版本':VERSION if h3_guard else None,'豆包账号模型':config.get('豆包账号模型','Seedance 2.0 Mini'),'视频生成渠道':provider,'豆包模型':config.get('豆包模型','doubao-seedance-2-0-260128'),'视频类型':config.get('视频类型','功能演示'),'编号':number,'root':str(root),'identity':'creative_'+batch.name,'产品':config.get('产品','产品'),'平台':'AI创作','参考视频':str(source) if source else None,'图片':assets,'创意要求':brief.strip(),'基线版本':baseline,'优化父版':str(parent) if parent else None,'优化反馈':feedback,'指定秒数':requested,'九图模式':bool(selected),'固定优胜版':pinned.get('批次'),'固定优胜提示词':pinned.get('提示词'),'固定优胜SHA256':pinned.get('SHA256'),'固定优胜策划':pinned.get('策划'),'固定优胜参考图':pinned.get('图片',[]),'host':cloud.get('host','www.runninghub.cn'),'workflowId':cloud.get('workflowId',''),'instanceType':cloud.get('instanceType','plus'),'outputNode':cloud.get('outputNode',''),'创建时间':time.time()}
        job['AI自由策划']=bool(config.get('AI自由策划'))
        job['DeepSeek安排时长']=model_duration
        if config.get('固定提示词直出') and provider=='RunningHub':
            fixed=read(config['固定分镜指定文件'])['策划']
            if requested is not None and abs(fixed['duration']-requested)>.05:raise ValueError('全文固定版为25秒，请选择25秒；修改时长需先解除全文固定。')
            save(batch/'全文固定策划.json',fixed)
            shutil.copy2(config['全文固定提示词文件'],batch/'全文固定提示词.txt')
            job['固定提示词直出']=True
            job['全文固定SHA256']=hashlib.sha256((batch/'全文固定提示词.txt').read_bytes()).hexdigest()
        if doubao_fixed:
            fixed=doubao_fixed['策划']
            if abs(fixed['duration']-requested)>.05:raise ValueError('豆包固定分镜与指定时长不一致，需调整对应模板或使用AI策划。')
            save(batch/'全文固定策划.json',fixed)
            shutil.copy2(doubao_fixed['提示词'],batch/'全文固定提示词.txt')
            job['固定提示词直出']=True
            job['全文固定SHA256']=hashlib.sha256((batch/'全文固定提示词.txt').read_bytes()).hexdigest()
        if provider in ('豆包API','豆包网页登录'):
            from doubao_skill import snapshot
            job['豆包策划Skill']=snapshot(home,batch)
        save(batch/'创作任务.json',job)
        if provider=='豆包API':
            from seedance_2 import RULES
            (batch/'Seedance2固定规范.txt').write_text(RULES,encoding='utf-8')
        save(batch/'记录.json',{'产品':job['产品'],'平台':job['平台'],'来源及许可':'用户图片及选填视频，仅用于创意参考；对比对象是生成版本','原片':{**({str(source.relative_to(batch)):str(reference)} if source else {}),**{str(Path(p).relative_to(batch)):str(images[i]) for i,p in enumerate(assets)}},'生成方式':'一键创作','版本编号':number})
        index.append(str(batch));save(root/'创作版本索引.json',index)
        update_queue(root,job['identity'],批次=str(batch),源文件=f'V{number:03} · '+(reference.name if reference else '图片创作'),状态='等待创作',创建时间=job['创建时间'],DeepSeek状态='等待策划')
        config['创作参考视频']=str(reference) if reference else '';config['创作参考图片']=[str(p) for p in images];config['创作要求']=brief;save(home/'自动工作.local.json',config)
    return batch


def image_content(path,label):
    from PIL import Image,ImageOps
    with Image.open(path) as image:
        image=ImageOps.contain(image.convert('RGB'),(960,960));data=io.BytesIO();image.save(data,format='JPEG',quality=82)
    return [{'type':'text','text':label},{'type':'image_url','image_url':{'url':'data:image/jpeg;base64,'+base64.b64encode(data.getvalue()).decode()}}]


def sample_sheet(path,target,count=12):
    import studio as s
    from PIL import Image,ImageOps,ImageDraw
    duration,_=s.probe(Path(path));sheet=Image.new('RGB',(960,math.ceil(count/4)*240),'#121a16');draw=ImageDraw.Draw(sheet);times=[]
    for i in range(count):
        at=duration*(i+.5)/count;frame=target.parent/(target.stem+f'_{i}.png');s.frame(Path(path),at,frame)
        with Image.open(frame) as image:tile=ImageOps.contain(image.convert('RGB'),(240,215))
        x,y=(i%4)*240,(i//4)*240;sheet.paste(tile,(x+(240-tile.width)//2,y));draw.text((x+5,y+218),f'{at:.2f}s',fill='white');times.append(round(at,3))
    sheet.save(target);return duration,times


def ask(content,instruction,usage_dir):
    from costs import record_deepseek
    from studio_extensions import deepseek_http_message
    from urllib.error import HTTPError,URLError
    body={'model':os.environ.get('DEEPSEEK_VISION_MODEL','deepseek-flash'),'thinking':{'type':'disabled'},'max_tokens':10000,'response_format':{'type':'json_object'},'messages':[{'role':'system','content':instruction},{'role':'user','content':content}]}
    secret=key('DeepSeek');request=Request('https://api.deepseek.com/chat/completions',json.dumps(body).encode(),{'Authorization':'Bearer '+secret,'Content-Type':'application/json'})
    try:
        with urlopen(request,timeout=180) as response:result=json.load(response)
    except HTTPError as error:raise ValueError(deepseek_http_message(error.code)) from None
    except (URLError,TimeoutError):raise ValueError('DeepSeek 网络失败，请检查后重试。') from None
    record_deepseek(result,usage_dir)
    choice=result['choices'][0]
    if choice.get('finish_reason')!='stop':raise ValueError('DeepSeek 输出不完整，未提交视频生成。')
    text=choice['message']['content'].strip()
    if text.startswith('```'):text=re.sub(r'^```(?:json)?\s*|\s*```$','',text)
    try:return json.loads(text)
    except json.JSONDecodeError:raise ValueError('DeepSeek 返回的JSON格式异常，未提交视频生成。') from None


def validate_plan(plan,previous=None,requested=None):
    if not isinstance(plan,dict):raise ValueError('策划格式异常。')
    duration=plan.get('duration');shots=plan.get('shots')
    if isinstance(duration,bool) or not isinstance(duration,(float,int)) or not math.isfinite(duration) or not 1<=duration<=30:raise ValueError('创作时长须为1–30秒。')
    if not isinstance(shots,list) or not 1<=len(shots)<=30:raise ValueError('镜头数量异常。')
    for field in ['background','hook','rationale']:
        if not isinstance(plan.get(field),str) or not plan[field].strip():raise ValueError('缺少策划字段：'+field)
    cursor=0.;spoken=''
    for shot in shots:
        a,b=shot.get('start'),shot.get('end')
        if any(isinstance(x,bool) or not isinstance(x,(int,float)) or not math.isfinite(x) for x in [a,b]):raise ValueError('镜头时间格式异常。')
        if abs(a-cursor)>.05 or not a<b<=duration+.05 or b-a<.5:raise ValueError('镜头时间轴不连续或过短。')
        for name in ['visual','voiceover']:
            if not isinstance(shot.get(name),str):raise ValueError('镜头内容格式异常。')
        voice=shot['voiceover'];characters=len(re.findall(r'[\u4e00-\u9fff]',voice))
        if characters>5*(b-a)+1e-6:raise ValueError(f'第{len(spoken)}累计字位置的镜头{a}–{b}秒：台词{characters}字超过{int(5*(b-a)+1e-6)}字，请只缩短此镜台词，正常短句优先。')
        spoken+=voice;cursor=b
    if abs(cursor-duration)>.05:raise ValueError('镜头未覆盖完整时长。')
    if re.search(r'绝对|百分百|永久|不伤手|全网最低|最锋利|保证不|包治',spoken):raise ValueError('口播含未经确认的绝对化承诺。')
    if any(x in json.dumps(plan,ensure_ascii=False) for x in ['<d>','</d>','【']):raise ValueError('策划含控制标签或占位符。')
    if requested is not None and abs(duration-requested)>.05:raise ValueError('策划时长与指定秒数不一致，未提交生成。')
    if previous and requested is None and abs(duration-float(previous.get('duration',-100)))<.5:raise ValueError('新版本时长与上一版相同，请调整后重试。')
    if previous and plan['background'].strip()==previous.get('background','').strip():raise ValueError('新版本场景与上一版相同，请调整后重试。')
    return plan


def plan_version(batch):
    batch=Path(batch);job=read(batch/'创作任务.json');guide=(batch/'固定产品动作基线.txt').read_text('utf-8');folder=batch/'H3参考包';folder.mkdir(exist_ok=True)
    if job.get('固定提示词直出'):
        plan=read(batch/'全文固定策划.json')
        validate_plan(plan,None,job.get('指定秒数'))
        from narration_sync import validate,bindings
        validate(plan)
        save(batch/'创作策划.json',plan)
        save(batch/'食材与口播绑定表.json',bindings(plan))
        save(batch/'策划来源.json',{'方式':'全文固定，未调用DeepSeek','时间':time.time()})
        return plan
    reference=folder/'视频参考宫格.png';duration=None;times=[]
    if job.get('参考视频'):duration,times=sample_sheet(job['参考视频'],reference)
    content=[{'type':'text','text':json.dumps({'创意要求':job['创意要求'],'参考时长':duration,'参考帧时间':times,'固定产品动作基线':guide.split('summary:',1)[0]+'\nPhysical action rules:\n'+guide.split('Physical action rules:',1)[1].split('overall_soundscape:',1)[0],'优化反馈':job['优化反馈'],'要求':('参考视频仅提供节奏与动作证据；有固定策划时不改场景、时长或动作骨架。' if job.get('参考视频') else '仅有静物图片参考，没有对标视频。有固定策划时只写对应口播；无固定策划时建立简单可复用分镜，不得声称看过原视频。')},ensure_ascii=False)}]
    for i,p in enumerate(job['图片'],1):content+=image_content(p,'静物/产品身份参考图 '+str(i))
    if job.get('九图模式'):content.append({'type':'text','text':'本次实际9图编号映射（只使用这些果蔬，不可使用未抽中的）：'+json.dumps(read(batch/'九图映射.json'),ensure_ascii=False)})
    if job.get('九图模式'):content.append({'type':'text','text':'固定分镜模板（除本次映射替换食材和增加中文口播外，保持其时间、场景及动作安排）：'+guide})
    if job.get('参考视频'):content+=image_content(reference,'参考视频按时间顺序的12帧，只作策划参考；成片验收不与它比较。')
    previous=read(Path(job['基线版本'])/'创作策划.json',None) if job.get('基线版本') else None
    if not previous and job.get('基线版本'):
        baseline=Path(job['基线版本']);info=read(baseline/'记录.json',{});scene=read(baseline/'模型生成背景口播.json',{});previous={'duration':info.get('目标秒',-100),'background':scene.get('background',''),'说明':'已完成版本，可能没有结构化策划'}
    if previous:content.append({'type':'text','text':'上一版策划供核对，不要求改变场景或时长；本次固定策划优先：'+json.dumps(previous,ensure_ascii=False)})
    if job.get('优化父版'):
        parent=Path(job['优化父版']);content.append({'type':'text','text':'被优化版本的实际提示词：'+(parent/'H3参考包/本视频专属提示词.txt').read_text('utf-8')})
    from deepseek_creative_rules import BASE,bounds as narration_bounds
    instruction=BASE+' 当前视频类型：'+job.get('视频类型','功能演示')+'。'
    if job.get('九图模式'):
        instruction+=' 九图模式：按当前图片映射使用6种果蔬，Picture8酒瓶、Picture9原Logo；不加入未抽中的果蔬。首次分镜以本次指定时长为准：开头至少2秒产品展示，完整开瓶至少4秒，结尾至少2秒，其余时长分给六种果蔬且每种至少2秒。不得强制30秒。已有本次固定策划则逐字沿用其时间轴和画面，不重新设计。旧模板No speech被全程中文口播覆盖。'
    if job.get('指定秒数') is not None:
        instruction+=f' 用户已指定本版总时长为{job["指定秒数"]}秒，必须精确遵守；可与上一版相同，不得为求差异修改总时长。按此时长优化镜头及口播，不强塞长句。'
    if job.get('视频生成渠道') in ('豆包API','豆包网页登录'):
        from seedance_2 import RULES
        from doubao_skill import planning_rules
        instruction+=planning_rules(batch)
        instruction+=' 当前模型Seedance 2.0，只允许4–15整数秒；当前指定秒数优先。14秒时恰好7镜，每镜2秒。原基线30秒时间表不适用，仅保留产品身份与物理动作。不要强制展示六种果蔬，按时长选少量动作，完整开瓶可跨多个连续短镜，每镜至少2秒，不能保留旧模板单镜4秒以上的规则。'+RULES
    if job.get('H3结构约束版本'):
        from h3_product_rules import RULES
        instruction+=' 以下H3产品结构约束固定不变，分镜不得违背：'+RULES
    from narration_sync import RULES as sync_rules
    from video_style import PLANNING
    instruction+=' '+PLANNING
    from h3_product_rules import applies as is_peeler
    if job.get('视频生成渠道','RunningHub')=='RunningHub' and is_peeler(guide):
        from reference_learning import PLANNING as learned_planning
        instruction+=' '+learned_planning
    instruction+=' '+sync_rules
    from event_sync import PLANNING as event_rules
    instruction+=' '+event_rules
    instruction+=' 本版口播表达方向：'+job.get('口播表达方向','自然厨房分享')+'。开头、开瓶和结尾都必须重新写，不复用示例台词；后段只讲此刻可见的功能和产品优点，不继续报已离开画面的食材。'
    if previous:
        tail=[{'start':x.get('start'),'台词':x.get('voiceover','')} for x in previous.get('shots',[])[-2:]]
        content.append({'type':'text','text':'上一版后段口播，仅用于避免整句照抄，不是本次台词：'+json.dumps(tail,ensure_ascii=False)})
    from fixed_creative_plan import target,RULES as fixed_rules
    fixed_target=None if job.get('AI自由策划') else target(batch,job)
    if not job.get('AI自由策划'):instruction+=' '+fixed_rules
    if job.get('AI自由策划'):
        instruction+=' 本次取消旧固定分镜与台词要求：只保留当前产品身份、正确结构、图片编号和用户明确要求。重新写本次背景、分镜与口播，不需要逐字返回旧模板。动作简单、接触可见、正常速度，保持快节奏，正确镜头不无故大幅改动。'
    if job.get('DeepSeek安排时长'):
        instruction+=' 本次总时长由你在20到30整数秒内随机选择，按该时长安排连续分镜和短口播，不沿用旧25秒或30秒模板。明确返回duration；不要返回范围。'
    if fixed_target:content.append({'type':'text','text':'本次固定策划，食材已轮换，只填口播，不更改其他镜头字段：'+json.dumps(fixed_target,ensure_ascii=False)})
    if fixed_target:content.append({'type':'text','text':'当前每镜口播字数范围：'+json.dumps(narration_bounds(fixed_target),ensure_ascii=False)})
    from voiceover_patch import INSTRUCTION as patch_instruction,merge as merge_voiceovers,warnings as voice_warnings
    if fixed_target:instruction+=' '+patch_instruction
    from planning_contract import rules as contract_rules,validate as validate_contract
    instruction+='\n'+contract_rules(job.get('视频生成渠道','RunningHub'),job.get('九图模式',False))
    save(batch/'DeepSeek策划输入快照.json',{'system':instruction,'文字输入':[x for x in content if x.get('type')=='text'],'图片数量':sum(x.get('type')=='image_url' for x in content)})
    draft=ask(content,instruction,batch/'费用')
    save(batch/'创作策划_模型原始返回.json',draft)
    def checked(value):
        value=merge_voiceovers(value,fixed_target)
        validate_contract(value,job.get('视频生成渠道','RunningHub'))
        validate_plan(value,None,job.get('指定秒数'))
        if job.get('DeepSeek安排时长') and (not 20<=value['duration']<=30 or value['duration']!=int(value['duration'])):raise ValueError('H3需由DeepSeek选择20–30整数秒。')
        from fixed_creative_plan import check
        check(value,fixed_target)
        from narration_sync import validate as validate_sync
        validate_sync(value)
        from event_sync import validate as validate_events
        validate_events(value)
        if previous and not job.get('优化反馈'):
            for current,old in zip(value['shots'][-2:],previous.get('shots',[])[-2:]):
                normalized=lambda text:re.sub(r'[^\u4e00-\u9fffA-Za-z0-9]','',text)
                if normalized(current['voiceover']) and normalized(current['voiceover'])==normalized(old.get('voiceover','')):raise ValueError('后段口播请重新写：开瓶和收尾不能整句复用上一版，画面不变。')
        if job.get('视频生成渠道') in ('豆包API','豆包网页登录'):
            from seedance_2 import validate_shots
            validate_shots(value)
        if job.get('九图模式'):
            if value['shots'][0]['start']!=0 or value['shots'][0]['end']>3.05 or not value['shots'][0]['voiceover'].strip():raise ValueError('九图版必须有0–3秒开场口播。')
            selected=read(batch/'九图映射.json');combined=' '.join(x['visual'].lower() for x in value['shots'])
            for row in selected:
                if row['角色']=='果蔬' and row['英文'].lower() not in combined:raise ValueError('策划缺少本次抽中的果蔬：'+row['名称'])
        if job.get('视频生成渠道','RunningHub')=='RunningHub' and 'Two or three strokes per ingredient are allowed' in guide:validate_multi_actions(value)
        return value
    try:plan=checked(draft)
    except ValueError as error:
        save(batch/'创作策划_校验失败.json',{'错误':str(error),'时间':time.time()})
        # A single bounded repair. Preserve identity/action constraints and save evidence.
        bounds=narration_bounds(fixed_target or draft)
        repair_content=content+[{'type':'text','text':'必须逐镜检查全部台词，不只改首条报错。硬上限为floor(每镜秒数×5)，不计标点。建议字数范围：'+json.dumps(bounds,ensure_ascii=False)+'。上一份策划未通过校验：'+str(error)+'。仅修正不合格字段，按镜头顺序使用数值start/end，从0秒连续到duration，不允许重叠、空档或少于0.5秒的镜头。保持正常语速、食材口播对应和完整开瓶；豆包每镜至少2秒，开瓶可跨多个连续镜头。上一份JSON：'+json.dumps(draft,ensure_ascii=False)}]
        fixed=ask(repair_content,instruction+' 这是一次纠错，不扩展创意。'+(patch_instruction if fixed_target else '返回修正后的完整策划JSON。'),batch/'费用')
        save(batch/'创作策划_纠错返回.json',fixed)
        plan=checked(fixed)
    from narration_sync import bindings
    save(batch/'食材与口播绑定表.json',bindings(plan))
    save(batch/'口播字数提醒.json',voice_warnings(plan))
    from fixed_creative_plan import persist
    if not job.get('AI自由策划'):persist(job,plan)
    save(batch/'创作策划.json',plan);return plan


def validate_multi_actions(plan):
    foods=[(r'冬瓜',r'winter melon|wax gourd'),(r'西瓜',r'watermelon'),(r'哈密瓜',r'hami melon|cantaloupe|muskmelon'),(r'南瓜',r'pumpkin')]
    seen=set();opening=False
    for shot in plan['shots']:
        visual=shot['visual'].lower();voice=shot['voiceover']
        for chinese,english in foods:
            if re.search(chinese,voice) and not re.search(english,visual):raise ValueError('口播与食材画面不对应：'+voice)
            if re.search(english,visual) and re.search(r'peel|stroke|scrap',visual):seen.add(chinese)
        if re.search(r'开瓶|瓶盖|撬',voice) and not re.search(r'bottle|crown.cap',visual):raise ValueError('开瓶口播没有对应开瓶画面。')
        if re.search(r'bottle|crown.cap',visual) and re.search(r'\blever(?:ing)?\b|\bpry(?:ing)?\b|hooks? under|engag(?:e|es|ing).*cap|cap.*lifts? free',visual):
            if shot['end']-shot['start']<4:raise ValueError('撬瓶盖镜头不足4秒，未提交。')
            if not re.search(r'smile|mouth',visual):raise ValueError('开瓶必须明确用笑脸开口，未提交。')
            opening=True
    if len(seen)<2:raise ValueError('本版要求至少两种瓜的削皮镜头，未提交。')
    if not opening:raise ValueError('缺少笑脸开口撬瓶盖镜头，未提交。')


def render(guide,plan,has_video=True):
    from subtitle_policy import enforce
    if 'subject_definitions:' not in guide or 'Physical action rules:' not in guide:raise ValueError('固定基线缺少产品定义或动作规则。')
    identity=guide.split('summary:',1)[0]
    # Replace stale image-role definitions from older sheets, keep the actual Subject definitions literal.
    positions=[identity.find(x) for x in ['Picture 2 is a single','Picture 2 contains static','Pictures 3 onward'] if x in identity]
    if positions:identity=identity[:min(positions)]
    physical=guide.split('Physical action rules:',1)[1].split('overall_soundscape:',1)[0].strip()
    # Guard appended to the baseline is rendered once below, never inside legacy physical prose.
    physical=physical.split('H3固定削皮器结构约束',1)[0].strip()
    from h3_product_rules import applies,RULES
    if applies(guide):physical=RULES
    role=('The last image is a video-derived chronological contact sheet for action rhythm.' if has_video else 'All images are static object references; no video or chronological action grid has been provided. Design the scene and motion from the script, without implying an observed source action.')
    parts=[identity.strip(),'Reference image roles:\nPicture 1 is the product identity sheet. Subsequent images are static identity/context references. '+role+' These are references only. Never render a grid, labels, white catalog background or duplicate tools. Use only the ingredient explicitly named in each shot. Use only the product functions explicitly present in the fixed identity/action baseline.',f'summary:\nExactly {plan["duration"]} seconds, vertical 9:16 realistic kitchen demonstration. '+plan['background'],'detailed_description:']
    for i,shot in enumerate(plan['shots'],1):
        visual=shot['visual']
        # Contact instruction is global, not repeated in every slot.
        from ingredient_slots import CONTACT
        visual=visual.replace(CONTACT,'')
        parts.append(f'[Shot {i}] {shot["start"]}–{shot["end"]} seconds. {visual}\nVoiceover: <d>[Chinese] {shot["voiceover"]}</d>')
    if any(s.get('参考图编号') for s in plan['shots']):
        from ingredient_slots import CONTACT
        parts.append('Peeling contact rule for every ingredient shot:\n'+CONTACT)
    if 'peeler' in identity.lower() and 'smile' in identity.lower():parts.append('Bottle-opener function supplied by the user: the smile-shaped mouth cutout is a crown-cap opener. Follow the fixed baseline: when opening is required, the lower smile-mouth opening engages beneath the crown-cap rim before levering. Never use the peeling blade or handle hanging hole.')
    parts+=['Physical action rules:\n'+physical,'overall_soundscape:\nOne consistent adult Mandarin female voice suitable for a short-form kitchen product demonstration: warm, approachable, clear, relaxed but lively, with natural pitch variation, conversational phrasing and gentle emphasis on visible results. No robotic reading, announcer shouting, exaggerated sales chant or monotone enumeration. Read only tagged Chinese lines once, with short breath pauses and room for action sounds; never stretch syllables, repeat words or rush the ending. Match each line to its ingredient and finish it within the shot. Off-screen voice only. Keep voice foregrounded and stable across cuts. Soft realistic peeling sounds only at blade contact, one cap pop at actual release. No harsh metallic snips for the peeler. No invented speech or subtitles.','non_diegetic_music:\nA very quiet light, clean rhythmic instrumental bed without vocals, suitable for a warm kitchen demonstration. Music automatically ducks under speech, never masks consonants, and does not force a faster speaking rhythm. Preserve subtle room tone and synchronized scraping/cap sounds; avoid sudden loud hits or abrupt volume changes.']
    from h3_product_rules import applies,RULES
    # Peeler rules already replace legacy physical prose above.
    from narration_sync import contract
    parts.append(contract(plan))
    from event_sync import RENDER as event_order
    parts.append(event_order+' Opening narration must concern the visible product or peeling only; bottle-opening narration belongs ONLY to the later bottle shot. Do not move the later cap-opening dialogue to the beginning.')
    from video_style import MUSIC,PACE
    parts=[x for x in parts if not x.startswith('non_diegetic_music:')]
    parts.extend(['Pacing direction:\n'+PACE,'non_diegetic_music:\n'+MUSIC])
    if applies(guide):
        from reference_learning import VISUAL
        parts.append(VISUAL)
    rendered=enforce('\n\n'.join(parts))
    if '<Picture 9>' in identity:
        rendered+='\nClosing logo exception: reproduce only the original Picture 9 logo as a small static brand mark in the closing frame; preserve glyphs and colors. No other captions, titles or spoken subtitles.\n'
    return rendered


def prepare_graph(batch,plan,prompt):
    batch=Path(batch)
    if read(batch/'创作任务.json',{}).get('视频生成渠道') in ('豆包API','豆包网页登录'):
        from seedance_2 import prompt as seed_prompt,RULES
        folder=batch/'H3参考包';folder.mkdir(exist_ok=True)
        job=read(batch/'创作任务.json')
        if not job.get('固定优胜版') and not job.get('固定提示词直出'):
            guide=(batch/'固定产品动作基线.txt').read_text('utf-8')
            identity=guide.split('summary:',1)[0].split('<Subject 2>',1)[0]
            physical=guide.split('Physical action rules:',1)[1].split('overall_soundscape:',1)[0]
            from narration_sync import contract
            prompt=identity+'\nPhysical action rules:\n'+physical+'\n图片顺序仅作静态参考，不要求每张都入镜。\n'+json.dumps(plan,ensure_ascii=False)+contract(plan)
        (folder/'本视频专属提示词.txt').write_text(prompt if job.get('固定提示词直出') else seed_prompt(prompt),encoding='utf-8')
        (batch/'Seedance2固定规范.txt').write_text(RULES,encoding='utf-8')
        save(batch/'runninghub.local.json',{'provider':'Doubao'})
        return

    batch=Path(batch);job=read(batch/'创作任务.json');folder=batch/'H3参考包';folder.mkdir(exist_ok=True);g=read(batch/'基础工作流.json');images=job.get('固定优胜参考图') or job['图片']+([str(folder/'视频参考宫格.png')] if job.get('参考视频') else [])
    if job.get('九图模式'):images=job['图片']
    if job.get('固定优胜参考图'):
        copied=[]
        for i,path in enumerate(images):
            source=Path(path);target=folder/f'固定优胜参考_{i}{source.suffix.lower()}'
            if not target.exists():shutil.copy2(source,target)
            copied.append(str(target))
        images=copied
    nodes=['950'+str(i) for i in range(len(images))]
    for nid in ['7','14']:
        for name in list(g[nid]['inputs']):
            if name.startswith('ref_images.'):del g[nid]['inputs'][name]
        for i,node in enumerate(nodes):g[nid]['inputs']['ref_images.ref_image_'+str(i)]=[node,0]
        g[nid]['inputs']['prompt']=prompt
    for nid in list(g):
        if nid.isdigit() and 9500<=int(nid)<=9599:del g[nid]
    for nid in nodes:g[nid]={'class_type':'LoadImage','inputs':{'image':''}}
    g['27']['inputs']['value']=plan['duration'];g['9200']['inputs']['length']=round(plan['duration']*24);g['9201']['inputs']['duration']=plan['duration'];g[job['outputNode']]['inputs']['filename_prefix']=f'小顽意_创作V{job["编号"]}_{plan["duration"]}秒'
    for node in g.values():
        for name in ['noise_seed','seed']:
            if name in node.get('inputs',{}):node['inputs'][name]=secrets.randbits(48)
    save(batch/'生成工作流.json',g)
    prompt_file=folder/'本视频专属提示词.txt';prompt_file.write_text(prompt,encoding='utf-8')
    inputs=[{'nodeId':nid,'fieldName':'image','file':str(Path(p).relative_to(batch))} for nid,p in zip(nodes,images)]
    inputs += [{'nodeId':nid,'fieldName':'prompt','textFile':str(prompt_file.relative_to(batch))} for nid in ['7','14']]
    save(batch/'runninghub.local.json',{'host':job['host'],'workflowId':job['workflowId'],'instanceType':job['instanceType'],'outputNode':job['outputNode'],'graphFile':'生成工作流.json','inputs':inputs,'cancelFile':str(Path(job['root'])/'取消请求'/f'{job["identity"]}.json')})
    info=read(batch/'记录.json');info['目标秒']=plan['duration'];save(batch/'记录.json',info)


def inspect_current(batch):
    batch=Path(batch)
    with (batch/'AI单片检查.lock').open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise ValueError('AI正在检查这条成片，请等待完成。')
        latest=read(batch/'AI单片检查最新.json',{})
        if latest and latest.get('检查规范版本')=='audio-visual-v2' and Path(latest['报告']).is_file():return Path(latest['报告'])
        clip=video(batch)
        if not clip:raise ValueError('请先等成片下载完成。')
        folder=batch/'AI单片检查'/str(time.time_ns());folder.mkdir(parents=True)
        duration,times=sample_sheet(clip,folder/'当前成片.png',24)
        content=[{'type':'text','text':f'当前成片时长{duration:.2f}秒，采样时间点{times}。只检查这一条生成视频。'}]
        content+=image_content(folder/'当前成片.png','当前成片连续时间采样')
        job=read(batch/'创作任务.json',{})
        images=job.get('图片',[])
        if not images:
            local=read(batch/'runninghub.local.json',{})
            images=[str(batch/x['file']) for x in local.get('inputs',[]) if 'file' in x][:1]
        for image in images[:1]:content+=image_content(image,'产品身份依据，只核对产品外观')
        from narration_sync import evidence
        sync=evidence(batch,clip,read(batch/'创作策划.json',{}))
        content.append({'type':'text','text':'本条实际音频识别证据（来源见记录）：'+json.dumps(sync,ensure_ascii=False)})
        if sync.get('实际口播时间点'):
            import studio as station
            from narration_sync import FOODS
            samples=[]
            for row in sync.get('实际口播时间点',[]):
                if row.get('食材') or any(name in row['text'] for name in FOODS):
                    at=min(max(0,float(row['second'])+float(row['duration'])/2),max(0,duration-.05))
                    if all(abs(at-old)>.4 for old in samples):
                        target=folder/f'食材口播同期_{len(samples)+1}.png';station.frame(clip,at,target)
                        content+=image_content(target,f'实际口播“{row["text"]}”对应约{at:.2f}秒的成片画面；仅据画面核对，不以计划代替证据。');samples.append(at)
                    if len(samples)>=6:break
        from prompt_review import submitted_prompt
        content.append({'type':'text','text':'实际提交提示词，仅代表创作意图，不能作为实际画面证据：'+submitted_prompt(batch)})
        report=ask(content,'只检查当前AI生成成片，不和任何原视频或上一版比较。根据带时间点的采样画面检查产品变形、手指异常、工具接触与动作因果、食材凭空分离、重复动作、穿模、场景不连续、画面字幕。若参考产品为笑脸削皮器，重点核对开瓶镜头是否保留完整原刀头、顶端削皮刃、两个眼孔和原尺寸封闭笑脸孔；不得扩大笑脸、删去刀头或变成C形缺口。检查原开瓶结构是否先卡住盖沿再撬起、盖子是否提前悬空或穿过实心金属；看不到接触点则说明无法确认，不臆测。Logo为次要问题。只报告有证据的问题，不编造。根据实际问题给局部提示词优化建议，保留正确产品结构和正常动作，不建议无关的大幅改写。输入包含采样画面与带来源的口播识别结果（如成功）。识别成功时，逐项按实际台词时间核对同一时间采样画面的食材与动作，报告说苹果却削冬瓜、台词跨食材切换等有证据的错配；ASR未识别到某时段不代表该时段静音、没有解说或漏读，绝对不能仅凭ASR缺失报告漏读；ASR错字或采样间隙只能列疑点。识别未完成时必须在limitations注明无法验证音画同步，不能当作通过。你没有直接听音频，不评判音色和音质；不能声称逐帧检查通过或保证没有穿帮。返回JSON：summary字符串，issues数组（每项start/end秒、problem、evidence、suggestion、confidence为high/medium/low），prompt_suggestions字符串数组，limitations字符串数组。',batch/'费用')
        if not isinstance(report.get('summary'),str) or not isinstance(report.get('issues'),list):raise ValueError('AI检查返回格式异常。')
        for row in report['issues']:
            a,b=row.get('start'),row.get('end')
            if any(isinstance(x,bool) or not isinstance(x,(int,float)) or not math.isfinite(x) for x in [a,b]) or not 0<=a<=b<=duration+.1:raise ValueError('AI检查时间点越界。')
            for field in ['problem','evidence','suggestion','confidence']:
                if not isinstance(row.get(field),str):raise ValueError('AI检查问题格式异常。')
        for field in ['prompt_suggestions','limitations']:
            if not isinstance(report.get(field),list) or any(not isinstance(x,str) for x in report[field]):raise ValueError('AI检查建议格式异常。')
        save(folder/'报告.json',report)
        rows=''.join(f'<article><h3>{x["start"]}–{x["end"]}秒 · {html.escape(x["problem"])}</h3><p>证据：{html.escape(x["evidence"])}</p><p>优化：{html.escape(x["suggestion"])}</p></article>' for x in report['issues'])
        suggestions='<br>'.join(html.escape(x) for x in report['prompt_suggestions'])
        target=folder/'报告.html';target.write_text('<meta charset="utf-8"><title>AI检查成片与提示词建议</title><style>body{background:#0c1913;color:#eef8ef;font:17px/1.8 system-ui;max-width:960px;margin:30px auto;padding:20px}article{background:#183f2c;padding:18px;margin:14px 0}</style><h1>AI检查当前成片</h1><p>'+html.escape(report['summary'])+'</p>'+rows+'<h2>提示词优化建议</h2><p>'+suggestions+'</p><p>采样画面与语音转写时间核对；未直接听辨音色，识别可能错漏，仍需完整观看。</p>',encoding='utf-8')
        save(batch/'AI单片检查最新.json',{'报告':str(target),'数据':str(folder/'报告.json'),'检查规范版本':'audio-visual-v2'});return target


def comparison(batch,baseline=None):
    batch=Path(batch)
    with (batch/'版本对比.lock').open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise ValueError('这条版本对比已在运行，请等待完成。')
        latest=read(batch/'版本对比最新.json',{})
        if latest and (baseline is None or str(Path(baseline).resolve())==latest.get('上一版')):
            path=Path(latest['报告'])
            if path.is_file():return path
        return _comparison(batch,baseline)


def _comparison(batch,baseline=None):
    batch=Path(batch);job=read(batch/'创作任务.json',{});baseline=Path(baseline or job.get('基线版本') or '')
    if not video(batch):raise ValueError('当前版本尚未下载完成。')
    if not video(baseline):raise ValueError('暂无上一版已完成视频，请先预览当前版本。')
    if baseline.resolve()==batch.resolve():raise ValueError('不能与自身比较。')
    folder=batch/'版本对比'/str(time.time_ns());folder.mkdir(parents=True)
    content=[];durations={}
    for label,b in [('上一版',baseline),('当前版',batch)]:
        sheet=folder/(label+'.png');duration,times=sample_sheet(video(b),sheet);durations[label]=duration
        content += [{'type':'text','text':f'{label}，实际时长{duration:.2f}秒，12个采样时间点：{times}'}]+image_content(sheet,label+'生成视频采样')
        prompt=b/'H3参考包/本视频专属提示词.txt'
        if not prompt.exists():prompt=next(b.glob('固定提示词*.txt'),None)
        if prompt:content.append({'type':'text','text':label+'提示词（只是意图，不能当成视频实际发生的证据）：'+prompt.read_text('utf-8')})
    for p in job.get('图片',[])[:1]:content+=image_content(p,'产品身份依据')
    instruction='''只比较两版AI生成视频，不读取或对比原参考视频。列出当前版比上一版改善了什么、退步了什么及仍存问题：产品外形稳定、手部、接触-动作-分离因果、重复动作、食材完整性、字幕、场景和视觉节奏；Logo问题次于主要画面。输入只有采样图和提示词，不是完整视频/声音。不能据提示词认定实际口播正确，不能宣称听过音频、动作全程通过或保证爆款。证据不足标记不确定，不强行选新版本。返回JSON：summary字符串；improvements和regressions数组，每项dimension、previous_start/previous_end（上一版秒）、current_start/current_end（当前版秒）、evidence、confidence（high/medium/low）；issues数组每项start/end（当前秒）、problem、suggestion、confidence；recommendation是current/previous/tie/uncertain之一；reason字符串；limitations字符串数组。AI推荐只作参考，最终由用户点满意固定。'''
    report=ask(content,instruction,batch/'费用')
    if report.get('recommendation') not in ['current','previous','tie','uncertain']:raise ValueError('版本对比推荐格式异常。')
    for field in ['summary','reason']:
        if not isinstance(report.get(field),str):raise ValueError('版本对比摘要格式异常。')
    for field in ['improvements','regressions','issues','limitations']:
        if not isinstance(report.get(field),list):raise ValueError('版本对比列表格式异常。')
    for field in ['improvements','regressions']:
        for row in report[field]:
            for prefix,label in [('previous','上一版'),('current','当前版')]:
                a,b=row.get(prefix+'_start'),row.get(prefix+'_end')
                if any(isinstance(x,bool) or not isinstance(x,(int,float)) or not math.isfinite(x) for x in [a,b]) or not 0<=a<=b<=durations[label]+.1:raise ValueError('版本对比时间越界。')
    for row in report['issues']:
        a,b=row.get('start'),row.get('end')
        if any(isinstance(x,bool) or not isinstance(x,(int,float)) or not math.isfinite(x) for x in [a,b]) or not 0<=a<=b<=durations['当前版']+.1:raise ValueError('问题时间越界。')
    report.update({'上一版':str(baseline.resolve()),'当前版':str(batch.resolve())});save(folder/'报告.json',report)
    # Copy both outputs into the report's directory for a local, portable side-by-side preview.
    for label,b in [('上一版',baseline),('当前版',batch)]:
        dest=folder/(label+'.mp4')
        try:os.link(video(b),dest)
        except OSError:shutil.copy2(video(b),dest)
    escaped=html.escape(json.dumps(report,ensure_ascii=False,indent=2))
    page=f'''<meta charset="utf-8"><title>生成版本对比</title><style>body{{background:#0b1712;color:#e9f8ee;font:16px/1.7 system-ui;margin:30px}}.videos{{display:flex;gap:20px}}video{{width:45vw;max-height:65vh}}pre{{white-space:pre-wrap;background:#153a29;padding:20px;border-radius:12px}}</style><h1>上一版与当前版</h1><p>只比较生成版本。采样检查不替代完整观看；未分析声音。AI推荐不会自动固定或生成下一版。</p><div class="videos"><div>上一版<br><video controls src="上一版.mp4"></video></div><div>当前版<br><video controls src="当前版.mp4"></video></div></div><pre>{escaped}</pre>'''
    (folder/'报告.html').write_text(page,encoding='utf-8');save(batch/'版本对比最新.json',{'报告':str(folder/'报告.html'),'数据':str(folder/'报告.json'),'上一版':str(baseline.resolve())});return folder/'报告.html'


def fix_winner(home,batch):
    batch=Path(batch).resolve();root,config=project(home)
    if not video(batch):raise ValueError('请先等待本版成片下载。')
    from prompt_review import submitted_prompt
    text=submitted_prompt(batch);folder=Path(home)/'固定优胜版'/f'{time.time_ns()}'
    folder.mkdir(parents=True);(folder/'固定提示词.txt').write_text(text,encoding='utf-8')
    for name in ['创作策划.json','生成工作流.json','runninghub.local.json']:
        if (batch/name).is_file():shutil.copy2(batch/name,folder/name)
    plan=read(batch/'创作策划.json')
    if not plan:
        shots=[]
        for match in re.finditer(r'\[Shot \d+\]\s*([\d.]+)[–—-]([\d.]+) seconds\.\s*(.*?)Voiceover: <d>\[Chinese\] (.*?)</d>',text,re.S):
            shots.append({'start':float(match[1]),'end':float(match[2]),'visual':match[3].strip(),'voiceover':match[4].strip()})
        if not shots:raise ValueError('无法提取本版时间轴，请保留完整的已提交提示词。')
        plan={'duration':shots[-1]['end'],'background':read(batch/'模型生成背景口播.json',{}).get('background','Preserve the accepted scene exactly.'),'hook':'保留已验收口播','rationale':'复用用户固定版本','shots':shots}
    save(folder/'创作策划.json',plan)
    images=[];assets=folder/'参考图';assets.mkdir()
    local=read(batch/'runninghub.local.json')
    for i,binding in enumerate(x for x in local['inputs'] if 'file' in x):
        source=(batch/binding['file']).resolve();target=assets/f'{i:02}{source.suffix.lower()}';shutil.copy2(source,target);images.append(str(target))
    record={'批次':str(batch),'提示词':str(folder/'固定提示词.txt'),'SHA256':hashlib.sha256(text.encode()).hexdigest(),'策划':str(folder/'创作策划.json'),'图片':images,'时间':time.time()}
    save(root/'创作优胜版.json',record);save(batch/'提示词验收.json',{'状态':'满意，已固定优胜版',**record});return folder


def run(batch):
    import runninghub as rh
    batch=Path(batch).resolve();job=read(batch/'创作任务.json');root=Path(job['root']);identity=job['identity'];cancel=root/'取消请求'/f'{identity}.json'
    with (batch/'运行.lock').open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:return
        def state(status,**extra):update_queue(root,identity,状态=status,**extra)
        def wait_cloud(seconds=20):
            deadline=time.monotonic()+seconds
            while time.monotonic()<deadline:
                if cancel.exists():return
                time.sleep(min(.2,max(0,deadline-time.monotonic())))
        def check_cancel():
            if cancel.exists():state('已取消',DeepSeek状态='已取消',完成时间=time.time());return True
            return False
        try:
            if cancel.exists() and (batch/'RunningHub任务.json').exists():
                from cancellation import cloud_state
                sent=False
                while True:
                    status,sent=cloud_state(batch,key('Doubao' if job.get('视频生成渠道')=='豆包API' else 'RunningHub'),sent);state(status,DeepSeek状态='已取消')
                    if status in ['已取消','云端失败','云端已完成，后续已取消','云端任务不存在，后续已取消']:return
                    time.sleep(2)
            if check_cancel():return
            state('读取固定提示词' if job.get('固定提示词直出') else 'DeepSeek策划',开始时间=read(root/'创作队列.json',{}).get(identity,{}).get('开始时间',time.time()))
            plan=read(batch/'创作策划.json')
            if not plan:
                pinned=job.get('固定优胜版')
                if pinned:
                    plan=read(job['固定优胜策划']) if job.get('固定优胜策划') else read(Path(pinned)/'创作策划.json')
                    if not plan:raise ValueError('固定优胜版缺少可复用策划，请开启重新创作。')
                    from prompt_review import submitted_prompt
                    frozen=job.get('固定优胜提示词')
                    prompt=Path(frozen).read_text('utf-8') if frozen else submitted_prompt(pinned)
                    if job.get('固定优胜SHA256') and hashlib.sha256(prompt.encode()).hexdigest()!=job['固定优胜SHA256']:raise ValueError('固定优胜版提示词校验失败。')
                    save(batch/'创作策划.json',plan)
                    sample_sheet(job['参考视频'],batch/'H3参考包/视频参考宫格.png') if job.get('参考视频') and (batch/'H3参考包').exists() else None
                else:
                    if not job.get('固定提示词直出') and (batch/'策划请求已发起.json').exists():raise ValueError('上次策划请求结果待核对，请创建新版本，不自动重复收费。')
                    if not job.get('固定提示词直出'):save(batch/'策划请求已发起.json',{'时间':time.time()})
                    plan=plan_version(batch);prompt=frozen_prompt(batch,job,plan)
                if check_cancel():return
                (batch/'H3参考包').mkdir(exist_ok=True)
                if job.get('参考视频') and not (batch/'H3参考包/视频参考宫格.png').exists():sample_sheet(job['参考视频'],batch/'H3参考包/视频参考宫格.png')
                prepare_graph(batch,plan,prompt)
            elif not (batch/'runninghub.local.json').exists():prepare_graph(batch,plan,frozen_prompt(batch,job,plan))
            if check_cancel():return
            if job.get('视频生成渠道')=='豆包网页登录':
                from doubao_skill import export_account_package
                folder=export_account_package(batch)
                state('待豆包客户端接管',DeepSeek状态='Skill、提示词、参考图已就绪，尚未发送',发送包=str(folder))
                return
            state('上传并提交中',DeepSeek状态='策划已完成')
            doubao=job.get('视频生成渠道')=='豆包API'
            secret=key('Doubao' if doubao else 'RunningHub');record=batch/'RunningHub任务.json';cloud=read(batch/'runninghub.local.json')
            if record.exists():
                task=read(record).get('taskId')
                if not task:raise ValueError('提交结果待核对，禁止重复提交。')
            else:
                if doubao:
                    from seedance_2 import submit
                    task=submit(batch,secret)
                else:task=rh.submit(batch,cloud,job['host'],secret,record)
            state('已提交',提交时间=record.stat().st_mtime,计费尝试=1)
            sent=False
            while True:
                if cancel.exists():
                    from cancellation import cloud_state
                    status,sent=cloud_state(batch,secret,sent);state(status,DeepSeek状态='已取消')
                    if status in ['已取消','云端失败','云端已完成，后续已取消','云端任务不存在，后续已取消']:return
                    time.sleep(2)
                    continue
                try:
                    if doubao:
                        from seedance_2 import query
                        response=query(secret,task)
                    else:response=rh.post(job['host'],secret,'/openapi/v2/query',{'taskId':task})
                except (OSError,ValueError) as error:
                    state('已提交',DeepSeek状态='云端查询断线，20秒后自动续查',查询错误=str(error).replace(secret,'[redacted]')[:300])
                    wait_cloud()
                    continue
                save(batch/'云端状态.json',response);status=response.get('status')
                if status=='SUCCESS':
                    
                    try:
                        if doubao:
                            from seedance_2 import fetch
                            downloaded=fetch(batch,response)
                        else:downloaded=rh.fetch(batch,job['host'],secret,task,job['outputNode'],0)
                        if not downloaded:raise ValueError('云端成片尚未就绪。')
                    except (OSError,ValueError) as error:
                        state('云端完成，下载重试中',DeepSeek状态='20秒后自动续传',查询错误=str(error).replace(secret,'[redacted]')[:300])
                        wait_cloud()
                        continue
                    state('已下载',完成时间=time.time(),下载完成时间=time.time());break
                if status in ['FAILED','CANCELLED','CANCELED']:state('云端失败' if status=='FAILED' else '已取消',错误=str(response.get('failedReason') or response.get('errorMessage') or response.get('error')),完成时间=time.time());return
                wait_cloud()
            if cancel.exists():return
            try:
                state('AI检查成片',DeepSeek状态='AI检查中')
                if not (batch/'AI单片检查最新.json').exists():
                    if (batch/'AI单片检查请求已发起.json').exists():raise ValueError('上次检查结果待核对，未自动重复调用。')
                    save(batch/'AI单片检查请求已发起.json',{'时间':time.time()});inspect_current(batch)
                latest=read(batch/'AI单片检查最新.json',{})
                report=read(latest.get('数据',''),{}) if latest.get('数据') else {}
                issues=[x for x in report.get('issues',[]) if x.get('confidence') in ('high','medium')]
                state('已下载',DeepSeek状态='AI发现问题，待修正' if issues else 'AI检查完成，仍需观看确认',AI问题数=len(issues))
            except Exception as error:state('已下载',DeepSeek状态='AI检查未完成',DeepSeek错误=str(error)[:500])
        except Exception as error:
            status='提交待核对' if (batch/'RunningHub任务.json').exists() else '处理失败'
            state(status,错误=str(error)[:700],完成时间=time.time())




def previous(home,batch):
    batch=Path(batch).resolve();job=read(batch/'创作任务.json',{})
    if job.get('基线版本') and video(job['基线版本']):return Path(job['基线版本'])
    root,config=project(home);index=read(root/'创作版本索引.json',[])
    if str(batch) in index:
        older=index[:index.index(str(batch))]
    else:
        older=[str(p.parent.resolve()) for p in sorted((Path(home)/'固定基线').glob('*/记录.json'),key=lambda p:p.stat().st_mtime) if p.parent.resolve()!=batch and read(p,{}).get('产品')==read(batch/'记录.json',{}).get('产品') and p.stat().st_mtime<(batch/'记录.json').stat().st_mtime]
    return next((Path(p) for p in reversed(older) if video(p)),None)


def launch(home,batch):
    batch=Path(batch)
    with (batch/'创作运行日志.txt').open('a') as log:
        environment=dict(os.environ);environment['PATH']=str(Path(home)/'runtime')+os.pathsep+str(Path(home)/'.venv/bin')+os.pathsep+environment.get('PATH','')
        return subprocess.Popen([sys.executable,str(Path(home)/'creative_versions.py'),str(batch)],cwd=home,stdout=log,stderr=log,start_new_session=True,env=environment)


def delete_version(home,batch):
    batch=Path(batch).resolve();home=Path(home).resolve();job=read(batch/'创作任务.json')
    if not batch.is_relative_to(home/'创作版本'):raise ValueError('仅能清理创作版本目录。')
    root=Path(job['root']);path=root/'创作队列.json'
    with (root/'创作队列.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX);state=read(path,{})
        row=state.get(job['identity'],{})
        if row.get('状态') not in ['已下载','云端失败','已取消','云端已完成，后续已取消','云端任务不存在，后续已取消','处理失败']:raise ValueError('请先取消任务并确认终态。')
        with (batch/'运行.lock').open('a') as worker:
            try:fcntl.flock(worker,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:raise ValueError('任务仍在运行，请稍后清理。')
            archive=home/'费用归档'/job['identity'];archive.mkdir(parents=True,exist_ok=True)
            for name in ['费用','RunningHub任务.json','云端状态.json']:
                source=batch/name
                if source.is_dir():shutil.copytree(source,archive/name,dirs_exist_ok=True)
                elif source.is_file():shutil.copy2(source,archive/name)
            shutil.rmtree(batch)
        state.pop(job['identity'],None);save(path,state)
    # Historical indices may keep unavailable versions; baseline lookup skips missing videos.




def frozen_prompt(batch,job,plan):
    batch=Path(batch)
    if job.get('固定提示词直出'):
        text=(batch/'全文固定提示词.txt').read_text('utf-8')
        if hashlib.sha256(text.encode()).hexdigest()!=job['全文固定SHA256']:raise ValueError('全文固定提示词校验失败，未提交。')
        return text
    return render((batch/'固定产品动作基线.txt').read_text('utf-8'),plan,bool(job.get('参考视频')))

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('batch',type=Path);args=parser.parse_args();run(args.batch)
