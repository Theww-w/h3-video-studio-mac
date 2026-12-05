"""Shared generation contract for both DeepSeek entry points; no API calls."""
import math,re
VERSION='2026-12-05-v1'
COMMON='''【工作站统一硬规范，覆盖旧参考模板的时长、台词及分镜示例】
参考模板只提供产品身份、结构及正确动作，旧示例台词和时间表不是本次输出。产品图决定颜色和结构，不改造刀头、刀刃、笑脸开口、螺丝及握柄；三视图不作为拼版场景拍进视频，图上文字不成为字幕。参考图左上角果蔬名称只用于确认物体身份；绿/橙色箭头只指示顶部削皮刃和笑脸开口内缘的功能位置，标签、箭头、边框、说明文字一律不能出现在成片中。
只返回完整JSON，字段duration、background、hook、rationale、shots；每镜只写start、end、visual、voiceover。时间为有限数字，按顺序连续覆盖0到duration，不空档、不重叠。visual用英文，明确该镜当前物体和实际Picture编号；voiceover为自然中文短句，不能混入时间、镜头号、英文说明或控制标签。
口播逐镜对应：削什么就说什么。单一食材削皮镜必须明确写出该食材中文名，不用“这个/它”代替；不能提下一镜食材。首镜只说当前产品或削皮结果，不预告开瓶。只有酒瓶已入镜的镜头才说瓶盖/开瓶；末镜完整产品展示允许简短回顾已展示功能。
字数按汉字计算，标点不计。每镜建议floor(max(0,镜头秒数-0.4)*3.4)字以内，硬上限floor(镜头秒数*5)字；2秒优先4–5字，3秒优先6–8字，不写完整长广告句。先写短句，再逐镜数汉字，所有超长台词同时缩短。不能靠抢读、加速、拖音或跨镜补读填满时长；每镜有短口播，允许自然停顿和动作声。
黄金开头用当前可见动作/结果吸引注意，卖点必须来自图中结构或实际展示，不虚构材质、价格、销量或安全保证。根据选定视频类型设计表现方式，剧情也必须保持产品和操作真实。
快节奏来自连续有效动作、干净切镜和低于人声的轻快无歌词配乐，动作与口播均自然速度；禁止字幕、标题、水印及额外文字。削皮只能用顶部横刃，开瓶只能用原有开瓶结构；剪刀按张开→包住食材→闭合→分离，不混用其他产品功能。
输出前逐条检查全部镜头：时间、字数、食材名、当前事件、产品结构、图片编号。发现错误只修错误项，保留正确画面；纠错时不能只修第一处报错。
'''

def rules(provider,nine=False):
    if provider in ('豆包API','豆包网页登录','豆包客户端'):
        return COMMON+'豆包本版14秒，恰好7镜，时间轴只能为0–2、2–4、4–6、6–8、8–10、10–12、12–14秒。每镜2秒，不留1秒尾镜。少量食材完整演示，不强塞六种果蔬。开瓶如需要，使用连续两镜展示卡住盖沿及撬起，状态连续。模型Mini/Fast等不改变此时间轴。'
    return COMMON+'H3按本次指定时长制作；未指定且由DeepSeek安排时，选20–30整数秒。'+('本次九图需包含抽中的六种果蔬。分配时间时先保证每种至少2秒、开场至少2秒、完整开瓶至少4秒、收尾至少2秒，剩余时间分配给动作；不要照抄旧模板3+5+3秒安排而挤压食材镜头。' if nine else '')

def validate(plan,provider):
    if not isinstance(plan,dict) or not isinstance(plan.get('shots'),list):return plan
    errors=[]
    for i,s in enumerate(plan['shots'],1):
        if not isinstance(s,dict):continue
        a,b=s.get('start'),s.get('end')
        if any(isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) for v in (a,b)):continue
        voice=s.get('voiceover')
        if isinstance(voice,str):
            count=len(re.findall(r'[\u4e00-\u9fff]',voice));limit=math.floor(max(0,b-a)*5+1e-6)
            if count>limit:errors.append(f'镜头{i}（{a}–{b}秒）台词{count}汉字，硬上限{limit}字')
    if provider in ('豆包API','豆包网页登录','豆包客户端'):
        if plan.get('duration')!=14 or len(plan['shots'])!=7:errors.append('豆包必须14秒、7个镜头')
        else:
            for i,s in enumerate(plan['shots']):
                if s.get('start')!=i*2 or s.get('end')!=i*2+2:errors.append(f'豆包镜头{i+1}时间必须{i*2}–{i*2+2}秒')
    if errors:raise ValueError('策划规范未通过，请一次修正全部问题：'+'；'.join(errors))
    return plan
