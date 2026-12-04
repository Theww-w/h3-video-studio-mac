"""Offline minesweeper; first reveal and its neighbors are safe."""
import random,time
import tkinter as tk
from tkinter import ttk
class Board:
    def __init__(self,n=9,mines=10):
        self.n=n;self.count=mines;self.mines=None;self.opened=set();self.flags=set();self.dead=False;self.won=False
    def neighbors(self,cell):
        x,y=cell
        return {(a,b) for a in range(max(0,x-1),min(self.n,x+2)) for b in range(max(0,y-1),min(self.n,y+2)) if (a,b)!=cell}
    def number(self,cell):return len(self.neighbors(cell)&(self.mines or set()))
    def flag(self,cell):
        if not self.dead and not self.won and cell not in self.opened:
            if cell in self.flags:self.flags.remove(cell)
            else:self.flags.add(cell)
    def reveal(self,cell):
        if self.dead or self.won or cell in self.flags or cell in self.opened:return
        if self.mines is None:
            available={(x,y) for x in range(self.n) for y in range(self.n)}-{cell}-self.neighbors(cell)
            self.mines=set(random.sample(sorted(available),self.count))
        if cell in self.mines:self.dead=True;return
        pending=[cell]
        while pending:
            p=pending.pop()
            if p in self.opened or p in self.flags or p in self.mines:continue
            self.opened.add(p)
            if not self.number(p):pending.extend(self.neighbors(p)-self.opened-self.flags)
        self.won=len(self.opened)==self.n*self.n-self.count

def open_mines(parent):
    win=tk.Toplevel(parent);win.title('等候小游戏 · 扫雷');win.configure(bg='#edf7f0');win.resizable(False,False)
    note=tk.StringVar();ttk.Label(win,textvariable=note).pack(padx=16,pady=10)
    board=tk.Canvas(win,width=324,height=324,bg='#dbeee1',highlightthickness=0);board.pack(padx=16)
    state={'game':Board(),'started':None,'timer':None}
    colors={1:'#226aa5',2:'#237b53',3:'#a44c39',4:'#6348a1',5:'#96472c',6:'#167978',7:'#333333',8:'#777777'}
    def draw():
        game=state['game'];board.delete('all')
        for y in range(9):
            for x in range(9):
                p=(x,y);visible=p in game.opened;mine=game.dead and p in game.mines
                board.create_rectangle(x*36+1,y*36+1,x*36+35,y*36+35,fill='#f4faf6' if visible else '#eeb7a5' if mine else '#a4d0b3',outline='#edf7f0')
                text='✹' if mine else '⚑' if p in game.flags else str(game.number(p)) if visible and game.number(p) else ''
                if text:board.create_text(x*36+18,y*36+18,text=text,fill=colors.get(game.number(p),'#174d35'),font=('Helvetica',16,'bold'))
        elapsed=int(time.monotonic()-state['started']) if state['started'] else 0
        note.set(f'剩余标记 {game.count-len(game.flags)} · {elapsed}秒'+(' · 踩雷了，再来一局' if game.dead else ' · 成功排雷！' if game.won else ''))
    def click(e,flag=False):
        cell=(e.x//36,e.y//36)
        if not all(0<=v<9 for v in cell):return
        game=state['game']
        if flag:game.flag(cell)
        else:
            if not state['started']:state['started']=time.monotonic()
            game.reveal(cell)
        draw();return 'break'
    board.bind('<Button-1>',click);board.bind('<Button-3>',lambda e:click(e,True));board.bind('<Button-2>',lambda e:click(e,True));board.bind('<Control-Button-1>',lambda e:click(e,True))
    def reset():state.update(game=Board(),started=None);draw()
    ttk.Label(win,text='左键揭开 · 右键 / Control＋点击插旗 · 首次点击安全').pack(padx=12,pady=8)
    ttk.Button(win,text='再来一局',command=reset).pack(pady=(0,12))
    def tick():
        game=state['game']
        if not game.dead and not game.won:draw()
        state['timer']=win.after(1000,tick)
    def close():
        if state['timer']:win.after_cancel(state['timer'])
        win.destroy()
    win.protocol('WM_DELETE_WINDOW',close);draw();tick();return win
