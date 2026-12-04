"""Horizontal toolbar with visible scrollbar and background drag handle."""
import tkinter as tk
from tkinter import ttk

def create(parent,bg):
    shell=tk.Frame(parent,bg=bg);shell.pack(fill='x',pady=(12,0))
    handle=tk.Label(shell,text='↔ 拖动此处或底部滑条查看全部',bg=bg,fg='#527466',cursor='fleur',font=('Helvetica',10));handle.pack(anchor='w')
    canvas=tk.Canvas(shell,bg=bg,highlightthickness=0,height=44);canvas.pack(fill='x')
    bar=ttk.Scrollbar(shell,orient='horizontal',command=canvas.xview);bar.pack(fill='x');canvas.configure(xscrollcommand=bar.set)
    row=tk.Frame(canvas,bg=bg);window=canvas.create_window(0,0,window=row,anchor='nw')
    def resize(event=None):
        canvas.configure(scrollregion=canvas.bbox('all'),height=max(40,row.winfo_reqheight()+4))
    row.bind('<Configure>',resize)
    canvas.bind('<Configure>',resize)
    def press(e):canvas.scan_mark(e.x_root,e.y_root)
    def drag(e):canvas.scan_dragto(e.x_root,e.y_root,gain=1);return 'break'
    for item in [handle,canvas,row]:
        item.bind('<ButtonPress-1>',press);item.bind('<B1-Motion>',drag)
        item.bind('<Shift-MouseWheel>',lambda e:canvas.xview_scroll(-1 if e.delta>0 else 1,'units'))
    row._scroll_canvas=canvas
    return row
