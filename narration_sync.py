"""Time-bound narration contracts and local ASR evidence, never inferred audio."""
import re
FOODS={'苹果':r'apple|苹果','梨':r'\bpear\b|梨','芒果':r'mango|芒果','西瓜':r'watermelon|西瓜','冬瓜':r'wax.?gourd|winter.?melon|冬瓜','哈密瓜':r'hami|cantaloupe|哈密瓜','南瓜':r'pumpkin|南瓜'}
RULES='''口播同步硬规则：每个镜头的visual明确写出当前食材英文名，voiceover只说该镜头可见的食材或动作。单一食材削皮镜头的台词必须明确说出该食材名称；先出现对应食材，再说它的名字。画面换食材前该食材台词必须读完，切换处留至少0.2秒自然停顿。每段建议汉字数下限为floor(镜头秒数×2.3)，上限为floor((镜头秒数－0.15)×4)，此范围为建议、不是严格字数门槛；按自然语速写作；每段末尾预留约0.15秒，每镜都有能自然读完的短句，口播覆盖整条视频，不留长段空白。食材名称不得跨到下一种食材的镜头。可用同一种食材跨多个短镜头完成一句，但逐镜拆成自然短分句，不重复、不抢读。只读voiceover文字，不读时间、食材编号或场景说明。动作声只发生于对应接触。优化时保留正确镜头，仅修错配的食材、台词或起止时间。'''
def validate(plan):
    for shot in plan['shots']:
        voice=shot['voiceover'];visual=shot['visual'].lower();span=shot['end']-shot['start']
        if not voice.strip():raise ValueError('口播为空，请补充本镜台词。')
        if len(re.findall(r'[\u4e00-\u9fff]',voice))>5*span:raise ValueError('口播明显超速，超过每秒5个汉字，请缩短。')
        visible=[name for name,pattern in FOODS.items() if re.search(pattern,visual)]
        if len(visible)==1 and re.search(r'peel|shav|skin|rind',visual) and visible[0] not in voice:
            raise ValueError('食材绑定：本镜正在削'+visible[0]+'，台词必须明确说出'+visible[0]+'，不能用“这个”“它”代替。')
        for name,pattern in FOODS.items():
            if name in voice and not re.search(pattern,visual):raise ValueError('口播同步：台词食材与该镜头画面不符：'+name)
    return plan

def bindings(plan):
    rows=[]
    for i,shot in enumerate(plan['shots'],1):
        foods=[name for name,pattern in FOODS.items() if re.search(pattern,shot['visual'],re.I)]
        rows.append({'镜头':i,'开始':shot['start'],'结束':shot['end'],'食材':foods,'台词':shot['voiceover']})
    return rows

def contract(plan):
    # Do not repeat dialogue: duplicate copies can be interpreted as extra speech.
    return ('\nAudio/visual synchronization rules (silent directions, not dialogue):\n'+RULES+
      '\nEach shot has exactly one Voiceover line above. Speak that line ONCE only during its stated shot window. '
      'Show the named food clearly BEFORE speaking its name; keep that same food visible until the line finishes. '
      'Never anticipate the next food, carry a food name across a food cut, read headings or repeat dialogue. '
      'Only the currently visible food is peeled. At a food change, finish the previous phrase and use one brief natural breath. '
      'If speech would overrun, keep natural speed and shorten phrasing, never swap food imagery or rush. '
      'Opening and closing narration must be newly worded for this version and match the visible bottle action or product display.')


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

def shorten_overlong(plan):
    """Shorten only over-budget narration. Keep all shot timing and visuals."""
    import math
    changes=[]
    count=lambda value:len(re.findall(r'[\u4e00-\u9fff]',value))
    for index,shot in enumerate(plan.get('shots',[]),1):
        voice=shot.get('voiceover')
        if not isinstance(voice,str):continue
        try:span=shot['end']-shot['start']
        except (KeyError,TypeError):continue
        if span<=0 or count(voice)<=5*span:continue
        budget=max(1,math.floor(span*4))
        visible=[name for name,pattern in FOODS.items() if re.search(pattern,shot.get('visual',''),re.I)]
        clauses=[x.strip() for x in re.split(r'[，。！？、；,!?;]',voice) if x.strip()]
        candidates=[]
        if len(visible)==1:
            food=visible[0]
            candidates=[x for x in clauses if food in x]
            if re.search(r'peel|shav|skin|rind',shot.get('visual',''),re.I):
                candidates += [food+'，薄削表皮',food]
        else:
            candidates=clauses
            if '笑脸' in voice and re.search(r'瓶盖|开瓶|开盖',voice):
                candidates=['笑脸口，轻撬瓶盖']+candidates
        replacement=next((x for x in candidates if count(x)<=budget),None)
        if replacement:
            shot['voiceover']=replacement+'。'
            changes.append({'镜头':index,'原口播':voice,'新口播':shot['voiceover']})
    return changes
