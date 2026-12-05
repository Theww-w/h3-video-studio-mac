"""Read-only Ark task status, independent of generation/resume workers."""
import json,time,re
from pathlib import Path
LABELS={'queued':'排队中','running':'生成中','SUCCESS':'生成成功','FAILED':'生成失败','CANCELED':'已取消','succeeded':'生成成功','failed':'生成失败','cancelled':'已取消','expired':'已过期'}
def inspect(batch=None,task=None,query_fn=None,secret=None):
    from creative_versions import key,read,save
    from seedance_2 import query
    batch=Path(batch) if batch else None
    if batch:
        record=read(batch/'RunningHub任务.json',{})
        if record.get('provider')!='Doubao':raise ValueError('选中任务不是豆包API任务。客户端任务请在豆包内查看。')
        task=record.get('taskId')
    if not task:raise ValueError('未取得豆包API任务ID；请到方舟控制台确认提交结果，不要重复提交。')
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,200}',task):raise ValueError('任务ID格式不正确。')
    data=(query_fn or query)(secret if secret is not None else key('Doubao'),task)
    status=data.get('status','unknown');error=data.get('error') or {}
    result={'任务ID':task,'状态':LABELS.get(status,'未知状态：'+str(status)),'接口状态':status,'查询时间':time.strftime('%Y-%m-%d %H:%M:%S'),'错误代码':error.get('code','') if isinstance(error,dict) else '', '错误说明':error.get('message','') if isinstance(error,dict) else str(error),'生成视频地址':data.get('content',{}).get('video_url',''),'说明':'只查询原任务，不会提交、重试生成或下载。排队/生成耗时不等于视频时长。'}
    if batch:save(batch/'豆包API状态.json',result)
    return result

def open_window(parent,home,selected=None):
    import tkinter as tk
    from tkinter import ttk,messagebox
    import threading
    win=tk.Toplevel(parent);win.title('豆包API · 实时任务状态');win.geometry('760x510');win.minsize(580,380)
    top=ttk.Frame(win,padding=16);top.pack(fill='x')
    ttk.Label(top,text='豆包 API 任务ID（可粘贴控制台任务ID）').pack(anchor='w')
    value=tk.StringVar();entry=ttk.Entry(top,textvariable=value);entry.pack(fill='x',pady=8)
    if selected:
        from creative_versions import read
        record=read(Path(selected)/'RunningHub任务.json',{})
        if record.get('provider')=='Doubao':value.set(record.get('taskId',''))
    auto=tk.BooleanVar(value=False);busy=[False];timer=[None]
    controls=ttk.Frame(top);controls.pack(fill='x');text=tk.Text(win,wrap='word',padx=16,pady=14);text.pack(fill='both',expand=True,padx=16,pady=(0,16))
    def show(result,error):
        if not win.winfo_exists():return
        busy[0]=False;refresh.configure(state='normal');text.delete('1.0','end')
        text.insert('end',error if error else '\n\n'.join(k+'：'+str(v) for k,v in result.items() if v))
        if auto.get() and not error and result['接口状态'] not in ('SUCCESS','FAILED','CANCELED','succeeded','failed','cancelled','expired'):timer[0]=win.after(10000,update)
    def update():
        if busy[0]:return
        if timer[0]:win.after_cancel(timer[0]);timer[0]=None
        task=value.get().strip()
        if not task:return messagebox.showinfo('豆包API状态','先输入任务ID，或选中豆包API任务再打开。',parent=win)
        busy[0]=True;refresh.configure(state='disabled');text.delete('1.0','end');text.insert('end','正在查询原任务…')
        def work():
            try:result=inspect(task=task);error=None
            except Exception as e:result=None;error=str(e)
            try:win.after(0,show,result,error)
            except RuntimeError:pass
        threading.Thread(target=work,daemon=True).start()
    refresh=ttk.Button(controls,text='查询 / 刷新',command=update);refresh.pack(side='left')
    ttk.Checkbutton(controls,text='每10秒自动刷新（完成后停止）',variable=auto,command=lambda:update() if auto.get() and value.get().strip() else None).pack(side='left',padx=12)
    def close():
        if timer[0]:win.after_cancel(timer[0])
        win.destroy()
    win.protocol('WM_DELETE_WINDOW',close)
    if value.get():update()
