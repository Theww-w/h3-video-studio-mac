"""Local action sampling and an explicit, single-request DeepSeek dialogue adapter."""
import json
import os
import re
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import numpy as np


def parse_ranges(text, duration):
    ranges = []
    for value in text.split(','):
        if not value.strip():
            continue
        match = re.fullmatch(r'\s*(\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)\s*', value)
        if not match:
            raise ValueError('区间格式为 3.2-6.8, 9-12，单位秒。')
        start, end = map(float, match.groups())
        if not 0 <= start < end <= duration:
            raise ValueError('区间须在视频时长内，结束时间须大于开始时间。')
        ranges.append([start, end])
    ranges.sort()
    if any(b[0] < a[1] for a, b in zip(ranges, ranges[1:])):
        raise ValueError('动作区间不能重叠。')
    return ranges


def action_grid(frames, cuts, duration, ranges):
    """Eight action frames and four context frames, with chronological output."""
    if ranges:
        ranges = parse_ranges(','.join(f'{a}-{b}' for a, b in ranges), duration)
        method = '指定重点动作优先，8 张动作帧＋4 张场景帧'
    else:
        # Frame differences identify motion candidates, including possible camera motion.
        # Preserve the surrounding window instead of sampling just the difference peak.
        motion = np.abs(np.diff(frames.astype(np.float32), axis=0)).mean(axis=(1, 2, 3))
        candidates = []
        for start, end in cuts:
            if end-start < 0.75:
                continue
            lo, hi = int(start*4), min(len(motion), int(end*4))
            if hi <= lo:
                continue
            peak = lo + int(np.argmax(motion[lo:hi]))
            center = (peak+1)/4
            width = min(3., end-start)
            left = max(start, min(center-width/2, end-width))
            candidates.append((float(motion[peak]), left, left+width))
        ranges = sorted([[a,b] for _,a,b in sorted(candidates,reverse=True)[:2]])
        if not ranges:
            ranges = [[0., duration]]
        method = '运动候选优先，需确认是否为重点动作；8 张动作帧＋4 张场景帧'
    lengths = np.array([b-a for a,b in ranges])
    cumulative = np.cumsum(lengths)
    times = []
    # Eight chronological samples along all action intervals, including both ends.
    for position in np.linspace(0, float(cumulative[-1]), 8):
        index = min(int(np.searchsorted(cumulative, position, side='right')), len(ranges)-1)
        offset = position - (cumulative[index-1] if index else 0)
        times.append(min(ranges[index][1], ranges[index][0]+offset))
    times.extend(duration*f for f in (0.04, 0.35, 0.65, 0.96))
    times = sorted(max(0., min(float(t), duration-.1)) for t in times)
    return [(t,t) for t in times], method


def generate_dialogue(key, original, brief, usage_dir=None):
    model = os.environ.get('DEEPSEEK_MODEL', 'deepseek-flash')
    body = {
        'model': model,
        'thinking': {'type': 'disabled'},
        'max_tokens': 1200,
        'response_format': {'type': 'json_object'},
        'messages': [
            {'role': 'system', 'content': '你负责产品视频口播改稿。仅输出 JSON 对象，唯一字段 dialogue 为新口播字符串。遵守用户时长要求，语速自然，不新增未经提供的产品功效。不要输出场景、动作、镜头或提示词。'},
            {'role': 'user', 'content': json.dumps({'原口播': original, '修改要求': brief}, ensure_ascii=False)},
        ],
    }
    request = Request('https://api.deepseek.com/chat/completions',
                      data=json.dumps(body).encode('utf-8'),
                      headers={'Authorization': 'Bearer '+key, 'Content-Type': 'application/json'})
    try:
        with urlopen(request, timeout=90) as response:
            result = json.load(response)
        from costs import record_deepseek
        record_deepseek(result,usage_dir)
    except HTTPError as error:
        raise ValueError(deepseek_http_message(error.code)) from None
    except (URLError, TimeoutError):
        raise ValueError('DeepSeek 网络请求失败，可稍后手动重试。') from None
    try:
        choice = result['choices'][0]
        if choice['finish_reason'] != 'stop':
            raise ValueError('DeepSeek 输出未完整结束，请缩短要求后重试。')
        content = json.loads(choice['message']['content'])
        if set(content) != {'dialogue'}:
            raise ValueError('DeepSeek 返回了口播之外的字段。')
        dialogue = content['dialogue']
        if not isinstance(dialogue, str) or not dialogue.strip():
            raise ValueError('DeepSeek 返回空口播。')
    except (KeyError, IndexError, TypeError, json.JSONDecodeError):
        raise ValueError('DeepSeek 响应格式异常。') from None
    return dialogue.strip()



def enqueue_download(source, root, url):
    import hashlib
    import shutil
    import uuid
    source=Path(source)
    destination=Path(root)/'对标视频'
    destination.mkdir(parents=True,exist_ok=True)
    with source.open('rb') as stream:
        checksum=hashlib.file_digest(stream,'sha256').hexdigest()
    (Path(root)/'已删除源'/f'{checksum}.json').unlink(missing_ok=True)
    target=destination/(checksum[:16]+source.suffix.lower())
    if not target.exists():
        temporary=destination/(uuid.uuid4().hex+'.part')
        try:
            shutil.copy2(source,temporary)
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)
    metadata=target.with_suffix(target.suffix+'.source.json')
    # Strip signed query parameters from saved source information.
    from urllib.parse import urlsplit,urlunsplit
    parsed=urlsplit(url)
    clean=urlunsplit((parsed.scheme,parsed.netloc,parsed.path,'',''))
    data={'来源':clean,'sha256':checksum}
    cache_root=Path(__file__).resolve().parent/'批次'/'链接下载'
    if source.resolve().is_relative_to(cache_root):
        data['自动下载缓存']=str(source.resolve())
    metadata.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    return target


def optimize_spoken_prompt(template, key, notes='', usage_dir=None):
    """One request edits only recognized narration spans. All other bytes stay fixed."""
    pattern=r'(?<=<d>\[Chinese\] )[^<]+(?=</d>)|(?<=Spoken line )[^\n]+?(?= [A-Za-z]|\n|$)'
    spans=list(re.finditer(pattern,template))
    if not spans:
        raise ValueError('模板未找到可替换口播段，固定场景未修改。')
    lines=[match.group() for match in spans]
    body={'model':os.environ.get('DEEPSEEK_MODEL','deepseek-flash'),
          'thinking':{'type':'disabled'},'max_tokens':2000,
          'response_format':{'type':'json_object'},
          'messages':[{'role':'system','content':'优化视频口播的自然度和清晰度。返回 JSON，唯一字段 lines 是与输入等长的字符串数组，按原顺序逐句改写。保留品牌、食材、原意和近似字数，不新增卖点，不输出动作和场景。质量备注来自画面抽样，只能作辅助，不代表看过连续视频。'},
                      {'role':'user','content':json.dumps({'lines':lines,'辅助备注':notes},ensure_ascii=False)}]}
    request=Request('https://api.deepseek.com/chat/completions',data=json.dumps(body).encode(),
                    headers={'Authorization':'Bearer '+key,'Content-Type':'application/json'})
    try:
        with urlopen(request,timeout=90) as response:
            result=json.load(response)
        from costs import record_deepseek
        record_deepseek(result,usage_dir)
        choice=result['choices'][0]
        if choice['finish_reason']!='stop':
            raise ValueError('口播优化输出不完整。')
        revised=json.loads(choice['message']['content'])['lines']
        if not isinstance(revised,list) or len(revised)!=len(lines) or any(not isinstance(x,str) or not x.strip() for x in revised):
            raise ValueError('口播优化段数不匹配。')
    except HTTPError as error:
        raise ValueError(deepseek_http_message(error.code)) from None
    except (URLError,TimeoutError):
        raise ValueError('DeepSeek 网络连接失败，请检查网络后重试。') from None
    except (KeyError,IndexError,TypeError,json.JSONDecodeError):
        raise ValueError('DeepSeek 返回格式异常，未修改固定提示词。') from None
    output=template
    for match,text in reversed(list(zip(spans,revised))):
        output=output[:match.start()]+text.strip()+output[match.end():]
    return output



def deepseek_http_message(code):
    messages={401:'DeepSeek 密钥无效（HTTP 401）。请在批量设置重新配置 DeepSeek API 密钥。',
              402:'DeepSeek 账户余额不足（HTTP 402）。',
              429:'DeepSeek 请求限流（HTTP 429），请稍后重试。',
              400:'DeepSeek 请求参数不被接受（HTTP 400），请检查模型配置。'}
    return messages.get(code,f'DeepSeek 服务请求失败（HTTP {code}）。')


def validate_deepseek_key(key):
    key=key.strip()
    if key.lower().startswith('bearer '):
        key=key[7:].strip()
    if not key or any(character.isspace() for character in key):
        raise ValueError('请只粘贴 API 密钥本身，不包含说明文字或换行。')
    request=Request('https://api.deepseek.com/models',headers={'Authorization':'Bearer '+key})
    try:
        with urlopen(request,timeout=15) as response:
            result=json.load(response)
        if not isinstance(result.get('data'),list):
            raise ValueError('DeepSeek 密钥验证返回异常。')
    except HTTPError as error:
        raise ValueError(deepseek_http_message(error.code)) from None
    except (URLError,TimeoutError):
        raise ValueError('无法连接 DeepSeek 验证密钥，请检查网络。') from None
    return key


def collect_video_files(folder):
    folder=Path(folder)
    supported={'.mp4','.mov','.mkv','.webm','.m4v','.avi'}
    return sorted(path for path in folder.rglob('*') if path.is_file()
                  and not path.is_symlink() and path.suffix.lower() in supported
                  and not any(part.startswith('.') for part in path.relative_to(folder).parts))
