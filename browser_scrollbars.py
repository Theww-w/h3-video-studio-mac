"""Slim rounded, arrow-free scrollbars for all ttk views."""
def install(root,style):
    from PIL import Image,ImageDraw,ImageTk
    photos=[]
    for orientation in ['Vertical','Horizontal']:
        vertical=orientation=='Vertical';size=(10,32) if vertical else (32,10)
        states=[]
        for color in ['#a3b9ae','#7d9c8c','#668878']:
            image=Image.new('RGBA',size,(0,0,0,0));draw=ImageDraw.Draw(image)
            draw.rounded_rectangle((2,2,size[0]-3,size[1]-3),radius=3,fill=color)
            photo=ImageTk.PhotoImage(image,master=root);photos.append(photo);states.append(photo)
        element='Browser.'+orientation+'.thumb'
        style.element_create(element,'image',states[0],('pressed',states[2]),('active',states[1]),border=4,sticky='ns' if vertical else 'ew')
        name=orientation+'.TScrollbar'
        style.layout(name,[(orientation+'.Scrollbar.trough',{'sticky':'nswe','children':[(element,{'expand':'1','sticky':'nswe'})]})])
        style.configure(name,background='#edf7f0',troughcolor='#edf7f0',borderwidth=0,arrowsize=0,width=10)
    root._browser_scrollbar_images=photos
