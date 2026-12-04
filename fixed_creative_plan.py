"""Reuse scene/timeline verbatim; rotate only food nouns and matching narration."""
import copy,hashlib,json,re
from pathlib import Path
from narration_sync import FOODS
RULES='''固定轮换模式：整个视频从开头到结尾都有自然中文口播，仅留正常换气与切换食材的短停顿。每镜必须有口播，按总时长约每秒2.5–3.3个汉字安排，不拖音、不抢读。开头和结尾固定展示完整产品，画面可确认的优点用口语说明，例如宽头结构、手柄纹理和实际削皮结果；不得编造锋利度、耐用年限、安全保证、价格或材质等级。只轮换各时间段的食材名和相应口播，背景、机位、产品结构、时间轴与动作骨架均不变。返回的duration、background和各镜start/end/visual必须逐字遵守提供的固定策划；只撰写voiceover、hook、rationale。'''
def path(job):
    signature=json.dumps([job['产品'],job.get('视频生成渠道','RunningHub'),job.get('指定秒数'),bool(job.get('九图模式'))],ensure_ascii=False)
    return Path(job['root'])/'固定分镜'/('口播v2_'+hashlib.sha256(signature.encode()).hexdigest()[:16]+'.json')
def target(batch,job):
    from creative_versions import read
    saved=read(path(job),{})
    specified=job.get('固定分镜指定文件')
    if specified:
        candidate=read(specified,{})
        plan=candidate.get('策划',{})
        requested=job.get('指定秒数')
        if plan and (job.get('随机20到30秒') or requested is None or abs(plan.get('duration',0)-requested)<.05) and job.get('视频生成渠道','RunningHub')=='RunningHub':saved=candidate
    if not saved:return None
    base=copy.deepcopy(saved['策划']);foods=saved.get('食材',[])
    current=read(Path(batch)/'九图映射.json',[])
    available=[r['名称'] for r in current if r.get('角色')=='果蔬'] or foods
    if foods and available:
        shift=max(0,int(job.get('编号',1))-int(saved.get('版本编号',0)))%len(available)
        replacements={name:available[(i+shift)%len(available)] for i,name in enumerate(foods)}
        english={'苹果':'apple','梨':'pear','芒果':'mango','西瓜':'watermelon','冬瓜':'wax gourd','哈密瓜':'Hami melon','南瓜':'pumpkin'}
        for shot in base['shots']:
            text=shot['visual'];tokens={}
            for i,(old,new) in enumerate(replacements.items()):
                token=f'__FOOD_{i}__';text=re.sub(FOODS[old],token,text,flags=re.I);tokens[token]=english[new]
            for token,value in tokens.items():text=text.replace(token,value)
            shot['visual']=text;shot['voiceover']=''
    requested=job.get('指定秒数')
    if job.get('随机20到30秒') and requested and abs(base['duration']-requested)>.01:
        base=retime(base,requested)
    return base

def retime(plan,seconds):
    import re
    base=copy.deepcopy(plan);old=base['duration'];cursor=0.
    # Preserve product opening/closing and the complete 5-second bottle action.
    durations=[s['end']-s['start'] for s in base['shots']]
    if len(durations)==9 and old==30:
        durations=[3]+[(seconds-11)/6]*6+[5,3]
    else:durations=[d*seconds/old for d in durations]
    for index,(shot,span) in enumerate(zip(base['shots'],durations)):
        before=shot['start'];oldspan=shot['end']-before;start=round(cursor,3);end=seconds if index==len(durations)-1 else round(cursor+span,3)
        def replace_time(match):
            return f'{start+(float(match[1])-before)*(end-start)/oldspan:.3f}'
        # Only time annotations are remapped, never product dimensions.
        text=shot['visual']
        ranges={}
        def range_time(match):
            token=f'__TIME_RANGE_{len(ranges)}__'
            a=start+(float(match[1])-before)*(end-start)/oldspan
            b=start+(float(match[2])-before)*(end-start)/oldspan
            ranges[token]=f'{a:.3f}–{b:.3f}s'
            return token
        text=re.sub(r'(\d+(?:\.\d+)?)[–-](\d+(?:\.\d+)?)s\b',range_time,text)
        text=re.sub(r'(\d+(?:\.\d+)?)(?=s\b)',replace_time,text)
        for token,value in ranges.items():text=text.replace(token,value)
        shot['visual']=text
        shot['start']=start;shot['end']=end;shot['voiceover']='';cursor=end
    base['duration']=seconds;return base

def check(plan,base):
    if base:
        if plan['duration']!=base['duration'] or plan['background']!=base['background'] or len(plan['shots'])!=len(base['shots']):raise ValueError('固定分镜不得更改时长、场景或镜头数。')
        for a,b in zip(plan['shots'],base['shots']):
            if any(a[k]!=b[k] for k in ['start','end','visual']):raise ValueError('固定分镜只能轮换食材和口播，不得重写动作或时间轴。')
    if any(not shot['voiceover'].strip() for shot in plan['shots']):raise ValueError('全程口播模式不允许空台词镜头。')
    return plan

def persist(job,plan):
    from creative_versions import save
    p=path(job)
    if not p.exists():
        foods=[name for name,pattern in FOODS.items() if any(re.search(pattern,s['visual'],re.I) for s in plan['shots'])]
        save(p,{'策划':plan,'食材':foods,'版本编号':job.get('编号',0)})
