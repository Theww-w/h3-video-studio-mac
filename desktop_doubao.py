import os,subprocess
from pathlib import Path
def launch():
    if os.name=='nt':
        root=Path('D:/豆包/Doubao')
        executables=list(root.glob('**/Doubao.exe'))+list(root.glob('**/doubao.exe'))
        if executables:
            subprocess.Popen([str(executables[0])]);return
        subprocess.Popen(['explorer.exe',r'shell:AppsFolder\Doubao.ChatApp'])
    else:
        subprocess.Popen(['/usr/bin/open','-a','Doubao'])
