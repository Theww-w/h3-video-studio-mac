from pathlib import Path
import json,threading
import tkinter as tk
from tkinter import ttk,filedialog as fd,messagebox as mb
from product_assets import libraries,identify,send_library,save

def open_library(parent,home,busy):
    home=Path(home);w=tk.Toplevel(parent);w.title('所有产品 · 素材库');w.geometry('880x640');w.minsize(720,500)
    ttk.Label(w,text='产品独立素材库',font=('PingFang SC',20,'bold')).pack(anchor='w',padx=20,pady=16)
    ttk.Label(w,text='导入图片由AI识别产品；未知素材保留待归类。上传仅使用当前选中产品，不混用削皮器素材。').pack(anchor='w',padx=20)
    combo=ttk.Combobox(w,state='readonly');combo.pack(fill='x',padx=20,pady=14);paths=[]
    body=tk.Text(w,wrap='word',height=12);body.pack(fill='both',expand=True,padx=20)
    note=ttk.Label(w,text='AI识别会调用DeepSeek API；上传停在豆包提交前。',wraplength=800);note.pack(fill='x',padx=20,pady=10)
    def show(*_):
        i=combo.current()
        if i<0:return
        data=json.loads(paths[i].read_text());body.config(state='normal');body.delete('1.0','end');body.insert('end',data['产品']+'\n\n')
        for n,row in enumerate(data['素材'],1):body.insert('end',f'{n:02}  {row["角色"]} · {row["名称"]}\n{row["文件"]}\n\n')
        body.insert('end','提示词：'+(data.get('固定提示词') or '尚未绑定，禁止套用其他产品模板'));body.config(state='disabled')
    def refresh():
        paths[:]=libraries(home);combo.config(values=[json.loads(p.read_text())['产品']+' · '+p.parent.name for p in paths]);combo.current(0) if paths else None;show()
    combo.bind('<<ComboboxSelected>>',show)
    def job(fn):
        if busy[0]:return note.config(text='另一个素材或上传操作正在运行。')
        busy[0]=True
        def done(value):busy[0]=False;note.config(text=value);refresh()
        def work():
            try:result=fn();w.after(0,done,str(result))
            except Exception as error:w.after(0,done,'未完成：'+str(error))
        threading.Thread(target=work,daemon=True).start()
    def import_ai():
        files=fd.askopenfilenames(title='导入1–9张产品素材，AI识别并归档',filetypes=[('图片','*.png *.jpg *.jpeg *.webp')],parent=w)
        if not files:return
        note.config(text='正在识别素材…')
        def run():
            folder,added,pending=identify(home,files);return f'已归档{len(added)}张产品图，{len(pending)}张待归类。记录：{folder}'
        job(run)
    def supplement():
        if combo.current()<0:return
        path=paths[combo.current()];data=json.loads(path.read_text());files=fd.askopenfilenames(title='补充到当前产品（不会自动改变生成配置）',filetypes=[('图片','*.png *.jpg *.jpeg *.webp')],parent=w)
        if not files:return
        import hashlib,shutil
        for value in files:
            src=Path(value);digest=hashlib.sha256(src.read_bytes()).hexdigest();dst=path.parent/'素材库'/(digest[:16]+src.suffix.lower());dst.parent.mkdir(exist_ok=True);shutil.copy2(src,dst)
            if not any(x.get('SHA256')==digest for x in data['素材']):data['素材'].append({'名称':src.stem,'角色':'参考','文件':str(dst.resolve()),'SHA256':digest,'已确认':True})
        save(path,data);show()
    def bind():
        if combo.current()<0:return
        value=fd.askopenfilename(title='绑定当前产品自己的提示词',filetypes=[('提示词','*.txt')],parent=w)
        if value:path=paths[combo.current()];data=json.loads(path.read_text());data['固定提示词']=value;save(path,data);show()
    def send():
        if combo.current()<0:return
        path=paths[combo.current()];job(lambda:'已上传当前产品图文草稿：'+str(send_library(home,path)))
    bar=ttk.Frame(w);bar.pack(fill='x',padx=20,pady=16)
    for title,fn in [('导入素材 · AI识别',import_ai),('补充当前产品图片',supplement),('绑定本产品提示词',bind),('上传当前产品到豆包',send)]:ttk.Button(bar,text=title,command=fn).pack(side='left',padx=(0,8))
    refresh();return w
