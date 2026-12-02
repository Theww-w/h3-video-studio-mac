"""Submit one RunningHub task for an existing H3 Studio batch."""
import argparse
import json
import os
import shutil
import sys
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

def post(host, key, action, fields, path=None):
    if path is None:
        payload=json.dumps(fields).encode()
        content_type='application/json'
    else:
        boundary=uuid.uuid4().hex
        payload=b''.join(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode()
            for name,value in fields.items())
        payload+=f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="input{path.suffix.lower()}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode()
        payload+=path.read_bytes()+f'\r\n--{boundary}--\r\n'.encode()
        content_type=f'multipart/form-data; boundary={boundary}'
    request=Request(f'https://{host}/task/openapi/{action}',payload,
                    {'Authorization':f'Bearer {key}','Content-Type':content_type})
    with urlopen(request,timeout=90) as response:
        return json.load(response)

def okay(response):
    if response['code']!=0:
        raise ValueError(f'RunningHub 返回错误码 {response["code"]}。请在 RunningHub 查看详情。')
    return response['data']

def submit(batch, config, host, key, record):
    nodes=[]
    overrides=config['inputs']
    for item in overrides:
        node_id,field=item['nodeId'],item['fieldName']
        if not str(node_id).isdigit() or not field:
            raise ValueError('请先配置实际工作流节点和字段名。')
        choices=[name for name in ('file','textFile','value') if name in item]
        if len(choices)!=1:
            raise ValueError('每个节点只填写一个 file、textFile 或 value。')
        kind=choices[0]
        value=item[kind]
        if kind!='value':
            path=(batch/value).resolve()
            if not path.is_relative_to(batch) or not path.is_file():
                raise ValueError(f'批次内找不到输入文件 {value}。')
            value=path.read_text('utf-8-sig') if kind=='textFile' else path
        nodes.append((str(node_id),field,kind,value))
    if not nodes or not any(kind=='file' and value.name=='对标12宫格.jpg' for _,_,kind,value in nodes):
        raise ValueError('请绑定对标12宫格.jpg 对应的图片加载节点。')
    bindings=[]
    for node,field,kind,value in nodes:
        if kind=='file':
            value=okay(post(host,key,'upload',{'apiKey':key,'fileType':'input'},value))['fileName']
        bindings.append({'nodeId':node,'fieldName':field,'fieldValue':value})
    with record.open('x',encoding='utf-8') as f:
        json.dump({'状态':'已发起提交，待获取 ID','workflowId':config['workflowId'],'host':host},f,ensure_ascii=False)
    request={'apiKey':key,'workflowId':config['workflowId'],'nodeInfoList':bindings}
    if config.get('instanceType'):
        request['instanceType']=config['instanceType']
    result=okay(post(host,key,'create',request))
    task_id=str(result['taskId'])
    save_task(record,host,task_id,str(config['outputNode']))
    return task_id

def save_task(record,host,task_id,node):
    pending=record.with_suffix('.tmp')
    pending.write_text(json.dumps({'host':host,'taskId':task_id,'outputNode':node}),encoding='utf-8')
    pending.replace(record)

def fetch(batch, host, key, task_id, node, wait):
    dest=batch/'03_H3生成视频'/f'RunningHub_{task_id}.mp4'
    if dest.is_file():
        return dest
    deadline=time.monotonic()+wait
    while True:
        response=post(host,key,'outputs',{'apiKey':key,'taskId':task_id})
        if response['code'] not in (804,813):
            outputs=okay(response)
            break
        if time.monotonic()>=deadline:
            print('任务仍在排队或运行，之后可执行 resume。')
            return None
        time.sleep(10)
    videos=[item for item in outputs if str(item.get('nodeId'))==node and item.get('fileType','').lower()=='mp4']
    if len(videos)!=1:
        raise ValueError('输出节点没有唯一的 MP4，请在 RunningHub 核对任务结果及节点。')
    url=videos[0]['fileUrl']
    if urlsplit(url).scheme!='https':
        raise ValueError('输出地址不是 HTTPS。')
    dest.parent.mkdir(exist_ok=True)
    tmp=dest.with_suffix('.part')
    with urlopen(url,timeout=120) as response, tmp.open('wb') as file:
        shutil.copyfileobj(response,file)
    if tmp.stat().st_size==0:
        raise ValueError('下载结果为空。')
    tmp.replace(dest)
    return dest

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('mode',choices=['submit','resume'])
    parser.add_argument('batch',type=Path)
    parser.add_argument('--config',type=Path)
    parser.add_argument('--wait',type=int,default=900)
    parser.add_argument('--task-id',help='已在 RunningHub 找到的任务，用于恢复提交时未收到响应的情况')
    args=parser.parse_args()
    key=os.environ.get('RUNNINGHUB_API_KEY')
    if not key:
        raise ValueError('请先在本机设置 RUNNINGHUB_API_KEY。')
    batch=args.batch.resolve()
    if not (batch/'记录.json').is_file():
        raise ValueError('请选择工作站生成的一轮批次目录。')
    record=batch/'RunningHub任务.json'
    config=json.loads(args.config.read_text('utf-8-sig')) if args.config else {}
    if args.mode=='resume' and not args.task_id:
        saved=json.loads(record.read_text('utf-8'))
        config={'host':saved['host'],'outputNode':saved.get('outputNode','')}
        task_id=saved.get('taskId','')
    else:
        task_id=args.task_id
    host=config.get('host','www.runninghub.cn')
    node=str(config.get('outputNode',''))
    if host not in ('www.runninghub.cn','www.runninghub.ai') or not node.isdigit():
        raise ValueError('需要填写实际的 RunningHub 域名和 MP4 输出节点 ID。若提交响应丢失，请用 --config 和 --task-id 恢复。')
    if args.mode=='submit':
        if record.exists():
            raise ValueError('这轮已有提交记录。请使用 resume，避免重复扣费。')
        if not str(config.get('workflowId','')).isdigit() or config.get('instanceType') not in (None,'default','plus','ultra'):
            raise ValueError('请填写实际工作流 ID 和适用的实例规格。')
        task_id=submit(batch,config,host,key,record)
    if not task_id or not task_id.isdigit():
        raise ValueError('任务 ID 无效，请到 RunningHub 查看任务列表。')
    print(f'RunningHub 任务 ID {task_id}',flush=True)
    result=fetch(batch,host,key,task_id,node,max(0,args.wait))
    if result:
        print(f'成片已保存 {result}')

if __name__=='__main__':
    try:
        main()
    except (OSError,ValueError,KeyError) as error:
        # Signed CDN URLs and HTTP response bodies stay out of logs.
        message=str(error) if type(error) is ValueError else f'{type(error).__name__}。请检查配置、网络或已有任务。'
        sys.exit(message)
