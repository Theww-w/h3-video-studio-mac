"""Explicit reruns get independent queue identities and preserve previous batches."""
import json
import uuid
from pathlib import Path


def enqueue(root, parent_id, source, state):
    root=Path(root)
    source=Path(source).resolve()
    if not source.is_file():
        raise ValueError('原始视频不存在，请重新上传。')
    folder=root/'重新生成请求'
    folder.mkdir(parents=True,exist_ok=True)
    active={'等待处理','准备素材','参考包已完成','提交待核对','已提交','取消中','取消待核对'}
    for path in folder.glob('*.json'):
        job=json.loads(path.read_text('utf-8'))
        if job.get('上一轮')==parent_id and (path.stem not in state or state[path.stem]['状态'] in active):
            return path.stem,False
    identity='rerun_'+uuid.uuid4().hex
    (folder/(identity+'.json')).write_text(json.dumps({'上一轮':parent_id,'源文件':str(source)},ensure_ascii=False,indent=2),encoding='utf-8')
    return identity,True


def candidates(root):
    root=Path(root)
    result=[(path,None) for path in sorted((root/'对标视频').glob('*'))]
    for path in sorted((root/'重新生成请求').glob('*.json')):
        data=json.loads(path.read_text('utf-8'))
        result.append((Path(data['源文件']),path.stem))
    return result
