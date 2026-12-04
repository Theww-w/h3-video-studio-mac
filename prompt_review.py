"""Versioned human acceptance and feedback-driven prompt revisions."""
import json
import os
import re
import shutil
import time
import uuid
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.error import HTTPError,URLError


def submitted_prompt(batch):
    batch=Path(batch)
    config=json.loads((batch/'runninghub.local.json').read_text('utf-8'))
    if (batch/'实际发送提示词.txt').is_file():return (batch/'实际发送提示词.txt').read_text('utf-8')
    if config.get('provider')=='Doubao':return (batch/'H3参考包/本视频专属提示词.txt').read_text('utf-8')
    name=next(binding['textFile'] for binding in config['inputs'] if 'textFile' in binding)
    path=(batch/name).resolve()
    if not path.is_relative_to(batch.resolve()) or not path.is_file():
        raise ValueError('找不到本轮实际提交的提示词。')
    return path.read_text('utf-8')


def accept(home,batch):
    batch=Path(batch)
    text=submitted_prompt(batch)
    folder=Path(home)/'已认可提示词'/uuid.uuid4().hex
    folder.mkdir(parents=True)
    (folder/'固定提示词.txt').write_text(text,encoding='utf-8')
    for name in ('runninghub.local.json','RunningHub任务.json','记录.json'):
        shutil.copy2(batch/name,folder/name)
    record={'状态':'已认可固定','批次':str(batch),'提示词':str(folder/'固定提示词.txt'),'时间':time.time()}
    (batch/'提示词验收.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
    import hashlib
    info=json.loads((batch/'记录.json').read_text('utf-8'))
    source=next(batch/name for name in info['原片'] if Path(name).parts[0]=='01_对标视频')
    with source.open('rb') as stream:
        checksum=hashlib.file_digest(stream,'sha256').hexdigest()
    index=Path(home)/'已认可提示词'/'索引.json'
    entries=json.loads(index.read_text('utf-8')) if index.exists() else {}
    entries[checksum]=record
    index.write_text(json.dumps(entries,ensure_ascii=False,indent=2),encoding='utf-8')
    return folder


def revise(batch,feedback,key):
    from costs import record_deepseek
    from studio_extensions import deepseek_http_message
    batch=Path(batch)
    versions=batch/'提示词优化版本'
    versions.mkdir(exist_ok=True)
    files=sorted(versions.glob('*.txt'))
    base=files[-1].read_text('utf-8') if files else submitted_prompt(batch)
    body={'model':os.environ.get('DEEPSEEK_MODEL','deepseek-flash'),'thinking':{'type':'disabled'},
          'max_tokens':10000,'response_format':{'type':'json_object'},
          'messages':[{'role':'system','content':'以当前固定提示词为基线，只局部替换用户指出问题的食材名称和剪切动作句子。产品、Logo定义、背景、光线、机位、镜头顺序、时间轴、字幕来源的口播、音效和音乐全部逐字保留。不得重写全文、增加镜头或无关修饰。Logo问题只作为报告提示，不改Logo定义。修动作优先补充或更正接触、闭合、分离、落下的先后，保持原来的简单动作。不得声称看过视频。返回JSON对象，唯一字段edits是数组，每项仅含old（原文中精确且仅出现一次的完整动作或食材句子）、new（局部修正句子）。没有可修改处返回空数组。'},
                      {'role':'user','content':json.dumps({'原提示词':base,'用户反馈':feedback},ensure_ascii=False)}]}
    request=Request('https://api.deepseek.com/chat/completions',json.dumps(body).encode(),
                    {'Authorization':'Bearer '+key,'Content-Type':'application/json'})
    try:
        with urlopen(request,timeout=180) as response:result=json.load(response)
        record_deepseek(result,batch/'费用')
        choice=result['choices'][0]
        if choice['finish_reason']!='stop':raise ValueError('提示词输出不完整。')
        edits=json.loads(choice['message']['content'])['edits']
        prompt=apply_local_edits(base,edits)
        # Identity is supplied by the product and logo images, and stays literal.
        before=base.split('summary:')[0]
        after=prompt.split('summary:')[0]
        if before!=after:raise ValueError('优化修改了产品或Logo定义，已拒绝保存。')
    except HTTPError as error:
        raise ValueError(deepseek_http_message(error.code)) from None
    except (URLError,TimeoutError):
        raise ValueError('DeepSeek 请求失败，请稍后重试。') from None
    name=f'{time.time_ns()}'
    path=versions/(name+'.txt')
    path.write_text(prompt,encoding='utf-8')
    path.with_suffix('.json').write_text(json.dumps({'用户反馈':feedback,'状态':'待复测'},ensure_ascii=False,indent=2),encoding='utf-8')
    (batch/'提示词验收.json').write_text(json.dumps({'状态':'已优化待复测','新版提示词':str(path),'用户反馈':feedback},ensure_ascii=False,indent=2),encoding='utf-8')
    return path


def apply_local_edits(base, edits):
    import difflib
    if not isinstance(edits,list) or len(edits)>8:
        raise ValueError('局部修改数量异常。')
    start=base.find('detailed_description:')
    end=base.find('Physical action rules:',start)
    if end<0:end=base.find('overall_soundscape:',start)
    if start<0 or end<0:raise ValueError('无法定位食材动作区域。')
    changes=[]
    for edit in edits:
        old,new=edit.get('old'),edit.get('new')
        if not isinstance(old,str) or not isinstance(new,str) or not old or not new:
            raise ValueError('局部修改格式异常。')
        if base.count(old)!=1:raise ValueError('修改位置无法唯一定位。')
        position=base.index(old)
        if position<start or position+len(old)>end:raise ValueError('修改超出食材动作区域。')
        if re.search(r'<d>|</d>|Voiceover:|Spoken line|\[Shot|\d+(?:\.\d+)?\s*[–—-]\s*\d+',old+new):
            raise ValueError('修改触及口播、镜头或时间轴。')
        if difflib.SequenceMatcher(None,old,new).ratio()<.45:raise ValueError('单处改动幅度过大。')
        if any(not(position+len(old)<=a or position>=b) for a,b,_ in changes):raise ValueError('修改位置重复。')
        changes.append((position,position+len(old),new))
    output=base
    for a,b,new in sorted(changes,reverse=True):output=output[:a]+new+output[b:]
    if difflib.SequenceMatcher(None,base,output).ratio()<.85:raise ValueError('整篇改动幅度过大。')
    return output
