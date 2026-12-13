"""Stage 3a: base layer. Ken Burns photo moves + subtitles + credit, one mp4 per scene.
In:  episodes/NN/scenes.json, script.json, durs.json, photos/, ../../assets/fonts
Out: episodes/NN/build/baseI.mp4
Run: python3 tools/render/engine.py episodes/NN I   (one scene per invocation)"""
import json, os, subprocess, sys, math, re
import spec as SP
import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFont, ImageFilter, ImageOps

d = sys.argv[1]; I = int(sys.argv[2])
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FD = os.path.join(ROOT, "assets", "fonts")
_LAT = os.path.join(FD, "NotoSans-Bold.ttf"); _DEV = os.path.join(FD, "NotoSansDevanagari-Bold.ttf")
_c = {}
def _lf(n):
    if n not in _c: _c[n] = ImageFont.truetype(_LAT, n)
    return _c[n]
def _runs(text):
    out=[];cur="";cd=None
    for ch in text:
        dv=("\u0900"<=ch<="\u097f") or ch in "\u200c\u200d"
        if ch in " ,.:-()0123456789": cur+=ch; continue
        if cd is None or dv==cd: cur+=ch; cd=dv
        else: out.append((cur,cd)); cur=ch; cd=dv
    out.append((cur, cd if cd is not None else True)); return out
class _D:
    def __init__(s, im): s.d=_Orig(im)
    def textlength(s, text, font=None):
        return sum(s.d.textlength(t, font=(font if dv else _lf(font.size))) for t,dv in _runs(text))
    def text(s, xy, text, font=None, fill=None, **k):
        x,y=xy
        for t,dv in _runs(text):
            f=font if dv else _lf(font.size)
            s.d.text((x,y),t,font=f,fill=fill); x+=s.d.textlength(t,font=f)
    def __getattr__(s,n): return getattr(s.d,n)
_Orig=ImageDraw.Draw
ImageDraw.Draw=lambda im,*a,**k:_D(im)

_META=json.load(open(os.path.join(d,"meta.json"),encoding="utf-8"))
K=SP.scale_of(_META)
W,H=SP.size(_META); FPS=SP.FPS
def px(v): return SP.px(v,K)
S=json.load(open(os.path.join(d,"script.json"),encoding="utf-8"))+[None]
# durs.json now ends with the end card's own length (the cached outro), so nothing is appended here.
D=json.load(open(os.path.join(d,"durs.json")))
SC=json.load(open(os.path.join(d,"scenes.json"),encoding="utf-8"))
KEY=json.load(open(os.path.join(d,"meta.json"),encoding="utf-8")).get("keywords",[])
F=lambda n:ImageFont.truetype(_DEV,n)
def ease(x): x=min(max(x,0),1); return 1-(1-x)**3
def kb(im,t,z0,z1,fx,fy,tx,ty):
    iw,ih=im.size; base=min(iw/W,ih/H); cw,ch=W*base,H*base
    z=z0+(z1-z0)*t; cw/=z; ch/=z
    cx=(fx+(tx-fx)*t)*iw; cy=(fy+(ty-fy)*t)*ih
    x0=min(max(cx-cw/2,0),iw-cw); y0=min(max(cy-ch/2,0),ih-ch)
    return im.crop((int(x0),int(y0),int(x0+cw),int(y0+ch))).resize((W,H),Image.BILINEAR)
def dim(im,a): return Image.alpha_composite(im,Image.new("RGBA",(W,H),(0,0,0,a)))
def wrap(dd,text,font,maxw):
    ls=[];cur=""
    for w in text.split(" "):
        t=(cur+" "+w).strip()
        if dd.textlength(t,font=font)<=maxw: cur=t
        else: ls.append(cur); cur=w
    ls.append(cur); return ls
def chunks(text):
    parts=[p.strip() for p in re.split(r"(?<=[,;!])", text) if p.strip()]
    if len(parts)<2:
        w=text.split(" ")
        if len(w)>6:
            mid=len(w)//2; parts=[" ".join(w[:mid])," ".join(w[mid:])]
        else: parts=[text]
    while len(parts)>3:
        i=min(range(len(parts)-1), key=lambda j: len(parts[j])+len(parts[j+1]))
        parts[i:i+2]=[parts[i]+" "+parts[i+1]]
    out=[p.split(" ") for p in parts]
    assert all(isinstance(c,list) for c in out), "caption chunks must be word lists, not strings - drawing chars singly breaks raqm Devanagari shaping (dotted circles)"
    return out
YEL=(255,225,0,255)
def caption(img,I,t):
    if not S[I]: return img
    ch=chunks(S[I]); sp=D[I]-0.3; tot=sum(len("".join(c)) for c in ch); acc=0.0; cur=ch[-1]
    for c in ch:
        L=len("".join(c))/tot*sp
        if t<acc+L+0.0001: cur=c; break
        acc+=L
    f=F(42*K); tmp=ImageDraw.Draw(Image.new("RGBA",(8,8)))
    def lay(words):
        ws=[tmp.textlength(x,font=f) for x in words]; sw=tmp.textlength(" ",font=f)
        return ws, sw, sum(ws)+sw*(len(words)-1)
    ws,sw,tw=lay(cur)
    lines=[cur]
    if tw>W-px(160) and len(cur)>1:
        best=None
        for k in range(1,len(cur)):
            t1=lay(cur[:k])[2]; t2=lay(cur[k:])[2]
            if t1<=W-px(160) and t2<=W-px(160) and (best is None or abs(t1-t2)<best[0]): best=(abs(t1-t2),k)
        if best: lines=[cur[:best[1]],cur[best[1]:]]
    lws=[lay(l)[2] for l in lines]
    bw=min(max(lws)+px(56),W-px(60)); x0=(W-bw)/2; y=px(1262); bh=px(72) if len(lines)==1 else px(132)
    box=Image.new("RGBA",(W,H),(0,0,0,0)); ImageDraw.Draw(box).rounded_rectangle((x0,y,x0+bw,y+bh),px(24),fill=(0,0,0,128))
    box=box.filter(ImageFilter.GaussianBlur(px(5)))
    ov=Image.new("RGBA",(W,H),(0,0,0,0)); dd=ImageDraw.Draw(ov)
    for li,l in enumerate(lines):
        ws,sw,_=lay(l); x=(W-lws[li])/2
        for wd,w in zip(l,ws):
            key=any(k in wd for k in KEY)
            dd.text((x,y+px(11)+li*px(56)),wd,font=f,fill=((255,255,255,255) if key else YEL)); x+=w+sw
    return Image.alpha_composite(Image.alpha_composite(img.convert("RGBA"),box),ov)
def credit(img,text):
    if not text: return img
    ov=Image.new("RGBA",(W,H),(0,0,0,0)); dd=ImageDraw.Draw(ov); f=F(28*K)
    w=dd.textlength(text,font=f); dd.rounded_rectangle((px(30),px(1830),px(50)+w+px(20),px(1885)),px(14),fill=(0,0,0,140))
    dd.text((px(50),px(1840)),text,font=f,fill=(230,230,230,255))
    return Image.alpha_composite(img,ov)

sc=SC[I]; dur=D[I]
ph=sc.get("photo")
# Commons files carry EXIF orientation (this series already shipped one photo sideways because of it),
# and PIL does not apply the tag on its own.
im0=ImageOps.exif_transpose(Image.open(os.path.join(d,"photos",ph))).convert("RGB") if ph else Image.new("RGB",(W,H),(16,20,28))
# keep enough photo pixels for a 4K crop: the 9:16 window of a 4000x3000 photo is 1687x3000 and is
# upscaled to 2160x3840, so do not throw the pixels away before the crop
_CAP = 2600 if K == 1 else 5200
if max(im0.size) > _CAP:
    r = _CAP / max(im0.size); im0 = im0.resize((int(im0.size[0]*r), int(im0.size[1]*r)), Image.LANCZOS)
k=sc.get("kb",{"z0":1.0,"z1":1.12,"fx":0.5,"fy":0.5,"tx":0.5,"ty":0.5})
os.makedirs(os.path.join(d,"build"),exist_ok=True)
_PRESET,_CRF=SP.x264(K, (json.load(open(os.path.join(d,"meta.json"),encoding="utf-8")) or {}).get("crf"))
enc=subprocess.Popen(["ffmpeg","-y","-v","error","-f","rawvideo","-pix_fmt","rgb24","-s",f"{W}x{H}","-r",str(FPS),"-i","-","-c:v","libx264","-preset",_PRESET,"-crf",str(_CRF),"-pix_fmt","yuv420p",os.path.join(d,"build",f"base{I}.mp4")],stdin=subprocess.PIPE)
n=int(round(dur*FPS))
for fr in range(n):
    t=fr/FPS; p=fr/max(n-1,1)
    if sc.get("end_card"):
        im=kb(im0,p,1.0,1.1,k["fx"],k["fy"],k["tx"],k["ty"]).convert("RGBA").filter(ImageFilter.GaussianBlur(px(6)))
        im=dim(im,150); dd=ImageDraw.Draw(im); f=F(88*K)
        t1="BHARAT UNFOLDED"; w=dd.textlength(t1,font=f); dd.text(((W-w)/2,px(800)),t1,font=f,fill=(255,170,0,255))
        f=F(72*K); t2="Follow for more"; w=dd.textlength(t2,font=f); dd.text(((W-w)/2,px(980)),t2,font=f,fill=(255,255,255,255))
    else:
        im=kb(im0,p,k["z0"],k["z1"],k["fx"],k["fy"],k["tx"],k["ty"]).convert("RGBA")
        if sc.get("sepia"):
            g=ImageOps.colorize(im.convert("L"),"#241a10","#f2e3c2").convert("RGBA")
            im=Image.blend(im,g,sc["sepia"])
            im=ImageEnhance.Contrast(im).enhance(2.0)
        else:
            im=ImageEnhance.Contrast(im).enhance(1.2)
        im=dim(im,sc.get("dim",40))
    if not sc.get("end_card"):               # the end card carries its own words, not a caption
        im=caption(im,I,t)
    im=credit(im,sc.get("credit",""))
    a=1.0
    if I==0: a=min(1,t/0.2)
    if I==len(SC)-1: a=min(1,max(0,(dur-t)/0.5))
    arr=np.asarray(im.convert("RGB"))
    if a<1: arr=(arr*a).astype(np.uint8)
    enc.stdin.write(arr.tobytes())
enc.stdin.close(); enc.wait()
print("base",I,"ok",dur)
