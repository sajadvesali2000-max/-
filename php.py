import asyncio
import json
import os
import sqlite3
import time
import uuid
from typing import Any
from urllib.parse import quote

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse

APP_NAME = "VESAWORLD"
DB_PATH = os.getenv("WORLD_DB", "vesaworld.sqlite3")

app = FastAPI(title=APP_NAME)

# Python's built-in SQLite keeps the placed blocks persistent when the host disk persists.
db = sqlite3.connect(DB_PATH, check_same_thread=False)
db.execute("PRAGMA journal_mode=WAL")
db.execute("PRAGMA synchronous=NORMAL")
db.execute("""
CREATE TABLE IF NOT EXISTS world_blocks (
    x INTEGER NOT NULL, y INTEGER NOT NULL, z INTEGER NOT NULL,
    kind TEXT NOT NULL, PRIMARY KEY (x, y, z)
)
""")
db.commit()
db_lock = asyncio.Lock()
room_lock = asyncio.Lock()
players: dict[str, dict[str, Any]] = {}
sockets: dict[str, WebSocket] = {}

BLOCK_KINDS = {"grass", "stone", "wood", "brick", "glass", "sand", "planks"}
SKINS = {
    "ocean": 0x397da8,
    "forest": 0x477b50,
    "royal": 0x7653a6,
    "sunset": 0xc36d42,
    "rose": 0xb65f79,
    "gold": 0xb18a3d,
    "violet": 0x5367a8,
}


def clean_text(value: Any, limit: int = 200) -> str:
    text = " ".join(str(value or "").replace("<", "").replace(">", "").split())
    return text[:limit]


def safe_int(value: Any, low: int, high: int):
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if low <= number <= high else None


async def broadcast(payload: dict, exclude: str | None = None):
    async with room_lock:
        targets = [(pid, ws) for pid, ws in sockets.items() if pid != exclude]
    if not targets:
        return
    results = await asyncio.gather(
        *(ws.send_json(payload) for _, ws in targets), return_exceptions=True
    )
    dead = [targets[i][0] for i, result in enumerate(results) if isinstance(result, Exception)]
    if dead:
        async with room_lock:
            for pid in dead:
                sockets.pop(pid, None)
                players.pop(pid, None)


@app.get("/health")
async def health():
    return {"status": "ok", "game": APP_NAME, "online": len(players)}


@app.get("/api/world")
async def world_info():
    async with db_lock:
        count = db.execute("SELECT COUNT(*) FROM world_blocks").fetchone()[0]
    return {"name": APP_NAME, "online": len(players), "saved_blocks": count}


@app.get("/api/config")
async def game_config():
    # TURN is optional but recommended for reliable voice across restrictive networks.
    ice_servers = [
        {"urls": "stun:stun.l.google.com:19302"},
        {"urls": "stun:stun.cloudflare.com:3478"},
    ]
    turn_url = os.getenv("TURN_URL", "").strip()
    turn_user = os.getenv("TURN_USERNAME", "").strip()
    turn_credential = os.getenv("TURN_CREDENTIAL", "").strip()
    if turn_url and turn_user and turn_credential:
        ice_servers.append({
            "urls": turn_url,
            "username": turn_user,
            "credential": turn_credential,
        })
    return {"iceServers": ice_servers, "turnConfigured": len(ice_servers) > 2}


PAGE = r'''<!doctype html>
<html lang="fa" dir="rtl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no,viewport-fit=cover">
<meta name="theme-color" content="#10242b">
<title>VESAWORLD | مدرسه‌ی بلوکی</title>
<style>
:root{--gold:#e7c77f;--gold2:#b98d47;--glass:rgba(12,25,30,.82);--line:rgba(255,255,255,.15);--mint:#78c6a4;--text:#f7f3e8}
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
html,body{margin:0;width:100%;height:100%;overflow:hidden;background:#9bc9df;color:var(--text);font-family:Tahoma,Arial,sans-serif;overscroll-behavior:none}
body{touch-action:none}canvas{display:block;width:100%;height:100%;outline:none;touch-action:none}
button,input{font:inherit}button{cursor:pointer}
#hud{position:fixed;inset:0;pointer-events:none;user-select:none}
#topbar{position:absolute;top:calc(10px + env(safe-area-inset-top));left:12px;right:12px;display:flex;align-items:flex-start;justify-content:space-between;gap:8px;direction:ltr}
.glass{background:var(--glass);border:1px solid var(--line);border-radius:15px;box-shadow:0 10px 30px #00101555;backdrop-filter:blur(12px);-webkit-backdrop-filter:blur(12px)}
#brandbox{padding:9px 13px;min-width:150px;direction:rtl}#brand{font-weight:900;color:var(--gold);letter-spacing:1.2px;font-size:15px}#status{font-size:10px;color:#c7d9d8;margin-top:4px}
#topactions{display:flex;gap:7px;align-items:center;pointer-events:auto;direction:rtl}
.hudbtn{border:1px solid var(--line);border-radius:12px;padding:9px 11px;color:#fff;background:#142b31eF;font-size:12px;box-shadow:0 5px 15px #0003;white-space:nowrap}
.hudbtn.on{background:#215d49;border-color:#76c49c}.hudbtn.muted{background:#653e38;border-color:#ce8977}
#online{padding:10px 12px;font-size:12px;direction:rtl;white-space:nowrap}
#crosshair{position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);font:20px Arial;color:#fff;text-shadow:0 1px 5px #000;pointer-events:none}
#bottom{position:absolute;bottom:calc(12px + env(safe-area-inset-bottom));left:50%;transform:translateX(-50%);display:flex;gap:6px;pointer-events:auto;direction:ltr}
.slot{width:48px;height:48px;border-radius:10px;border:2px solid #ffffff55;background:#152329e8;display:grid;place-items:center;font-size:23px;position:relative;box-shadow:0 5px 18px #0004}
.slot small{position:absolute;top:1px;left:4px;font-size:10px;color:#ddd}.slot.selected{border-color:var(--gold);box-shadow:0 0 0 2px #e7c77f44,0 0 14px #e7c77f66}
#chatToggle{position:absolute;left:13px;top:82px;pointer-events:auto}
#chatPanel{position:absolute;left:13px;bottom:76px;width:min(330px,42vw);max-height:42vh;display:flex;flex-direction:column;pointer-events:auto;overflow:hidden;transform-origin:bottom left;transition:opacity .18s,transform .18s}
#chatPanel.closed{opacity:0;transform:translateY(12px) scale(.96);pointer-events:none}
#chatHead{padding:10px 12px;border-bottom:1px solid var(--line);display:flex;align-items:center;justify-content:space-between;font-size:12px;font-weight:bold;color:var(--gold)}
#chatHead small{font-weight:normal;color:#a9c2c1;font-size:10px}
#messages{padding:9px 10px;display:flex;flex-direction:column;gap:7px;overflow:auto;min-height:48px;max-height:220px;scrollbar-width:thin;scrollbar-color:#b99a61 transparent}
.message{align-self:flex-start;max-width:95%;background:#21363bd9;border:1px solid #ffffff12;border-radius:12px 12px 12px 3px;padding:7px 9px;font-size:11px;line-height:1.65;overflow-wrap:anywhere;direction:rtl}
.message .who{color:var(--gold);font-size:10px;font-weight:bold;margin-bottom:2px}.message.system{align-self:center;background:#15262bbd;color:#b9d1ce;font-size:10px;border-radius:20px}
#chatRow{display:flex;gap:6px;padding:8px;border-top:1px solid var(--line);background:#09181dcc}
#chatInput{min-width:0;flex:1;background:#172b30;color:white;border:1px solid #ffffff20;border-radius:10px;padding:10px;outline:none;font-size:12px;direction:rtl}
#sendChat{background:linear-gradient(135deg,#f1d99f,#cda65e);color:#281c0d;border:0;border-radius:10px;padding:0 13px;font-weight:bold;font-size:12px}
#toast{position:absolute;top:84px;left:50%;transform:translateX(-50%);background:#10242beF;border:1px solid var(--line);padding:9px 14px;border-radius:12px;font-size:11px;opacity:0;transition:opacity .2s;white-space:nowrap;max-width:90vw;overflow:hidden;text-overflow:ellipsis}
#desktopHelp{position:absolute;right:13px;bottom:16px;max-width:230px;padding:9px 12px;color:#f1eee4;font-size:10px;line-height:1.9;pointer-events:none;text-shadow:0 1px 4px #000;background:#10242b9c;border:1px solid #ffffff22;border-radius:12px}
#touchControls{display:none;pointer-events:none;position:absolute;inset:0}
#dpad{position:absolute;left:13px;bottom:calc(17px + env(safe-area-inset-bottom));width:146px;height:146px;pointer-events:auto}
.touchkey{position:absolute;width:45px;height:45px;border:1px solid #ffffff66;background:#142930cf;color:#fff;border-radius:13px;box-shadow:0 4px 12px #0006;font-size:20px;display:grid;place-items:center;touch-action:none;user-select:none}
.touchkey:active,.touchkey.pressed{background:#b18b4fe8;border-color:#ffe0a2;color:#1b1710;transform:scale(.96)}
#keyForward{left:50px;top:0}#keyBack{left:50px;bottom:0}#keyLeft{left:0;top:50px}#keyRight{right:0;top:50px}
#touchActions{position:absolute;right:13px;bottom:calc(18px + env(safe-area-inset-bottom));display:flex;flex-direction:column;gap:8px;pointer-events:auto}
.actionkey{min-width:62px;height:48px;padding:0 10px;border:1px solid #ffffff66;border-radius:13px;background:#142930dc;color:#fff;font-size:11px;font-weight:bold;box-shadow:0 4px 12px #0006;touch-action:none}
.actionkey.jump{background:#b38d4ee8;color:#20180d;border-color:#f6d79a}.actionkey.pressed{filter:brightness(1.3);transform:scale(.96)}
#touchLookHint{position:absolute;bottom:174px;right:14px;color:#fff9;font-size:10px;text-shadow:0 2px 4px #000;pointer-events:none}
#overlay{position:fixed;inset:0;z-index:10;display:grid;place-items:center;padding:18px;background:radial-gradient(ellipse at 50% 20%,#2d4d4cdd,#0a1a22f5 70%)}
#panel{width:min(510px,100%);max-height:94dvh;overflow:auto;background:linear-gradient(155deg,#172e33,#0d1b21);border:1px solid #e7c77f66;border-radius:25px;padding:22px;box-shadow:0 25px 100px #000a;text-align:center}
#logoMark{width:62px;height:62px;margin:0 auto 10px;border-radius:17px;border:2px solid var(--gold);background:linear-gradient(135deg,#41654b,#173a40);display:grid;place-items:center;font-size:31px;box-shadow:0 0 35px #e7c77f25}
#panel h1{margin:0;color:var(--gold);font-size:30px;letter-spacing:2px}#panel .sub{color:#d2e0d9;line-height:1.85;font-size:12px;margin:8px 0 15px}
#playerName{width:100%;padding:12px;border:1px solid #ffffff2a;border-radius:11px;background:#0d2026;color:#fff;text-align:center;font-size:14px;outline:none}
#skinTitle{margin:17px 0 9px;text-align:right;font-size:12px;color:#f1d99f;font-weight:bold}
#skins{display:grid;grid-template-columns:repeat(4,1fr);gap:8px}
.skin{background:#10252a;border:1px solid #ffffff1f;border-radius:13px;padding:8px 5px;color:#e8eeee;font-size:10px;display:flex;flex-direction:column;align-items:center;gap:6px}
.skin.selected{border:2px solid var(--gold);background:#263b36;box-shadow:0 0 14px #e7c77f22}
.skinPreview{position:relative;width:28px;height:42px;display:block}
.skinPreview:before{content:'';position:absolute;top:0;left:6px;width:16px;height:15px;background:#d9aa83;border:1px solid #0005;box-shadow:inset 0 4px #573b2c}
.skinPreview:after{content:'';position:absolute;left:3px;top:15px;width:22px;height:17px;background:var(--skin);box-shadow:-3px 17px 0 -2px #273a54,3px 17px 0 -2px #273a54}
#enter{width:100%;margin-top:16px;padding:13px;border:0;border-radius:12px;background:linear-gradient(120deg,#f3dfa9,#c79d4f);color:#24190b;font-weight:900;font-size:14px}
#fineprint{font-size:10px;color:#9eb4b6;margin-top:11px;line-height:1.8}
@media(max-width:720px){#desktopHelp{display:none}#touchControls{display:block}#brandbox{min-width:0;padding:8px 10px}#brand{font-size:12px}#status{font-size:9px}#topactions{gap:5px}.hudbtn{font-size:10px;padding:8px 9px}#online{font-size:10px;padding:9px 8px}#bottom{bottom:calc(172px + env(safe-area-inset-bottom));gap:4px}.slot{width:39px;height:39px;font-size:19px}#chatPanel{left:10px;bottom:calc(170px + env(safe-area-inset-bottom));width:min(300px,76vw);max-height:34vh}#messages{max-height:120px}#chatToggle{top:72px;left:10px}.touchkey{width:43px;height:43px}#dpad{width:132px;height:132px;left:9px;bottom:calc(13px + env(safe-area-inset-bottom))}#keyForward{left:44px}#keyBack{left:44px}#keyLeft{top:44px}#keyRight{top:44px}#touchActions{right:9px;bottom:calc(14px + env(safe-area-inset-bottom));gap:6px}.actionkey{height:43px;min-width:59px;font-size:10px}#toast{top:71px;font-size:10px}}
@media(max-width:390px){#voice{font-size:0}#voice:before{content:'🎙';font-size:15px}#sound{font-size:0}#sound:before{content:'🔊';font-size:15px}#online{padding:8px 6px}#dpad{transform:scale(.9);transform-origin:bottom left}#touchActions{transform:scale(.92);transform-origin:bottom right}#bottom{bottom:calc(160px + env(safe-area-inset-bottom))}}
</style>
<script type="importmap">{"imports":{"three":"https://cdn.jsdelivr.net/npm/three@0.187.0/build/three.module.js"}}</script>
</head>
<body>
<div id="overlay">
 <div id="panel">
  <div id="logoMark">🏫</div><h1>VESAWORLD</h1>
  <div class="sub">یک دنیای بلوکی برای یادگیری، بازی و دیدار با دوستانت.<br>نام و ظاهر شخصیتت را انتخاب کن.</div>
  <input id="playerName" maxlength="18" placeholder="نام بازیکن" value="دانش‌آموز" autocomplete="off">
  <div id="skinTitle">انتخاب اسکین</div>
  <div id="skins">
   <button class="skin selected" data-skin="ocean" style="--skin:#397da8"><span class="skinPreview"></span>کاوشگر آبی</button>
   <button class="skin" data-skin="forest" style="--skin:#477b50"><span class="skinPreview"></span>جنگلی</button>
   <button class="skin" data-skin="royal" style="--skin:#7653a6"><span class="skinPreview"></span>شاهزاده</button>
   <button class="skin" data-skin="sunset" style="--skin:#c36d42"><span class="skinPreview"></span>ماجراجو</button>
   <button class="skin" data-skin="rose" style="--skin:#b65f79"><span class="skinPreview"></span>رز</button>
   <button class="skin" data-skin="gold" style="--skin:#b18a3d"><span class="skinPreview"></span>طلایی</button>
   <button class="skin" data-skin="violet" style="--skin:#5367a8"><span class="skinPreview"></span>بنفش</button>
  </div>
  <button id="enter">ورود به مدرسه</button>
  <div id="fineprint">کامپیوتر: WASD یا جهت‌ها، موس برای نگاه، Space پرش، Shift دویدن، C نشستن<br>گوشی: دکمه‌های حرکتی و لمس/کشیدن روی محیط برای چرخاندن دوربین</div>
 </div>
</div>
<div id="hud">
 <div id="topbar">
  <div id="brandbox" class="glass"><div id="brand">VESAWORLD</div><div id="status">در انتظار ورود…</div></div>
  <div id="topactions"><button class="hudbtn" id="sound">🔊 صدای بازی</button><button class="hudbtn" id="voice">🎙 میکروفون خاموش</button><div class="glass" id="online">آنلاین: 0</div></div>
 </div>
 <div id="crosshair">+</div><div id="toast"></div>
 <button class="hudbtn" id="chatToggle">💬 گفت‌وگو</button>
 <div id="chatPanel" class="glass closed">
  <div id="chatHead"><span>گفت‌وگوی مدرسه</span><small>پیام برای همه‌ی بازیکنان</small></div>
  <div id="messages"><div class="message system">به چت مدرسه خوش آمدی؛ گفت‌وگو محترمانه باشد.</div></div>
  <div id="chatRow"><input id="chatInput" maxlength="200" placeholder="پیامت را بنویس…" autocomplete="off"><button id="sendChat">ارسال</button></div>
 </div>
 <div id="bottom">
  <div class="slot selected" data-kind="grass"><small>1</small>🟩</div><div class="slot" data-kind="stone"><small>2</small>🪨</div><div class="slot" data-kind="wood"><small>3</small>🪵</div><div class="slot" data-kind="brick"><small>4</small>🧱</div><div class="slot" data-kind="glass"><small>5</small>🪟</div><div class="slot" data-kind="sand"><small>6</small>🟨</div>
 </div>
 <div id="desktopHelp">W A S D حرکت · موس نگاه کردن<br>Space پرش · Shift دویدن · C نشستن<br>کلیک چپ شکستن · راست‌کلیک گذاشتن بلوک<br>۱ تا ۶ انتخاب بلوک · T بازکردن چت</div>
 <div id="touchControls">
  <div id="dpad">
   <button class="touchkey" id="keyForward" data-key="KeyW" aria-label="جلو">▲</button>
   <button class="touchkey" id="keyBack" data-key="KeyS" aria-label="عقب">▼</button>
   <button class="touchkey" id="keyLeft" data-key="KeyA" aria-label="چپ">◀</button>
   <button class="touchkey" id="keyRight" data-key="KeyD" aria-label="راست">▶</button>
  </div>
  <div id="touchActions">
   <button class="actionkey jump" data-key="Space">پرش ⤒</button>
   <button class="actionkey" data-key="ShiftLeft">دویدن</button>
   <button class="actionkey" data-key="KeyC">نشستن</button>
   <button class="actionkey" data-action="break">کندن</button>
   <button class="actionkey" data-action="place">گذاشتن</button>
  </div>
  <div id="touchLookHint">برای چرخاندن دوربین، صفحه را بکش</div>
 </div>
</div>
<script type="module">
import * as THREE from 'three';

const $ = id => document.getElementById(id);
const isTouch = matchMedia('(pointer:coarse)').matches || navigator.maxTouchPoints > 0;
const SKIN_COLORS={ocean:0x397da8,forest:0x477b50,royal:0x7653a6,sunset:0xc36d42,rose:0xb65f79,gold:0xb18a3d,violet:0x5367a8};
let selectedSkin='ocean',playerName='دانش‌آموز';
const scene=new THREE.Scene();scene.background=new THREE.Color(0x9bc9df);scene.fog=new THREE.Fog(0x9bc9df,70,170);
const camera=new THREE.PerspectiveCamera(76,innerWidth/innerHeight,.08,260);camera.rotation.order='YXZ';
const renderer=new THREE.WebGLRenderer({antialias:!isTouch,powerPreference:'high-performance'});
renderer.setPixelRatio(Math.min(devicePixelRatio,isTouch?1.35:1.75));renderer.setSize(innerWidth,innerHeight);renderer.shadowMap.enabled=!isTouch;renderer.shadowMap.type=THREE.PCFSoftShadowMap;
renderer.outputColorSpace=THREE.SRGBColorSpace;document.body.insertBefore(renderer.domElement,document.body.firstChild);
scene.add(new THREE.HemisphereLight(0xe8f7ff,0x59604a,2.0));
const sun=new THREE.DirectionalLight(0xffedcf,2.05);sun.position.set(-35,65,35);sun.castShadow=!isTouch;sun.shadow.mapSize.set(1024,1024);scene.add(sun);

// Pixel-like procedural textures; no copyrighted Minecraft texture files are used.
function pixelMaterial(base,variation=18){const c=document.createElement('canvas');c.width=32;c.height=32;const g=c.getContext('2d');const r=(base>>16)&255,gg=(base>>8)&255,b=base&255;for(let y=0;y<32;y+=2)for(let x=0;x<32;x+=2){const n=Math.floor(Math.random()*variation-variation/2);g.fillStyle=`rgb(${Math.max(0,Math.min(255,r+n))},${Math.max(0,Math.min(255,gg+n))},${Math.max(0,Math.min(255,b+n))})`;g.fillRect(x,y,2,2)}const t=new THREE.CanvasTexture(c);t.magFilter=THREE.NearestFilter;t.minFilter=THREE.NearestMipmapNearestFilter;t.colorSpace=THREE.SRGBColorSpace;return new THREE.MeshStandardMaterial({map:t,roughness:1})}
const mats={
 grass:pixelMaterial(0x75a84e,32),grassTop:pixelMaterial(0x75a84e,32),stone:pixelMaterial(0x858d91,20),wood:pixelMaterial(0x95623c,24),brick:pixelMaterial(0x9b5142,22),
 glass:new THREE.MeshStandardMaterial({color:0x86c9d8,transparent:true,opacity:.48,roughness:.2}),wall:pixelMaterial(0xe5dfc8,10),trim:pixelMaterial(0x8b5538,16),roof:pixelMaterial(0x7d3931,18),dark:pixelMaterial(0x30444a,12),white:pixelMaterial(0xf5f0df,8),blue:pixelMaterial(0x3c7294,14),green:pixelMaterial(0x3e754b,18),gold:pixelMaterial(0xc9a45b,12),sand:pixelMaterial(0xcab27b,14),planks:pixelMaterial(0xb27b49,15)
};
const solids=[],rayObjects=[],customMeshes=new Map();
function box(x,y,z,w,h,d,mat,collide=true,ray=true){const m=new THREE.Mesh(new THREE.BoxGeometry(w,h,d),mat);m.position.set(x,y,z);m.castShadow=true;m.receiveShadow=true;scene.add(m);if(collide)solids.push({minX:x-w/2,maxX:x+w/2,minY:y-h/2,maxY:y+h/2,minZ:z-d/2,maxZ:z+d/2});if(ray)rayObjects.push(m);return m}
function label(text,x,y,z,width=5){const c=document.createElement('canvas');c.width=512;c.height=128;const g=c.getContext('2d');g.fillStyle='#17343b';g.fillRect(0,0,512,128);g.strokeStyle='#e7c77f';g.lineWidth=9;g.strokeRect(5,5,502,118);g.fillStyle='#f6e8c1';g.font='bold 54px Tahoma';g.textAlign='center';g.textBaseline='middle';g.fillText(text,256,66);const t=new THREE.CanvasTexture(c);const m=new THREE.MeshBasicMaterial({map:t,transparent:true,side:THREE.DoubleSide});const s=new THREE.Mesh(new THREE.PlaneGeometry(width,1.25),m);s.position.set(x,y,z);scene.add(s);return s}
function tree(x,z){box(x,.8,z,.8,1.6,.8,mats.wood);box(x,2.25,z,3.2,2.8,3.2,mats.green,false,false);box(x,3.7,z,2.1,1.7,2.1,mats.green,false,false)}
function bench(x,z,rot=0){const g=new THREE.Group();const seat=new THREE.Mesh(new THREE.BoxGeometry(2.4,.22,.7),mats.wood);seat.position.y=.75;g.add(seat);for(const xx of [-.85,.85]){const leg=new THREE.Mesh(new THREE.BoxGeometry(.2,.75,.2),mats.trim);leg.position.set(xx,.37,0);g.add(leg)}g.position.set(x,0,z);g.rotation.y=rot;scene.add(g)}
function desk(x,z){box(x,.72,z,1.7,.18,1,mats.wood);box(x,.35,z,.16,.7,.16,mats.trim);box(x,.35,z,.16,.7,.16,mats.trim)}
const ground=new THREE.Mesh(new THREE.PlaneGeometry(170,170),mats.grassTop);ground.rotation.x=-Math.PI/2;ground.position.y=-.06;ground.receiveShadow=true;scene.add(ground);
box(0,.01,0,23,.08,43,mats.sand,false,false);box(0,.0,-22,51,.18,33,mats.white,false,false);
box(-15,4,-5.5,22,8,1,mats.wall);box(15,4,-5.5,22,8,1,mats.wall);box(0,4,-38.5,52,8,1,mats.wall);box(-25.5,4,-22,1,8,34,mats.wall);box(25.5,4,-22,1,8,34,mats.wall);
box(0,8.15,-22,52,.35,1.4,mats.roof,false,false);box(-25.5,8.15,-22,1.4,.35,34,mats.roof,false,false);box(25.5,8.15,-22,1.4,.35,34,mats.roof,false,false);box(0,6.2,-4.5,8,.35,4,mats.roof,false,false);
for(const side of [-1,1]){const x=side*5.2;for(const zc of [-10.5,-18.5,-26.5,-34.5]){box(x,4,zc-3.1,.55,8,1.6,mats.wall);box(x,4,zc+3.1,.55,8,1.6,mats.wall)}}
for(const z of [-14.5,-22.5,-30.5]){box(-15.3,4,z,20.4,8,.55,mats.wall);box(15.3,4,z,20.4,8,.55,mats.wall)}
for(let z=-34;z<=-9;z+=5){box(-25,4,z,.12,2.4,2.8,mats.glass,false,false);box(25,4,z,.12,2.4,2.8,mats.glass,false,false)}for(let x=-21;x<=21;x+=6)box(x,4,-38,2.8,2.4,.12,mats.glass,false,false);
box(-2.2,2,-5.1,.25,4,.35,mats.trim,false,false);box(2.2,2,-5.1,.25,4,.35,mats.trim,false,false);label('مدرسه VESAWORLD',0,7.2,-5,11);
const roomNames=[['کلاس ریاضی',-15,-10.7],['آزمایشگاه علوم',-15,-18.7],['کتابخانه',-15,-26.7],['کارگاه هنر',-15,-34.7],['کلاس زبان',15,-10.7],['آزمایشگاه رایانه',15,-18.7],['سالن مطالعه',15,-26.7],['بوفه مدرسه',15,-34.7]];
for(const [t,x,z] of roomNames)label(t,x,6.4,z,5.5);for(const z of [-10.5,-18.5,-26.5,-34.5])for(const x of [-20,-15,-10,10,15,20])desk(x,z-1.6);
for(const x of [-15,15]){box(x,1.8,-8.2,4.2,1.7,.25,mats.green,false,false);box(x,1,-12.7,3.2,.25,1.3,mats.trim,false,false)}
box(0,.02,16,7,.1,37,mats.sand,false,false);for(const x of [-18,-12,12,18]){tree(x,7);tree(x,27)}bench(-7,8,.15);bench(7,8,-.15);bench(-7,22,.15);bench(7,22,-.15);
box(0,.04,39,28,.12,17,mats.wood,false,false);box(0,.12,39,24,.08,13,mats.green,false,false);box(0,.2,32.5,24,.1,.18,mats.white,false,false);box(0,.2,45.5,24,.1,.18,mats.white,false,false);box(-12,.2,39,.18,.1,13,mats.white,false,false);box(12,.2,39,.18,.1,13,mats.white,false,false);label('حیاط مدرسه',0,4,2,7);
// Extra school details: flag, lanterns and a small fountain.
box(0,2.4,29,.18,4.8,.18,mats.trim,false,false);box(1.0,3.7,29,1.9,1.05,.08,mats.roof,false,false);box(0,.3,13,2.2,.5,2.2,mats.stone,false,false);box(0,.72,13,1.25,.25,1.25,mats.glass,false,false);
for(const x of [-10,10])for(const z of [1,28]){box(x,2.3,z,.25,4.6,.25,mats.trim,false,false);box(x,4.8,z,.8,.55,.8,mats.gold,false,false)}

// Character builder with a selectable shirt skin and a simple pixel face.
function makeAvatar(color,name){const g=new THREE.Group();const skin=new THREE.MeshStandardMaterial({color:0xd9aa83}),shirt=new THREE.MeshStandardMaterial({color}),pants=new THREE.MeshStandardMaterial({color:0x273c59}),hair=new THREE.MeshStandardMaterial({color:0x493326}),eye=new THREE.MeshBasicMaterial({color:0x171717});
 function limb(w,h,d,mat,x,y,z){const m=new THREE.Mesh(new THREE.BoxGeometry(w,h,d),mat);m.position.set(x,y,z);m.castShadow=true;g.add(m);return m}
 limb(.62,.72,.34,shirt,0,1.12,0);limb(.66,.66,.66,skin,0,1.85,0);limb(.68,.16,.68,hair,0,2.23,0);
 limb(.09,.08,.035,eye,-.16,1.91,-.34);limb(.09,.08,.035,eye,.16,1.91,-.34);
 const armL=limb(.25,.72,.27,shirt,-.46,1.12,0),armR=limb(.25,.72,.27,shirt,.46,1.12,0),legL=limb(.27,.75,.29,pants,-.18,.38,0),legR=limb(.27,.75,.29,pants,.18,.38,0);
 const cv=document.createElement('canvas');cv.width=256;cv.height=64;const cx=cv.getContext('2d');cx.fillStyle='#102027';cx.fillRect(0,0,256,64);cx.fillStyle='white';cx.font='bold 30px Tahoma';cx.textAlign='center';cx.fillText(name,128,42);const tag=new THREE.Sprite(new THREE.SpriteMaterial({map:new THREE.CanvasTexture(cv),transparent:true}));tag.position.y=2.65;tag.scale.set(2.5,.62,1);g.add(tag);return{group:g,armL,armR,legL,legR};}
const remote=new Map(),voicePeers=new Map();let playerId=null,ws=null,joined=false,locked=false;
const pos=new THREE.Vector3(0,0,8),velocity=new THREE.Vector3();let yaw=0,pitch=0,onGround=true,walkPhase=0,stepClock=0;
const keys=Object.create(null),touchKeys=Object.create(null);let selectedBlock='grass';
const hands=new THREE.Group();camera.add(hands);scene.add(camera);let armMat=new THREE.MeshStandardMaterial({color:SKIN_COLORS[selectedSkin]});
const handL=new THREE.Mesh(new THREE.BoxGeometry(.18,.48,.2),armMat),handR=new THREE.Mesh(new THREE.BoxGeometry(.18,.48,.2),armMat);handL.position.set(-.37,-.43,-.68);handR.position.set(.37,-.43,-.68);hands.add(handL,handR);
function setLocalSkin(id){selectedSkin=id;armMat.color.setHex(SKIN_COLORS[id]);document.querySelectorAll('.skin').forEach(b=>b.classList.toggle('selected',b.dataset.skin===id))}
document.querySelectorAll('.skin').forEach(b=>b.addEventListener('click',()=>setLocalSkin(b.dataset.skin)));
function toast(t){$('toast').textContent=t;$('toast').style.opacity=1;clearTimeout(toast.timer);toast.timer=setTimeout(()=>$('toast').style.opacity=0,2100)}
function addSystem(t){const e=document.createElement('div');e.className='message system';e.textContent=t;$('messages').appendChild(e);trimChat()}
function trimChat(){$('messages').scrollTop=$('messages').scrollHeight;while($('messages').children.length>65)$('messages').firstChild.remove()}
function addChat(name,text){const line=document.createElement('div');line.className='message';const who=document.createElement('div');who.className='who';who.textContent=name;const body=document.createElement('div');body.textContent=text;line.append(who,body);$('messages').appendChild(line);trimChat()}
function isTyping(){return document.activeElement===$('chatInput')||document.activeElement===$('playerName')}
function held(code){return !!(keys[code]||touchKeys[code])}
function blocked(x,y,z,height=1.78){const r=.31;for(const b of solids){if(x+r>b.minX&&x-r<b.maxX&&y+height>b.minY&&y<b.maxY&&z+r>b.minZ&&z-r<b.maxZ)return true}return false}
function blockKey(x,y,z){return `${x},${y},${z}`}
function addCustomBlock(b){const k=blockKey(b.x,b.y,b.z);if(customMeshes.has(k))return;const m=new THREE.Mesh(new THREE.BoxGeometry(1,1,1),mats[b.kind]||mats.grass);m.position.set(b.x+.5,b.y+.5,b.z+.5);m.castShadow=true;m.receiveShadow=true;m.userData.voxel={x:b.x,y:b.y,z:b.z};scene.add(m);customMeshes.set(k,m);rayObjects.push(m);solids.push({minX:b.x,maxX:b.x+1,minY:b.y,maxY:b.y+1,minZ:b.z,maxZ:b.z+1,voxel:k})}
function removeCustomBlock(x,y,z){const k=blockKey(x,y,z),m=customMeshes.get(k);if(!m)return;scene.remove(m);customMeshes.delete(k);const i=rayObjects.indexOf(m);if(i>=0)rayObjects.splice(i,1);const j=solids.findIndex(s=>s.voxel===k);if(j>=0)solids.splice(j,1)}
function isInsidePlayer(x,y,z){return x+.5>pos.x-.4&&x<pos.x+.4&&y+1>pos.y&&y<pos.y+1.8&&z+.5>pos.z-.4&&z<pos.z+.4}
const raycaster=new THREE.Raycaster();raycaster.far=6;
function interact(place){if(!joined)return;raycaster.setFromCamera(new THREE.Vector2(0,0),camera);const hits=raycaster.intersectObjects(rayObjects,false);if(!hits.length)return;const hit=hits[0],v=hit.object.userData.voxel;if(place){const n=hit.face.normal,x=Math.floor(hit.point.x+n.x*.51),y=Math.floor(hit.point.y+n.y*.51),z=Math.floor(hit.point.z+n.z*.51);if(y<0||y>128||Math.abs(x)>1000||Math.abs(z)>1000||isInsidePlayer(x,y,z))return;const b={x,y,z,kind:selectedBlock};addCustomBlock(b);ws?.send(JSON.stringify({type:'block_place',block:b}))}else if(v){removeCustomBlock(v.x,v.y,v.z);ws?.send(JSON.stringify({type:'block_remove',x:v.x,y:v.y,z:v.z}))}}
function setSelectedSlot(slot){const el=document.querySelector(`.slot:nth-child(${slot})`);if(!el)return;document.querySelectorAll('.slot').forEach(s=>s.classList.remove('selected'));el.classList.add('selected');selectedBlock=el.dataset.kind}
document.querySelectorAll('.slot').forEach((el,i)=>el.addEventListener('click',()=>setSelectedSlot(i+1)));

// A small WebAudio sound system makes original footsteps; no external sound assets are required.
let audioCtx=null,soundEnabled=true,noiseBuffer=null;
function setupAudio(){if(!audioCtx){const Ctx=window.AudioContext||window.webkitAudioContext;if(!Ctx)return null;audioCtx=new Ctx();const length=Math.floor(audioCtx.sampleRate*.12);noiseBuffer=audioCtx.createBuffer(1,length,audioCtx.sampleRate);const data=noiseBuffer.getChannelData(0);for(let i=0;i<length;i++)data[i]=(Math.random()*2-1)*(1-i/length)}if(audioCtx.state==='suspended')audioCtx.resume().catch(()=>{});return audioCtx}
function playFootstep(worldPosition=null,sprint=false){if(!soundEnabled)return;const ctx=setupAudio();if(!ctx)return;const now=ctx.currentTime,amp=sprint ? 0.11 : 0.075;
 const gain=ctx.createGain();gain.gain.setValueAtTime(amp,now);gain.gain.exponentialRampToValueAtTime(.001,now+.11);
 let destination=ctx.destination;if(worldPosition){const p=ctx.createPanner();p.panningModel='HRTF';p.distanceModel='inverse';p.refDistance=2;p.maxDistance=28;p.rolloffFactor=1.25;p.positionX.setValueAtTime(worldPosition.x,now);p.positionY.setValueAtTime(.25,now);p.positionZ.setValueAtTime(worldPosition.z,now);gain.connect(p);p.connect(ctx.destination);destination=gain}else gain.connect(destination);
 const src=ctx.createBufferSource();src.buffer=noiseBuffer;const filter=ctx.createBiquadFilter();filter.type='lowpass';filter.frequency.value=500+(Math.random()*180);src.connect(filter);filter.connect(gain);src.start(now);src.stop(now+.12);
 const osc=ctx.createOscillator(),og=ctx.createGain();osc.type='sine';osc.frequency.setValueAtTime(105,now);osc.frequency.exponentialRampToValueAtTime(55,now+.07);og.gain.setValueAtTime(amp*.65,now);og.gain.exponentialRampToValueAtTime(.001,now+.085);osc.connect(og);if(worldPosition){const p2=ctx.createPanner();p2.positionX.value=worldPosition.x;p2.positionY.value=.2;p2.positionZ.value=worldPosition.z;og.connect(p2);p2.connect(ctx.destination)}else og.connect(ctx.destination);osc.start(now);osc.stop(now+.09)}
$('sound').onclick=()=>{soundEnabled=!soundEnabled;if(soundEnabled){setupAudio();$('sound').textContent='🔊 صدای بازی';$('sound').classList.add('on')}else{$('sound').textContent='🔇 صدای بازی';$('sound').classList.remove('on')}};

// Voice chat: WebRTC peer connections with perfect-negotiation glare handling and queued ICE.
let localStream=null,micEnabled=false,iceServers=[{urls:'stun:stun.l.google.com:19302'},{urls:'stun:stun.cloudflare.com:3478'}];
fetch('/api/config').then(r=>r.json()).then(c=>{if(Array.isArray(c.iceServers))iceServers=c.iceServers}).catch(()=>{});
function sendSignal(to,signal){if(ws?.readyState===WebSocket.OPEN)ws.send(JSON.stringify({type:'signal',to,signal}))}
function closeVoicePeer(id){const p=voicePeers.get(id);if(p){p.pc.close();voicePeers.delete(id)}const a=document.getElementById('voice-'+id);if(a)a.remove()}
function ensureVoicePeer(id){if(id===playerId)return null;let item=voicePeers.get(id);if(item){if(localStream&&item.sender){const track=localStream.getAudioTracks()[0];if(track)item.sender.replaceTrack(track).catch(()=>{})}return item;}
 const pc=new RTCPeerConnection({iceServers});item={pc,polite:String(playerId)>String(id),makingOffer:false,ignoreOffer:false,settingRemoteAnswer:false,pendingCandidates:[],remoteStream:new MediaStream(),lastStep:0};voicePeers.set(id,item);
 const transceiver=pc.addTransceiver('audio',{direction:'sendrecv'});item.sender=transceiver.sender;if(localStream){const track=localStream.getAudioTracks()[0];if(track)item.sender.replaceTrack(track).catch(()=>{})}
 pc.onicecandidate=e=>{if(e.candidate)sendSignal(id,{candidate:e.candidate})};
 pc.ontrack=e=>{const audioId='voice-'+id;let el=$(audioId);if(!el){el=document.createElement('audio');el.id=audioId;el.autoplay=true;el.playsInline=true;el.volume=.9;document.body.appendChild(el)}el.srcObject=e.streams[0]||item.remoteStream;el.play().catch(()=>toast('برای شنیدن صدا یک بار روی صفحه لمس کن'))};
 pc.onnegotiationneeded=async()=>{try{item.makingOffer=true;await pc.setLocalDescription();sendSignal(id,{description:pc.localDescription})}catch(err){console.warn('negotiation',err)}finally{item.makingOffer=false}};
 pc.onconnectionstatechange=()=>{if(pc.connectionState==='failed')toast('شبکه نتوانست صدای یکی از بازیکنان را وصل کند؛ TURN می‌تواند کمک کند')};
 return item;
}
async function handleSignal(from,signal){try{const item=ensureVoicePeer(from);if(!item)return;const pc=item.pc;
 if(signal?.description){const desc=signal.description;const readyForOffer=!item.makingOffer&&(pc.signalingState==='stable'||item.settingRemoteAnswer);const offerCollision=desc.type==='offer'&&!readyForOffer;item.ignoreOffer=!item.polite&&offerCollision;if(item.ignoreOffer)return;item.settingRemoteAnswer=desc.type==='answer';if(offerCollision)await pc.setLocalDescription({type:'rollback'});await pc.setRemoteDescription(desc);item.settingRemoteAnswer=false;for(const c of item.pendingCandidates.splice(0)){try{await pc.addIceCandidate(c)}catch(e){if(!item.ignoreOffer)console.warn(e)}}if(desc.type==='offer'){await pc.setLocalDescription();sendSignal(from,{description:pc.localDescription})}}
 else if(signal?.candidate){if(pc.remoteDescription)await pc.addIceCandidate(signal.candidate);else item.pendingCandidates.push(signal.candidate)}
 }catch(err){console.warn('voice signal',err)}}
function updateVoiceButton(){ $('voice').textContent=micEnabled?'🎙 میکروفون روشن':'🔇 میکروفون خاموش';$('voice').classList.toggle('on',micEnabled);$('voice').classList.toggle('muted',!micEnabled)}
$('voice').onclick=async()=>{try{if(!navigator.mediaDevices?.getUserMedia){toast('برای میکروفون، سایت باید با HTTPS باز شود');return}if(!localStream){localStream=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true,autoGainControl:true,channelCount:1},video:false});for(const id of remote.keys())ensureVoicePeer(id)}micEnabled=!micEnabled;for(const t of localStream.getAudioTracks())t.enabled=micEnabled;for(const id of remote.keys()){const item=ensureVoicePeer(id);if(item&&item.pc.signalingState==='stable'&&item.pc.connectionState==='new'){} }
 if(ws?.readyState===WebSocket.OPEN)ws.send(JSON.stringify({type:'voice_state',enabled:micEnabled}));updateVoiceButton();toast(micEnabled?'میکروفون روشن شد؛ برای قطع صدا دوباره بزن':'میکروفون خاموش شد')
 }catch(err){toast(err.name==='NotAllowedError'?'اجازه‌ی میکروفون را در مرورگر فعال کن':'میکروفون در دسترس نیست');console.warn(err)}};

function addRemote(p){if(remote.has(p.id))return;const a=makeAvatar(p.color||SKIN_COLORS[p.skin]||SKIN_COLORS.ocean,p.name||'دانش‌آموز');scene.add(a.group);a.group.position.set(p.x||0,p.y||0,p.z||0);remote.set(p.id,{...a,target:{x:p.x||0,y:p.y||0,z:p.z||0,yaw:p.yaw||0,walk:false},skin:p.skin||'ocean',lastStep:0,voice:!!p.voice})}
function removeRemote(id){const a=remote.get(id);if(a){scene.remove(a.group);remote.delete(id)}closeVoicePeer(id)}
function connect(name,skin){const scheme=location.protocol==='https:'?'wss':'ws';ws=new WebSocket(`${scheme}://${location.host}/ws?name=${encodeURIComponent(name)}&skin=${encodeURIComponent(skin)}`);
 ws.onopen=()=>{$('status').textContent='● متصل به جهان مدرسه';addSystem('به مدرسه خوش آمدی، '+name)};
 ws.onmessage=e=>{let m;try{m=JSON.parse(e.data)}catch{return}
  if(m.type==='welcome'){playerId=m.id;for(const p of m.players||[]){addRemote(p);if(p.voice)ensureVoicePeer(p.id)}for(const b of m.blocks||[])addCustomBlock(b);$('online').textContent='آنلاین: '+(m.players.length+1)}
  else if(m.type==='player_joined'){addRemote(m.player);$('online').textContent='آنلاین: '+(remote.size+1);addSystem(m.player.name+' وارد مدرسه شد')}
  else if(m.type==='voice_state'){const a=remote.get(m.id);if(a){a.voice=!!m.enabled;if(a.voice)ensureVoicePeer(m.id)}}
  else if(m.type==='signal')handleSignal(m.from,m.signal);
  else if(m.type==='player_left'){const n=remote.get(m.id)?.group;removeRemote(m.id);$('online').textContent='آنلاین: '+(remote.size+1);addSystem('یک بازیکن از مدرسه خارج شد')}
  else if(m.type==='state'){const a=remote.get(m.id);if(a)a.target={x:m.x,y:m.y,z:m.z,yaw:m.yaw,walk:m.walk}}
  else if(m.type==='block_place')addCustomBlock(m.block);
  else if(m.type==='block_remove')removeCustomBlock(m.x,m.y,m.z);
  else if(m.type==='chat')addChat(m.name,m.text);
 };
 ws.onclose=()=>{$('status').textContent='ارتباط قطع شد؛ برای اتصال دوباره صفحه را تازه‌سازی کن'};ws.onerror=()=>toast('خطا در اتصال آنلاین');
}

$('enter').onclick=()=>{if(joined)return;joined=true;playerName=$('playerName').value.trim().slice(0,18)||'دانش‌آموز';setupAudio();$('overlay').style.display='none';connect(playerName,selectedSkin);if(!isTouch)renderer.domElement.requestPointerLock?.();};
renderer.domElement.addEventListener('click',()=>{if(joined&&!isTouch&&!locked&&!isTyping())renderer.domElement.requestPointerLock?.()});
document.addEventListener('pointerlockchange',()=>{locked=document.pointerLockElement===renderer.domElement;$('crosshair').style.display=locked?'block':'none'});
document.addEventListener('mousemove',e=>{if(!locked)return;yaw-=e.movementX*.00235;pitch-=e.movementY*.00225;pitch=Math.max(-1.48,Math.min(1.48,pitch))});
let lookPointer=null,lastTouchX=0,lastTouchY=0;
renderer.domElement.addEventListener('pointerdown',e=>{if(!isTouch||!joined)return;lookPointer=e.pointerId;lastTouchX=e.clientX;lastTouchY=e.clientY;renderer.domElement.setPointerCapture?.(e.pointerId)});
renderer.domElement.addEventListener('pointermove',e=>{if(!isTouch||lookPointer!==e.pointerId)return;const dx=e.clientX-lastTouchX,dy=e.clientY-lastTouchY;lastTouchX=e.clientX;lastTouchY=e.clientY;yaw-=dx*.006;pitch-=dy*.005;pitch=Math.max(-1.48,Math.min(1.48,pitch))});
function endLook(e){if(lookPointer===e.pointerId)lookPointer=null}renderer.domElement.addEventListener('pointerup',endLook);renderer.domElement.addEventListener('pointercancel',endLook);
document.addEventListener('keydown',e=>{if(isTyping())return;keys[e.code]=true;if(['Space','ArrowUp','ArrowDown','ArrowLeft','ArrowRight'].includes(e.code))e.preventDefault();if(e.code.startsWith('Digit')){const n=Number(e.code.slice(5));if(n>=1&&n<=6)setSelectedSlot(n)}if(e.code==='KeyT'&&joined){$('chatPanel').classList.remove('closed');$('chatInput').focus();e.preventDefault()}if(e.code==='Escape'&&document.activeElement!==$('chatInput')){$('chatPanel').classList.add('closed')}});
document.addEventListener('keyup',e=>{keys[e.code]=false});window.addEventListener('blur',()=>{for(const k of Object.keys(keys))keys[k]=false;for(const k of Object.keys(touchKeys))touchKeys[k]=false});document.addEventListener('visibilitychange',()=>{if(document.hidden){for(const k of Object.keys(keys))keys[k]=false;for(const k of Object.keys(touchKeys))touchKeys[k]=false}});
document.addEventListener('mousedown',e=>{if(!joined||isTouch||isTyping())return;if(e.button===0)interact(false);if(e.button===2)interact(true)});document.addEventListener('contextmenu',e=>e.preventDefault());
document.querySelectorAll('[data-key]').forEach(btn=>{const code=btn.dataset.key;const down=e=>{e.preventDefault();touchKeys[code]=true;btn.classList.add('pressed');setupAudio()};const up=e=>{e.preventDefault();touchKeys[code]=false;btn.classList.remove('pressed')};btn.addEventListener('pointerdown',down);btn.addEventListener('pointerup',up);btn.addEventListener('pointercancel',up);btn.addEventListener('pointerleave',up)});
document.querySelectorAll('[data-action]').forEach(btn=>btn.addEventListener('pointerdown',e=>{e.preventDefault();setupAudio();if(btn.dataset.action==='break')interact(false);if(btn.dataset.action==='place')interact(true)}));
$('chatToggle').onclick=()=>{$('chatPanel').classList.toggle('closed');if(!$('chatPanel').classList.contains('closed'))$('chatInput').focus()};
$('sendChat').onclick=sendChat;$('chatInput').addEventListener('keydown',e=>{if(e.key==='Enter'){sendChat();e.preventDefault()}if(e.key==='Escape'){$('chatPanel').classList.add('closed');$('chatInput').blur()}});
function sendChat(){const text=$('chatInput').value.trim().slice(0,200);if(!text||!ws||ws.readyState!==WebSocket.OPEN)return;ws.send(JSON.stringify({type:'chat',text}));$('chatInput').value='';if(!isTouch){$('chatInput').blur();renderer.domElement.requestPointerLock?.()}}

let prev=performance.now(),lastStateSend=0;function animate(now){requestAnimationFrame(animate);const dt=Math.min((now-prev)/1000,.05);prev=now;
 if(joined){const fwd=new THREE.Vector3(-Math.sin(yaw),0,-Math.cos(yaw));const right=new THREE.Vector3(Math.cos(yaw),0,-Math.sin(yaw));let dx=0,dz=0;
  if(held('KeyW')||held('ArrowUp')){dx+=fwd.x;dz+=fwd.z}if(held('KeyS')||held('ArrowDown')){dx-=fwd.x;dz-=fwd.z}if(held('KeyD')||held('ArrowRight')){dx+=right.x;dz+=right.z}if(held('KeyA')||held('ArrowLeft')){dx-=right.x;dz-=right.z}
  const moving=Math.hypot(dx,dz)>.001;if(moving){const len=Math.hypot(dx,dz);dx/=len;dz/=len}
  const crouch=held('ControlLeft')||held('ControlRight')||held('KeyC'),sprint=held('ShiftLeft')||held('ShiftRight');const speed=crouch?1.85:sprint?7.2:4.45;const targetX=dx*speed,targetZ=dz*speed;const accel=onGround?24:8;const blend=Math.min(1,accel*dt);
  velocity.x+=(targetX-velocity.x)*blend;velocity.z+=(targetZ-velocity.z)*blend;if(!moving){const drag=Math.exp(-11*dt);velocity.x*=drag;velocity.z*=drag}
  const nx=pos.x+velocity.x*dt;if(!blocked(nx,pos.y,pos.z,crouch?1.25:1.78))pos.x=nx;else velocity.x=0;const nz=pos.z+velocity.z*dt;if(!blocked(pos.x,pos.y,nz,crouch?1.25:1.78))pos.z=nz;else velocity.z=0;
  if(onGround&&held('Space')){velocity.y=8.1;onGround=false}velocity.y-=22*dt;const ny=pos.y+velocity.y*dt;if(ny<=0){pos.y=0;velocity.y=0;onGround=true}else if(!blocked(pos.x,ny,pos.z,crouch?1.25:1.78)){pos.y=ny}else{velocity.y=0;onGround=true}
  if(pos.y< -15){pos.set(0,0,8);velocity.set(0,0,0);toast('به حیاط برگشتی')}
  if(moving&&onGround){walkPhase+=dt*(sprint?14:crouch?6:9);stepClock-=dt;if(stepClock<=0){playFootstep(null,sprint);stepClock=sprint ? 0.29 : (crouch ? 0.62 : 0.43)}}else{stepClock=0}
  const bob=moving&&onGround?Math.sin(walkPhase*2)*.045:0,camHeight=crouch?1.23:1.62;
  camera.position.set(pos.x,pos.y+camHeight+bob,pos.z);camera.rotation.set(pitch,yaw,0,'YXZ');hands.position.y=-Math.abs(bob)*2;hands.rotation.z=moving?Math.sin(walkPhase)*.055:0;hands.rotation.x=held('Space')?-.12:0;
  if(audioCtx){const l=audioCtx.listener;l.positionX?.setTargetAtTime(pos.x,audioCtx.currentTime,.05);l.positionY?.setTargetAtTime(pos.y+camHeight,audioCtx.currentTime,.05);l.positionZ?.setTargetAtTime(pos.z,audioCtx.currentTime,.05);l.forwardX?.setTargetAtTime(-Math.sin(yaw),audioCtx.currentTime,.05);l.forwardY?.setTargetAtTime(Math.sin(pitch),audioCtx.currentTime,.05);l.forwardZ?.setTargetAtTime(-Math.cos(yaw),audioCtx.currentTime,.05)}
  const t=performance.now();if(t-lastStateSend>75&&ws?.readyState===WebSocket.OPEN){ws.send(JSON.stringify({type:'state',x:pos.x,y:pos.y,z:pos.z,yaw,walk:moving}));lastStateSend=t}
 }
 for(const a of remote.values()){const q=a.target;a.group.position.x+=(q.x-a.group.position.x)*Math.min(1,dt*13);a.group.position.y+=(q.y-a.group.position.y)*Math.min(1,dt*13);a.group.position.z+=(q.z-a.group.position.z)*Math.min(1,dt*13);a.group.rotation.y=q.yaw;const swing=q.walk?Math.sin(now*.012)*.68:0;a.legL.rotation.x=swing;a.legR.rotation.x=-swing;a.armL.rotation.x=-swing*.72;a.armR.rotation.x=swing*.72;if(q.walk&&soundEnabled&&now-a.lastStep>490){playFootstep(a.group.position,false);a.lastStep=now}}
 renderer.render(scene,camera)}requestAnimationFrame(animate);
addEventListener('resize',()=>{camera.aspect=innerWidth/innerHeight;camera.updateProjectionMatrix();renderer.setSize(innerWidth,innerHeight);renderer.setPixelRatio(Math.min(devicePixelRatio,isTouch?1.35:1.75))});
</script></body></html>'''


@app.get("/", response_class=HTMLResponse)
async def index():
    return HTMLResponse(PAGE)


@app.websocket("/ws")
async def game_socket(ws: WebSocket, name: str = "دانش‌آموز", skin: str = "ocean"):
    await ws.accept()
    pid = uuid.uuid4().hex[:12]
    skin = skin if skin in SKINS else "ocean"
    player = {
        "id": pid, "name": clean_text(name, 18) or "دانش‌آموز",
        "skin": skin, "color": SKINS[skin], "x": 0.0, "y": 0.0,
        "z": 8.0, "yaw": 0.0, "walk": False, "voice": False,
    }
    async with room_lock:
        existing = list(players.values())
        players[pid] = player
        sockets[pid] = ws
    async with db_lock:
        rows = db.execute("SELECT x,y,z,kind FROM world_blocks ORDER BY y,x,z LIMIT 30000").fetchall()
    blocks = [{"x": r[0], "y": r[1], "z": r[2], "kind": r[3]} for r in rows]
    await ws.send_json({"type": "welcome", "id": pid, "players": existing, "blocks": blocks})
    await broadcast({"type": "player_joined", "player": player}, exclude=pid)
    last_chat = 0.0
    last_block = 0.0
    try:
        while True:
            data = await ws.receive_json()
            if not isinstance(data, dict):
                continue
            kind = data.get("type")
            if kind == "state":
                try:
                    x, y, z = float(data.get("x", 0)), float(data.get("y", 0)), float(data.get("z", 0))
                    yaw = float(data.get("yaw", 0))
                except (TypeError, ValueError):
                    continue
                if not all(map(lambda n: abs(n) < 1500, (x, y, z, yaw))):
                    continue
                player.update({"x": x, "y": max(0.0, min(y, 100.0)), "z": z, "yaw": yaw, "walk": bool(data.get("walk"))})
                await broadcast({"type": "state", "id": pid, "x": x, "y": player["y"], "z": z, "yaw": yaw, "walk": player["walk"]}, exclude=pid)
            elif kind == "voice_state":
                player["voice"] = bool(data.get("enabled"))
                await broadcast({"type": "voice_state", "id": pid, "enabled": player["voice"]}, exclude=pid)
            elif kind == "signal":
                target = str(data.get("to", ""))[:24]
                signal = data.get("signal")
                if target in sockets and isinstance(signal, dict):
                    # Signaling payloads are kept small to avoid arbitrary large messages.
                    if len(json.dumps(signal, separators=(",", ":"))) < 24000:
                        try:
                            await sockets[target].send_json({"type": "signal", "from": pid, "signal": signal})
                        except Exception:
                            pass
            elif kind == "chat":
                now = time.monotonic()
                if now - last_chat < 0.65:
                    continue
                last_chat = now
                text = clean_text(data.get("text"), 200)
                if text:
                    await broadcast({"type": "chat", "id": pid, "name": player["name"], "text": text})
            elif kind == "block_place":
                now = time.monotonic()
                if now - last_block < 0.08:
                    continue
                last_block = now
                b = data.get("block") or {}
                x = safe_int(b.get("x"), -1000, 1000)
                y = safe_int(b.get("y"), 0, 128)
                z = safe_int(b.get("z"), -1000, 1000)
                block_kind = b.get("kind")
                if None in (x, y, z) or block_kind not in BLOCK_KINDS:
                    continue
                block = {"x": x, "y": y, "z": z, "kind": block_kind}
                async with db_lock:
                    db.execute("INSERT OR REPLACE INTO world_blocks(x,y,z,kind) VALUES(?,?,?,?)", (x, y, z, block_kind))
                    db.commit()
                await broadcast({"type": "block_place", "block": block}, exclude=pid)
            elif kind == "block_remove":
                x = safe_int(data.get("x"), -1000, 1000)
                y = safe_int(data.get("y"), 0, 128)
                z = safe_int(data.get("z"), -1000, 1000)
                if None in (x, y, z):
                    continue
                async with db_lock:
                    db.execute("DELETE FROM world_blocks WHERE x=? AND y=? AND z=?", (x, y, z))
                    db.commit()
                await broadcast({"type": "block_remove", "x": x, "y": y, "z": z}, exclude=pid)
    except WebSocketDisconnect:
        pass
    except Exception as exc:
        print(f"WebSocket {pid} ended: {type(exc).__name__}: {exc}")
    finally:
        async with room_lock:
            sockets.pop(pid, None)
            players.pop(pid, None)
        await broadcast({"type": "player_left", "id": pid})
