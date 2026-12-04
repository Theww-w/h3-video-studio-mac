"""Per-batch usage records. Unknown charges remain explicit."""
import hashlib
import json
from decimal import Decimal
from pathlib import Path


def record_deepseek(result, directory):
    if directory is None:
        return
    directory=Path(directory)
    directory.mkdir(parents=True,exist_ok=True)
    identity=str(result.get('id') or json.dumps(result.get('usage'),sort_keys=True))
    name=hashlib.sha256(identity.encode()).hexdigest()+'.json'
    data={'model':result.get('model'),'usage':result.get('usage'),'id':result.get('id')}
    temporary=directory/(name+'.tmp')
    temporary.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    temporary.replace(directory/name)


def summary(batches, rates):
    points=Decimal(0)
    tokens=0
    rh=Decimal(0)
    ds=Decimal(0)
    unknown_rh=unknown_ds=unknown_doubao=0
    seen_tasks=set()
    seen_calls=set()
    def rate(name):
        value=rates.get(name)
        return Decimal(str(value)) if value not in (None,'') else None
    point_rate=rate('RunningHub每积分元')
    prices=[rate(k) for k in ('DeepSeek缓存输入每百万元','DeepSeek输入每百万元','DeepSeek输出每百万元')]
    for batch in map(Path,batches):
        task=batch/'RunningHub任务.json'
        if task.is_file():
            task_record=json.loads(task.read_text());task_id=task_record.get('taskId')
            if task_id and task_id not in seen_tasks:
                seen_tasks.add(task_id)
                status=batch/'云端状态.json'
                data=json.loads(status.read_text()) if status.is_file() else {}
                usage=data.get('usage') or {}
                value=usage.get('chargedPoint')
                # consumeMoney has no explicit currency in the response, so do not assume CNY.
                if task_record.get('provider')=='Doubao':
                    unknown_doubao+=1
                elif value is None:
                    unknown_rh+=1
                else:
                    count=Decimal(str(value));points+=count
                    if point_rate is None:unknown_rh+=1
                    else:rh+=count*point_rate
        records=list((batch/'费用').glob('*.json'))
        if not records and (batch/'H3参考包'/'DeepSeek下一版提示词.txt').is_file():
            unknown_ds+=1
        for path in records:
            data=json.loads(path.read_text())
            identity=data.get('id') or str(path)
            if identity in seen_calls:continue
            seen_calls.add(identity)
            usage=data.get('usage') or {}
            if 'prompt_tokens' not in usage or 'completion_tokens' not in usage:
                unknown_ds+=1
                continue
            prompt=int(usage['prompt_tokens']);output=int(usage['completion_tokens'])
            hit=int(usage.get('prompt_cache_hit_tokens',0));miss=prompt-hit
            tokens+=prompt+output
            if any(price is None for price in prices):
                unknown_ds+=1
            else:
                ds+=(Decimal(hit)*prices[0]+Decimal(miss)*prices[1]+Decimal(output)*prices[2])/1000000
    return {'积分':str(points),'tokens':tokens,'RunningHub元':rh,'DeepSeek元':ds,
            '合计元':rh+ds,'豆包待核对':unknown_doubao,'待核对':unknown_rh+unknown_ds+unknown_doubao,'RunningHub待核对':unknown_rh,'DeepSeek待核对':unknown_ds}
