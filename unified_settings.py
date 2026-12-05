"""One settings surface, clearly separated API/account channels and fixed prompt versions."""
from pathlib import Path
import json,subprocess,os,copy
import tkinter as tk
from tkinter import ttk,filedialog as fd,messagebox as mb,simpledialog
from PIL import Image,ImageOps,ImageTk
from channel_settings import defaults

def read(path):
    p=Path(path);return json.loads(p.read_text()) if p.is_file() else {}
def save(path,data):
    p=Path(path);temp=p.with_suffix(p.suffix+'.tmp');temp.write_text(json.dumps(data,ensure_ascii=False,indent=2));temp.replace(p)

def open_settings(parent,home,on_saved,on_client,run_after=False):
    home=Path(home);config=read(home/'自动工作.local.json');dur=defaults(config)
    bg='#e8f4ed';fg='#163e32';muted='#527064'
    dialog=tk.Toplevel(parent);dialog.title('创作与生成设置');dialog.geometry('1040x850');dialog.minsize(800,640);dialog.configure(bg=bg)
    footer=tk.Frame(dialog,bg=bg,padx=24,pady=14);footer.pack(side='bottom',fill='x')
    canvas=tk.Canvas(dialog,bg=bg,highlightthickness=0);scroll=ttk.Scrollbar(dialog,orient='vertical',command=canvas.yview);scroll.pack(side='right',fill='y');canvas.pack(fill='both',expand=True);canvas.configure(yscrollcommand=scroll.set)
    form=tk.Frame(canvas,bg=bg,padx=26,pady=22);slot=canvas.create_window(0,0,window=form,anchor='nw')
    form.bind('<Configure>',lambda e:canvas.configure(scrollregion=canvas.bbox('all')));canvas.bind('<Configure>',lambda e:canvas.itemconfigure(slot,width=e.width))
    dialog.bind('<MouseWheel>',lambda e:canvas.yview_scroll(-int(e.delta) if abs(e.delta)<10 else -int(e.delta/120),'units'))
    def label(where,text,size=12,bold=False):
        w=tk.Label(where,text=text,bg=bg,fg=fg if bold else muted,font=('PingFang SC',size,'bold' if bold else 'normal'),anchor='w',justify='left',wraplength=880);w.pack(anchor='w',pady=(3,5));return w
    def section(title):
        p=tk.Frame(form,bg=bg);p.pack(fill='x',pady=(14,3));label(p,title,16,True);return p
    label(form,'创作与生成设置',24,True);label(form,'先选渠道，再检查参考图、提示词和时长。批量与保存设置统一放在最后。')
    channels=section('01  生成方式')
    tabs=ttk.Notebook(channels);tabs.pack(fill='x')
    api_tab=tk.Frame(tabs,bg=bg,padx=14,pady=12);account_tab=tk.Frame(tabs,bg=bg,padx=14,pady=12)
    tabs.add(api_tab,text='API 生成');tabs.add(account_tab,text='客户端 / 网页')
    api=tk.StringVar(value=config.get('视频生成渠道','RunningHub') if config.get('视频生成渠道') in ('RunningHub','豆包API') else 'RunningHub')
    row=tk.Frame(api_tab,bg=bg);row.pack(fill='x')
    for title,value in [('RunningHub · MiniMax H3','RunningHub'),('豆包视频 API','豆包API')]:ttk.Radiobutton(row,text=title,variable=api,value=value).pack(side='left',padx=(0,24))
    label(api_tab,'API 密钥统一管理；固定版生成跳过 DeepSeek 策划。AI检查等功能可能另用 DeepSeek。')
    keyrow=tk.Frame(api_tab,bg=bg);keyrow.pack(fill='x',pady=4)
    def key(service):
        secret=simpledialog.askstring(service+' API 密钥','输入密钥，仅保存到本机钥匙串。',show='*',parent=dialog)
        if not secret:return
        secret=secret.strip()
        if not 16<=len(secret)<=256 or any(c.isspace() for c in secret):return mb.showerror('密钥格式','请填写完整密钥。',parent=dialog)
        result=subprocess.run(['/usr/bin/security','add-generic-password','-U','-s','H3Studio.'+service,'-a',os.environ.get('USER','user'),'-w',secret],capture_output=True)
        if result.returncode:return mb.showerror('保存失败','请检查本机钥匙串。',parent=dialog)
        os.environ[service.upper()+'_API_KEY']=secret
        notice.config(text=service+' 密钥已保存到本机。')
    for title,service in [('RunningHub 密钥','RunningHub'),('豆包 API 密钥','Doubao'),('DeepSeek 密钥','DeepSeek'),('语音识别密钥','SpeechASR')]:ttk.Button(keyrow,text=title,command=lambda s=service:key(s)).pack(side='left',padx=(0,10))
    label(api_tab,'语音识别：火山录音识别极速版，需单独开通 volc.bigasr.auc_turbo。当前未启用语音API自动调用，继续使用本机识别；配置密钥不会自动开启。若启用，音频会发送到火山引擎并按账单计费。')
    cloud=read(config.get('云端配置',''));workflow=tk.StringVar(value=cloud.get('workflowId',''));model=tk.StringVar(value=config.get('豆包模型','doubao-seedance-2-0-260128'))
    apifields=tk.Frame(api_tab,bg=bg);apifields.pack(fill='x',pady=6)
    for i,(title,var) in enumerate([('RunningHub 工作流 ID',workflow),('豆包 API 模型 ID',model)]):
        tk.Label(apifields,text=title,bg=bg,fg=muted).grid(row=i,column=0,sticky='w',padx=(0,10),pady=4);ttk.Entry(apifields,textvariable=var).grid(row=i,column=1,sticky='ew',pady=4)
    apifields.columnconfigure(1,weight=1)
    account=tk.StringVar(value=config.get('账号入口','豆包客户端'))
    row=tk.Frame(account_tab,bg=bg);row.pack(fill='x')
    for title in ['豆包客户端','豆包网页']:ttk.Radiobutton(row,text=title,variable=account,value=title).pack(side='left',padx=(0,24))
    account_model=tk.StringVar(value=config.get('豆包账号模型','Seedance 2.0 Mini'))
    ttk.Combobox(account_tab,textvariable=account_model,values=['Seedance 2.5','Seedance 2.5 Flash','Seedance 2.0','Seedance 2.0 Fast','Seedance 2.0 Mini'],state='readonly',width=30).pack(anchor='w',pady=7)
    label(account_tab,'客户端自动上传图文，核对后单次发送；模型和时长以豆包界面为准。网页入口目前仅打开网页，不自动上传。')
    row=tk.Frame(account_tab,bg=bg);row.pack(fill='x')
    ttk.Button(row,text='打开豆包客户端',command=lambda:subprocess.Popen(['/usr/bin/open','-a','Doubao'])).pack(side='left',padx=(0,10))
    ttk.Button(row,text='打开豆包网页',command=lambda:__import__('webbrowser').open('https://www.doubao.com/chat/')).pack(side='left')
    if config.get('工作方式')=='账号':tabs.select(account_tab)
    refs=section('02  图片参考')
    refnote=label(refs,'')
    gallery=tk.Frame(refs,bg=bg);gallery.pack(fill='x')
    from reference_nine import select
    h3rows=select(config) if config.get('九图模式') else [{'名称':f'参考图{i+1}','文件':p} for i,p in enumerate(config.get('创作参考图片',[]))]
    spec=read(config.get('豆包固定方案',''));doubaorows=copy.deepcopy(spec.get('参考图',[]))
    groups={'H3':copy.deepcopy(h3rows),'豆包':doubaorows};changed=set();photos=[]
    def selected_group():return 'H3' if tabs.select()==str(api_tab) and api.get()=='RunningHub' else '豆包'
    def replace_image(group,index):
        path=fd.askopenfilename(title='替换 '+groups[group][index]['名称']+'（保留该编号用途）',filetypes=[('图片','*.png *.jpg *.jpeg *.webp')],parent=dialog)
        if not path:return
        try:
            with Image.open(path) as image:image.verify()
        except OSError:return mb.showerror('图片无效','请选择正常图片。',parent=dialog)
        groups[group][index]['文件']=path;changed.add(group);render_gallery()
    def render_gallery(*_):
        for child in gallery.winfo_children():child.destroy()
        photos.clear();group=selected_group();rows=groups[group];refnote.config(text=f'{group} 独立参考图 · {len(rows)} 张 · 点击图片替换，编号和用途保持不变')
        for i,row in enumerate(rows):
            tile=tk.Frame(gallery,bg=bg);tile.grid(row=i//5,column=i%5,sticky='nsew',padx=(0,12),pady=5)
            try:
                with Image.open(row['文件']) as img:
                    preview=Image.new('RGB',(132,88),'white');im=ImageOps.contain(ImageOps.exif_transpose(img).convert('RGBA'),(132,88));preview.paste(im,((132-im.width)//2,(88-im.height)//2),im)
                    photo=ImageTk.PhotoImage(preview,master=dialog);photos.append(photo)
                    ttk.Button(tile,image=photo,command=lambda g=group,n=i:replace_image(g,n)).pack(anchor='w')
            except (OSError,KeyError):ttk.Button(tile,text='选择图片',command=lambda g=group,n=i:replace_image(g,n)).pack()
            tk.Label(tile,text=f'{i+1:02}  {row["名称"]}',bg=bg,fg=fg).pack(anchor='w')
        for n in range(5):gallery.columnconfigure(n,weight=1)
    reference=tk.StringVar(value=config.get('创作参考视频',''))
    row=tk.Frame(refs,bg=bg);row.pack(fill='x',pady=(10,0));label(row,'对标视频（选填）')
    ttk.Entry(row,textvariable=reference).pack(side='left',fill='x',expand=True)
    def pick_video():
        p=fd.askopenfilename(title='选择对标视频',filetypes=[('视频','*.mp4 *.mov *.mkv *.webm')],parent=dialog)
        if p:reference.set(p)
    ttk.Button(row,text='选择视频',command=pick_video).pack(side='left',padx=8);ttk.Button(row,text='清空',command=lambda:reference.set('')).pack(side='left')
    prompts=section('03  固定提示词与独立时长')
    h3policy=tk.StringVar(value=config.get('H3时长策略','指定秒数'))
    policyrow=tk.Frame(prompts,bg=bg);policyrow.pack(fill='x',pady=5)
    tk.Label(policyrow,text='H3时长方式',bg=bg,fg=fg,width=16,anchor='w').pack(side='left')
    ttk.Combobox(policyrow,textvariable=h3policy,values=['DeepSeek随机20–30秒','指定秒数'],state='readonly',width=25).pack(side='left')
    h3sec=tk.StringVar(value=str(dur['H3指定秒数'] or 25));dbsec=tk.StringVar(value=str(dur['豆包指定秒数']))
    def view_prompt(group):
        path=Path(config['全文固定提示词文件']) if group=='H3' else Path(spec.get('提示词',''))
        if not path.is_file():return mb.showinfo('提示词','该渠道尚未固定提示词。',parent=dialog)
        viewer=tk.Toplevel(dialog);viewer.title(group+' 固定提示词');viewer.geometry('840x650')
        area=tk.Text(viewer,wrap='word',bg=bg,fg=fg,padx=18,pady=18);ys=ttk.Scrollbar(viewer,command=area.yview);ys.pack(side='right',fill='y');area.configure(yscrollcommand=ys.set);area.pack(fill='both',expand=True);area.insert('1.0',path.read_text());area.configure(state='disabled')
    for group,variable,limit in [('H3',h3sec,30),('豆包',dbsec,15)]:
        row=tk.Frame(prompts,bg=bg);row.pack(fill='x',pady=6)
        tk.Label(row,text=group+' 视频时长',bg=bg,fg=fg,width=16,anchor='w').pack(side='left');ttk.Spinbox(row,from_=4 if group=='豆包' else 1,to=limit,textvariable=variable,width=7).pack(side='left');tk.Label(row,text='秒',bg=bg,fg=muted).pack(side='left',padx=6)
        ttk.Button(row,text='查看 '+group+' 固定提示词',command=lambda g=group:view_prompt(g)).pack(side='left',padx=16)
    label(prompts,'当前为AI策划：产品结构与图片身份保留，台词不锁定。H3可由DeepSeek选择20–30秒，豆包14秒，7镜各2秒。下方查看的是历史基础规范，不代表每次原文提交。')
    batch=section('04  排队与成片保存')
    parallel=tk.StringVar(value=str(config.get('同时任务数',3)));row=tk.Frame(batch,bg=bg);row.pack(fill='x');tk.Label(row,text='API同时任务数',bg=bg,fg=muted).pack(side='left',padx=(0,12));ttk.Spinbox(row,from_=1,to=3,textvariable=parallel,width=7).pack(side='left');label(batch,'客户端每次只操作一个上传草稿。')
    delivery=read(home/'成片保存.local.json');output=tk.StringVar(value=delivery.get('保存目录',''));auto_merge=tk.BooleanVar(value=delivery.get('自动合并',True))
    row=tk.Frame(batch,bg=bg);row.pack(fill='x',pady=5);ttk.Entry(row,textvariable=output).pack(side='left',fill='x',expand=True)
    def pick_output():
        p=fd.askdirectory(title='选择成片保存目录',parent=dialog)
        if p:output.set(p)
    ttk.Button(row,text='成片保存位置',command=pick_output).pack(side='left',padx=(10,0));ttk.Checkbutton(batch,text='满意成片自动合并2–3分钟，保留短视频',variable=auto_merge).pack(anchor='w',pady=6)
    notice=label(footer,'配置只在本机保存；保存设置不会生成视频。')
    def apply(start=False):
        try:
            h=float(h3sec.get());d=int(dbsec.get());n=int(parallel.get())
            if not 1<=h<=30 or not 4<=d<=15 or not 1<=n<=3:raise ValueError('H3为1–30秒，豆包为4–15整数秒，并发为1–3。')
            if config.get('固定提示词直出'):
                fixed=read(config['固定分镜指定文件'])['策划']['duration']
                if abs(h-fixed)>.01:raise ValueError(f'H3固定分镜为{fixed}秒，请先调整H3固定模板；豆包设置不受影响。')
            if d!=14:raise ValueError('当前豆包采用14秒，7镜各2秒。')
            if reference.get() and not Path(reference.get()).is_file():raise ValueError('对标视频不存在。')
            destination=output.get().strip()
            if destination:Path(destination).expanduser().mkdir(parents=True,exist_ok=True)
            current=read(home/'自动工作.local.json');current.update({'H3指定秒数':None if h3policy.get()=='DeepSeek随机20–30秒' else h,'H3时长策略':h3policy.get(),'H3随机时长':False,'豆包指定秒数':d,'同时任务数':n,'豆包账号模型':account_model.get(),'豆包模型':model.get().strip(),'账号入口':account.get(),'工作方式':'API' if tabs.select()==str(api_tab) else '账号','视频生成渠道':api.get(),'创作参考视频':reference.get(),'创作指定秒数':None if h3policy.get()=='DeepSeek随机20–30秒' else h,'随机20到30秒':False})
            if 'H3' in changed:
                rows=groups['H3'];current['创作参考图片']=[x['文件'] for x in rows]
                if current.get('九图模式'):
                    current['九图产品图']=rows[0]['文件'];current['九图酒瓶图']=rows[-2]['文件'];current['九图Logo图']=rows[-1]['文件']
                    replacements={x['名称']:x['文件'] for x in rows if x.get('角色')=='果蔬'}
                    for item in current['水果参考图库']:
                        if item['名称'] in replacements:item['文件']=replacements[item['名称']]
            if '豆包' in changed:
                updated=read(current['豆包固定方案']);updated['参考图']=groups['豆包'];save(current['豆包固定方案'],updated)
            save(home/'成片保存.local.json',{'保存目录':str(Path(destination).expanduser()) if destination else '', '自动合并':auto_merge.get()})
            cloudfile=current.get('云端配置')
            if cloudfile and workflow.get().strip()!=cloud.get('workflowId',''):
                updated=read(cloudfile);updated['workflowId']=workflow.get().strip();save(cloudfile,updated)
            save(home/'自动工作.local.json',current);dialog.destroy();on_saved(current,start)
        except (ValueError,OSError,KeyError) as error:mb.showerror('设置未保存',str(error),parent=dialog)
    buttons=tk.Frame(footer,bg=bg);buttons.pack(fill='x')
    ttk.Button(buttons,text='保存设置',command=apply).pack(side='right')
    primary=ttk.Button(buttons,command=lambda:apply(True));primary.pack(side='right',padx=12)
    def update_channel(*_):
        render_gallery();primary.config(text='保存并生成1版' if tabs.select()==str(api_tab) else '保存并开始豆包制作' if account.get()=='豆包客户端' else '保存并打开网页')
    tabs.bind('<<NotebookTabChanged>>',update_channel);api.trace_add('write',update_channel);account.trace_add('write',update_channel);update_channel()
    dialog._settings_test={'tabs':tabs,'api_tab':api_tab,'account_tab':account_tab,'h3sec':h3sec,'dbsec':dbsec,'gallery':gallery,'form':form,'footer':footer}
    return dialog

def open_prompt_versions(parent,home):
    home=Path(home);config=read(home/'自动工作.local.json');spec=read(config.get('豆包固定方案',''))
    window=tk.Toplevel(parent);window.title('固定提示词规范 · H3 / 豆包');window.geometry('900x700');window.minsize(640,480)
    tabs=ttk.Notebook(window);tabs.pack(fill='both',expand=True,padx=16,pady=16)
    for title,path,seconds in [('MiniMax H3',config.get('全文固定提示词文件',''),config.get('H3指定秒数',25)),('豆包',spec.get('提示词',''),config.get('豆包指定秒数',14))]:
        frame=ttk.Frame(tabs,padding=12);tabs.add(frame,text=title)
        ttk.Label(frame,text=f'{title} 独立固定版 · {seconds if seconds is not None else '20–30随机'}秒 · 历史基础规范，当前由DeepSeek策划',font=('PingFang SC',15,'bold')).pack(anchor='w',pady=(0,10))
        body=ttk.Frame(frame);body.pack(fill='both',expand=True);text=tk.Text(body,wrap='word',bg='#e8f4ed',fg='#163e32',padx=16,pady=16);ys=ttk.Scrollbar(body,command=text.yview);ys.pack(side='right',fill='y');text.configure(yscrollcommand=ys.set);text.pack(fill='both',expand=True)
        text.insert('1.0',Path(path).read_text() if Path(path).is_file() else '尚未配置该渠道固定提示词。');text.configure(state='disabled')
    return window
