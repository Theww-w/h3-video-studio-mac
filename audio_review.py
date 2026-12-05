"""On-device transcription of generated audio, without a paid API."""
import difflib
import json
import re
import subprocess
import tempfile
from pathlib import Path


def recognize(video, folder):
    import studio as s
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    audio=folder/'成片音频.wav'
    s.ff('-y','-i',video,'-vn','-ac','1','-ar','16000','-c:a','pcm_s16le',audio)
    config=s.read(s.HOME/'自动工作.local.json',{})
    if config.get('音频识别渠道')=='火山语音API':
        from speech_api import recognize as recognize_api
        return recognize_api(audio,folder),audio
    result=subprocess.run(['swift',str(s.HOME/'source_speech.swift'),str(audio)],capture_output=True,text=True,timeout=70)
    if result.returncode:
        reason=result.stderr.strip()[-400:]
        raise ValueError('本机语音识别未完成。请检查 macOS 语音识别权限及普通话离线语音支持。'+(' 原因：'+reason if reason else ''))
    rows=json.loads(result.stdout)
    rows=[r for r in rows if isinstance(r,dict) and isinstance(r.get('text'),str) and r['text'].strip() and isinstance(r.get('second'),(int,float)) and isinstance(r.get('duration'),(int,float)) and r['duration']>0]
    if not rows:raise ValueError('未识别到清晰口播；音频已提取，可播放核对。')
    return rows,audio


def review(batch):
    import studio as s
    batch=Path(batch);task=s.read(batch/'RunningHub任务.json')['taskId']
    clip=batch/s.CLIP/f'RunningHub_{task}.mp4'
    if not clip.is_file():raise ValueError('请等待生成视频下载完成。')
    folder=batch/'成片音频检查';folder.mkdir(exist_ok=True)
    rows,audio=recognize(clip,folder)
    expected=[]
    # Original OCR is the user's narration source; ASR output is kept separate.
    captions=[]
    from creative_versions import previous,video
    baseline=previous(s.HOME,batch)
    reference=video(baseline) if baseline else None
    reference_rows=[];reference_error=''
    if reference and reference.is_file():
        try:reference_rows,_=recognize(reference,folder/'参考音频')
        except (ValueError,OSError,subprocess.TimeoutExpired) as error:reference_error=str(error)
    actual=''.join(row['text'] for row in rows)
    original=''.join(row['text'] for row in reference_rows)
    normalize=lambda value:re.sub(r'[^\w\u4e00-\u9fff]','',value).lower()
    changes=[]
    if original:
        left,right=normalize(original),normalize(actual)
        for op,a,b,c,d in difflib.SequenceMatcher(None,left,right,autojunk=False).get_opcodes():
            if op!='equal':changes.append({'类型':op,'参考':left[a:b],'成片':right[c:d]})
    report={'成片':str(clip),'音频':str(audio),'成片识别':rows,'成片口播':actual,'参考识别':reference_rows,'参考口播':original,'参考识别错误':reference_error,'字幕OCR':captions,'文字差异':changes,'说明':'本机普通话识别，错字和漏字需试听确认。文字差异不等于实际口播错误；未自动评判配乐、音质或音画同步。'}
    s.save(folder/'音频检查.json',report)
    lines=['成片口播（已配置的识别渠道）',actual,'','时间点']
    lines += [f"{row['second']:.2f}–{row['second']+row['duration']:.2f} 秒：{row['text']}" for row in rows]
    lines += ['','上一版口播（本机识别）',original or reference_error or '暂无上一版已完成视频','', '疑似文字差异（请试听确认）']
    lines += [f"{x['类型']}：参考「{x['参考']}」 → 成片「{x['成片']}」" for x in changes]
    lines += ['',report['说明']]
    (folder/'口播对比.txt').write_text('\n'.join(lines),encoding='utf-8')
    return folder,report
