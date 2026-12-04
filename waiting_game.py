"""Small offline waiting game, independent of generation workers."""
import random
import tkinter as tk
from tkinter import ttk

def open_snake(parent):
    win=tk.Toplevel(parent);win.title('等候小憩 · 贪吃蛇');win.resizable(False,False);win.configure(bg='#edf7f0')
    note=tk.StringVar();ttk.Label(win,textvariable=note).pack(pady=10)
    board=tk.Canvas(win,width=440,height=360,bg='#e0eee5',highlightthickness=0);board.pack(padx=14)
    ttk.Label(win,text='方向键 / WASD移动 · 空格暂停 · 回车重新开始').pack(pady=10)
    state={'timer':None,'paused':False,'dead':False}
    def food():
        free=[(x,y) for x in range(22) for y in range(18) if (x,y) not in state['snake']]
        state['food']=random.choice(free) if free else None
    def draw():
        board.delete('all')
        for i,(x,y) in enumerate(state['snake']):board.create_rectangle(x*20+2,y*20+2,x*20+18,y*20+18,fill='#237b53' if i else '#114d36',outline='')
        if state['food']:
            x,y=state['food'];board.create_oval(x*20+3,y*20+3,x*20+17,y*20+17,fill='#e29a56',outline='')
        note.set(f"得分 {len(state['snake'])-3}"+(' · 已结束，回车重开' if state['dead'] else ' · 已暂停' if state['paused'] else ''))
    def reset():
        state.update(snake=[(6,8),(5,8),(4,8)],direction=(1,0),next=(1,0),paused=False,dead=False);food();draw()
    def turn(event):
        moves={'Up':(0,-1),'w':(0,-1),'Down':(0,1),'s':(0,1),'Left':(-1,0),'a':(-1,0),'Right':(1,0),'d':(1,0)}
        if event.keysym in moves:
            d=moves[event.keysym]
            if d!=tuple(-v for v in state['direction']):state['next']=d
        elif event.keysym=='space':state['paused']=not state['paused'];draw()
        elif event.keysym=='Return':reset()
        return 'break'
    def tick():
        if not win.winfo_exists():return
        if not state['paused'] and not state['dead']:
            state['direction']=state['next'];x,y=state['snake'][0];dx,dy=state['direction'];head=(x+dx,y+dy);eat=head==state['food']
            if not 0<=head[0]<22 or not 0<=head[1]<18 or head in (state['snake'] if eat else state['snake'][:-1]):state['dead']=True
            else:
                state['snake'].insert(0,head)
                if eat:food();state['dead']=state['food'] is None
                else:state['snake'].pop()
            draw()
        state['timer']=win.after(135,tick)
    def close():
        if state['timer']:win.after_cancel(state['timer'])
        win.destroy()
    win.bind('<KeyPress>',turn);win.protocol('WM_DELETE_WINDOW',close);reset();tick();win.focus_set()
    return win


def open_game(parent):
    menu=tk.Toplevel(parent);menu.title('等候小游戏');menu.configure(bg='#edf7f0');menu.resizable(False,False)
    ttk.Label(menu,text='等视频时，轻松玩一局',font=('Helvetica',16)).pack(padx=32,pady=(22,14))
    def snake():open_snake(parent);menu.destroy()
    def mines():
        from minesweeper import open_mines
        open_mines(parent);menu.destroy()
    ttk.Button(menu,text='贪吃蛇',command=snake).pack(fill='x',padx=32,pady=6)
    ttk.Button(menu,text='扫雷',command=mines).pack(fill='x',padx=32,pady=(6,22))
    return menu
