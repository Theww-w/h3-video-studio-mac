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
from urllib.error import HTTPError, URLError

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
    route=action if action.startswith('/') else f'/task/openapi/{action}'
    stage={'/api/openapi/getJsonApiFormat':'核对云端工作流','upload':'上传参考图','create':'提交生成','outputs':'查询任务','cancel':'取消任务','/openapi/v2/query':'查询用量'}[action]
    request=Request(f'https://{host}{route}',payload,
                    {'Authorization':f'Bearer {key}','Content-Type':content_type})
    try:
        with urlopen(request,timeout=90) as response:
            return json.load(response)
    except HTTPError as error:
        tip='请核对 API Key 和工作流所属账号。' if error.code in (401,403) else '请检查平台服务和配置的域名。'
        raise ValueError(f'{stage}失败，{host} 返回 HTTP {error.code}。{tip}') from None
    except (URLError,TimeoutError) as error:
        reason=getattr(error,'reason',error)
        raise ValueError(f'{stage}时无法连接 {host}（{type(reason).__name__}）。') from None
    except (json.JSONDecodeError,UnicodeError):
        raise ValueError(f'{stage}失败，{host} 未返回有效的 API 响应。') from None

def okay(response):
    if response['code']!=0:
        hints={380:'请用保存后的云端工作流 ID，并核对 API Key 是否能访问。',802:'请核对 API Key 是否有效。',
               803:'请重新核对云端工作流的节点映射。',810:'请确认云端工作流已保存，并按平台要求完成首次运行。'}
        raise ValueError(f'RunningHub 返回错误码 {response["code"]}。{hints.get(response["code"],"请在 RunningHub 查看详情。")}')
    return response['data']

def check_workflow(config,host,key,nodes):
    try:
        data=okay(post(host,key,'/api/openapi/getJsonApiFormat',
                       {'apiKey':key,'workflowId':config['workflowId']}))
        graph=json.loads(data['prompt']) if isinstance(data['prompt'],str) else data['prompt']
    except (ValueError,KeyError,TypeError) as error:
        message=str(error) if type(error) is ValueError else '返回的 API 工作流格式不可读。'
        raise ValueError('云端绑定检查未通过。'+message) from None
    for node,field,_,_ in nodes:
        if field not in graph.get(node,{}).get('inputs',{}):
            raise ValueError(f'云端工作流缺少 {node}:{field}。请保存正确版本，再导入对应 JSON。')
    if str(config['outputNode']) not in graph:
        raise ValueError(f'云端工作流缺少输出节点 {config["outputNode"]}。')

def submit(batch, config, host, key, record):
    def check_cancel():
        path=Path(config.get('cancelFile',str(batch/'取消请求.json')))
        if path.is_file():
            raise ValueError('任务已请求取消，停止上传和提交。')
    check_cancel()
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
    if not any(kind=='file' for _,_,kind,_ in nodes):
        raise ValueError('请绑定至少一份参考文件对应的加载节点。')
    graph=None
    if config.get('graphFile'):
        graph_path=(batch/config['graphFile']).resolve()
        if not graph_path.is_relative_to(batch) or not graph_path.is_file():
            raise ValueError('批次内找不到保存的工作流。')
        graph=json.loads(graph_path.read_text('utf-8'))
        for node,field,_,_ in nodes:
            if field not in graph.get(node,{}).get('inputs',{}):
                raise ValueError(f'保存的工作流缺少 {node}:{field}。')
        if str(config['outputNode']) not in graph:
            raise ValueError('保存的工作流缺少输出节点。')
    else:
        check_workflow(config,host,key,nodes)
    bindings=[]
    for node,field,kind,value in nodes:
        check_cancel()
        if kind=='file':
            try:
                value=okay(post(host,key,'upload',{'apiKey':key,'fileType':'input'},value))['fileName']
            except ValueError as error:
                raise ValueError(f'参考图节点 {node} 上传失败。{error}') from None
        bindings.append({'nodeId':node,'fieldName':field,'fieldValue':value})
    check_cancel()
    with record.open('x',encoding='utf-8') as f:
        json.dump({'状态':'已发起提交，待获取 ID','workflowId':config['workflowId'],'host':host},f,ensure_ascii=False)
    request={'apiKey':key,'workflowId':config['workflowId'],'nodeInfoList':bindings}
    if graph is not None:
        for binding in bindings:
            graph[binding['nodeId']]['inputs'][binding['fieldName']]=binding['fieldValue']
        request.pop('nodeInfoList')
        request['workflow']=json.dumps(graph,ensure_ascii=False)
        (batch/'已提交工作流.json').write_text(json.dumps(graph,ensure_ascii=False,indent=2),encoding='utf-8')
    if config.get('instanceType'):
        request['instanceType']=config['instanceType']
    check_cancel()
    response=post(host,key,'create',request)
    if response.get('code')!=0 and not (response.get('data') or {}).get('taskId'):
        # A response with an explicit rejection can be corrected and retried.
        if response.get('code') in (301,380,412,416,421,433,435,436,801,802,803,810,811,812,814):
            record.unlink()
    result=okay(response)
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
        from delivery import export_clip
        try:
            export_clip(Path(__file__).resolve().parent,batch,dest)
        except OSError:
            print('原片已保留；自定义保存目录不可写，请检查目录。')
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
    try:
        usage=post(host,key,'/openapi/v2/query',{'taskId':task_id})
        (batch/'云端状态.json').write_text(json.dumps(usage,ensure_ascii=False,indent=2),encoding='utf-8')
    except (ValueError,OSError):
        pass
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
    from delivery import export_clip
    try:
        export_clip(Path(__file__).resolve().parent,batch,dest)
    except OSError:
        print("成片已下载；自定义保存目录不可写，请检查目录后续查重试。")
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
        if not saved.get('taskId'):
            raise ValueError('提交结果未知。请先在 RunningHub 任务列表核对，避免重复提交。')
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
