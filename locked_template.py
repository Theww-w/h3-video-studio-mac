"""Render literal placeholders while preserving all other template text."""
import hashlib
import json
import re
from pathlib import Path


def render(config_file):
    path=Path(config_file)
    data=json.loads(path.read_text('utf-8'))
    template=(path.parent/data['文件']).read_text('utf-8')
    if hashlib.sha256(template.encode()).hexdigest()!=data['SHA256']:
        raise ValueError('固定模板校验失败。')
    values=data.get('变量',{})
    tokens=list(dict.fromkeys(re.findall(r'【[^】]+】',template)))
    missing=[token for token in tokens if not str(values.get(token,'')).strip()]
    if missing:
        raise ValueError('请在固定模板填写：'+'、'.join(missing))
    # A single substitution prevents a replacement value from becoming another variable.
    return re.sub(r'【[^】]+】',lambda match:str(values[match.group()]),template)
