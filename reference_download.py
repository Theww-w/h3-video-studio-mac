import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

def download_reference(url, folder, ffmpeg_dir=None):
    from link_documents import extract_links
    import re
    matches=re.findall(r'https?://[^\s<>\"\u3000]+',url)
    if matches:url=matches[0].rstrip('，。；！？,;!?)）]')
    url=url.strip()
    parsed=urlsplit(url)
    if parsed.scheme not in ('http','https') or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError('请输入有效的 http 或 https 视频链接。')
    if importlib.util.find_spec('yt_dlp'):
        command=[sys.executable,'-B','-m','yt_dlp']
    elif executable:=shutil.which('yt-dlp'):
        command=[executable]
    else:
        raise RuntimeError('没有找到 yt-dlp。Mac 可以执行 brew install yt-dlp。')
    folder.mkdir(parents=True)
    command+=['--ignore-config','--no-cache-dir','--no-playlist','--no-progress',
              '--socket-timeout','20','--retries','1','--extractor-retries','1',
              '-f','bv*[height<=1080][ext=mp4]+ba[ext=m4a]/b[ext=mp4]/b',
              '--merge-output-format','mp4','-o','对标视频.%(ext)s',
              '--print','after_move:filepath']
    if ffmpeg_dir and any((ffmpeg_dir/name).is_file() for name in ('ffmpeg','ffmpeg.exe')):
        command+=['--ffmpeg-location',str(ffmpeg_dir)]
    result=subprocess.run([*command,'--',url],cwd=folder,capture_output=True,
                          encoding='utf-8',errors='replace',timeout=600)
    if result.returncode:
        errors=[line for line in result.stderr.splitlines() if line.startswith('ERROR:')]
        raise RuntimeError(errors[-1] if errors else 'yt-dlp 下载失败，未返回详细原因。')
    files=[p for p in folder.iterdir() if p.suffix.lower() in ('.mp4','.mov','.mkv','.webm') and p.stat().st_size]
    if len(files)!=1:
        raise RuntimeError('下载没有得到可导入的单条视频文件。')
    (folder/'来源.json').write_text(json.dumps({'来源':url,'文件':files[0].name},
                                             ensure_ascii=False,indent=2),encoding='utf-8')
    return files[0]
