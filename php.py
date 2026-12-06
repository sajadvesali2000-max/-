import asyncio
import json
import os
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Dict, Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, JSONResponse

APP_NAME = "VESAWORLD"
DB_PATH = os.getenv("WORLD_DB", "vesaworld.sqlite3")

app = FastAPI(title=APP_NAME)

# SQLite is built into Python; edits to the shared voxel world survive restarts.
db = sqlite3.connect(DB_PATH, check_same_thread=False)
db.execute("PRAGMA journal_mode=WAL")
db.execute("""
CREATE TABLE IF NOT EXISTS world_blocks (
    x INTEGER NOT NULL,
    y INTEGER NOT NULL,
    z INTEGER NOT NULL,
    kind TEXT NOT NULL,
    PRIMARY KEY (x, y, z)
)
""")
db.commit()
db_lock = asyncio.Lock()

players: Dict[str, Dict[str, Any]] = {}
sockets: Dict[str, WebSocket] = {}
room_lock = asyncio.Lock()

BLOCK_KINDS = {"grass", "stone", "wood", "brick", "glass"}

async def broadcast(payload: dict, exclude: str | None = None):
    async with room_lock:
        targets = [(pid, ws) for pid, ws in sockets.items() if pid != exclude]
    if not targets:
        return
    results = await asyncio.gather(
        *(ws.send_json(payload) for _, ws in targets),
        return_exceptions=True
    )
    # Dead sockets are cleaned by their own disconnect handler.


def clean_name(value: Any) -> str:
    name = str(value or "دانش‌آموز")
    name = " ".join(name.replace("<", "").replace(">", "").split())
    return name[:18] or "دانش‌آموز"


def safe_int(value: Any, low: int, high: int):
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if low <= number <= high else None


@app.get("/health")
async def health():
    return {"status": "ok", "game": APP_NAME, "online": len(players)}


@app.get("/api/world")
async def world_info():
    async with db_lock:
        count = db.execute("SELECT COUNT(*) FROM world_blocks").fetchone()[0]
    return {"name": APP_NAME, "online": len(players), "saved_blocks": count}


PAGE = r'''<!doctype html>
<html lang="fa" dir="rtl">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no">
<title>VESAWORLD | مدرسه مجازی</title>
<style>
:root{--gold:#e5c27b;--panel:rgba(14,22,25,.92);--line:rgba(255,255,255,.16)}
*{box-sizing:border-box}html,body{margin:0;width:100%;height:100%;overflow:hidden;background:#9bc9df;color:#fff;font-family:Tahoma,Arial,sans-serif}
canvas{display:block;width:100%;height:100%;outline:none}#hud{position:fixed;inset:0;pointer-events:none}
#top{position:absolute;top:14px;left:14px;right:14px;display:flex;justify-content:space-between;align-items:flex-start;gap:12px}
.pill{background:var(--panel);border:1px solid var(--line);border-radius:13px;padding:9px 13px;backdrop-filter:blur(8px);font-size:12px;box-shadow:0 5px 25px #0002}
#brand{font-weight:bold;color:var(--gold);font-size:15px;letter-spacing:1px}#status{color:#d8e6e9;margin-top:4px}
#voice{pointer-events:auto;background:#173c36;color:#eaffef;border:1px solid #78b49a;border-radius:12px;padding:9px 12px;font-size:12px;cursor:pointer}#voice.active{background:#7a342b;border-color:#e4a18f}
#cross{position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);font-size:25px;color:#fff;text-shadow:0 1px 5px #000}
#bottom{position:absolute;bottom:15px;left:50%;transform:translateX(-50%);display:flex;gap:7px;pointer-events:auto}
.slot{width:48px;height:48px;border-radius:9px;border:2px solid #ffffff55;background:#152125d9;display:grid;place-items:center;font-size:23px;position:relative}
.slot small{position:absolute;top:1px;left:4px;font-size:10px;color:#ddd}.slot.selected{border-color:var(--gold);box-shadow:0 0 0 2px #e5c27b44}
#help{position:absolute;bottom:16px;right:15px;max-width:230px;line-height:1.9;color:#eff8f8;font-size:11px}
#chat{position:absolute;left:14px;bottom:15px;width:min(310px,42vw);pointer-events:auto}
#messages{max-height:150px;overflow:hidden;font-size:12px;text-shadow:0 2px 3px #000;background:linear-gradient(transparent,#0006);padding:4px 8px}
#chatrow{display:flex;gap:5px;margin-top:5px}#chatInput{min-width:0;flex:1;background:#101b20e8;color:white;border:1px solid var(--line);border-radius:9px;padding:9px;outline:none}
#send{background:#d6b46d;color:#231b0b;border:0;border-radius:9px;padding:0 12px;font-weight:bold}
#overlay{position:fixed;inset:0;display:grid;place-items:center;background:linear-gradient(135deg,#10252cdd,#18232bed);z-index:5;padding:20px}
#panel{width:min(440px,100%);background:#101b20;border:1px solid #d6b46d66;border-radius:22px;padding:25px;box-shadow:0 25px 90px #0008;text-align:center}
#panel h1{margin:0 0 8px;color:var(--gold);font-size:32px;letter-spacing:2px}#panel p{color:#d4e0df;line-height:1.9;font-size:13px}
#name{width:100%;padding:13px;border:1px solid #ffffff2b;border-radius:10px;background:#1a2a30;color:white;text-align:center;font-size:15px;outline:none}
#enter{width:100%;margin-top:12px;padding:13px;border:0;border-radius:10px;background:linear-gradient(120deg,#f0d99c,#c69c4e);color:#251b0b;font-weight:bold;font-size:15px;cursor:pointer}
#notice{font-size:11px;color:#9eb4b6;margin-top:15px;line-height:1.8}
#toast{position:absolute;top:76px;left:50%;transform:translateX(-50%);background:#101b20e8;border:1px solid var(--line);padding:8px 13px;border-radius:10px;font-size:12px;opacity:0;transition:opacity .2s}
@media(max-width:650px){#help{display:none}.slot{width:42px;height:42px}.pill{font-size:10px;padding:7px 9px}#chat{width:55vw}#messages{max-height:95px}}
</style>
<script type="importmap">{"imports":{"three":"https://cdn.jsdelivr.net/npm/three@0.187.0/build/three.module.js"}}</script>
</head>
<body>
<div id="overlay"><div id="panel"><h1>VESAWORLD</h1><p>به مدرسه‌ی بلوکی وصال خوش آمدی.<br>نام نمایشی‌ات را بنویس و وارد حیاط شو.</p><input id="name" maxlength="18" placeholder="نام بازیکن" value="دانش‌آموز"><button id="enter">ورود به مدرسه</button><div id="notice">WASD حرکت · موس نگاه کردن · Space پرش · Shift دویدن<br>برای بازی، صفحه باید تمام‌صفحه و دارای WebGL باشد.</div></div></div>
<div id="hud"><div id="top"><div class="pill"><div id="brand">VESAWORLD</div><div id="status">در حال آماده‌سازی جهان…</div></div><div style="display:flex;gap:8px;align-items:flex-start"><button id="voice">🎙 فعال‌سازی صدا</button><div class="pill" id="online">آنلاین: 1</div></div></div><div id="cross">+</div><div id="toast"></div><div id="help">W A S D حرکت · موس نگاه<br>Space پرش · Shift دویدن · Ctrl نشستن<br>کلیک چپ شکستن بلوک · راست‌کلیک گذاشتن بلوک<br>۱ تا ۵ انتخاب بلوک · T نوشتن پیام · Esc آزادکردن موس</div><div id="bottom">
<div class="slot selected" data-kind="grass"><small>1</small>🟩</div><div class="slot" data-kind="stone"><small>2</small>🪨</div><div class="slot" data-kind="wood"><small>3</small>🪵</div><div class="slot" data-kind="brick"><small>4</small>🧱</div><div class="slot" data-kind="glass"><small>5</small>🪟</div></div>
<div id="chat"><div id="messages"></div><div id="chatrow"><input id="chatInput" maxlength="200" placeholder="پیام برای همه…"><button id="send">ارسال</button></div></div></div>
<script type="module">
import * as THREE from 'three';

const $ = id => document.getElementById(id);
const scene = new THREE.Scene();
scene.background = new THREE.Color(0x9bc9df);
scene.fog = new THREE.Fog(0x9bc9df, 65, 155);
const camera = new THREE.PerspectiveCamera(76, innerWidth/innerHeight, .08, 240);
camera.rotation.order = 'YXZ';
const renderer = new THREE.WebGLRenderer({antialias:true, powerPreference:'high-performance'});
renderer.setPixelRatio(Math.min(devicePixelRatio,1.7)); renderer.setSize(innerWidth,innerHeight);
renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFSoftShadowMap;
document.body.insertBefore(renderer.domElement, document.body.firstChild);
scene.add(new THREE.HemisphereLight(0xdff4ff,0x59604a,2.0));
const sun = new THREE.DirectionalLight(0xffedcf,2.2); sun.position.set(-35,65,35); sun.castShadow=true; sun.shadow.mapSize.set(1024,1024); scene.add(sun);

const mats = {
 grass:new THREE.MeshStandardMaterial({color:0x76a85a,roughness:1}),
 grassTop:new THREE.MeshStandardMaterial({color:0x6d9d4e,roughness:1}),
 stone:new THREE.MeshStandardMaterial({color:0x858d91,roughness:1}),
 wood:new THREE.MeshStandardMaterial({color:0x95623c,roughness:1}),
 brick:new THREE.MeshStandardMaterial({color:0x9b5142,roughness:1}),
 glass:new THREE.MeshStandardMaterial({color:0x86c9d8,transparent:true,opacity:.48,roughness:.2}),
 wall:new THREE.MeshStandardMaterial({color:0xe5dfc8,roughness:1}),
 trim:new THREE.MeshStandardMaterial({color:0x8b5538,roughness:1}),
 roof:new THREE.MeshStandardMaterial({color:0x7d3931,roughness:1}),
 dark:new THREE.MeshStandardMaterial({color:0x30444a,roughness:1}),
 white:new THREE.MeshStandardMaterial({color:0xf5f0df,roughness:1}),
 blue:new THREE.MeshStandardMaterial({color:0x3c7294,roughness:1}),
 green:new THREE.MeshStandardMaterial({color:0x3e754b,roughness:1}),
 gold:new THREE.MeshStandardMaterial({color:0xc9a45b,roughness:.8})
};
const solids=[]; const rayObjects=[]; const customMeshes=new Map();
function box(x,y,z,w,h,d,mat,collide=true,ray=true){
 const mesh=new THREE.Mesh(new THREE.BoxGeometry(w,h,d),mat); mesh.position.set(x,y,z); mesh.castShadow=true; mesh.receiveShadow=true; scene.add(mesh);
 if(collide) solids.push({minX:x-w/2,maxX:x+w/2,minY:y-h/2,maxY:y+h/2,minZ:z-d/2,maxZ:z+d/2});
 if(ray) rayObjects.push(mesh); return mesh;
}
function label(text,x,y,z,width=5){
 const canvas=document.createElement('canvas');canvas.width=512;canvas.height=128;const c=canvas.getContext('2d');
 c.fillStyle='#17343b';c.fillRect(0,0,512,128);c.strokeStyle='#e7c77f';c.lineWidth=9;c.strokeRect(5,5,502,118);
 c.fillStyle='#f6e8c1';c.font='bold 54px Tahoma';c.textAlign='center';c.textBaseline='middle';c.fillText(text,256,66);
 const tex=new THREE.CanvasTexture(canvas);const m=new THREE.MeshBasicMaterial({map:tex,transparent:true,side:THREE.DoubleSide});
 const s=new THREE.Mesh(new THREE.PlaneGeometry(width,1.25),m);s.position.set(x,y,z);scene.add(s);return s;
}
function tree(x,z){box(x,.8,z,.8,1.6,.8,mats.wood);box(x,2.25,z,3.2,2.8,3.2,mats.green,false,false);box(x,3.7,z,2.1,1.7,2.1,mats.green,false,false);}
function bench(x,z,rot=0){const g=new THREE.Group();const seat=new THREE.Mesh(new THREE.BoxGeometry(2.4,.22,.7),mats.wood);seat.position.y=.75;g.add(seat);for(const xx of [-.85,.85]){const leg=new THREE.Mesh(new THREE.BoxGeometry(.2,.75,.2),mats.trim);leg.position.set(xx,.37,0);g.add(leg)}g.position.set(x,0,z);g.rotation.y=rot;scene.add(g);}
function desk(x,z){box(x,.72,z,1.7,.18,1,mats.wood);box(x,.35,z,.16,.7,.16,mats.trim);box(x,.35,z,.16,.7,.16,mats.trim);}

// Campus grounds and walkable school building.
const ground=new THREE.Mesh(new THREE.PlaneGeometry(150,150),mats.grassTop);ground.rotation.x=-Math.PI/2;ground.position.y=-.06;ground.receiveShadow=true;scene.add(ground);
box(0,.01,0,23,.08,43,new THREE.MeshStandardMaterial({color:0xb8aa8a}),false,false);
// Main school footprint: x=-26..26, z=-39..-5. A central corridor connects all rooms.
box(0,.0,-22,51,.18,33,mats.white,false,false);
// Outer walls, with a large central entrance gap on the south/front side.
box(-15,4,-5.5,22,8,1,mats.wall); box(15,4,-5.5,22,8,1,mats.wall);
box(0,4,-38.5,52,8,1,mats.wall); box(-25.5,4,-22,1,8,34,mats.wall); box(25.5,4,-22,1,8,34,mats.wall);
// Roof rim and entrance canopy; central roof is intentionally open so the rooms remain visible.
box(0,8.15,-22,52,.35,1.4,mats.roof,false,false);
box(-25.5,8.15,-22,1.4,.35,34,mats.roof,false,false);box(25.5,8.15,-22,1.4,.35,34,mats.roof,false,false);
box(0,6.2,-4.5,8,.35,4,mats.roof,false,false);
// Corridor divider walls, with door gaps to each room.
for(const side of [-1,1]){
 const x=side*5.2;
 for(const zc of [-10.5,-18.5,-26.5,-34.5]){
  box(x,4,zc-3.1,.55,8,1.6,mats.wall);
  box(x,4,zc+3.1,.55,8,1.6,mats.wall);
 }
}
// Cross walls divide the wings into named rooms.
for(const z of [-14.5,-22.5,-30.5]){
 box(-15.3,4,z,20.4,8,.55,mats.wall); box(15.3,4,z,20.4,8,.55,mats.wall);
}
// Windows along the outer walls.
for(let z=-34;z<=-9;z+=5){box(-25.0,4,z,.12,2.4,2.8,mats.glass,false,false);box(25.0,4,z,.12,2.4,2.8,mats.glass,false,false)}
for(let x=-21;x<=21;x+=6){box(x,4,-38.0,2.8,2.4,.12,mats.glass,false,false)}
// Doors and room name boards.
box(-2.2,2,-5.1,.25,4,.35,mats.trim,false,false);box(2.2,2,-5.1,.25,4,.35,mats.trim,false,false);
label('مدرسه VESAWORLD',0,7.2,-5.0,11);
const roomNames=[
 ['کلاس ریاضی',-15,-10.7],['آزمایشگاه علوم',-15,-18.7],['کتابخانه',-15,-26.7],['کارگاه هنر',-15,-34.7],
 ['کلاس زبان',15,-10.7],['آزمایشگاه رایانه',15,-18.7],['سالن مطالعه',15,-26.7],['بوفه مدرسه',15,-34.7]
];
for(const [t,x,z] of roomNames){label(t,x,6.4,z,5.5)}
// Furnish every room with a few block-style desks and shelves.
for(const z of [-10.5,-18.5,-26.5,-34.5]){
 for(const x of [-20,-15,-10,10,15,20]) desk(x,z-1.6);
}
// Teacher desks and boards.
for(const x of [-15,15]){box(x,1.8,-8.2,4.2,1.7,.25,mats.green,false,false);box(x,1.0,-12.7,3.2,.25,1.3,mats.trim,false,false)}
// Courtyard entrance path, garden, benches, trees and sports court.
box(0,.02,16,7,.1,37,new THREE.MeshStandardMaterial({color:0xc4b38c}),false,false);
for(let x of [-18,-12,12,18]){tree(x,7);tree(x,27)}
bench(-7,8,.15);bench(7,8,-.15);bench(-7,22,.15);bench(7,22,-.15);
box(0,.04,39,28,.12,17,new THREE.MeshStandardMaterial({color:0x9b815f}),false,false);
box(0,.12,39,24,.08,13,new THREE.MeshStandardMaterial({color:0x6b9b8a}),false,false);
box(0,.2,32.5,24,.1,.18,mats.white,false,false);box(0,.2,45.5,24,.1,.18,mats.white,false,false);
box(-12,.2,39,.18,.1,13,mats.white,false,false);box(12,.2,39,.18,.1,13,mats.white,false,false);
label('حیاط مدرسه',0,4,2,7);

// Player body model used for other students.
function makeAvatar(color,name){
 const g=new THREE.Group();const skin=new THREE.MeshStandardMaterial({color:0xd9a779});const shirt=new THREE.MeshStandardMaterial({color});const pants=new THREE.MeshStandardMaterial({color:0x273c59});
 function limb(w,h,d,mat,x,y,z){const m=new THREE.Mesh(new THREE.BoxGeometry(w,h,d),mat);m.position.set(x,y,z);m.castShadow=true;g.add(m);return m;}
 limb(.62,.72,.34,shirt,0,1.12,0);limb(.66,.66,.66,skin,0,1.85,0);
 const armL=limb(.25,.72,.27,shirt,-.46,1.12,0),armR=limb(.25,.72,.27,shirt,.46,1.12,0);
 const legL=limb(.27,.75,.29,pants,-.18,.38,0),legR=limb(.27,.75,.29,pants,.18,.38,0);
 const cv=document.createElement('canvas');cv.width=256;cv.height=64;const cx=cv.getContext('2d');cx.fillStyle='#102027';cx.fillRect(0,0,256,64);cx.fillStyle='white';cx.font='bold 30px Tahoma';cx.textAlign='center';cx.fillText(name,128,42);
 const sm=new THREE.SpriteMaterial({map:new THREE.CanvasTexture(cv),transparent:true});const tag=new THREE.Sprite(sm);tag.position.y=2.65;tag.scale.set(2.5,.62,1);g.add(tag);
 return {group:g,armL,armR,legL,legR};
}
const remote=new Map();const voicePeers=new Map();let localStream=null,voiceEnabled=false;const colors=[0x4e8fbb,0x9b6849,0x568b65,0x9b638f,0xb08a45,0x547b87];
function addRemote(p){if(remote.has(p.id))return;const a=makeAvatar(p.color||colors[remote.size%colors.length],p.name||'دانش‌آموز');scene.add(a.group);remote.set(p.id,{...a,last:{x:p.x||0,y:p.y||0,z:p.z||0,yaw:p.yaw||0,walk:false},target:{x:p.x||0,y:p.y||0,z:p.z||0,yaw:p.yaw||0,walk:false}})}
function removeRemote(id){const a=remote.get(id);if(a){scene.remove(a.group);remote.delete(id)}}

// Local first-person player physics.
const pos=new THREE.Vector3(0,0,8), velocity=new THREE.Vector3();let yaw=0,pitch=0,onGround=true,walkPhase=0;
const keys={};let locked=false,joined=false,playerId=null,ws=null,lastSend=0,selected='grass';
const raycaster=new THREE.Raycaster();raycaster.far=6;
const armMaterial=new THREE.MeshStandardMaterial({color:0x3d7899});
const hands=new THREE.Group();camera.add(hands);scene.add(camera);
const handL=new THREE.Mesh(new THREE.BoxGeometry(.18,.48,.2),armMaterial);handL.position.set(-.37,-.43,-.68);hands.add(handL);
const handR=new THREE.Mesh(new THREE.BoxGeometry(.18,.48,.2),armMaterial);handR.position.set(.37,-.43,-.68);hands.add(handR);
function blocked(x,y,z){const r=.31,h=keys.ControlLeft||keys.ControlRight?1.35:1.78;for(const b of solids){if(x+r>b.minX&&x-r<b.maxX&&y+h>b.minY&&y<b.maxY&&z+r>b.minZ&&z-r<b.maxZ)return true}return false}
function toast(t){$('toast').textContent=t;$('toast').style.opacity=1;clearTimeout(toast.timer);toast.timer=setTimeout(()=>$('toast').style.opacity=0,1800)}
function addChat(name,text){const line=document.createElement('div');line.textContent=name+': '+text;$('messages').appendChild(line);while($('messages').children.length>6)$('messages').firstChild.remove()}

function blockKey(x,y,z){return `${x},${y},${z}`}
function addCustomBlock(b){const k=blockKey(b.x,b.y,b.z);if(customMeshes.has(k))return;const mat=mats[b.kind]||mats.grass;const m=new THREE.Mesh(new THREE.BoxGeometry(1,1,1),mat);m.position.set(b.x+.5,b.y+.5,b.z+.5);m.castShadow=true;m.receiveShadow=true;m.userData.voxel={x:b.x,y:b.y,z:b.z};scene.add(m);customMeshes.set(k,m);rayObjects.push(m);solids.push({minX:b.x,maxX:b.x+1,minY:b.y,maxY:b.y+1,minZ:b.z,maxZ:b.z+1,voxel:k});}
function removeCustomBlock(x,y,z){const k=blockKey(x,y,z);const m=customMeshes.get(k);if(!m)return;scene.remove(m);customMeshes.delete(k);const i=rayObjects.indexOf(m);if(i>=0)rayObjects.splice(i,1);const j=solids.findIndex(s=>s.voxel===k);if(j>=0)solids.splice(j,1)}
function isInsidePlayer(x,y,z){return x+.5>pos.x-.45&&x<pos.x+.45&&y+1>pos.y&&y<pos.y+1.8&&z+.5>pos.z-.45&&z<pos.z+.45}
function interact(place){if(!locked)return;raycaster.setFromCamera(new THREE.Vector2(0,0),camera);const hits=raycaster.intersectObjects(rayObjects,false);if(!hits.length)return;const hit=hits[0];const v=hit.object.userData.voxel;
 if(place){const n=hit.face.normal;const x=Math.floor(hit.point.x+n.x*.51),y=Math.floor(hit.point.y+n.y*.51),z=Math.floor(hit.point.z+n.z*.51);if(isInsidePlayer(x,y,z))return;const b={x,y,z,kind:selected};addCustomBlock(b);ws?.send(JSON.stringify({type:'block_place',block:b}));}
 else if(v){removeCustomBlock(v.x,v.y,v.z);ws?.send(JSON.stringify({type:'block_remove',x:v.x,y:v.y,z:v.z}));}
}

function sendSignal(to,signal){if(ws?.readyState===1)ws.send(JSON.stringify({type:'signal',to,signal}));}
function closeVoicePeer(id){const pc=voicePeers.get(id);if(pc){pc.close();voicePeers.delete(id)}const a=document.getElementById('audio-'+id);if(a)a.remove()}
function ensureVoicePeer(id){
 let pc=voicePeers.get(id);if(pc){if(localStream)for(const track of localStream.getAudioTracks())if(!pc.getSenders().some(sender=>sender.track===track))pc.addTrack(track,localStream);return pc;}
 pc=new RTCPeerConnection({iceServers:[{urls:'stun:stun.l.google.com:19302'},{urls:'stun:stun.cloudflare.com:3478'}]});
 voicePeers.set(id,pc);
 if(localStream)for(const track of localStream.getAudioTracks())pc.addTrack(track,localStream);
 pc.onicecandidate=e=>{if(e.candidate)sendSignal(id,{candidate:e.candidate})};
 pc.ontrack=e=>{let audio=document.getElementById('audio-'+id);if(!audio){audio=document.createElement('audio');audio.id='audio-'+id;audio.autoplay=true;audio.playsInline=true;audio.style.display='none';document.body.appendChild(audio)}audio.srcObject=e.streams[0];audio.play().catch(()=>toast('برای شنیدن صدا، یک بار روی صفحه کلیک کن'))};
 pc.onconnectionstatechange=()=>{if(pc.connectionState==='failed')toast('ارتباط صوتی با یک بازیکن برقرار نشد')};
 pc.onnegotiationneeded=async()=>{try{await pc.setLocalDescription();sendSignal(id,{description:pc.localDescription})}catch(err){console.warn('Voice negotiation:',err)}};
 return pc;
}
async function handleSignal(from,signal){
 try{
  const pc=ensureVoicePeer(from);
  if(signal?.description){
   const desc=signal.description;const collision=desc.type==='offer'&&(pc.signalingState!=='stable');
   const polite=String(playerId)>String(from);const ignore=collision&&!polite;
   if(ignore)return;
   if(collision&&polite)await pc.setLocalDescription({type:'rollback'});
   await pc.setRemoteDescription(desc);
   if(desc.type==='offer'){await pc.setLocalDescription();sendSignal(from,{description:pc.localDescription})}
  }else if(signal?.candidate){try{await pc.addIceCandidate(signal.candidate)}catch(err){console.warn('ICE candidate:',err)}}
 }catch(err){console.warn('Voice signal:',err)}
}
$('voice').onclick=async()=>{
 if(!navigator.mediaDevices?.getUserMedia){toast('برای صدا باید سایت با HTTPS باز شود');return}
 try{
  if(!localStream){localStream=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true,autoGainControl:true},video:false});voiceEnabled=true;toast('میکروفون وصل شد؛ صدای مرورگر را هم بررسی کن')}
  else voiceEnabled=!voiceEnabled;
  for(const track of localStream.getAudioTracks())track.enabled=voiceEnabled;
  if(voiceEnabled){for(const id of remote.keys())ensureVoicePeer(id);$('voice').textContent='🎙 میکروفون روشن';$('voice').classList.add('active')}
  else{$('voice').textContent='🔇 میکروفون خاموش';$('voice').classList.remove('active')}
 }catch(err){toast('اجازه دسترسی به میکروفون داده نشد');console.warn(err)}
};

function connect(name){const scheme=location.protocol==='https:'?'wss':'ws';ws=new WebSocket(`${scheme}://${location.host}/ws?name=${encodeURIComponent(name)}`);
 ws.onopen=()=>{$('status').textContent='به جهان مدرسه وصل شدی';};
 ws.onmessage=e=>{let m;try{m=JSON.parse(e.data)}catch{return}
  if(m.type==='welcome'){playerId=m.id;for(const p of m.players||[])addRemote(p);for(const b of m.blocks||[])addCustomBlock(b);$('online').textContent='آنلاین: '+(m.players.length+1);}
  if(m.type==='player_joined'){addRemote(m.player);$('online').textContent='آنلاین: '+(remote.size+1)}
  if(m.type==='signal')handleSignal(m.from,m.signal);
  if(m.type==='player_left'){removeRemote(m.id);closeVoicePeer(m.id);$('online').textContent='آنلاین: '+(remote.size+1)}
  if(m.type==='state'){const a=remote.get(m.id);if(a)a.target={x:m.x,y:m.y,z:m.z,yaw:m.yaw,walk:m.walk}}
  if(m.type==='block_place')addCustomBlock(m.block);
  if(m.type==='block_remove')removeCustomBlock(m.x,m.y,m.z);
  if(m.type==='chat')addChat(m.name,m.text);
 };
 ws.onclose=()=>{$('status').textContent='ارتباط قطع شد؛ صفحه را تازه‌سازی کن';};
 ws.onerror=()=>toast('خطا در اتصال آنلاین');
}

$('enter').onclick=()=>{if(joined)return;joined=true;const name=$('name').value.trim().slice(0,18)||'دانش‌آموز';$('overlay').style.display='none';connect(name);renderer.domElement.requestPointerLock?.();};
renderer.domElement.addEventListener('click',()=>{if(joined&&!locked)renderer.domElement.requestPointerLock?.()});
document.addEventListener('pointerlockchange',()=>{locked=document.pointerLockElement===renderer.domElement;$('cross').style.display=locked?'block':'none'});
document.addEventListener('mousemove',e=>{if(!locked)return;yaw-=e.movementX*.0022;pitch-=e.movementY*.0022;pitch=Math.max(-1.48,Math.min(1.48,pitch))});
document.addEventListener('keydown',e=>{keys[e.code]=true;if(['Space','ArrowUp','ArrowDown','ArrowLeft','ArrowRight'].includes(e.code))e.preventDefault();if(e.code.startsWith('Digit')&&+e.code.slice(5)>=1&&+e.code.slice(5)<=5){const slots=[...document.querySelectorAll('.slot')];slots.forEach(s=>s.classList.remove('selected'));slots[+e.code.slice(5)-1].classList.add('selected');selected=slots[+e.code.slice(5)-1].dataset.kind;}if(e.code==='KeyT'&&joined){$('chatInput').focus();}});
document.addEventListener('keyup',e=>keys[e.code]=false);
document.addEventListener('mousedown',e=>{if(e.button===0)interact(false);if(e.button===2)interact(true)});
document.addEventListener('contextmenu',e=>e.preventDefault());
$('send').onclick=sendChat;$('chatInput').addEventListener('keydown',e=>{if(e.key==='Enter')sendChat();if(e.key==='Escape')renderer.domElement.requestPointerLock?.()});
function sendChat(){const text=$('chatInput').value.trim().slice(0,200);if(!text||!ws||ws.readyState!==1)return;ws.send(JSON.stringify({type:'chat',text}));$('chatInput').value='';renderer.domElement.requestPointerLock?.()}

let prev=performance.now();function animate(now){requestAnimationFrame(animate);const dt=Math.min((now-prev)/1000,.05);prev=now;
 if(locked){const forward=new THREE.Vector3(Math.sin(yaw),0,-Math.cos(yaw));const right=new THREE.Vector3(Math.cos(yaw),0,Math.sin(yaw));let dx=0,dz=0;if(keys.KeyW||keys.ArrowUp){dx+=forward.x;dz+=forward.z}if(keys.KeyS||keys.ArrowDown){dx-=forward.x;dz-=forward.z}if(keys.KeyD||keys.ArrowRight){dx+=right.x;dz+=right.z}if(keys.KeyA||keys.ArrowLeft){dx-=right.x;dz-=right.z}
  const moving=Math.hypot(dx,dz)>0.001;if(moving){const len=Math.hypot(dx,dz);dx/=len;dz/=len}const crouch=!!(keys.ControlLeft||keys.ControlRight);const sprint=!!keys.ShiftLeft&&!crouch;const speed=crouch?2.0:sprint?7.1:4.5;const tx=dx*speed,tz=dz*speed;const accel=onGround?18:6;velocity.x+=(tx-velocity.x)*Math.min(1,accel*dt);velocity.z+=(tz-velocity.z)*Math.min(1,accel*dt);
  const nx=pos.x+velocity.x*dt;if(!blocked(nx,pos.y,pos.z))pos.x=nx;else velocity.x=0;const nz=pos.z+velocity.z*dt;if(!blocked(pos.x,pos.y,nz))pos.z=nz;else velocity.z=0;
  if(onGround&&(keys.Space)){velocity.y=8.2;onGround=false}velocity.y-=22*dt;const ny=pos.y+velocity.y*dt;if(ny<=0){pos.y=0;velocity.y=0;onGround=true}else if(!blocked(pos.x,ny,pos.z)){pos.y=ny}else{velocity.y=0;onGround=true}
  if(moving&&onGround)walkPhase+=dt*(sprint?13:9);const bob=moving&&onGround?Math.sin(walkPhase)*.045:0;const camHeight=crouch?1.22:1.62;
  camera.position.set(pos.x,pos.y+camHeight+bob,pos.z);camera.rotation.y=yaw;camera.rotation.x=pitch;hands.position.y=-Math.abs(bob)*2;hands.rotation.z=moving?Math.sin(walkPhase)*.045:0;
  const t=performance.now();if(t-lastSend>65&&ws?.readyState===1){ws.send(JSON.stringify({type:'state',x:pos.x,y:pos.y,z:pos.z,yaw,walk:moving}));lastSend=t;}
 }
 for(const a of remote.values()){const q=a.target;a.group.position.x+=(q.x-a.group.position.x)*Math.min(1,dt*12);a.group.position.y+=(q.y-a.group.position.y)*Math.min(1,dt*12);a.group.position.z+=(q.z-a.group.position.z)*Math.min(1,dt*12);a.group.rotation.y=q.yaw;const swing=q.walk?Math.sin(now*.012)*.65:0;a.legL.rotation.x=swing;a.legR.rotation.x=-swing;a.armL.rotation.x=-swing*.7;a.armR.rotation.x=swing*.7;}
 renderer.render(scene,camera);
}
requestAnimationFrame(animate);
addEventListener('resize',()=>{camera.aspect=innerWidth/innerHeight;camera.updateProjectionMatrix();renderer.setSize(innerWidth,innerHeight)});
</script></body></html>'''


@app.get("/", response_class=HTMLResponse)
async def index():
    return HTMLResponse(PAGE)


@app.websocket("/ws")
async def game_socket(ws: WebSocket, name: str = "دانش‌آموز"):
    await ws.accept()
    pid = uuid.uuid4().hex[:10]
    player = {"id": pid, "name": clean_name(name), "x": 0.0, "y": 0.0, "z": 8.0, "yaw": 0.0, "walk": False, "color": 0x4e8fbb}
    async with room_lock:
        existing = list(players.values())
        players[pid] = player
        sockets[pid] = ws
    async with db_lock:
        rows = db.execute("SELECT x,y,z,kind FROM world_blocks").fetchall()
    blocks = [{"x": r[0], "y": r[1], "z": r[2], "kind": r[3]} for r in rows]
    await ws.send_json({"type": "welcome", "id": pid, "players": existing, "blocks": blocks})
    await broadcast({"type": "player_joined", "player": player}, exclude=pid)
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
                if not all(map(lambda n: abs(n) < 10000, (x, y, z, yaw))):
                    continue
                player.update({"x": x, "y": max(0.0, min(y, 100.0)), "z": z, "yaw": yaw, "walk": bool(data.get("walk"))})
                await broadcast({"type": "state", "id": pid, "x": x, "y": player["y"], "z": z, "yaw": yaw, "walk": player["walk"]}, exclude=pid)
            elif kind == "signal":
                target = str(data.get("to", ""))[:20]
                signal = data.get("signal")
                if target in sockets and isinstance(signal, dict):
                    try:
                        await sockets[target].send_json({"type": "signal", "from": pid, "signal": signal})
                    except Exception:
                        pass
            elif kind == "chat":
                text = " ".join(str(data.get("text", "")).replace("<", "").replace(">", "").split())[:200]
                if text:
                    await broadcast({"type": "chat", "id": pid, "name": player["name"], "text": text})
            elif kind == "block_place":
                b = data.get("block") or {}
                x, y, z = safe_int(b.get("x"), -10000, 10000), safe_int(b.get("y"), 0, 256), safe_int(b.get("z"), -10000, 10000)
                block_kind = b.get("kind")
                if None in (x, y, z) or block_kind not in BLOCK_KINDS:
                    continue
                block = {"x": x, "y": y, "z": z, "kind": block_kind}
                async with db_lock:
                    db.execute("INSERT OR REPLACE INTO world_blocks(x,y,z,kind) VALUES(?,?,?,?)", (x, y, z, block_kind))
                    db.commit()
                await broadcast({"type": "block_place", "block": block}, exclude=pid)
            elif kind == "block_remove":
                x, y, z = safe_int(data.get("x"), -10000, 10000), safe_int(data.get("y"), 0, 256), safe_int(data.get("z"), -10000, 10000)
                if None in (x, y, z):
                    continue
                async with db_lock:
                    db.execute("DELETE FROM world_blocks WHERE x=? AND y=? AND z=?", (x, y, z))
                    db.commit()
                await broadcast({"type": "block_remove", "x": x, "y": y, "z": z}, exclude=pid)
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        async with room_lock:
            sockets.pop(pid, None)
            players.pop(pid, None)
        await broadcast({"type": "player_left", "id": pid})
