"""Observe the native Doubao composer before clicking a mode toggle."""
import sys,tempfile,json
from pathlib import Path

def observe():
    from doubao_submit import screen
    with tempfile.TemporaryDirectory(prefix='xwy-doubao-check-') as folder:
        data=screen(Path(folder))
        (Path(__file__).parent/'豆包模式识别最近记录.json').write_text(json.dumps(data,ensure_ascii=False,indent=2))
        return data

def is_video(data):
    # Ignore chat history and sidebar text: only the composer controls count.
    rows=[r for r in data.get('text',[]) if r.get('y',0)>.80]
    text=' '.join(r['text'] for r in rows)
    return '视频生成' in text and 'seedance' in text.lower()

def preflight():
    from doubao_client import probe
    probe();observe()

def ensure_video():
    import subprocess,time
    data=observe()
    if is_video(data):return
    rows=[r for r in data['text'] if r.get('y',0)>.90 and r.get('x',0)>.25 and '视频生成' in r['text']]
    if len(rows)!=1:raise ValueError('未识别到唯一的视频生成入口，停止点击')
    r=rows[0]
    subprocess.run(['osascript','-l','JavaScript',str(Path(__file__).with_name('doubao_click.js')),str(r['x']*1200),str(r['y']*800)],check=True,capture_output=True)
    time.sleep(.8)
    if not is_video(observe()):raise ValueError('点击入口后未确认视频模式，未上传')

def configure(seconds,model):
    import subprocess,time,re
    subprocess.run(['osascript','-e','tell application "Doubao" to activate'],check=True,capture_output=True)
    time.sleep(.4)
    helper=Path(__file__).with_name('doubao_click.js')
    def click(x,y):
        subprocess.run(['osascript','-l','JavaScript',str(helper),str(x),str(y)],check=True,capture_output=True)
        time.sleep(.4)
    if not is_video(observe()):raise ValueError('尚未进入视频模式')
    click(590,755)
    data=observe()
    norm=lambda v:re.sub(r'\s+','',v).lower()
    options=[r for r in data['text'] if norm(r['text'])==norm(model)]
    if len(options)!=1:raise ValueError('未找到唯一的模型选项：'+model)
    r=options[0];click(r['x']*1200,r['y']*800)
    click(770,755)
    data=observe();text=' '.join(r['text'] for r in data['text'])
    if '4s' not in text or '15s' not in text:raise ValueError('时长面板未核对为4–15秒，停止设置')
    click(594+(seconds-4)/11*334,687.5)
    click(505,635)
    from doubao_submit import verify
    data=observe();verify({'text':[r for r in data['text'] if r.get('y',0)>.90]},{'秒数':seconds,'工作站模型偏好':model})
    return data

if __name__=='__main__':
    try:
        if len(sys.argv)>1 and sys.argv[1]=='--ensure':ensure_video();print('video')
        elif len(sys.argv)>1 and sys.argv[1]=='--configure':configure(int(sys.argv[2]),sys.argv[3]);print('configured')
        else:print('video' if is_video(observe()) else 'chat')
    except Exception as error:
        print(str(error),file=sys.stderr);sys.exit(1)
