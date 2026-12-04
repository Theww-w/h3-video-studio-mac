import tkinter as tk
from tkinter import ttk,filedialog,messagebox
from pathlib import Path
import json,shutil,hashlib,threading,base64,os
from urllib.request import Request,urlopen

def open_settings(win,home,creative,advanced):
    home=Path(home)
    dialog=tk.Toplevel(win);dialog.title('创作与生成设置');dialog.geometry('720x560')
    tabs=ttk.Notebook(dialog);tabs.pack(fill='both',expand=True,padx=18,pady=18)
    for title,channel in [('API','RunningHub'),('桌面端','豆包网页登录')]:
        frame=ttk.Frame(tabs,padding=18);tabs.add(frame,text=title)
        ttk.Label(frame,text='选择渠道后进入素材与时长设置').pack(anchor='w')
        choices=['RunningHub','豆包API'] if title=='API' else ['豆包网页登录']
        value=tk.StringVar(value=channel)
        ttk.Combobox(frame,textvariable=value,values=choices,state='readonly').pack(fill='x',pady=12)
        if title=='桌面端':
            ttk.Label(frame,text='当前桌面账号流程生成待接管发送包，上传和下载需要客户端接管。',wraplength=580).pack(anchor='w',pady=8)
        def configure(v=value):
            p=home/'自动工作.local.json';data=json.loads(p.read_text('utf8'))
            data['视频生成渠道']=v.get();p.write_text(json.dumps(data,ensure_ascii=False,indent=2),'utf8')
            creative(False)
        ttk.Button(frame,text='素材、时长与创意',command=configure).pack(anchor='w')
        if title=='API':ttk.Button(frame,text='密钥、工作流与批量设置',command=advanced).pack(anchor='w',pady=10)
    for name in ['H3','豆包']:
        frame=ttk.Frame(tabs,padding=15);tabs.add(frame,text=name+'提示词模板')
        path=home/'提示词模板'/f'{name}.txt';path.parent.mkdir(exist_ok=True)
        if not path.exists():
            path.write_text('使用 H3 Ref2VA 六段结构，明确产品身份、镜头时间和动作因果。' if name=='H3' else '按短镜头写画面、动作、中文口播与声音。每镜一到两个主要动作，保持自然接触与分离。','utf8')
        text=tk.Text(frame,wrap='word',height=14);text.pack(fill='both',expand=True);text.insert('1.0',path.read_text('utf8'))
        ttk.Button(frame,text='保存模板',command=lambda p=path,t=text:p.write_text(t.get('1.0','end-1c'),'utf8')).pack(anchor='e',pady=8)
    frame=ttk.Frame(tabs,padding=15);tabs.add(frame,text='素材库')
    library=home/'素材库';library.mkdir(exist_ok=True)
    table=ttk.Treeview(frame,columns=('category',),show='tree headings',selectmode='extended')
    table.heading('#0',text='素材');table.heading('category',text='品类');table.pack(fill='both',expand=True)
    entries={}
    def refresh():
        table.delete(*table.get_children());entries.clear()
        for p in sorted(library.glob('*/*')):
            if p.is_file() and p.suffix.lower() in ('.png','.jpg','.jpeg','.webp'):
                i=table.insert('', 'end',text=p.name,values=(p.parent.name,));entries[i]=p
    def upload():
        for file in filedialog.askopenfilenames(parent=dialog,filetypes=[('图片','*.png *.jpg *.jpeg *.webp')]):
            source=Path(file);folder=library/'待识别';folder.mkdir(exist_ok=True)
            target=folder/(hashlib.sha256(source.read_bytes()).hexdigest()[:10]+'_'+source.name)
            if not target.exists():shutil.copyfile(source,target)
        refresh()
    def classify():
        selected=[entries[i] for i in table.selection()]
        if not selected:return messagebox.showinfo('素材库','先选素材，可按 Ctrl 多选。',parent=dialog)
        from creative_versions import key
        try:secret=key('DeepSeek')
        except Exception as e:return messagebox.showerror('素材识别',str(e),parent=dialog)
        classify_button.configure(state='disabled')
        def worker():
            errors=[]
            for path in selected:
                try:
                    from PIL import Image
                    import io
                    with Image.open(path) as im:
                        im=im.convert('RGB');im.thumbnail((768,768));buffer=io.BytesIO();im.save(buffer,'JPEG')
                    body={'model':os.environ.get('DEEPSEEK_VISION_MODEL','deepseek-flash'),'messages':[{'role':'user','content':[{'type':'text','text':'识别图片主要素材，只回答一个分类：厨具、果蔬、酒水、Logo、人物、场景、其他。无法确定回答其他。'},{'type':'image_url','image_url':{'url':'data:image/jpeg;base64,'+base64.b64encode(buffer.getvalue()).decode()}}]}]}
                    req=Request('https://api.deepseek.com/chat/completions',json.dumps(body).encode(),{'Authorization':'Bearer '+secret,'Content-Type':'application/json'})
                    with urlopen(req,timeout=60) as r:category=json.load(r)['choices'][0]['message']['content'].strip()
                    if category not in ('厨具','果蔬','酒水','Logo','人物','场景','其他'):raise ValueError('分类结果无法识别')
                    folder=library/category;folder.mkdir(exist_ok=True)
                    target=folder/path.name
                    if target!=path and not target.exists():path.rename(target)
                except Exception as e:errors.append(path.name+'：'+type(e).__name__)
            def finish():
                classify_button.configure(state='normal');refresh()
                if errors:messagebox.showwarning('识别未完成','\n'.join(errors),parent=dialog)
            dialog.after(0,finish)
        threading.Thread(target=worker,daemon=True).start()
    def use():
        paths=[str(entries[i]) for i in table.selection()]
        if not paths:return
        p=home/'自动工作.local.json';data=json.loads(p.read_text('utf8'));data['创作参考图片']=paths
        p.write_text(json.dumps(data,ensure_ascii=False,indent=2),'utf8')
        messagebox.showinfo('素材库','已设为创作参考，请在快速创作确认第一张是产品图。',parent=dialog)
    bar=ttk.Frame(frame);bar.pack(fill='x',pady=10)
    ttk.Button(bar,text='上传素材',command=upload).pack(side='left')
    classify_button=ttk.Button(bar,text='AI识别品类',command=classify);classify_button.pack(side='left',padx=8)
    ttk.Button(bar,text='用于创作',command=use).pack(side='left')
    ttk.Label(frame,text='AI识别会向 DeepSeek 发送选中图片并消耗额度。').pack(anchor='w')
    refresh()

