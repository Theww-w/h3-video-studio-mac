import json,random
from pathlib import Path

def optimize(reference,images,home,seconds=None):
    from creative_versions import ask
    from PIL import Image
    import io,base64
    seconds=seconds if seconds is not None else random.SystemRandom().randint(20,30)
    if not 20<=seconds<=30:raise ValueError('时长需要20–30秒。')
    if not reference.strip():raise ValueError('请先填写参考提示词。')
    content=[{'type':'text','text':json.dumps({'目标秒数':seconds,'参考提示词':reference,'参考图顺序':[Path(p).name for p in images]},ensure_ascii=False)}]
    for i,path in enumerate(images,1):
        with Image.open(path) as image:
            image=image.convert('RGB');image.thumbnail((768,768));buf=io.BytesIO();image.save(buf,'JPEG')
        content.extend([{'type':'text','text':f'Picture {i}'},{'type':'image_url','image_url':{'url':'data:image/jpeg;base64,'+base64.b64encode(buf.getvalue()).decode()}}])
    instruction="""优化用户的产品视频参考提示词。严格保留产品结构、功能分工、右手正握、真实接触施力分离与远景结尾，按实际提供的图片编号，不增加不存在的图位。根据目标秒数调整原分镜时间和动作节奏，复杂开瓶至少4秒，结尾拉远至少3秒。返回JSON：duration整数，shots数组每项start、end数字与description字符串，prompt字符串。shots从0连续到目标秒数。prompt采用H3六段subject_definitions、summary、retention_analysis、detailed_description、overall_soundscape、non_diegetic_music，镜头逐一引用时间。只优化文本，不要求生成视频。"""
    result=ask(content,instruction,Path(home))
    shots=result.get('shots',[])
    if result.get('duration')!=seconds or not shots:raise ValueError('返回时长不符，请重试。')
    previous=0
    for shot in shots:
        if shot.get('start')!=previous or not isinstance(shot.get('end'),(int,float)) or shot['end']<=previous:
            raise ValueError('镜头时间轴不连续，请重试。')
        previous=shot['end']
    if previous!=seconds:raise ValueError('时间轴终点不符。')
    prompt=result.get('prompt','')
    if not all(part+':' in prompt for part in ('subject_definitions','summary','retention_analysis','detailed_description','overall_soundscape','non_diegetic_music')):
        raise ValueError('提示词结构不完整。')
    folder=Path(home)/'提示词优化';folder.mkdir(exist_ok=True)
    from datetime import datetime
    record=folder/(datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'.json')
    record.write_text(json.dumps({'参考':reference,'图片':images,**result},ensure_ascii=False,indent=2),'utf8')
    return prompt,seconds
