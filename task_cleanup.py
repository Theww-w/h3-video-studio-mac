"""Clean one local task while preserving outside originals and billing records."""
import hashlib
import json
import shutil
from pathlib import Path


ACTIVE={'准备素材','参考包已完成','提交待核对','已提交','取消中','取消待核对','DeepSeek编写提示词'}


def request(root, identity):
    folder=Path(root)/'删除请求'
    folder.mkdir(parents=True,exist_ok=True)
    (folder/f'{identity}.json').write_text('{"删除":true}',encoding='utf-8')


def delete(home, root, identity, state):
    home=Path(home).resolve()
    root=Path(root).resolve()
    item=state[identity]
    if item['状态'] in ACTIVE or item.get('DeepSeek状态')=='请求已发起':
        raise ValueError('任务仍在运行，请先取消并等待状态确认，再删除。')
    batch=Path(item['批次']).resolve() if item.get('批次') else None
    if batch and (not batch.is_relative_to(home/'批次') or batch==home/'批次'):
        raise ValueError('任务目录不在工作站批次目录中，已拒绝删除。')
    if batch:
        for other_id,other in state.items():
            if other_id!=identity and other['状态'] in ACTIVE|{'等待处理','待DeepSeek密钥'} and other.get('源文件'):
                if Path(other['源文件']).resolve().is_relative_to(batch):
                    raise ValueError('其他运行任务正在使用该目录中的原片，请等待它完成。')
        for pending in (root/'重新生成请求').glob('*.json'):
            if pending.stem not in state:
                data=json.loads(pending.read_text('utf-8'))
                if Path(data.get('源文件','')).resolve().is_relative_to(batch):
                    raise ValueError('待处理的重新生成请求正在使用这条原片，请先取消该请求。')
    source=Path(item['源文件']) if item.get('源文件') else None
    if (source is None or not source.is_file()) and batch and (batch/'记录.json').is_file():
        data=json.loads((batch/'记录.json').read_text('utf-8'))
        refs=[batch/name for name in data.get('原片',{}) if Path(name).parts[0]=='01_对标视频']
        source=refs[0] if refs else None
    checksum=None
    if source and source.is_file():
        with source.open('rb') as stream:
            checksum=hashlib.file_digest(stream,'sha256').hexdigest()
    # Keep small usage records so deleting videos does not reset the cost total.
    if batch and batch.is_dir():
        protect_configuration(home,batch)
        archive=home/'费用归档'/identity
        (archive/'费用').mkdir(parents=True,exist_ok=True)
        for name in ('RunningHub任务.json','云端状态.json'):
            if (batch/name).is_file():shutil.copy2(batch/name,archive/name)
        if (batch/'费用').is_dir():
            shutil.copytree(batch/'费用',archive/'费用',dirs_exist_ok=True)
        review=batch/'RunningHub复核.json'
        if review.is_file():
            name=json.loads(review.read_text('utf-8')).get('复核批次','')
            linked=(batch.parent/name).resolve()
            used={Path(v['批次']).resolve() for k,v in state.items() if k!=identity and v.get('批次')}
            if name and linked.parent==batch.parent and linked!=batch and linked not in used and linked.is_dir():
                shutil.rmtree(linked)
        shutil.rmtree(batch)
    if checksum:
        ignored=root/'已删除源'
        ignored.mkdir(exist_ok=True)
        (ignored/f'{checksum}.json').write_text('{}')
        # Remove copies owned by the inbox, never the user's external source.
        for folder in (root/'对标视频',root/'下载缓存'):
            for path in folder.rglob('*') if folder.exists() else []:
                if not path.is_file() or path.suffix.lower() not in ('.mp4','.mov','.mkv','.webm'):
                    continue
                if any(k!=identity and v['状态'] in ACTIVE|{'等待处理','待DeepSeek密钥'} and v.get('源文件') and Path(v['源文件']).resolve()==path.resolve() for k,v in state.items()):
                    continue
                with path.open('rb') as stream:
                    same=hashlib.file_digest(stream,'sha256').hexdigest()==checksum
                if same:
                    metadata=path.with_suffix(path.suffix+'.source.json')
                    if metadata.is_file():
                        data=json.loads(metadata.read_text('utf-8'))
                        cached=data.get('自动下载缓存')
                        if cached:
                            cached=Path(cached).resolve()
                            base=home/'批次'/'链接下载'
                            if cached.is_relative_to(base) and cached.parent.parent.parent==base and cached.parent.parent.is_dir():
                                shutil.rmtree(cached.parent.parent)
                    path.unlink()
                    path.with_suffix(path.suffix+'.source.json').unlink(missing_ok=True)
    for folder in ('重新生成请求','取消请求'):
        (root/folder/f'{identity}.json').unlink(missing_ok=True)
    del state[identity]


def protect_configuration(home, batch):
    import uuid
    home=Path(home).resolve()
    batch=Path(batch).resolve()
    path=Path(home)/'自动工作.local.json'
    if not path.is_file():
        return
    config=json.loads(path.read_text('utf-8'))
    cloud_path=Path(config.get('云端配置',''))
    if not cloud_path.is_file():
        return
    cloud=json.loads(cloud_path.read_text('utf-8'))
    assets=Path(home)/'运行配置素材'
    assets.mkdir(exist_ok=True)

    def preserve(value, base):
        original=(base/value).resolve()
        if original.is_file() and original.is_relative_to(batch):
            target=assets/(uuid.uuid4().hex+original.suffix)
            shutil.copy2(original,target)
            return str(target)
        return value

    if cloud.get('graphFile'):
        cloud['graphFile']=preserve(cloud['graphFile'],cloud_path.parent)
    for binding in cloud.get('inputs',[]):
        for field in ('file','textFile'):
            if field in binding:
                binding[field]=preserve(binding[field],cloud_path.parent)
    for field in ('Logo细节图','产品合图'):
        if config.get(field):
            config[field]=preserve(config[field],Path(home))
    cloud_path.write_text(json.dumps(cloud,ensure_ascii=False,indent=2),encoding='utf-8')
    path.write_text(json.dumps(config,ensure_ascii=False,indent=2),encoding='utf-8')
