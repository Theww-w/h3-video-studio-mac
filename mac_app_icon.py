"""Set the running Tk application's macOS Dock icon."""
import ctypes
import os
import sys
from pathlib import Path


def apply(path):
    if sys.platform!='darwin':
        return
    path=Path(path)
    if not path.is_file():
        return
    ctypes.CDLL('/System/Library/Frameworks/AppKit.framework/AppKit')
    objc=ctypes.CDLL('/usr/lib/libobjc.A.dylib')
    objc.objc_getClass.argtypes=[ctypes.c_char_p]
    objc.objc_getClass.restype=ctypes.c_void_p
    objc.sel_registerName.argtypes=[ctypes.c_char_p]
    objc.sel_registerName.restype=ctypes.c_void_p
    def send(receiver,name,*args):
        function=ctypes.CFUNCTYPE(ctypes.c_void_p,ctypes.c_void_p,ctypes.c_void_p,*[ctypes.c_void_p for _ in args])(('objc_msgSend',objc))
        return function(receiver,objc.sel_registerName(name),*args)
    string_class=objc.objc_getClass(b'NSString')
    create=ctypes.CFUNCTYPE(ctypes.c_void_p,ctypes.c_void_p,ctypes.c_void_p,ctypes.c_char_p)(('objc_msgSend',objc))
    app_name=create(string_class,objc.sel_registerName(b'stringWithUTF8String:'),'小顽意'.encode())
    process=send(objc.objc_getClass(b'NSProcessInfo'),b'processInfo')
    send(process,b'setProcessName:',app_name)
    filename=create(string_class,objc.sel_registerName(b'stringWithUTF8String:'),str(path.resolve()).encode())
    image=send(objc.objc_getClass(b'NSImage'),b'alloc')
    image=send(image,b'initWithContentsOfFile:',filename)
    if image:
        app=send(objc.objc_getClass(b'NSApplication'),b'sharedApplication')
        send(app,b'setApplicationIconImage:',image)
        if os.environ.get('XWY_NATIVE_LAUNCH')=='1':
            policy=ctypes.CFUNCTYPE(ctypes.c_bool,ctypes.c_void_p,ctypes.c_void_p,ctypes.c_long)(('objc_msgSend',objc))
            policy(app,objc.sel_registerName(b'setActivationPolicy:'),1)
        send(image,b'release')
