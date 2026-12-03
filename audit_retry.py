"""One explicit audit -> correction -> generation request cycle."""
import json
from pathlib import Path


def run(home,batch,key,log):
    from video_audit import inspect
    from prompt_review import revise
    from regeneration import enqueue
    home=Path(home);batch=Path(batch)
    log('AI正在检查原片与生成片…')
    report=inspect(batch,key)
    latest=json.loads((batch/'AI检查最新.json').read_text('utf-8'))
    data=json.loads(Path(latest['数据']).read_text('utf-8'))
    issues=[issue for issue in data.get('issues',[]) if issue.get('confidence') in ('high','medium')]
    if not issues:
        return report,None,'未发现中高置信度问题，保留当前版。'
    feedback='根据连续采样画面检查发现的问题做最小修改；未验证声音，不修改无依据的口播。\n'+'\n'.join(
        f"{issue['start']}–{issue['end']}秒：{issue['problem']}；证据：{issue['evidence']}；建议：{issue['suggestion']}"
        for issue in issues)
    log('DeepSeek正在针对检查问题修改提示词…')
    prompt=revise(batch,feedback,key)
    config=json.loads((home/'自动工作.local.json').read_text('utf-8'))
    root=Path(config['素材目录'])
    state=json.loads((root/'自动队列.json').read_text('utf-8'))
    parent=next(identity for identity,item in state.items() if item.get('批次') and Path(item['批次']).resolve()==batch.resolve())
    info=json.loads((batch/'记录.json').read_text('utf-8'))
    source=next(batch/name for name in info['原片'] if Path(name).parts[0]=='01_对标视频')
    job,created=enqueue(root,parent,source,state,prompt_file=prompt)
    return report,job,'检查问题已修订，新的生成任务已入队。' if created else '已有复测任务，等待当前任务完成。'
