import studio as s
import sys
import numpy as np
from pathlib import Path
s.ROOT=Path(sys.argv[1]).resolve()
args=s.demo()
folder=s.run(*args)
d=s.read(folder/'记录.json')
assert d['顺序']==[1,2] and d['补生成额度']==0
assert len(d['图片映射'])==6
bad=[(v['start'],v['end']) for v in d['候选'][2]['segments'] if v['issues']]
assert bad==[(5,7.5),(7.5,10)],bad
for name,item in d['原片'].items():
    assert s.digest(folder/name)==s.digest(s.HOME/'demo'/item['文件名'])==item['sha256']
out=folder/s.MIX/'成片.mp4'
length,audio=s.probe(out)
assert abs(length-30)<.1 and audio
for t,hz in [(1,440),(13,440),(16,550),(28,550)]:
    samples=np.frombuffer(s.ff('-ss',t,'-i',out,'-t','1','-vn','-ar','8000','-ac','1','-f','f32le','-'),np.float32)
    assert abs(np.argmax(abs(np.fft.rfft(samples)))*8000/len(samples)-hz)<2
key='产品匹配偏低'
assert s.RULE[key] in (folder/s.PACK/'改动.txt').read_text('utf-8')
s.confirm(folder,[key])
silent=folder/'mute.mp4'
s.ff('-i',args[-1][0],'-an','-c:v','copy',silent)
base=(folder/s.PACK/'初版.txt').read_text('utf-8')
second=s.run(*args[:5],[silent,silent],old=base)
check=s.read(second/'记录.json')
assert not check['顺序'] and not (second/s.MIX/'成片.mp4').exists()
assert check['候选'][1]['state']=='重复文件'
assert '缺少音轨' in check['建议规则'] and list(check['已应用规则'])==[key]
assert (second/s.PACK/'初版.txt').read_text('utf-8')==base
updated=(second/s.PACK/'下一版.txt').read_text('utf-8')
assert s.RULE[key] in updated and s.RULE['缺少音轨'] in updated
third=s.run(*args[:5],[],seconds=30)
assert '00:30.000' in (third/s.PACK/'初版.txt').read_text('utf-8')
assert s.scope(args[0],'other')!=folder.parent
print('PASS',length,bad,'440 -> 550 Hz',folder)
