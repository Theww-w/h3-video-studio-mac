"""Clear completed queue rows only after two verified output copies exist."""
import file_lock as fcntl
import json
import shutil
import time
from pathlib import Path
from delivery import export_clip,checksum,settings


def clean(home,root):
    home=Path(home).resolve();root=Path(root).resolve();report=[]
    if not settings(home).get('保存目录'):raise ValueError('请先设置成片保存目录。')
    from creative_versions import read,save
    for queue_name in ['自动队列.json','创作队列.json']:
        path=root/queue_name
        if not path.exists():continue
        with (root/'创作队列.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX);state=read(path,{})
            for identity,item in list(state.items()):
                batch=Path(item.get('批次','')).resolve()
                if not any(batch.is_relative_to(home/name) for name in ['批次','创作版本','固定基线']):continue
                task=read(batch/'RunningHub任务.json',{}).get('taskId');cloud=read(batch/'云端状态.json',{})
                clip=batch/'03_H3生成视频'/f'RunningHub_{task}.mp4'
                if not clip.is_file() or not task:continue
                if item.get('DeepSeek状态') in ('请求已发起','版本对比中'):continue
                # A stale queue label is not authority; require completed output + matching cloud success.
                if cloud.get('status')!='SUCCESS' or str(cloud.get('taskId'))!=str(task):continue
                with (batch/'运行.lock').open('a') as worker:
                    try:fcntl.flock(worker,fcntl.LOCK_EX|fcntl.LOCK_NB)
                    except BlockingIOError:continue
                    export_clip(home,batch,clip);retained=read(batch/'成片保存.json')
                    for name in ['单条视频','批量视频']:
                        if checksum(retained[name])!=retained['SHA256']:raise ValueError('两份成片尚未完整保存，停止清理。')
                    archive=home/'费用归档'/identity;archive.mkdir(parents=True,exist_ok=True)
                    for name in ['RunningHub任务.json','云端状态.json','记录.json','成片保存.json']:
                        if (batch/name).is_file():shutil.copy2(batch/name,archive/name)
                    if (batch/'费用').is_dir():shutil.copytree(batch/'费用',archive/'费用',dirs_exist_ok=True)
                    bytes_removed=clip.stat().st_size;clip.unlink()
                    for name in ['预览','源视频分析','AI成片检查','版本对比','成片音频检查']:
                        folder=batch/name
                        if folder.is_dir() and not folder.is_symlink():
                            bytes_removed+=sum(p.stat().st_size for p in folder.rglob('*') if p.is_file());shutil.rmtree(folder)
                    state.pop(identity)
                    report.append({'任务':identity,'batch':str(batch),'单条视频':retained['单条视频'],'批量视频':retained['批量视频'],'SHA256':retained['SHA256'],'清理缓存字节':bytes_removed})
            save(path,state)
    receipt=home/'重置存档'/('完成任务清理_'+str(time.time_ns())+'.json');save(receipt,report);return report
