"""Extract video links from local text/Word files and resume batch downloads."""
import hashlib
import json
import re
import subprocess
import uuid
import zipfile
from pathlib import Path
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET


def extract_links(path):
    path=Path(path)
    if path.suffix.lower()=='.docx':
        with zipfile.ZipFile(path) as document:
            root=ET.fromstring(document.read('word/document.xml'))
            ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
            text='\n'.join(''.join(p.itertext()) for p in root.findall('.//w:p',ns))
            # Include hyperlink targets even when the displayed text is a title.
            if 'word/_rels/document.xml.rels' in document.namelist():
                rels=ET.fromstring(document.read('word/_rels/document.xml.rels'))
                text+='\n'+'\n'.join(r.get('Target','') for r in rels
                    if r.get('Type','').endswith('/hyperlink') and r.get('TargetMode')=='External')
    elif path.suffix.lower()=='.rtf':
        import shutil
        converter=shutil.which('textutil')
        if not converter:
            raise ValueError('此系统无法读取 RTF，请另存为 TXT 或 DOCX。')
        result=subprocess.run([converter,'-convert','txt','-stdout',str(path.resolve())],
                              capture_output=True,text=True,timeout=30)
        if result.returncode:
            raise ValueError('RTF 文档无法读取，请用文本编辑打开后另存为 TXT。')
        text=result.stdout
    elif path.suffix.lower() in ('.txt','.md','.csv'):
        raw=path.read_bytes()
        for encoding in ('utf-8-sig','utf-16','gb18030'):
            try:
                text=raw.decode(encoding)
                break
            except UnicodeError:
                continue
        else:
            raise ValueError('无法读取文档编码，请另存为 UTF-8 文本。')
    else:
        raise ValueError('支持 TXT、RTF、Markdown、CSV 和 Word DOCX。')
    links=[]
    for candidate in re.findall(r'https?://[^\s<>"\x00-\x20]+',text):
        url=candidate.rstrip('.,;:!?，。；：！？、)]}）】》')
        # Split Chinese prose immediately following a pasted URL.
        url=re.split(r'[，。；！？]',url)[0]
        parsed=urlsplit(url)
        if parsed.hostname and not parsed.username and not parsed.password and url not in links:
            links.append(url)
    if not links:
        raise ValueError('文档中没有找到有效的 http 或 https 链接。')
    return links


def download_document(path, root, runtime, verify, log):
    from reference_download import download_reference
    from studio_extensions import enqueue_download
    root=Path(root)
    root.mkdir(parents=True,exist_ok=True)
    record=root/'链接下载记录.json'
    state=json.loads(record.read_text('utf-8')) if record.exists() else {}
    links=extract_links(path)
    complete=failed=skipped=0

    def save():
        temporary=record.with_suffix('.tmp')
        temporary.write_text(json.dumps(state,ensure_ascii=False,indent=2),encoding='utf-8')
        temporary.replace(record)

    for index,url in enumerate(links,1):
        key=hashlib.sha256(url.encode()).hexdigest()
        existing=state.get(key,{})
        if existing.get('状态')=='成功' and Path(existing.get('文件','')).is_file():
            skipped+=1
            continue
        log(f'下载链接 {index}/{len(links)}…')
        state[key]={'状态':'下载中','文档':Path(path).name}
        save()
        folder=root/'下载缓存'/uuid.uuid4().hex
        try:
            source=download_reference(url,folder,Path(runtime))
            verify(source)
            target=enqueue_download(source,root,url)
            state[key].update({'状态':'成功','文件':str(target)})
            complete+=1
        except (OSError,ValueError,RuntimeError,TimeoutError,subprocess.TimeoutExpired) as error:
            # Platform errors can contain signed URLs. Keep details out of the journal.
            state[key].update({'状态':'失败','错误类型':type(error).__name__,
                              '说明':'下载或视频校验失败，可能需要平台登录或链接已失效。再次导入文档可重试。'})
            failed+=1
        save()
    return complete,failed,skipped
