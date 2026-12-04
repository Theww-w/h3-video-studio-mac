"""Time-bound narration contracts and local ASR evidence, never inferred audio."""
import re
FOODS={'苹果':r'apple|苹果','梨':r'\bpear\b|梨','芒果':r'mango|芒果','西瓜':r'watermelon|西瓜','冬瓜':r'wax.?gourd|winter.?melon|冬瓜','哈密瓜':r'hami|cantaloupe|哈密瓜','南瓜':r'pumpkin|南瓜'}
RULES='''口播同步硬规则：每个镜头的visual明确写出当前食材英文名，voiceover只说该镜头可见的食材或动作。画面换食材前该食材台词必须读完，切换处留至少0.2秒自然停顿。每秒最多3.5个汉字，每段末尾预留0.2秒，每镜都有能自然读完的短句，口播覆盖整条视频，不留长段空白。食材名称不得跨到下一种食材的镜头。可用同一种食材跨多个短镜头完成一句，但逐镜拆成自然短分句，不重复、不抢读。只读voiceover文字，不读时间、食材编号或场景说明。动作声只发生于对应接触。优化时保留正确镜头，仅修错配的食材、台词或起止时间。'''
def validate(plan):
    for shot in plan['shots']:
        voice=shot['voiceover'];visual=shot['visual'].lower();span=shot['end']-shot['start']
        if len(re.findall(r'[\u4e00-\u9fff]',voice))>int(max(0,span-.2)*3.5):raise ValueError('口播同步：台词超出镜头自然语速，请在自然语速范围调整台词。')
        for name,pattern in FOODS.items():
            if name in voice and not re.search(pattern,visual):raise ValueError('口播同步：台词食材与该镜头画面不符：'+name)
    return plan

def contract(plan):
    return '\nNarration timing contract (audio only):\n'+RULES+'\n'+'\n'.join(f"{s['start']}–{s['end']}s | visible: {s['visual']} | speak ONLY: {s['voiceover'] or '[silence]'}" for s in plan['shots'])

def evidence(batch,clip,plan):
    from pathlib import Path
    from creative_versions import read,save
    from audio_review import recognize
    import subprocess
    folder=Path(batch)/'口播同步检查';folder.mkdir(exist_ok=True);cached=read(folder/'本机口播识别.json')
    if cached:return cached
    try:
        rows,_=recognize(clip,folder)
        result={'状态':'本机识别完成','实际口播时间点':rows,'计划镜头':plan.get('shots',[]),'说明':'普通话离线ASR可能错字、漏字，时间为近似值；须与同一时间画面核对，不能只凭提示词判断同步。'}
    except (ValueError,OSError,subprocess.TimeoutExpired) as error:
        result={'状态':'未完成，不能验证口播同步','原因':str(error)[:400],'计划镜头':plan.get('shots',[])}
    save(folder/'本机口播识别.json',result);return result
