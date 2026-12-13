"""Stage 3b: transparent overlays. Turns scenes.json overlay specs into HTML+GSAP pages,
rendered to WebM by the hyperframes CLI (npm i hyperframes, needs Chrome).
Overlay types: bars, counters, pills, title, stamp, route, join, reveal, diagram.
Run: python3 tools/render/overlays.py episodes/NN   (writes build/ovI/ + ovI.webm)"""
import json, os, shutil, subprocess, sys
import spec as SP
d = sys.argv[1]; only = set(int(x) for x in sys.argv[2:])
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FD = os.path.join(ROOT, "assets", "fonts")
S = json.load(open(os.path.join(d, "scenes.json"), encoding="utf-8"))
# Overlay specs are written in 1080x1920 coordinates. At 4K the stage keeps those coordinates and is
# scaled up as one block, so text stays vector-sharp and no coordinate has to be touched.
_META = json.load(open(os.path.join(d, "meta.json"), encoding="utf-8"))
K = SP.scale_of(_META)
W, H = SP.size(_META)
D = json.load(open(os.path.join(d, "durs.json")))   # ends with the end card
GSAP = "https://cdn.jsdelivr.net/npm/gsap@3.12.5/dist/gsap.min.js"
CSS = """@font-face{font-family:'DevaBold';src:url('NotoSansDevanagari-Bold.ttf')}@font-face{font-family:'LatB';src:url('NotoSans-Bold.ttf')}
*{margin:0;padding:0;box-sizing:border-box}html,body{width:__W__px;height:__H__px;overflow:hidden;background:transparent}
body{font-family:'LatB','DevaBold',sans-serif;font-weight:700}
.pill{position:absolute;left:0;right:0;margin:0 auto;width:fit-content;white-space:nowrap;border-radius:34px;padding:18px 40px;opacity:0}
.amber{background:rgba(255,170,0,.95);color:#141414}.navy{background:rgba(10,40,80,.92);color:#fff}.red{background:rgba(180,30,30,.95);color:#fff}.white{background:rgba(255,255,255,.93);color:#141414}"""
CSS = CSS.replace("__W__", str(W)).replace("__H__", str(H))
def pills(items, t0=0.4, step=1.4):
    body = "".join(f'<div id="q{k}" class="pill {it.get("style","amber")}" style="top:{it["y"]}px;font-size:{it.get("size",68)}px">{it["text"]}</div>' for k, it in enumerate(items))
    js = ";".join(f'tl.fromTo("#q{k}",{{opacity:0,x:{120 if k%2 else -120}}},{{opacity:1,x:0,duration:.45,ease:"power3.out"}},{t0+k*step})' for k in range(len(items)))
    return body, js
def build(o):
    ty = o["type"]
    if ty == "bars":
        p = o; h1 = p["h1"]; h2 = p["h2"]
        body = f'''<div id="b1" style="position:absolute;left:210px;width:260px;bottom:920px;height:0;background:#ffaa00"></div>
<div id="b2" style="position:absolute;left:610px;width:260px;bottom:920px;height:0;background:#96aabe"></div>
<div id="n1" style="position:absolute;left:160px;width:360px;text-align:center;color:#fff;font-size:100px;top:870px;opacity:0">0{p.get("unit","")}</div>
<div id="n2" style="position:absolute;left:560px;width:360px;text-align:center;color:#fff;font-size:72px;top:874px;opacity:0">{p["v2"]}{p.get("unit","")}</div>
<div id="l1" style="position:absolute;left:160px;width:360px;text-align:center;color:#fff;font-size:44px;top:1015px;opacity:0">{p["label1"]}</div>
<div id="l2" style="position:absolute;left:560px;width:360px;text-align:center;color:#fff;font-size:44px;top:1015px;opacity:0">{p["label2"]}</div>
<div id="p" class="pill amber" style="top:150px;font-size:80px">{p["pill"]}</div>'''
        js = f'''const o={{v:0}};
tl.to("#b1",{{height:{h1},duration:2.6,ease:"power3.out"}},0.1).to("#b2",{{height:{h2},duration:2.6,ease:"power3.out"}},0.1);
tl.to(o,{{v:{p["v1"]},duration:2.6,ease:"power3.out",onUpdate(){{document.getElementById("n1").textContent=Math.round(o.v).toLocaleString("en-US")+"{p.get("unit","")}"}}}},0.1);
tl.to("#n1",{{opacity:1,duration:.3}},0.1).to("#n1",{{y:-{h1},duration:2.6,ease:"power3.out"}},0.1);
tl.to("#n2",{{opacity:1,duration:.3}},0.1).to("#n2",{{y:-{h2},duration:2.6,ease:"power3.out"}},0.1);
tl.to("#l1,#l2",{{opacity:1,duration:.4}},0.4);
tl.fromTo("#p",{{opacity:0,y:40,scale:.8}},{{opacity:1,y:0,scale:1,duration:.5,ease:"back.out(2)"}},2.7);'''
        return body, js
    if ty == "counters":
        body = "".join(f'<div id="c{k}" class="pill navy" style="top:{c["y"]}px;font-size:{c.get("size",74)}px">0{c.get("unit","")}  {c["label"]}</div>' for k, c in enumerate(o["items"]))
        js = "".join(f'''const v{k}={{v:0}};
tl.fromTo("#c{k}",{{opacity:0,y:40}},{{opacity:1,y:0,duration:.4}},{c["t"]});
tl.to(v{k},{{v:{c["target"]},duration:1.5,ease:"power2.out",onUpdate(){{document.getElementById("c{k}").textContent=v{k}.v.toFixed({c.get("decimals",0)})+"{c.get("unit","")}  {c["label"]}"}}}},{c["t"]});''' for k, c in enumerate(o["items"]))
        return body, js
    if ty == "pills": return pills(o["items"], o.get("t0", 0.4), o.get("step", 1.4))
    if ty == "title":
        body = f'<div id="t1" class="pill navy" style="top:150px;font-size:{o.get("size",84)}px">{o["main"]}</div>'
        js = 'tl.fromTo("#t1",{opacity:0,y:-40},{opacity:1,y:0,duration:.5,ease:"power3.out"},0);'
        if o.get("sub"):
            body += f'<div id="t2" class="pill white" style="top:400px;font-size:{o.get("sub_size",60)}px">{o["sub"]}</div>'
            js += f'tl.fromTo("#t2",{{opacity:0,y:30}},{{opacity:1,y:0,duration:.5,ease:"power3.out"}},{o.get("sub_t",1.5)});'
        return body, js
    if ty == "stamp":
        return f'<div id="s" class="pill red" style="top:{o.get("y",260)}px;font-size:{o.get("size",120)}px;padding:20px 60px">{o["text"]}</div>', \
            'tl.fromTo("#s",{opacity:0,scale:2.2,rotate:-8},{opacity:1,scale:1,rotate:-3,duration:.45,ease:"power4.out"},0.1);'
    if ty == "route":
        stops = o["stops"]; n = len(stops); span = 740; x0 = 30; step = span // (n - 1)
        body = '<div style="position:absolute;left:140px;top:420px;width:800px;height:220px"><div id="rl" style="position:absolute;left:30px;top:48px;width:0;height:8px;background:#ffaa00;border-radius:4px"></div>'
        for k, s in enumerate(stops):
            x = x0 + k * step
            body += f'<div id="n{k}" style="position:absolute;left:{x-12+30}px;top:30px;width:44px;height:44px;border-radius:50%;background:#fff;border:8px solid #ffaa00;opacity:0"></div>'
            body += f'<div id="a{k}" style="position:absolute;left:{x-70+30}px;top:95px;width:200px;text-align:center;color:#fff;font-size:40px;opacity:0;background:rgba(0,0,0,.7);border-radius:16px">{s}</div>'
        body += "</div>"
        if o.get("title"): body += f'<div id="rt" class="pill navy" style="top:300px;font-size:52px">{o["title"]}</div>'
        js = (f'tl.fromTo("#rt",{{opacity:0,y:-30}},{{opacity:1,y:0,duration:.5}},0.3);' if o.get("title") else "")
        js += f'tl.to("#n0,#a0",{{opacity:1,duration:.3}},0.8);tl.to("#rl",{{width:{span},duration:{o.get("draw",2.6)},ease:"power1.inOut"}},1);'
        for k in range(1, n): js += f'tl.to("#n{k},#a{k}",{{opacity:1,duration:.3}},{1+o.get("draw",2.6)*k/(n-1)});'
        return body, js
    if ty == "diagram":
        parts = []
        for k, it in enumerate(o["items"]):
            if it["kind"] == "rect":
                bd=f'border:{it["border"]};background:transparent' if it.get("border") else f'background:{it.get("bg","#96aabe")}'
                parts.append(f'<div id="d{k}" style="position:absolute;left:{it["x"]}px;top:{it["y"]}px;width:{it["w"]}px;height:{it["h"]}px;{bd};border-radius:8px;opacity:0"></div>')
            elif it["kind"] == "label": parts.append(f'<div id="d{k}" style="position:absolute;left:{it["x"]}px;top:{it["y"]}px;color:#fff;font-size:{it.get("size",44)}px;opacity:0;white-space:nowrap">{it["text"]}</div>')
            elif it["kind"] == "arrow": parts.append(f'<div id="d{k}" style="position:absolute;left:{it["x"]}px;top:{it["y"]}px;width:6px;height:0;background:#ffaa00;opacity:0"></div>')
        body = "".join(parts)
        js = "".join(f'tl.to("#d{k}",{{opacity:1,duration:.4}},{it.get("t",0.3)});' + (f'tl.to("#d{k}",{{height:{it["h"]},duration:{it.get("draw",1.2)},ease:"power2.out"}},{it.get("t",0.3)});' if it["kind"] == "arrow" else "") for k, it in enumerate(o["items"]))
        return body, js
    if ty in ("scherzer","lift","sensor"):
        def truss(x,y,w,h,c,nd=6):
            d=f"M{x},{y} L{x+w},{y} L{x+w},{y+h} L{x},{y+h} Z "
            st=w/nd
            for i in range(nd):
                x0=x+i*st; d+=f"M{x0},{y+h} L{x0+st/2},{y} "
            return f'<path d="{d}" fill="none" stroke="{c}" stroke-width="6" stroke-linejoin="round"/>'
        water='<rect x="0" y="1040" width="1080" height="150" fill="#1b6f8f" opacity="0.8"/><path d="M0,1060 Q60,1050 120,1060 T240,1060 T360,1060 T480,1060 T600,1060 T720,1060 T840,1060 T960,1060 T1080,1060" fill="none" stroke="#7fd4e8" stroke-width="4" opacity="0.6"/>'
        note='<div class="pill white" style="top:1760px;font-size:30px;opacity:0" id="nt">(समझाने के लिए चित्रण)</div>'
        if ty=="scherzer":
            svg=f'''<svg width="1080" height="1920" viewBox="0 0 1080 1920" style="position:absolute;left:0;top:0">{water}
<rect x="40" y="1000" width="260" height="40" fill="#7f93a8"/>{truss(40,930,260,70,"#9fb4c8",4)}
<rect x="780" y="1000" width="260" height="40" fill="#7f93a8"/>{truss(780,930,260,70,"#9fb4c8",4)}
<path d="M252,1042 A60 60 0 0 1 348,1042" fill="none" stroke="#7f93a8" stroke-width="6"/><circle cx="300" cy="1030" r="12" fill="#222"/>
<path d="M732,1042 A60 60 0 0 1 828,1042" fill="none" stroke="#7f93a8" stroke-width="6"/><circle cx="780" cy="1030" r="12" fill="#222"/>
<g id="leafL"><rect x="300" y="1000" width="240" height="40" fill="#d98f00"/>{truss(300,930,240,70,"#ffaa00",4)}</g>
<g id="leafR"><rect x="540" y="1000" width="240" height="40" fill="#d98f00"/>{truss(540,930,240,70,"#ffaa00",4)}</g>
<g id="gap" opacity="0"><text x="540" y="1130" text-anchor="middle" fill="#fff" font-size="42" font-family="DevaBold">जहाज़ के लिए रास्ता खुलता था</text></g></svg>'''
            pills_='<div id="p1" class="pill navy" style="top:480px;font-size:52px">16 लोग · हाथ से लीवर घुमाते थे</div>'
            js='''tl.fromTo("#p1",{opacity:0,y:40},{opacity:1,y:0,duration:.4},0.3);
tl.to("#leafL",{rotation:-68,svgOrigin:"300 1030",duration:2.6,ease:"power2.inOut"},1.2);
tl.to("#leafR",{rotation:68,svgOrigin:"780 1030",duration:2.6,ease:"power2.inOut"},1.2);
tl.to("#gap",{opacity:1,duration:.4},3.9);
tl.fromTo("#nt",{opacity:0},{opacity:1,duration:.4},0.2);'''
            return svg+pills_+note, js
        if ty=="lift":
            svg=f'''<svg width="1080" height="1920" viewBox="0 0 1080 1920" style="position:absolute;left:0;top:0">{water}
<rect x="330" y="560" width="90" height="480" fill="#aeb9c6"/><path d="M330,560 L420,1040 M420,560 L330,1040 M330,800 L420,800" stroke="#7f93a8" stroke-width="6"/>
<rect x="660" y="560" width="90" height="480" fill="#aeb9c6"/><path d="M660,560 L750,1040 M750,560 L660,1040 M660,800 L750,800" stroke="#7f93a8" stroke-width="6"/>
<rect x="330" y="520" width="420" height="40" fill="#8fa1b5"/>
<rect x="60" y="1000" width="270" height="40" fill="#7f93a8"/>{truss(60,930,270,70,"#9fb4c8",4)}
<rect x="750" y="1000" width="270" height="40" fill="#7f93a8"/>{truss(750,930,270,70,"#9fb4c8",4)}
<g id="span"><rect x="420" y="1000" width="240" height="40" fill="#d98f00"/>{truss(420,930,240,70,"#ffaa00",4)}</g>
<g id="meas" opacity="0"><line x1="830" y1="740" x2="830" y2="1030" stroke="#ffaa00" stroke-width="5" stroke-dasharray="12 8"/><path d="M830,740 L820,760 L840,760 Z M830,1030 L820,1010 L840,1010 Z" fill="#ffaa00"/><text x="860" y="900" fill="#ffaa00" font-size="52" font-family="LatB">17 M</text></g>
<g id="ship" opacity="0"><path d="M0,1052 L110,1052 L92,1078 L18,1078 Z" fill="#e8eef4"/><rect x="42" y="1032" width="34" height="20" fill="#e8eef4"/></g></svg>'''
            pills_='<div id="p1" class="pill navy" style="top:380px;font-size:54px">72.5 M का हिस्सा ऊपर उठता है</div>'
            js='''tl.fromTo("#p1",{opacity:0,y:40},{opacity:1,y:0,duration:.4},0.3);
tl.to("#span",{y:-290,duration:3.0,ease:"power2.inOut"},1.0);
tl.to("#meas",{opacity:1,duration:.4},4.2);
tl.fromTo("#ship",{opacity:0,x:-260},{opacity:1,x:1250,duration:2.0,ease:"none"},4.4);
tl.fromTo("#nt",{opacity:0},{opacity:1,duration:.4},0.2);'''
            return svg+pills_+note, js
        if ty=="sensor":
            svg='''<svg width="1080" height="1920" viewBox="0 0 1080 1920" style="position:absolute;left:0;top:0">
<g id="wind" stroke="#cfe8ff" stroke-width="6" fill="none" opacity="0.9">
<path d="M60,380 q120,-30 240,0 t240,0 t240,0 t240,0" stroke-dasharray="50 34"/>
<path d="M20,470 q120,-30 240,0 t240,0 t240,0 t240,0" stroke-dasharray="50 34"/>
<path d="M90,290 q120,-30 240,0 t240,0 t240,0 t240,0" stroke-dasharray="50 34"/></g>
<rect x="292" y="560" width="10" height="150" fill="#9fb4c8"/>
<g id="cups"><line x1="297" y1="545" x2="255" y2="505" stroke="#9fb4c8" stroke-width="6"/><line x1="297" y1="545" x2="339" y2="505" stroke="#9fb4c8" stroke-width="6"/><line x1="297" y1="545" x2="297" y2="490" stroke="#9fb4c8" stroke-width="6"/><circle cx="252" cy="502" r="15" fill="#ffaa00"/><circle cx="342" cy="502" r="15" fill="#ffaa00"/><circle cx="297" cy="486" r="15" fill="#ffaa00"/></g>
<text x="380" y="520" fill="#fff" font-size="44" font-family="DevaBold">हवा का सेंसर</text>
<path id="a1" d="M320,760 L460,860" stroke="#ffaa00" stroke-width="6" stroke-dasharray="200" stroke-dashoffset="200"/>
<rect id="ctl" x="400" y="860" width="330" height="100" rx="16" fill="rgba(10,40,80,.92)" opacity="0"/><text id="ctlt" x="435" y="922" fill="#fff" font-size="44" font-family="DevaBold" opacity="0">कंट्रोल सिस्टम</text>
<path id="a2" d="M560,960 L560,1060" stroke="#ffaa00" stroke-width="6" stroke-dasharray="200" stroke-dashoffset="200"/>
<circle id="sig" cx="560" cy="1120" r="36" fill="#b41e1e" opacity="0"/>
<circle id="glow" cx="560" cy="1120" r="52" fill="none" stroke="#ff5050" stroke-width="6" opacity="0"/>
<text id="sigt" x="640" y="1135" fill="#fff" font-size="44" font-family="DevaBold" opacity="0">लाल सिग्नल, ट्रेन रुकी</text></svg>'''
            pills_='<div id="p1" class="pill amber" style="top:150px;font-size:64px">58 km/h से तेज़ हवा</div>'
            js='''tl.fromTo("#p1",{opacity:0,y:30},{opacity:1,y:0,duration:.4},0.2);
tl.to("#wind path",{strokeDashoffset:-168,duration:1.5,repeat:-1,ease:"none"},0);
tl.to("#cups",{rotation:360,svgOrigin:"297 545",duration:1.3,repeat:-1,ease:"none"},0);
tl.to("#a1",{strokeDashoffset:0,duration:.6},0.9);
tl.to("#ctl,#ctlt",{opacity:1,duration:.4},1.4);
tl.to("#a2",{strokeDashoffset:0,duration:.6},1.9);
tl.to("#sig",{opacity:1,duration:.3},2.4);
tl.to("#glow",{opacity:1,duration:.4},2.5);
tl.to("#glow",{opacity:0.15,duration:.5,repeat:-1,yoyo:true},2.9);
tl.to("#sigt",{opacity:1,duration:.4},2.7);
tl.fromTo("#nt",{opacity:0},{opacity:1,duration:.4},0.2);'''
            return svg+pills_+note, js
    raise SystemExit("unknown overlay type " + ty)
os.makedirs(os.path.join(d, "build"), exist_ok=True)
made = []
for i, sc in enumerate(S):
    o = sc.get("overlay")
    if not o or (only and i not in only): continue
    body, js = build(o)
    sd = os.path.join(d, "build", f"ov{i}")
    if os.path.exists(sd): shutil.rmtree(sd)
    os.makedirs(sd)
    for f in ("NotoSansDevanagari-Bold.ttf", "NotoSans-Bold.ttf"): shutil.copy(os.path.join(FD, f), os.path.join(sd, f))
    open(os.path.join(sd, "index.html"), "w").write(f'''<!doctype html><html lang="hi"><head><meta charset="UTF-8"><meta name="viewport" content="width={W}, height={H}"><script src="{GSAP}"></script><style>{CSS}</style></head><body>
<div id="root" data-composition-id="main" data-start="0" data-duration="{D[i]:.3f}" data-width="{W}" data-height="{H}" style="position:relative;width:{W}px;height:{H}px;overflow:hidden">
<div id="stage" style="position:absolute;left:0;top:0;width:1080px;height:1920px;transform:scale({K});transform-origin:top left">
{body}
</div></div><script>const tl=gsap.timeline({{paused:true}});{js}
window.__timelines={{"main":tl}};tl.seek(0);</script></body></html>''')
    r = subprocess.run(["npx", "--yes", "hyperframes@0.10.23", "render", ".", "-o", "out.mov", "--format", "mov", "-f", "30"], cwd=sd, capture_output=True, text=True)
    if r.returncode != 0: print(r.stdout[-500:], r.stderr[-500:]); raise SystemExit(f"hyperframes failed on scene {i}")
    shutil.move(os.path.join(sd, "out.mov"), os.path.join(d, "build", f"ov{i}.mov"))
    made.append(i)
    print("overlay", i, "ok")
oj = os.path.join(d, "build", "overlays.json")
prev = json.load(open(oj)) if os.path.exists(oj) else []
json.dump(sorted(set(prev) | set(made)), open(oj, "w"))
