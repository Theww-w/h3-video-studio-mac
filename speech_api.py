"""Volcengine recording ASR: one request, cached by audio hash, no public upload URL."""
import base64,hashlib,json,math,uuid,time
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.error import HTTPError,URLError
ENDPOINT='https://openspeech.bytedance.com/api/v3/auc/bigmodel/recognize/flash'
RESOURCE='volc.bigasr.auc_turbo'

def parse(result):
    rows=[]
    for utterance in result.get('result',{}).get('utterances',[]):
        words=utterance.get('words') or [utterance]
        for word in words:
            a,b=word.get('start_time'),word.get('end_time');text=word.get('text','').strip()
            if not text or any(isinstance(x,bool) or not isinstance(x,(int,float)) or not math.isfinite(x) for x in [a,b]) or not 0<=a<b:continue
            rows.append({'text':text,'second':a/1000,'duration':(b-a)/1000,'来源':'火山语音API'})
    if not rows:raise ValueError('语音API未返回有效时间戳，无法据此核对同步。')
    return rows

def recognize(audio,folder):
    from creative_versions import key,save
    audio=Path(audio);folder=Path(folder);digest=hashlib.sha256(audio.read_bytes()).hexdigest();cache=folder/'语音API识别.json'
    if cache.exists():
        data=json.loads(cache.read_text())
        if data.get('音频SHA256')==digest:
            if data.get('状态码')!='20000000':raise ValueError('上次语音API状态 '+str(data.get('状态码'))+'，请先核对服务权限与账单。')
            return parse(data['原始结果'])
    marker=folder/'语音API请求.json'
    if marker.exists() and json.loads(marker.read_text()).get('音频SHA256')==digest:raise ValueError('上次语音API请求结果待核对，未自动重复收费。')
    secret=key('SpeechASR');request_id=str(uuid.uuid4())
    body={'user':{'uid':'h3studio'},'audio':{'data':base64.b64encode(audio.read_bytes()).decode()},'request':{'model_name':'bigmodel','enable_itn':True,'enable_punc':True}}
    req=Request(ENDPOINT,json.dumps(body).encode(),{'Content-Type':'application/json','X-Api-Key':secret,'X-Api-Resource-Id':RESOURCE,'X-Api-Request-Id':request_id,'X-Api-Sequence':'-1'})
    save(marker,{'音频SHA256':digest,'requestId':request_id,'时间':time.time(),'状态':'已发起'})
    try:
        with urlopen(req,timeout=120) as response:
            code=response.headers.get('X-Api-Status-Code','');logid=response.headers.get('X-Tt-Logid','');result=json.load(response)
    except HTTPError as error:raise ValueError(f'语音API HTTP {error.code}，请检查语音服务密钥、权限和额度；未自动重试。') from None
    except (URLError,TimeoutError):raise ValueError('语音API网络未完成；结果待核对，不自动重复请求。') from None
    save(folder/'费用/语音API用量.json',{'provider':'VolcengineASR','requestId':request_id,'resource':RESOURCE,'音频毫秒':result.get('audio_info',{}).get('duration'),'费用元':None,'说明':'按语音控制台账单核对，不计入DeepSeek token费用。'})
    save(cache,{'音频SHA256':digest,'状态码':code,'logid':logid,'原始结果':result})
    if code!='20000000':raise ValueError('语音API返回状态 '+code+'，未将其当作成功。')
    return parse(result)
