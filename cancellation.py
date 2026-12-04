"""Durable cancellation requests, separate from the queue writer."""
import json
from pathlib import Path


def marker(root, identity):
    return Path(root)/'取消请求'/f'{identity}.json'


def request(root, identity):
    path=marker(root,identity)
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text('{"取消":true}',encoding='utf-8')


def cloud_state(batch, key, sent=False):
    import runninghub as rh
    batch=Path(batch)
    record=batch/'RunningHub任务.json'
    if not record.exists():
        return '已取消',False
    saved=json.loads(record.read_text('utf-8'))
    if not saved.get('taskId'):
        return '取消待核对',sent
    if saved.get('provider')=='Doubao':
        from seedance_2 import query,request
        from creative_versions import key as credential
        key=credential('Doubao')
        response=query(key,saved['taskId']);status=response['status']
        if status=='SUCCESS':return '云端已完成，后续已取消',sent
        if status=='FAILED':return '云端失败',sent
        if status=='CANCELED':return '已取消',True
        if status=='running':return '取消中',sent
        if not sent:
            request(key,'DELETE',saved['taskId']);sent=True
        # Successful deletion means no more local processing; never submit another task.
        return '已取消',True
    host=saved['host']
    task=saved['taskId']
    response=rh.post(host,key,'/openapi/v2/query',{'taskId':task})
    (batch/'云端状态.json').write_text(json.dumps(response,ensure_ascii=False,indent=2),encoding='utf-8')
    status=response.get('status')
    if status in ('CANCELLED','CANCELED'):
        return '已取消',True
    if status=='SUCCESS':
        return '云端已完成，后续已取消',sent
    if status=='FAILED':
        return '云端失败',sent
    if not sent:
        rh.okay(rh.post(host,key,'cancel',{'apiKey':key,'taskId':task}))
        sent=True
    return '取消中',sent
