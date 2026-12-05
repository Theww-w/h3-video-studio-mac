"""Time-bound narration contracts and local ASR evidence, never inferred audio."""
import re
FOODS={'苹果':r'apple|苹果','梨':r'\bpear\b|梨','芒果':r'mango|芒果','西瓜':r'watermelon|西瓜','冬瓜':r'wax.?gourd|winter.?melon|冬瓜','哈密瓜':r'hami|cantaloupe|哈密瓜','南瓜':r'pumpkin|南瓜'}
RULES='''口播同步硬规则：每个镜头的visual明确写出当前食材英文名，voiceover只说该镜头可见的食材或动作。单一食材削皮镜头的台词必须明确说出该食材名称；先出现对应食材，再说它的名字。画面换食材前该食材台词必须读完，切换处留至少0.2秒自然停顿。每段建议汉字数下限为floor(镜头秒数×2.0)，上限为floor((镜头秒数－0.4)×3.4)，此范围为建议、不是严格字数门槛；按自然语速写作；每段末尾预留约0.4秒，每镜都有能自然读完的短句，口播分布全片，但允许动作声与自然短停顿，不为填满而抢读。食材名称不得跨到下一种食材的镜头。可用同一种食材跨多个短镜头完成一句，但逐镜拆成自然短分句，不重复、不抢读。只读voiceover文字，不读时间、食材编号或场景说明。动作声只发生于对应接触。优化时保留正确镜头，仅修错配的食材、台词或起止时间。'''
def validate(plan):
    for shot in plan['shots']:
        voice=shot['voiceover'];visual=shot['visual'].lower();span=shot['end']-shot['start']
        if not voice.strip():raise ValueError('口播为空，请补充本镜台词。')
        if len(re.findall(r'[\u4e00-\u9fff]',voice))>5*span+1e-6:raise ValueError('口播明显超速，超过每秒5个汉字，请缩短。')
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
    config=read(Path(__file__).parent/'自动工作.local.json',{})
    api=config.get('音频识别渠道')=='火山语音API'
    folder=Path(batch)/('口播同步检查_API' if api else '口播同步检查');folder.mkdir(exist_ok=True);cached=read(folder/'本机口播识别.json')
    if cached:
        valid=[r for r in cached.get('实际口播时间点',[]) if isinstance(r.get('text'),str) and r['text'].strip() and r.get('duration',0)>0]
        if not valid:
            result={**cached,'状态':'未取得有效口播，无法判断同步','实际口播时间点':[],'说明':'旧识别为空或零时长。未识别不代表静音或漏读，不能据此诊断音频内容。'}
        else:
            recognized=sum(float(r['duration']) for r in valid);total=plan.get('duration',0)
            result={**cached,'实际口播时间点':valid,'状态':'本机部分识别，不能判断未识别片段' if total and recognized/total<.25 else '本机识别完成','说明':'识别缺失不等于没有口播；仅可核对实际识别到的词及同期画面，不能据此断言漏读或静音。'}
        save(folder/'本机口播识别.json',result)
        return result
    try:
        rows,_=recognize(clip,folder)
        rows=food_events(rows)+rows
        result={'来源':'火山语音API' if api else '本机识别','状态':'识别完成，仍需核对错字和画面','实际口播时间点':rows,'计划镜头':plan.get('shots',[]),'说明':'普通话离线ASR可能错字、漏字，时间为近似值。没有识别到某段不代表没有口播或漏读；只能据已识别词与同期画面核对。'}
    except (ValueError,OSError,subprocess.TimeoutExpired) as error:
        result={'状态':'未完成，不能验证口播同步','原因':str(error)[:400],'计划镜头':plan.get('shots',[])}
    save(folder/'本机口播识别.json',result);return result


def food_events(rows):
    events=[]
    for i,row in enumerate(rows):
        merged=''
        for end in range(i,min(i+6,len(rows))):
            nextrow=rows[end]
            if end>i and nextrow['second']-(rows[end-1]['second']+rows[end-1]['duration'])>.6:break
            merged+=nextrow['text']
            for name in FOODS:
                if name in merged:
                    event={'text':merged,'second':row['second'],'duration':nextrow['second']+nextrow['duration']-row['second'],'食材':name}
                    if not any(x['食材']==name and abs(x['second']-event['second'])<.6 for x in events):events.append(event)
                    break
            else:continue
            break
    return events
