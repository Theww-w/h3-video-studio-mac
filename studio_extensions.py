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


def generate_dialogue(key, original, brief):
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
    except HTTPError as error:
        raise ValueError(f'DeepSeek HTTP {error.code}，检查密钥、余额和模型配置。') from None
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
    metadata.write_text(json.dumps({'来源':clean,'sha256':checksum},ensure_ascii=False,indent=2),encoding='utf-8')
    return target
