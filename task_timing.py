"""Display persisted queue timing without inventing times for historical tasks."""
import json
import time
from pathlib import Path


def clock(seconds):
    seconds=max(0,int(seconds))
    hours,remainder=divmod(seconds,3600)
    minutes,seconds=divmod(remainder,60)
    return f'{hours:02}:{minutes:02}:{seconds:02}' if hours else f'{minutes:02}:{seconds:02}'


def elapsed(item, now=None):
    now=time.time() if now is None else now
    start=item.get('提交时间',item.get('开始时间'))
    if start is not None:
        end=item.get('完成时间',now)
        return clock(end-start)
    if item.get('创建时间') is not None and item.get('状态')=='等待处理':
        return '等待 '+clock(now-item['创建时间'])
    if item.get('批次'):
        status=Path(item['批次'])/'云端状态.json'
        if status.is_file():
            data=json.loads(status.read_text('utf-8'))
            seconds=(data.get('usage') or {}).get('taskCostTime')
            if seconds is not None:
                return '云端 '+clock(float(seconds))
        record=Path(item['批次'])/'RunningHub任务.json'
        if record.is_file() and item.get('状态') in ('已提交','提交待核对','取消中','取消待核对'):
            return '提交后 '+clock(now-record.stat().st_mtime)
    return '—'
