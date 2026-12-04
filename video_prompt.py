"""Create one source-specific H3 prompt from visual evidence and local transcripts."""
import base64
import io
import json
import math
import os
import re
import subprocess
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from PIL import Image, ImageOps


def local_transcripts(video, batch):
    import studio as s
    home=Path(__file__).resolve().parent
    folder=Path(batch)/'源视频分析'
    folder.mkdir(exist_ok=True)
    s.ff('-i',video,'-vf','fps=2,scale=640:-2','-q:v','3',folder/'frame_%04d.jpg')
    source=home/'caption_transcript.swift'
    executable=home/'runtime'/'caption_transcript'
    if not executable.exists() or executable.stat().st_mtime<source.stat().st_mtime:
        subprocess.run(['swiftc',str(source),'-o',str(executable)],check=True,capture_output=True)
    files=sorted(folder.glob('frame_*.jpg'))
    result=subprocess.run([str(executable),*map(str,files)],check=True,capture_output=True,text=True,timeout=180)
    captions=json.loads(result.stdout)
    (folder/'字幕OCR.json').write_text(json.dumps(captions,ensure_ascii=False,indent=2),encoding='utf-8')
    speech=[]
    speech_source=home/'source_speech.swift'
    try:
        speech_result=subprocess.run(['swift',str(speech_source),str(video)],capture_output=True,text=True,timeout=45)
        if speech_result.returncode==0:
            speech=json.loads(speech_result.stdout)
    except (OSError,ValueError,subprocess.TimeoutExpired):
        pass
    (folder/'本机语音识别.json').write_text(json.dumps(speech,ensure_ascii=False,indent=2),encoding='utf-8')
    return {'字幕OCR':captions,'本机语音识别':speech}


def source_prompt(guide, evidence, images, duration, key, usage_dir, brand='小顽意'):
    from costs import record_deepseek
    from studio_extensions import deepseek_http_message
    content=[{'type':'text','text':json.dumps({
        '规范模板':guide,'原视频证据':evidence,'目标秒':duration,
        '图片顺序':'第1张是产品三视图，第2张是Logo细节，后续为原视频按时间分组的动作宫格，部分帧可能保留源字幕；文字只用于理解口播，不得复制进成片画面。'},
        ensure_ascii=False)}]
    for path in images:
        with Image.open(path) as image:
            image=ImageOps.contain(image.convert('RGB'),(960,960))
            output=io.BytesIO()
            image.save(output,format='JPEG',quality=80)
        content.append({'type':'image_url','image_url':{'url':'data:image/jpeg;base64,'+base64.b64encode(output.getvalue()).decode()}})
    instruction='''根据本条原视频的宫格、时间映射、字幕OCR和本机语音识别，重新编写这条视频专属的H3分镜。模板只提供产品、Logo和物理动作规范，不沿用示例食材、固定镜头数量或时间分配。不得编造观察结果；字幕OCR可能含背景文字，语音也可能识别错字，结合证据纠正，不把装饰文字当口播。口播只根据原视频字幕OCR整理，按字幕出现顺序去重，保留原台词、品牌和含义，不增删卖点或润色。语音识别仅辅助辨认OCR错字，不能补出字幕里没有的句子。字幕不足或无法可靠辨认时voiceover留空，不编造台词。Logo仅保留参考，不安排额外特写、动作或镜头时间，不为Logo牺牲原片动作。每个食材只剪一次，剪断后才落下，产品和Logo以图片为准。输出JSON对象，字段background为原片背景描述，summary为本条概述，shots为连续时间顺序数组，每项仅含start、end（秒）、visual（英文画面描述）、voiceover（中文台词）。第一镜start为0，前后衔接，最后end等于目标秒。禁止占位符、字幕、宫格画面和额外重复切剪。必须按宫格时间映射定位原片镜头，不把每张宫格直接当作一个顺序镜头。口播提到鱼虾海鲜时画面必须为鱼虾；提到鸡脚或鸡爪时必须为鸡脚，只剪软皮连接处，不换成鸡腿肉。口播提到哪种食材，visual必须明确写同种食材的英文名。一句口播同时包含鱼虾和鸡脚时，必须拆成相邻两个镜头，第一镜只读鱼虾海鲜部分并展示鱼虾，第二镜读鸡脚部分并展示鸡脚，不允许一镜同时读两种食材。若原片画面与口播冲突，以口播食材对应画面为准，同时保留背景和镜头节奏。纠正明显语音错字，例如“薅羊毛”语境用“不薅”，不要误写“不要”。按原视频字幕时间安排口播，保留结尾完整字幕，不强制留一秒无声而删掉原台词。'''
    is_peeler='This is a peeler' in guide
    if is_peeler:
        instruction=instruction.replace('每个食材只剪一次，剪断后才落下，产品和Logo以图片为准。','使用当前削皮器产品与Logo。削皮必须先接触、再沿表面滑动、薄皮分离、最后落下，不出现剪刀闭合。大冬瓜、南瓜、哈密瓜按模板及原片镜头选择；保留原片实际镜头切点、动作次数、停顿、语速及收尾。替换食材时只修改对应食材名和动作对象，其余台词、场景及时间轴不变。不强塞三种食材。')
        instruction=instruction.replace('禁止占位符、字幕、宫格画面和额外重复切剪。','禁止占位符、字幕、宫格画面和无依据的重复削皮。')
        start=instruction.index('口播提到鱼虾海鲜时')
        end=instruction.index('若原片画面与口播冲突',start)
        instruction=instruction[:start]+'口播提到冬瓜、南瓜或哈密瓜时，visual必须出现对应英文食材名。'+instruction[end:]
        instruction=instruction.replace('口播只根据原视频字幕OCR整理，','口播以原视频字幕OCR为基础；按模板替换食材时，仅允许修改对应食材名称。')
    body={'model':os.environ.get('DEEPSEEK_VISION_MODEL','deepseek-flash'),
          'thinking':{'type':'disabled'},'max_tokens':16000,'response_format':{'type':'json_object'},
          'messages':[{'role':'system','content':instruction},{'role':'user','content':content}]}
    request=Request('https://api.deepseek.com/chat/completions',json.dumps(body).encode(),
                    {'Authorization':'Bearer '+key,'Content-Type':'application/json'})
    try:
        with urlopen(request,timeout=180) as response:result=json.load(response)
        record_deepseek(result,usage_dir)
        choice=result['choices'][0]
        if choice['finish_reason']!='stop':raise ValueError('专属提示词生成不完整。')
        plan=json.loads(choice['message']['content'])
        shots=plan['shots']
        if not isinstance(shots,list) or not 1<=len(shots)<=24:raise ValueError('专属提示词镜头数异常。')
        previous=0.
        for shot in shots:
            start=float(shot['start']);end=float(shot['end'])
            if not math.isfinite(start+end) or abs(start-previous)>.05 or not start<end<=duration+.05:
                raise ValueError('专属提示词时间轴不连续，已停止提交。')
            if not isinstance(shot['visual'],str) or not isinstance(shot['voiceover'],str):
                raise ValueError('专属提示词内容格式异常。')
            previous=end
        if abs(previous-duration)>.05:raise ValueError('专属提示词没有覆盖目标时长。')
        foods=[(r'鱼虾|海鲜',r'fish|shrimp|seafood'),(r'鸡脚|鸡爪',r'chicken (?:foot|feet)|claw'),
               (r'葱',r'scallion|spring onion|green onion'),(r'菜花|西兰花',r'cauliflower|broccoli')]
        if is_peeler:
            foods=[(r'冬瓜',r'winter melon|wax gourd'),(r'南瓜',r'pumpkin'),(r'哈密瓜',r'hami melon|cantaloupe|muskmelon')]
        for shot in shots:
            for chinese,english in foods:
                if re.search(chinese,shot['voiceover']) and not re.search(english,shot['visual'],re.I):
                    raise ValueError('食材口播与分镜不一致，已暂停提交：'+shot['voiceover'])

        if '【' in json.dumps(plan,ensure_ascii=False):raise ValueError('专属提示词仍含占位符。')
        identity=guide.split('summary:')[0].strip()
        identity+='\nLogo is a secondary reference only. Preserve normal product geometry and source actions; do not add logo holds or enforce exact glyph reproduction.'
        physical=guide.split('Physical action rules:',1)[1].split('overall_soundscape:',1)[0].strip()
        background=str(plan['background']);summary=str(plan['summary'])
        lines=[]
        for index,shot in enumerate(shots,1):
            lines.append(f"[Shot {index}] {shot['start']}–{shot['end']} seconds. {shot['visual']}\nVoiceover: <d>[Chinese] {shot['voiceover']}</d>")
        action_sound=('Soft scraping only during visible peeling contact; no scissor snips.' if is_peeler else 'One snip per actual severing; water sound only during rinse.')
        prompt='\n\n'.join([identity,'summary:\n'+summary,
            'Reference kitchen background:\n'+background,'detailed_description:\n'+'\n\n'.join(lines),
            'Physical action rules:\n'+physical,
            f'overall_soundscape:\nOne consistent Mandarin female voice. Read only tagged Chinese dialogue once in order. Match ingredient to narration. Complete within {duration} seconds. No subtitles or screen graphics. {action_sound}',
            'non_diegetic_music:\nQuiet light instrumental below narration, no vocals.'])
        from subtitle_policy import enforce
        return enforce(prompt),plan
    except HTTPError as error:
        raise ValueError(deepseek_http_message(error.code)) from None
    except (URLError,TimeoutError):
        raise ValueError('DeepSeek 视频专属提示词请求超时或网络失败。') from None
    except (KeyError,IndexError,TypeError,json.JSONDecodeError):
        raise ValueError('DeepSeek 视频专属提示词格式异常，未提交生成。') from None


def source_prompt_with_repair(guide,evidence,images,duration,key,usage_dir,brand='小顽意'):
    try:
        return source_prompt(guide,evidence,images,duration,key,usage_dir,brand)
    except ValueError as error:
        if not any(text in str(error) for text in ('食材口播','时间轴','收尾','目标时长','生成不完整')):
            raise
        repaired=dict(evidence)
        repaired['校验错误']=str(error)
        repaired['纠错要求']=('按原片镜头时间修正冬瓜、南瓜、哈密瓜与口播的对应；保留完整接触、滑动、薄皮分离动作及收尾台词，不添加镜头。' if 'This is a peeler' in guide else '鱼虾和鸡脚拆成两个镜头，分别读对应短句。不要一镜读完整句。保留原视频结尾字幕台词。')
        return source_prompt(guide,repaired,images,duration,key,usage_dir,brand)
