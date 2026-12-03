"""Explicit reruns get independent queue identities and preserve previous batches."""
import json
import uuid
from pathlib import Path


def enqueue(root, parent_id, source, state, prompt_file=None):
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
    if prompt_file is None:
        import hashlib
        home=Path(__file__).resolve().parent
        index=home/'已认可提示词'/'索引.json'
        if index.is_file():
            with source.open('rb') as stream:
                checksum=hashlib.file_digest(stream,'sha256').hexdigest()
            accepted=json.loads(index.read_text('utf-8')).get(checksum)
            if accepted and Path(accepted['提示词']).is_file():
                prompt_file=Path(accepted['提示词'])
    if prompt_file is not None and not Path(prompt_file).is_file():
        raise ValueError('找不到本轮优化提示词。')
    identity='rerun_'+uuid.uuid4().hex
    job={'上一轮':parent_id,'源文件':str(source)}
    if prompt_file is not None:
        import shutil
        snapshot=folder/(identity+'.txt')
        shutil.copy2(prompt_file,snapshot)
        job['指定提示词']=str(snapshot.resolve())
    (folder/(identity+'.json')).write_text(json.dumps(job,ensure_ascii=False,indent=2),encoding='utf-8')
    return identity,True


def candidates(root):
    root=Path(root)
    result=[(path,None) for path in sorted((root/'对标视频').glob('*'))]
    for path in sorted((root/'重新生成请求').glob('*.json')):
        data=json.loads(path.read_text('utf-8'))
        result.append((Path(data['源文件']),path.stem))
    return result
