
import os
import uuid
import asyncio
from datetime import timedelta

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

app = FastAPI(title="VESAWORLD")

players = {}
connections = {}
ROOM = "vesaworld-school"
MAX_PLAYERS = 25

PAGE = r"""
<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>VESAWORLD | Minecraft School</title>
<style>
*{box-sizing:border-box}
body{margin:0;overflow:hidden;background:#101923;color:white;font-family:Tahoma}
#game{position:fixed;inset:0}
#top{
 position:fixed;top:14px;left:14px;right:14px;
 display:flex;justify-content:space-between;pointer-events:none
}
.panel{
 background:#142332e8;border:1px solid #ffffff25;
 border-radius:14px;padding:12px 16px
}
#logo{font-size:21px;font-weight:bold;color:#edc879}
#count{font-size:13px}
#bottom{
 position:fixed;bottom:15px;left:15px;right:15px;
 display:flex;justify-content:space-between;align-items:end;
 pointer-events:none
}
#help{font-size:12px;line-height:2;color:#e3e8ec}
button{
 pointer-events:auto;border:0;border-radius:12px;
 padding:13px 18px;background:#edc879;color:#18232c;
 font-weight:bold;cursor:pointer;margin:3px
}
#join{
 position:fixed;inset:0;display:grid;place-items:center;
 background:#0d1722ed;padding:20px
}
.card{
 width:min(390px,100%);background:#1b2b39;
 border:1px solid #ffffff25;border-radius:22px;
 padding:28px;text-align:center
}
input{
 width:100%;padding:14px;border:1px solid #ffffff30;
 background:#101923;color:white;border-radius:10px;
 margin:10px 0;font-size:16px
}
#status{font-size:12px;color:#b8c6d0;line-height:2}
#voiceStatus{font-size:11px;color:#b8c6d0}
</style>
</head>
<body>
<div id="game"></div>

<div id="top">
 <div class="panel">
  <div id="logo">VESAWORLD</div>
  <small>مدرسه مجازی بلوکی</small>
 </div>
 <div class="panel" id="count">بازیکنان: 0</div>
</div>

<div id="bottom">
 <div class="panel" id="help">
  حرکت: W A S D<br>
  پرش: Space<br>
  چرخش دوربین: موس
 </div>
 <div class="panel">
  <button id="voice">ورود به اتاق صدا</button>
  <button id="mute" disabled>میکروفون خاموش</button>
  <div id="voiceStatus">صدا هنوز متصل نیست</div>
 </div>
</div>

<div id="join">
 <div class="card">
  <div id="logo">VESAWORLD</div>
  <h2>به مدرسه خوش آمدی!</h2>
  <p style="color:#bdcbd5;font-size:13px;line-height:2">
   نام خودت را وارد کن و وارد دنیای بلوکی شو.
  </p>
  <input id="name" maxlength="20" placeholder="نام بازیکن">
  <button id="start" style="width:100%">ورود به مدرسه</button>
  <p id="status">منتظر ورود تو هستیم...</p>
 </div>
</div>

<script type="module">
import * as THREE from
'https://cdn.jsdelivr.net/npm/three@0.170.0/build/three.module.js';

const root=document.getElementById("game");
const scene=new THREE.Scene();
scene.background=new THREE.Color(0x9ac9df);
scene.fog=new THREE.Fog(0x9ac9df,45,115);

const camera=new THREE.PerspectiveCamera(
 72,innerWidth/innerHeight,.1,250
);
const renderer=new THREE.WebGLRenderer({antialias:true});
renderer.setSize(innerWidth,innerHeight);
renderer.setPixelRatio(Math.min(devicePixelRatio,1.5));
renderer.shadowMap.enabled=true;
root.appendChild(renderer.domElement);

scene.add(new THREE.HemisphereLight(0xffffff,0x65734d,2.1));

const sun=new THREE.DirectionalLight(0xfff0cf,2.5);
sun.position.set(-25,40,25);
sun.castShadow=true;
scene.add(sun);

function block(x,y,z,w,h,d,color){
 const mesh=new THREE.Mesh(
  new THREE.BoxGeometry(w,h,d),
  new THREE.MeshStandardMaterial({color})
 );
 mesh.position.set(x,y,z);
 mesh.castShadow=true;
 mesh.receiveShadow=true;
 scene.add(mesh);
 return mesh;
}

// زمین و چمن
block(0,-1,0,120,2,120,0x65a65b);

// مسیر ورودی
block(0,.02,27,12,.12,65,0xc3aa7b);
for(let z=-2;z<55;z+=7){
 block(0,.1,z,9,.08,.2,0xe4d4ae);
}

// ساختمان اصلی مدرسه
block(0,6,-23,34,12,17,0xe4d2a9);
block(0,13,-23,36,2,19,0x873f36);
block(0,2.2,-14.35,5,4.4,.4,0x65452e);

// ورودی و تابلو
block(0,10,-14.15,15,2,.4,0x315d73);
block(0,10.05,-13.9,10,1,.15,0xe8c879);

// پنجره‌های مدرسه
for(let x=-13;x<=13;x+=6.5){
 block(x,7,-14.25,3.2,3.2,.35,0x62b5d1);
 block(x,7,-14.02,.16,3.4,.1,0xf5e4bd);
 block(x,7,-14.02,3.3,.16,.1,0xf5e4bd);
}

// ساختمان کلاس‌ها در سمت حیاط
block(-28,5,-4,13,10,18,0xd7bc8c);
block(-28,11,-4,14,2,19,0x8e473a);
for(let z=-10;z<=2;z+=6){
 block(-21.35,6,z,0.2,2.5,3.5,0x65b4d2);
}

// پنجره‌های ساختمان دوم
for(let z=-10;z<=2;z+=6){
 block(-21.25,6,z,.2,2.8,3.6,0x65b4d2);
}

// حیاط و باغچه‌ها
for(let x of [-38,38]){
 for(let z of [-25,-5,15,35]){
  block(x,.2,z,7,.4,7,0x426e43);
 }
}

// درخت‌های بلوکی
function tree(x,z){
 block(x,2,z,1.5,4,1.5,0x79502c);
 block(x,5.5,z,5,4,5,0x287a43);
 block(x,8,z,3.5,2.5,3.5,0x368d4b);
}
for(let x=-48;x<=48;x+=16){
 tree(x,-38);
 tree(x,43);
}
tree(-42,10);
tree(42,10);

// نیمکت‌های حیاط
for(let x of [-12,12]){
 block(x,.8,12,5,.4,1.5,0x79502c);
 block(x,1.5,12,5,.3,.3,0x79502c);
}

function avatar(color=0x428bd1){
 const g=new THREE.Group();
 const skin=new THREE.MeshStandardMaterial({color:0xe9b88c});
 const shirt=new THREE.MeshStandardMaterial({color});
 const pants=new THREE.MeshStandardMaterial({color:0x263e71});
 const black=new THREE.MeshStandardMaterial({color:0x242424});

 function part(w,h,d,x,y,z,mat){
  const m=new THREE.Mesh(new THREE.BoxGeometry(w,h,d),mat);
  m.position.set(x,y,z);
  m.castShadow=true;
  g.add(m);
  return m;
 }

 part(.95,1.05,.75,0,2.65,0,skin);
 part(1.05,1.35,.65,0,1.45,0,shirt);
 part(.36,.9,.42,-.27,.45,0,pants);
 part(.36,.9,.42,.27,.45,0,pants);
 part(.16,.15,.08,-.2,2.75,.39,black);
 part(.16,.15,.08,.2,2.75,.39,black);
 part(.35,.25,.3,0,3.25,0,0x463126);
 return g;
}

function nameTag(text){
 const c=document.createElement("canvas");
 c.width=512;c.height=128;
 const ctx=c.getContext("2d");
 ctx.fillStyle="#142332";
 ctx.fillRect(0,0,512,128);
 ctx.fillStyle="white";
 ctx.font="bold 44px Tahoma";
 ctx.textAlign="center";
 ctx.fillText(text,256,80);
 const s=new THREE.Sprite(new THREE.SpriteMaterial({
  map:new THREE.CanvasTexture(c),transparent:true
 }));
 s.scale.set(3.2,.8,1);
 s.position.y=4;
 return s;
}

let player=null, socket=null, myId=null;
let others={};
let yaw=0,pitch=.25;
let keys={};
let velocityY=0,onGround=true,lastUpdate=0;

function makeOther(id,p){
 if(others[id])return;
 const a=avatar(0x45a7a5);
 a.add(nameTag(p.name));
 a.position.set(p.x,0,p.z);
 scene.add(a);
 others[id]=a;
}

function removeOther(id){
 if(!others[id])return;
 scene.remove(others[id]);
 delete others[id];
}

function connect(name){
 const protocol=location.protocol==="https:"?"wss":"ws";
 socket=new WebSocket(
  protocol+"://"+location.host+"/ws?name="+encodeURIComponent(name)
 );

 socket.onopen=()=>document.getElementById("status").textContent="اتصال برقرار شد";

 socket.onmessage=e=>{
  const m=JSON.parse(e.data);

  if(m.type==="welcome"){
   myId=m.id;
   player=avatar(0x398bd0);
   player.add(nameTag(name));
   player.position.set(0,0,20);
   scene.add(player);
   for(const [id,p] of Object.entries(m.players))makeOther(id,p);
   document.getElementById("join").style.display="none";
  }

  if(m.type==="player_joined")makeOther(m.id,m.player);
  if(m.type==="player_left")removeOther(m.id);

  if(m.type==="player_moved"&&others[m.id]){
   others[m.id].position.set(m.x,0,m.z);
  }

  if(m.type==="count"){
   document.getElementById("count").textContent="بازیکنان: "+m.value;
  }
 };

 socket.onclose=()=>document.getElementById("status").textContent="ارتباط قطع شد";
 socket.onerror=()=>document.getElementById("status").textContent="خطای اتصال";
}

document.getElementById("start").onclick=()=>{
 const name=document.getElementById("name").value.trim();
 if(name.length<2){
  document.getElementById("status").textContent="نام حداقل دو حرف باشد.";
  return;
 }
 connect(name);
};

// کنترل صفحه‌کلید
addEventListener("keydown",e=>{
 keys[e.code]=true;
 if(["Space","ArrowUp","ArrowDown"].includes(e.code))e.preventDefault();
});
addEventListener("keyup",e=>keys[e.code]=false);

// کنترل دوربین با موس
renderer.domElement.addEventListener("click",()=>{
 if(player)renderer.domElement.requestPointerLock();
});
addEventListener("mousemove",e=>{
 if(document.pointerLockElement===renderer.domElement){
  yaw-=e.movementX*.002;
  pitch=Math.max(-.1,Math.min(.8,pitch+e.movementY*.0015));
 }
});

const clock=new THREE.Clock();

function loop(){
 requestAnimationFrame(loop);
 const dt=Math.min(clock.getDelta(),.04);

 if(player){
  let f=0,s=0;
  if(keys["KeyW"])f=1;
  if(keys["KeyS"])f=-1;
  if(keys["KeyA"])s=-1;
  if(keys["KeyD"])s=1;

  const speed=9*dt;
  const dx=(s*Math.cos(yaw)-f*Math.sin(yaw))*speed;
  const dz=(s*Math.sin(yaw)+f*Math.cos(yaw))*speed;

  player.position.x+=dx;
  player.position.z+=dz;

  if(keys["Space"]&&onGround){
   velocityY=8;
   onGround=false;
  }

  velocityY-=20*dt;
  player.position.y+=velocityY*dt;
  if(player.position.y<0){
   player.position.y=0;
   velocityY=0;
   onGround=true;
  }

  player.rotation.y=yaw;

  const distance=11;
  camera.position.set(
   player.position.x+Math.sin(yaw)*distance,
   player.position.y+6+pitch*3,
   player.position.z+Math.cos(yaw)*distance
  );
  camera.lookAt(
   player.position.x,
   player.position.y+1.6,
   player.position.z
  );

  const now=Date.now();
  if(socket&&socket.readyState===1&&now-lastUpdate>60){
   socket.send(JSON.stringify({
    x:player.position.x,
    z:player.position.z
   }));
   lastUpdate=now;
  }
 }

 renderer.render(scene,camera);
}
loop();

addEventListener("resize",()=>{
 camera.aspect=innerWidth/innerHeight;
 camera.updateProjectionMatrix();
 renderer.setSize(innerWidth,innerHeight);
});

// صدای زنده
let voiceRoom=null;
let mic=false;

document.getElementById("voice").onclick=async()=>{
 const status=document.getElementById("voiceStatus");
 try{
  status.textContent="در حال اتصال به اتاق صوتی...";
  const r=await fetch("/api/voice-token",{method:"POST"});
  const data=await r.json();
  if(!r.ok)throw new Error(data.detail||"تنظیمات صدا کامل نیست");

  const {Room,RoomEvent}=await import(
   "https://cdn.jsdelivr.net/npm/livekit-client/+esm"
  );
  voiceRoom=new Room();

  voiceRoom.on(RoomEvent.TrackSubscribed,(track)=>{
   if(track.kind==="audio"){
    const audio=track.attach();
    document.body.appendChild(audio);
    audio.play().catch(()=>{});
   }
  });

  await voiceRoom.connect(data.url,data.token);
  document.getElementById("mute").disabled=false;
  status.textContent="به اتاق صدا متصل شدی. میکروفون خاموش است.";
 }catch(e){
  status.textContent="خطای صدا: "+e.message;
 }
};

document.getElementById("mute").onclick=async()=>{
 if(!voiceRoom)return;
 try{
  mic=!mic;
  await voiceRoom.localParticipant.setMicrophoneEnabled(mic);
  document.getElementById("mute").textContent=
   mic?"قطع میکروفون":"روشن کردن میکروفون";
 }catch(e){
  document.getElementById("voiceStatus").textContent=e.message;
 }
};
</script>
</body>
</html>
"""

@app.get("/", response_class=HTMLResponse)
async def home():
    return HTMLResponse(PAGE)


@app.get("/health")
async def health():
    return {"status": "ok", "players": len(connections)}


async def send_all(message, exclude=None):
    for pid, ws in list(connections.items()):
        if pid == exclude:
            continue
        try:
            await ws.send_json(message)
        except Exception:
            pass


@app.websocket("/ws")
async def game_socket(ws: WebSocket, name: str = "بازیکن"):
    await ws.accept()

    if len(connections) >= MAX_PLAYERS:
        await ws.close(code=1008)
        return

    pid = uuid.uuid4().hex[:12]
    name = "".join(c for c in name if c.isalnum() or c in " _-")[:20]
    name = name or "بازیکن"

    connections[pid] = ws
    players[pid] = {"name": name, "x": 0, "z": 20}

    await ws.send_json({
        "type": "welcome",
        "id": pid,
        "players": {k: v for k, v in players.items() if k != pid}
    })

    await send_all({
        "type": "player_joined",
        "id": pid,
        "player": players[pid]
    }, exclude=pid)

    await send_all({"type": "count", "value": len(connections)})

    try:
        while True:
            data = await ws.receive_json()
            x = max(-55, min(55, float(data.get("x", 0))))
            z = max(-55, min(55, float(data.get("z", 20))))

            players[pid]["x"] = x
            players[pid]["z"] = z

            await send_all({
                "type": "player_moved",
                "id": pid,
                "x": x,
                "z": z
            }, exclude=pid)

    except (WebSocketDisconnect, ValueError, TypeError):
        pass
    finally:
        connections.pop(pid, None)
        players.pop(pid, None)
        await send_all({"type": "player_left", "id": pid})
        await send_all({"type": "count", "value": len(connections)})


@app.post("/api/voice-token")
async def voice_token():
    try:
        from livekit import api
    except ImportError:
        raise HTTPException(503, "کتابخانه LiveKit نصب نشده است.")

    url = os.getenv("LIVEKIT_URL")
    key = os.getenv("LIVEKIT_API_KEY")
    secret = os.getenv("LIVEKIT_API_SECRET")

    if not all([url, key, secret]):
        raise HTTPException(
            503,
            "برای فعال شدن صدا، تنظیمات LiveKit در Render لازم است."
        )

    identity = uuid.uuid4().hex

    token = (
        api.AccessToken(key, secret)
        .with_identity(identity)
        .with_name("Student")
        .with_ttl(timedelta(minutes=30))
        .with_grants(api.VideoGrants(
            room_join=True,
            room=ROOM,
            can_publish=True,
            can_subscribe=True
        ))
    )

    return {"url": url, "token": token.to_jwt()}
