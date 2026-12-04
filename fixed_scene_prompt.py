"""Generate only background and narration; fixed product and action text stays literal."""
import json
import os
import re
from urllib.request import Request,urlopen


def validate(plan):
    if not isinstance(plan,dict) or set(plan)!={'background','voiceover'}:
        raise ValueError('模型只能返回背景和口播。')
    background=plan['background'];voice=plan['voiceover']
    if not isinstance(background,str) or not 20<=len(background)<=1400:
        raise ValueError('背景描述格式异常。')
    if not isinstance(voice,list) or len(voice)!=3 or any(not isinstance(x,str) or not x.strip() for x in voice):
        raise ValueError('10秒版本需要三句短口播。')
    if sum(len(re.findall(r'[\u4e00-\u9fff]',x)) for x in voice)>40:
        raise ValueError('10秒口播过长，未提交生成。')
    if any(re.search(r'绝对|永不|百分百|不伤手|最锋利|秒杀|永久|保证|买一送|元|块钱',x) for x in voice):
        raise ValueError('口播含未经确认的承诺或价格。')
    if any(x in background+' '.join(voice) for x in ['<d>','</d>','subject_definitions:','【']):
        raise ValueError('背景或口播包含格式控制符。')
    return plan


def generate(key,usage_dir):
    from costs import record_deepseek
    body={'model':os.environ.get('DEEPSEEK_MODEL','deepseek-flash'),'thinking':{'type':'disabled'},'max_tokens':1800,'response_format':{'type':'json_object'},'messages':[
      {'role':'system','content':'你只生成10秒削皮器视频的厨房背景和中文口播，不生成或修改产品结构、动作、食材、时长。只返回JSON，字段background为英文静态背景描述（家庭厨房、台面、平放木砧板、自然光，无人物、动作、品牌、文字和摆满食材），voiceover为3句中文短句数组，分别对应0–2秒展示冬瓜、2–7秒一次削皮、7–10秒看结果。总共不超过35个汉字。食材仅大冬瓜；不出现西瓜、哈密瓜、南瓜、开瓶或酒。自然口吻，只描述操作和结果，不夸大功能，不编造材料、价格、促销、安全承诺。背景不得添加字幕、标牌、屏幕或水印。不要生成完整提示词。'},
      {'role':'user','content':'产品为蓝绿色宽头削皮器。大冬瓜稳放砧板，一次接触、顺瓜身滑动、薄皮分离、落到砧板，最后看窄削皮痕迹。用普通家庭厨房自然光，给一套简洁可拍的背景和口播。'}]}
    req=Request('https://api.deepseek.com/chat/completions',json.dumps(body).encode(),{'Authorization':'Bearer '+key,'Content-Type':'application/json'})
    with urlopen(req,timeout=180) as response:result=json.load(response)
    record_deepseek(result,usage_dir)
    choice=result['choices'][0]
    if choice.get('finish_reason')!='stop':raise ValueError('背景口播返回不完整。')
    return validate(json.loads(choice['message']['content']))
