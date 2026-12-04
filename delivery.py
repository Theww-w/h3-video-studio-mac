"""Keep a verified single-video copy and a separate batch-organized copy."""
import hashlib
import json
import os
import shutil
import time
import uuid
from pathlib import Path


def settings(home):
    path=Path(home)/'成片保存.local.json'
    return json.loads(path.read_text('utf-8')) if path.exists() else {}


def checksum(path):
    with Path(path).open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()


def verified_copy(source,target,sha):
    target=Path(target);target.parent.mkdir(parents=True,exist_ok=True)
    if target.is_file() and checksum(target)==sha:return
    if target.exists():raise ValueError('目标文件已存在但内容不同，已停止，避免覆盖：'+str(target))
    temp=target.with_name(target.name+'.'+uuid.uuid4().hex+'.part')
    try:
        shutil.copy2(source,temp)
        if checksum(temp)!=sha:raise OSError('成片复制校验失败，原片保留。')
        temp.replace(target)
    finally:temp.unlink(missing_ok=True)


def export_clip(home,batch,clip):
    config=settings(home)
    if not config.get('保存目录'):return None
    root=Path(config['保存目录']).expanduser();batch=Path(batch).resolve();clip=Path(clip)
    identity=hashlib.sha256(str(batch).encode()).hexdigest()[:12];name=identity+'_'+clip.name
    target=root/'单条视频'/name
    grouped=root/'批量成片'/batch.name/name
    sha=checksum(clip)
    for path in [target,grouped]:verified_copy(clip,path,sha)
    record={'原视频':str(clip.resolve()),'单条视频':str(target.resolve()),'批量视频':str(grouped.resolve()),'SHA256':sha,'时间':time.time()}
    (batch/'成片保存.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
    (grouped.parent/'保留清单.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
    return target


def deliver_accepted(home,batch):
    import studio as s
    batch=Path(batch);task=s.read(batch/'RunningHub任务.json')['taskId'];clip=batch/s.CLIP/f'RunningHub_{task}.mp4'
    # Task output may have been cleaned after verified copies were retained.
    if not clip.is_file():
        record=s.read(batch/'成片保存.json');clip=Path(record['单条视频'])
        if checksum(clip)!=record['SHA256']:raise ValueError('保留视频校验失败。')
    else:export_clip(home,batch,clip)
    config=settings(home)
    if not config.get('自动合并',True):return '已保留单条视频与批量副本，自动合并未开启。'
    # The legacy joiner validates the original task folder; restore only for acceptance.
    original=batch/s.CLIP/f'RunningHub_{task}.mp4'
    if not original.is_file():
        original.parent.mkdir(exist_ok=True);shutil.copy2(clip,original)
    seconds,output=s.approve_for_long_video(batch,original)
    message=f'已导出 {seconds:.2f} 秒长片：{output}' if output else f'满意素材已累计 {seconds:.2f} 秒，达到 120 秒自动合并。'
    s.save(batch/'自动合并结果.json',{'说明':message,'成片':str(output) if output else None,'时间':time.time()})
    return message
