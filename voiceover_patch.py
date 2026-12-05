"""Merge only indexed narration; model output never overwrites the fixed scene."""
import copy,re
INSTRUCTION='''当前采用台词补丁模式，覆盖之前完整JSON输出格式要求。只返回JSON对象：hook非空字符串、rationale非空字符串、voiceovers数组。voiceovers每项仅有shot（从1开始的整数）和text（中文台词）。必须逐镜完整覆盖，每镜恰好一项。不返回duration、background、visual或时间轴，不改食材；这些字段由程序保留固定原文。口播字数范围为写作建议，略有差异会提示；不能空白或明显超速。'''
def merge(raw,base):
    if base is None:return raw
    if not isinstance(raw,dict):raise ValueError('台词补丁必须为JSON对象。')
    items=raw.get('voiceovers')
    if not isinstance(items,list) or len(items)!=len(base['shots']):raise ValueError('台词补丁未完整覆盖所有镜头。')
    result=copy.deepcopy(base);seen=set()
    for item in items:
        if not isinstance(item,dict):raise ValueError('台词补丁字段异常。')
        index=item.get('shot');voice=item.get('text')
        if isinstance(index,bool) or not isinstance(index,int) or not 1<=index<=len(result['shots']) or index in seen or not isinstance(voice,str) or not voice.strip():raise ValueError('台词补丁镜头编号重复、缺失或台词为空。')
        seen.add(index);result['shots'][index-1]['voiceover']=voice.strip()
    for name in ['hook','rationale']:
        if not isinstance(raw.get(name),str) or not raw[name].strip():raise ValueError('台词补丁缺少'+name)
        result[name]=raw[name]
    return result

def warnings(plan):
    rows=[]
    for s in plan['shots']:
        count=len(re.findall(r'[\u4e00-\u9fff]',s['voiceover']));span=s['end']-s['start'];low=max(1,int(span*2.0));high=int(max(0,span-.4)*3.4)
        if not low<=count<=high:rows.append({'开始':s['start'],'结束':s['end'],'汉字数':count,'建议范围':[low,high],'提醒':'口播偏短或偏密，成片需核对实际覆盖与自然语速；未仅因建议字数拦截。'})
    return rows
