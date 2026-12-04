"""Explicit local merge, without modifying originals or invoking generation APIs."""
from pathlib import Path
import tempfile,shutil,json,os

def merge(clips,output):
    import studio as s
    from PIL import Image
    clips=[Path(p).resolve() for p in clips];output=Path(output).resolve()
    if len(clips)<2 or output in clips:raise ValueError('至少两条视频，输出不能覆盖原片。')
    for p in clips:s.probe(p)
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='xiaowanyi-join-',dir=output.parent) as t:
        folder=Path(t);sample=folder/'frame.jpg';s.frame(clips[0],.1,sample)
        with Image.open(sample) as im:size=im.size
        duration=s.join(clips,folder/'成片.mp4',size)
        (folder/'成片.mp4').replace(output)
    s.save(output.with_suffix('.来源.json'),{'输入顺序':[str(p) for p in clips],'时长':duration,'原片保留':True})
    return output
