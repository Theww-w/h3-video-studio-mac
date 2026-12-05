"""Visual styles shared by the SKU workflow pages."""

SURFACE = '#ffffff'
INK = '#18342e'
MUTED = '#506a63'
BORDER = '#cbdad4'
FIELD = '#f5f8f6'


def configure(style, font):
    style.configure('Commerce.TFrame', background=SURFACE)
    style.configure('Commerce.TLabel', background=SURFACE, foreground=INK, font=font(13))
    style.configure('Commerce.Title.TLabel', background=SURFACE, foreground=INK, font=font(25, True))
    style.configure('Commerce.Section.TLabel', background=SURFACE, foreground=INK, font=font(14, True))
    style.configure('Commerce.Note.TLabel', background=SURFACE, foreground=MUTED, font=font(12))
    style.configure('Commerce.Treeview', background=SURFACE, fieldbackground=SURFACE,
                    foreground=INK, rowheight=31, bordercolor=BORDER, font=font(13))
    style.configure('Commerce.Treeview.Heading', background=FIELD, foreground=INK,
                    padding=(12, 8), font=font(13, True))
    style.map('Commerce.Treeview', background=[('selected', '#d9eee4')],
              foreground=[('selected', INK)])
