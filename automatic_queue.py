"""Persistent automatic queue. A recorded submission is always resumed."""
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path


def watch(home, config, stop, log):
    import studio as s
    from cancellation import marker,cloud_state
    home = Path(home)
    root = Path(config['素材目录'])
    state_path = root/'自动队列.json'
    state = s.read(state_path) if state_path.exists() else {}
    mapping_path = Path(config['云端配置'])
    cloud = s.read(mapping_path)
    key = os.environ.get('RUNNINGHUB_API_KEY', '')
    if not key:
        stored=subprocess.run(['/usr/bin/security','find-generic-password','-s','H3Studio.RunningHub','-a',os.environ.get('USER','user'),'-w'],capture_output=True,text=True)
        key=stored.stdout.strip() if stored.returncode==0 else ''
    if not key:
        raise ValueError('自动生成需要 RUNNINGHUB_API_KEY 或钥匙串中的 H3Studio.RunningHub。')
    product = Path(config['产品合图'])
    videos = root/'对标视频'
    snapshots = {}
    next_poll = 0

    def request(mode, batch):
        args = [sys.executable, str(home/'runninghub.py'), mode, str(batch), '--wait', '0']
        if mode == 'submit':
            args += ['--config', str(batch/'runninghub.local.json')]
        result = subprocess.run(args, capture_output=True, text=True,
                                env={**os.environ, 'RUNNINGHUB_API_KEY': key})
        log((result.stdout+result.stderr).strip().replace(key, '[redacted]')[-500:])
        return result.returncode

    def persist():
        temp = state_path.with_suffix('.tmp')
        s.save(temp, state)
        temp.replace(state_path)

    while not stop.is_set():
        for identity,item in state.items():
            if not marker(root,identity).is_file():
                continue
            item['DeepSeek状态']='已取消'
            if item['状态'] in ('已取消','云端已完成，后续已取消','云端失败'):
                continue
            try:
                item['状态'],item['已发送云端取消']=cloud_state(item['批次'],key,item.get('已发送云端取消',False))
                item.pop('取消错误',None)
                if item['状态'] in ('已取消','云端已完成，后续已取消','云端失败'):
                    item.setdefault('完成时间',time.time())
            except Exception as error:
                item['状态']='取消待核对'
                item['取消错误']=str(error).replace(key,'[redacted]')
            persist()

        if state_path.is_file():
            saved=s.read(state_path)
            for checksum,item in state.items():
                if item.get('DeepSeek状态')=='失败' and checksum in saved and 'DeepSeek状态' not in saved[checksum]:
                    item.pop('DeepSeek状态',None)
                    item.pop('DeepSeek错误',None)
        if time.monotonic() >= next_poll:
            next_poll = time.monotonic()+20
            for item in state.values():
                if item['状态'] not in ('已提交', '提交待核对'):
                    continue
                batch = Path(item['批次'])
                task = batch/'RunningHub任务.json'
                if not task.exists() or not s.read(task).get('taskId'):
                    item['状态'] = '提交待核对'
                    continue
                code=request('resume', batch)
                if code:
                    # outputs API reports terminal failure as 805, while 804/813 are pending.
                    # Ask the status endpoint to distinguish network errors from failure.
                    from urllib.request import Request, urlopen
                    payload=json.dumps({'taskId':s.read(task)['taskId']}).encode()
                    query=Request('https://'+cloud.get('host','www.runninghub.cn')+'/openapi/v2/query',
                                  payload,{'Authorization':'Bearer '+key,'Content-Type':'application/json'})
                    try:
                        with urlopen(query,timeout=30) as response:
                            status=json.load(response)
                        if status.get('status') in ('FAILED','CANCELLED','CANCELED'):
                            item['状态']='云端失败'
                            item.setdefault('完成时间',time.time())
                            item['错误']=status.get('errorCode','')
                    except (OSError,ValueError):
                        pass
                task_id = s.read(task)['taskId']
                if (batch/s.CLIP/f'RunningHub_{task_id}.mp4').exists():
                    item['状态'] = '已下载'
                    item.setdefault('完成时间',time.time())
                    s.log_runninghub_review(batch, log)
                persist()

        for identity,item in state.items():
            if marker(root,identity).is_file():
                continue
            if item['状态']!='已下载' or item.get('DeepSeek状态') in ('已完成','失败','请求已发起'):
                continue
            secret=os.environ.get('DEEPSEEK_API_KEY','')
            if not secret:
                saved=subprocess.run(['/usr/bin/security','find-generic-password','-s','H3Studio.DeepSeek','-a',os.environ.get('USER','user'),'-w'],capture_output=True,text=True)
                secret=saved.stdout.strip() if saved.returncode==0 else ''
            if not secret:
                if item.get('DeepSeek状态')!='待配置密钥':
                    log('成片已下载；请在批量设置配置 DeepSeek 密钥，以启用自动优化。')
                item['DeepSeek状态']='待配置密钥'
                persist()
                continue
            batch=Path(item['批次'])
            try:
                from studio_extensions import optimize_spoken_prompt
                local=s.read(batch/'runninghub.local.json')
                text=next(b['textFile'] for b in local['inputs'] if 'textFile' in b)
                template=(batch/text).read_text('utf-8')
                # Mark before the paid API call so interruptions require review.
                item['DeepSeek状态']='请求已发起'
                persist()
                revised=optimize_spoken_prompt(template,secret,usage_dir=batch/'费用')
                if marker(root,identity).is_file():
                    item['DeepSeek状态']='已取消'
                    persist()
                    continue
                s.write(batch/s.PACK/'DeepSeek下一版提示词.txt',revised)
                item['DeepSeek状态']='已完成'
                log('DeepSeek 下一版提示词已保存，动作场景文字保持锁定。')
            except Exception as error:
                item['DeepSeek状态']='失败'
                item['DeepSeek错误']=str(error).replace(secret,'[redacted]')
                log('DeepSeek 自动优化失败，请检查批次记录。')
            persist()

        # Reload limits while listening, so settings apply without restarting jobs.
        settings=home/'自动工作.local.json'
        if settings.is_file():
            latest=s.read(settings)
            config['同时任务数']=latest.get('同时任务数',1)
        from regeneration import candidates
        for source,requested_id in candidates(root):
            if stop.is_set():
                break
            if source.suffix.lower() not in ('.mp4', '.mov', '.mkv', '.webm') or not source.is_file():
                continue
            stat = source.stat()
            signature = (stat.st_size, stat.st_mtime_ns)
            previous = snapshots.get(source)
            snapshots[source] = signature
            if previous != signature:
                continue
            checksum = requested_id or s.digest(source)
            if marker(root,checksum).is_file() and checksum not in state:
                state[checksum]={'状态':'已取消','批次':'','计费尝试':0,'DeepSeek状态':'已取消','源文件':str(source)}
                persist()
            if checksum in state and state[checksum]['状态'] not in ('等待处理','待完善模板'):
                continue
            if checksum not in state:
                state[checksum]={'状态':'等待处理','批次':'','源文件':str(source),'计费尝试':0,'创建时间':time.time()}
                persist()
            active=sum(item['状态'] in ('已提交','提交待核对','取消中','取消待核对') for item in state.values())
            if active>=max(1,min(3,int(config.get('同时任务数',1)))):
                continue
            item=state[checksum]
            latest=s.read(home/'自动工作.local.json')
            product=Path(latest.get('产品合图',str(product)))
            cloud=s.read(mapping_path)
            template_file=latest.get('固定模板配置')
            rendered=None
            if template_file:
                from locked_template import render
                try:
                    rendered=render(template_file)
                except ValueError as error:
                    item['状态']='待完善模板'
                    item['错误']=str(error)
                    persist()
                    log(str(error))
                    continue
            item['状态']='准备素材'
            item['开始时间']=time.time()
            persist()
            try:
                batch = s.run(config['产品'], config['平台'], str(source), source, [product], [],
                              seconds=config['目标秒'], old=rendered or '', log=log, export=False)
            except Exception as error:
                item.update({'状态':'处理失败','错误':str(error),'完成时间':time.time()})
                persist()
                log('参考包处理失败：'+str(error))
                continue
            item.update({'状态':'参考包已完成', '批次':str(batch)})
            state[checksum] = item
            persist()
            try:
                from PIL import Image, ImageOps
                pack = batch/s.PACK
                if template_file:
                    template_config=s.read(Path(template_file))
                    s.save(pack/'固定模板变量快照.json',template_config)
                    shutil.copy2(Path(template_file).parent/template_config['文件'],pack/'固定模板原文.txt')
                local = dict(cloud)
                if cloud.get('graphFile'):
                    graph = (mapping_path.parent/cloud['graphFile']).resolve()
                    if requested_id:
                        import secrets
                        workflow=s.read(graph)
                        for node in workflow.values():
                            if 'noise_seed' in node.get('inputs',{}):
                                node['inputs']['noise_seed']=secrets.randbits(48)
                        s.save(pack/'自动工作流.json',workflow)
                    else:
                        shutil.copy2(graph, pack/'自动工作流.json')
                    local['graphFile'] = f'{s.PACK}/自动工作流.json'
                bindings = []
                duration, _ = s.probe(source)
                for index, binding in enumerate(cloud['inputs']):
                    binding = dict(binding)
                    role = binding.pop('autoSource', None)
                    interval = binding.pop('relativeRange', [0., 1.])
                    crop = binding.pop('crop', None)
                    if role == 'product':
                        dest = pack/f'自动产品_{index}.png'
                        shutil.copy2(product, dest)
                        binding['file'] = dest.relative_to(batch).as_posix()
                    elif role == 'logo':
                        src=Path(latest.get('Logo细节图',''))
                        if not src.is_file():
                            raise ValueError('请在产品与Logo设置选择 Logo 细节图。')
                        dest=pack/f'自动Logo_{index}{src.suffix}'
                        shutil.copy2(src,dest)
                        binding['file']=dest.relative_to(batch).as_posix()
                    elif role == 'grid':
                        grid = Image.new('RGB', (1920,1080), 'black')
                        for frame_index in range(12):
                            at = duration*(interval[0]+(interval[1]-interval[0])*(frame_index+.5)/12)
                            still = pack/f'自动抽帧_{index}_{frame_index}.jpg'
                            s.reference_frame(source, at, still)
                            with Image.open(still) as image:

                                tile=ImageOps.contain(image,(480,360))
                                grid.paste(tile,((frame_index%4)*480+(480-tile.width)//2,
                                                 (frame_index//4)*360+(360-tile.height)//2))
                        dest=pack/f'自动宫格_{index}.png'
                        grid.save(dest)
                        binding['file']=dest.relative_to(batch).as_posix()
                    elif role == 'prompt':
                        prompt=rendered if rendered is not None else (mapping_path.parent/binding['textFile']).read_text('utf-8')
                        dest=pack/'自动提交提示词.txt'
                        s.write(dest,prompt)
                        binding['textFile']=dest.relative_to(batch).as_posix()
                    elif 'file' in binding:
                        src=(mapping_path.parent/binding['file']).resolve()
                        dest=pack/f'固定参考_{index}{src.suffix}'
                        shutil.copy2(src,dest)
                        binding['file']=dest.relative_to(batch).as_posix()
                    bindings.append(binding)
                local['inputs']=bindings
                local['cancelFile']=str(marker(root,checksum))
                s.save(batch/'runninghub.local.json',local)
                if marker(root,checksum).is_file():
                    item['状态']='已取消'
                    item.setdefault('完成时间',time.time())
                    persist()
                    continue
                item['状态']='提交待核对'
                item['计费尝试']=1
                item['提交时间']=time.time()
                persist()
                code=request('submit',batch)
                if (batch/'RunningHub任务.json').exists():
                    item['状态']='已提交'
                elif code:
                    item['状态']='已取消' if marker(root,checksum).is_file() else '提交失败'
                    item.setdefault('完成时间',time.time())
                persist()
            except Exception as error:
                item['状态']='处理失败'
                item.setdefault('完成时间',time.time())
                item['错误']=str(error).replace(key,'[redacted]')
                persist()
                log('自动处理失败：'+item['错误'])
        stop.wait(2)
