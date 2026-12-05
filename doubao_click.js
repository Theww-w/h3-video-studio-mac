// Native mouse events used by the explicitly authorized AppleScript uploader.
ObjC.import('CoreGraphics');
function run(args) {
 var list=ObjC.deepUnwrap(ObjC.castRefToObject($.CGWindowListCopyWindowInfo(1,0)));
 var windows=list.filter(x=>(x.kCGWindowOwnerName==='豆包'||x.kCGWindowOwnerName==='Doubao')&&x.kCGWindowLayer===0&&x.kCGWindowBounds.Width>=900);
 if(windows.length!==1) throw Error('需要豆包单个主窗口，停止点击。');
 var b=windows[0].kCGWindowBounds;
 if(Math.abs(b.Width-1200)>2||Math.abs(b.Height-800)>2)throw Error('豆包窗口尺寸不是1200×800，停止点击。');
 var pt=$.CGPointMake(b.X+Number(args[0]),b.Y+Number(args[1]));
 $.CGEventPost(0,$.CGEventCreateMouseEvent(null,5,pt,0)); delay(0.1);
 $.CGEventPost(0,$.CGEventCreateMouseEvent(null,1,pt,0)); delay(0.12);
 $.CGEventPost(0,$.CGEventCreateMouseEvent(null,2,pt,0));
 return 'clicked';
}
