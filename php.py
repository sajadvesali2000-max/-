
import os
import json
import uuid
import asyncio
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

app = FastAPI(title="VESAWORLD")

# -----------------------------
# تنظیمات بازی
# -----------------------------

ROOM_NAME = "vesaworld-classroom"
MAX_PLAYERS = 20

players = {}
connections = {}

# -----------------------------
# صفحه بازی
# -----------------------------

PAGE = r"""
<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>VESAWORLD | مدرسه سه بعدی</title>

<style>
*{box-sizing:border-box}
body{
 margin:0;
 background:#111923;
 color:white;
 font-family:Tahoma,Arial;
 overflow:hidden;
}
#game{position:fixed;inset:0}
#hud{
 position:fixed;top:15px;right:15px;left:15px;
 display:flex;justify-content:space-between;
 align-items:center;pointer-events:none;
}
.panel{
 background:#142332eF;
 border:1px solid #ffffff25;
 border-radius:13px;
 padding:12px 16px;
}
#logo{color:#e8c47b;font-weight:bold;font-size:19px}
#players{font-size:12px;color:#c5d3df}
#controls{
 position:fixed;bottom:15px;left:15px;
 display:flex;gap:8px;flex-wrap:wrap;
}
button{
 border:0;border-radius:10px;padding:12px 16px;
 background:#e8c47b;color:#19232c;
 font-weight:bold;cursor:pointer;
}
button:disabled{opacity:.5}
#join{
 position:fixed;inset:0;background:#101923f5;
 display:flex;align-items:center;justify-content:center;
 padding:20px;
}
.card{
 width:100%;max-width:380px;
 background:#1b2b39;border:1px solid #ffffff25;
 border-radius:20px;padding:27px;text-align:center;
}
input{
 width:100%;padding:14px;margin:9px 0;
 border:1px solid #ffffff30;border-radius:10px;
 background:#101923;color:white;font-size:15px;
}
#status{font-size:12px;color:#b8c5d0;margin-top:12px}
#help{
 position:fixed;bottom:18px;right:15px;
 font-size:11px;color:#d4dce4;
 background:#142332dd;padding:12px;
 border-radius:10px;pointer-events:none;
}
</style>
</head>

<body>
<div id="game"></div>

<div id="hud">
 <div class="panel">
  <div id="logo">VESAWORLD</div>
  <div style="font-size:11px">مدرسه مجازی سه‌بعدی</div>
 </div>
 <div class="panel" id="players">بازیکنان: 0</div>
</div>

<div id="help">
 حرکت: W A S D<br>
 چرخش دوربین: کلیدهای جهت‌نما
</div>

<div id="controls">
 <button id="voiceBtn" disabled>اتصال صوتی</button>
 <button id="muteBtn" disabled>قطع میکروفون</button>
</div>

<div id="join">
 <div class="card">
  <div style="font-size:27px;color:#e8c47b;font-weight:bold">
   VESAWORLD
  </div>
  <h2>ورود به مدرسه</h2>
  <p style="font-size:13px;color:#b9c8d3;line-height:2">
   نام نمایشی خود را وارد کن و وارد دنیای سه‌بعدی شو.
  </p>
  <input id="nickname" maxlength="20" placeholder="نام نمایشی">
  <button id="startBtn" style="width:100%">ورود به مدرسه</button>
  <div id="status">در انتظار ورود...</div>
 </div>
</div>

<script type="module">
import * as THREE from
'https://cdn.jsdelivr.net/npm/three@0.170.0/build/three.module.js';

const game = document.getElementById("game");
const statusBox = document.getElementById("status");
const playerCount = document.getElementById("players");

let scene, camera, renderer;
let myPlayer = null;
let socket = null;
let myId = null;
let remotePlayers = {};
let keys = {};
let cameraAngle = 0;
let lastSend = 0;

const clock = new THREE.Clock();

function createWorld(){
 scene = new THREE.Scene();
 scene.background = new THREE.Color(0x9bc7dc);
 scene.fog = new THREE.Fog(0x9bc7dc, 35, 100);

 camera = new THREE.PerspectiveCamera(
  70, window.innerWidth/window.innerHeight, 0.1, 200
 );

 renderer = new THREE.WebGLRenderer({antialias:true});
 renderer.setSize(window.innerWidth,window.innerHeight);
 renderer.setPixelRatio(Math.min(window.devicePixelRatio,1.5));
 renderer.shadowMap.enabled = true;
 game.appendChild(renderer.domElement);

 const ambient = new THREE.HemisphereLight(0xffffff,0x65745c,2);
 scene.add(ambient);

 const sun = new THREE.DirectionalLight(0xffffff,2);
 sun.position.set(20,35,15);
 sun.castShadow = true;
 scene.add(sun);

 // زمین بلوکی
 const ground = new THREE.Mesh(
  new THREE.BoxGeometry(100,2,100),
  new THREE.MeshStandardMaterial({color:0x68a85c})
 );
 ground.position.y=-1;
 ground.receiveShadow=true;
 scene.add(ground);

 // مسیر وسط حیاط
 const path = new THREE.Mesh(
  new THREE.BoxGeometry(12,0.1,70),
  new THREE.MeshStandardMaterial({color:0xb8a17b})
 );
 path.position.set(0,0.05,0);
 scene.add(path);

 // ساختمان مدرسه
 const building = new THREE.Mesh(
  new THREE.BoxGeometry(25,12,10),
  new THREE.MeshStandardMaterial({color:0xd9c49b})
 );
 building.position.set(0,6,-25);
 building.castShadow=true;
 scene.add(building);

 // سقف
 const roof = new THREE.Mesh(
  new THREE.BoxGeometry(27,2,12),
  new THREE.MeshStandardMaterial({color:0x8c4234})
 );
 roof.position.set(0,13,-25);
 scene.add(roof);

 // پنجره‌ها
 for(let x=-9;x<=9;x+=6){
  const windowMesh = new THREE.Mesh(
   new THREE.BoxGeometry(3,3,0.2),
   new THREE.MeshStandardMaterial({
    color:0x5ca7c4,metalness:0.2,roughness:0.3
   })
  );
  windowMesh.position.set(x,7,-19.85);
  scene.add(windowMesh);
 }

 // درخت‌های بلوکی
 for(let i=0;i<14;i++){
  const x=(i%7)*13-39;
  const z=Math.floor(i/7)*24-5;

  const trunk=new THREE.Mesh(
   new THREE.BoxGeometry(1.5,4,1.5),
   new THREE.MeshStandardMaterial({color:0x79502c})
  );
  trunk.position.set(x,2,z);
  scene.add(trunk);

  const leaves=new THREE.Mesh(
   new THREE.BoxGeometry(5,5,5),
   new THREE.MeshStandardMaterial({color:0x287a43})
  );
  leaves.position.set(x,6,z);
  scene.add(leaves);
 }

 // چند مکعب تزئینی
 for(let i=0;i<10;i++){
  const cube=new THREE.Mesh(
   new THREE.BoxGeometry(2,2,2),
   new THREE.MeshStandardMaterial({color:0xe8c47b})
  );
  cube.position.set(i*4-18,1,13);
  scene.add(cube);
 }
}

function createAvatar(color=0x3f8fce){
 const group=new THREE.Group();

 const material=new THREE.MeshStandardMaterial({color});

 const body=new THREE.Mesh(
  new THREE.BoxGeometry(1.2,1.5,0.7),material
 );
 body.position.y=1.65;
 group.add(body);

 const head=new THREE.Mesh(
  new THREE.BoxGeometry(0.9,0.9,0.9),
  new THREE.MeshStandardMaterial({color:0xe4b98e})
 );
 head.position.y=2.85;
 group.add(head);

 const legsMat=new THREE.MeshStandardMaterial({color:0x273b63});

 for(const x of [-0.3,0.3]){
  const leg=new THREE.Mesh(
   new THREE.BoxGeometry(0.4,1,0.5),legsMat
  );
  leg.position.set(x,0.5,0);
  group.add(leg);
 }

 return group;
}

function addNameTag(name){
 const canvas=document.createElement("canvas");
 canvas.width=512;
 canvas.height=128;
 const ctx=canvas.getContext("2d");
 ctx.fillStyle="#142332";
 ctx.fillRect(0,0,512,128);
 ctx.fillStyle="#ffffff";
 ctx.font="bold 44px Tahoma";
 ctx.textAlign="center";
 ctx.fillText(name,256,80);

 const texture=new THREE.CanvasTexture(canvas);
 const sprite=new THREE.Sprite(
  new THREE.SpriteMaterial({map:texture,transparent:true})
 );
 sprite.scale.set(3.2,0.8,1);
 sprite.position.y=4;
 return sprite;
}

function addRemote(id,data){
 if(remotePlayers[id]) return;

 const avatar=createAvatar(0x55a9d8);
 avatar.add(addNameTag(data.name));
 avatar.position.set(data.x,0,data.z);
 scene.add(avatar);

 remotePlayers[id]=avatar;
}

function removeRemote(id){
 if(!remotePlayers[id])return;
 scene.remove(remotePlayers[id]);
 delete remotePlayers[id];
}

function connectGame(name){
 const scheme=location.protocol==="https:"?"wss":"ws";
 const url=scheme+"://"+location.host+
  "/ws?name="+encodeURIComponent(name);

 socket=new WebSocket(url);

 socket.onopen=()=>{
  statusBox.textContent="به مدرسه وصل شدی!";
 };

 socket.onmessage=(event)=>{
  const msg=JSON.parse(event.data);

  if(msg.type==="welcome"){
   myId=msg.id;
   myPlayer=createAvatar(0xe8c47b);
   myPlayer.add(addNameTag(name));
   scene.add(myPlayer);

   for(const [id,p] of Object.entries(msg.players)){
    addRemote(id,p);
   }

   document.getElementById("join").style.display="none";
   document.getElementById("voiceBtn").disabled=false;
  }

  if(msg.type==="player_joined"){
   addRemote(msg.id,msg.player);
  }

  if(msg.type==="player_moved"){
   const p=remotePlayers[msg.id];
   if(p){
    p.position.set(msg.x,0,msg.z);
   }
  }

  if(msg.type==="player_left"){
   removeRemote(msg.id);
  }

  if(msg.type==="count"){
   playerCount.textContent="بازیکنان: "+msg.value;
  }
 };

 socket.onclose=()=>{
  statusBox.textContent="ارتباط بازی قطع شد.";
 };
 socket.onerror=()=>{
  statusBox.textContent="خطا در اتصال بازی.";
 };
}

function updateMovement(delta){
 if(!myPlayer)return;

 let forward=0,side=0;

 if(keys["w"]||keys["ArrowUp"])forward=1;
 if(keys["s"]||keys["ArrowDown"])forward=-1;
 if(keys["a"])side=-1;
 if(keys["d"])side=1;

 const speed=9*delta;

 const dx=(side*Math.cos(cameraAngle)+
           forward*Math.sin(cameraAngle))*speed;

 const dz=(-forward*Math.cos(cameraAngle)+
           side*Math.sin(cameraAngle))*speed;

 myPlayer.position.x=Math.max(-45,Math.min(45,myPlayer.position.x+dx));
 myPlayer.position.z=Math.max(-45,Math.min(45,myPlayer.position.z+dz));

 camera.position.set(
  myPlayer.position.x+Math.sin(cameraAngle)*12,
  9,
  myPlayer.position.z+Math.cos(cameraAngle)*12
 );
 camera.lookAt(
  myPlayer.position.x,
  1.5,
  myPlayer.position.z
 );

 const now=Date.now();
 if(socket && socket.readyState===1 && now-lastSend>80){
  socket.send(JSON.stringify({
   x:myPlayer.position.x,
   z:myPlayer.position.z
  }));
  lastSend=now;
 }
}

function animate(){
 requestAnimationFrame(animate);
 const delta=Math.min(clock.getDelta(),0.05);
 updateMovement(delta);
 renderer.render(scene,camera);
}

window.addEventListener("keydown",e=>{
 keys[e.key.toLowerCase()]=true;
 if(["ArrowLeft","ArrowRight"].includes(e.key)){
  cameraAngle+=(e.key==="ArrowLeft"?1:-1)*0.08;
 }
});

window.addEventListener("keyup",e=>{
 keys[e.key.toLowerCase()]=false;
});

window.addEventListener("resize",()=>{
 if(!camera)return;
 camera.aspect=window.innerWidth/window.innerHeight;
 camera.updateProjectionMatrix();
 renderer.setSize(window.innerWidth,window.innerHeight);
});

createWorld();
animate();

document.getElementById("startBtn").onclick=()=>{
 const name=document.getElementById("nickname").value.trim();
 if(name.length<2){
  statusBox.textContent="یک نام نمایشی حداقل دو حرفی وارد کن.";
  return;
 }
 connectGame(name);
};

// -----------------------------
// صدای زنده LiveKit
// -----------------------------

let voiceRoom=null;
let microphoneOn=false;

document.getElementById("voiceBtn").onclick=async()=>{
 const btn=document.getElementById("voiceBtn");
 btn.disabled=true;
 statusBox.textContent="در حال اتصال به اتاق صدا...";

 try{
  const roomCode=prompt("رمز اتاق را از معلم بگیر:");
  if(!roomCode)throw new Error("رمز اتاق وارد نشد.");

  const response=await fetch("/api/voice-token",{
   method:"POST",
   headers:{"Content-Type":"application/json"},
   body:JSON.stringify({
    name:document.getElementById("nickname").value.trim(),
    room_code:roomCode
   })
  });

  const data=await response.json();
  if(!response.ok)throw new Error(data.detail||"خطای دریافت توکن");

  const {Room,RoomEvent}=await import(
   "https://cdn.jsdelivr.net/npm/livekit-client/+esm"
  );

  voiceRoom=new Room();

  voiceRoom.on(RoomEvent.TrackSubscribed,(track)=>{
   if(track.kind==="audio"){
    const audio=track.attach();
    audio.autoplay=true;
    document.body.appendChild(audio);
   }
  });

  await voiceRoom.connect(data.server_url,data.token);

  // میکروفون ابتدا خاموش می‌ماند.
  document.getElementById("muteBtn").disabled=false;
  document.getElementById("muteBtn").textContent="روشن کردن میکروفون";
  btn.textContent="اتصال برقرار شد";
  statusBox.textContent="به اتاق صوتی وصل شدی. میکروفون خاموش است.";
 }catch(error){
  statusBox.textContent="صدا: "+error.message;
  btn.disabled=false;
 }
};

document.getElementById("muteBtn").onclick=async()=>{
 if(!voiceRoom)return;

 try{
  microphoneOn=!microphoneOn;
  await voiceRoom.localParticipant.setMicrophoneEnabled(microphoneOn);

  document.getElementById("muteBtn").textContent=
   microphoneOn?"قطع میکروفون":"روشن کردن میکروفون";
 }catch(error){
  microphoneOn=false;
  statusBox.textContent="خطای میکروفون: "+error.message;
 }
};
</script>
</body>
</html>
"""

@app.get("/", response_class=HTMLResponse)
async def home():
    return HTMLResponse(PAGE)


# -----------------------------
# ارتباط چندنفره
# -----------------------------

async def broadcast(message, exclude=None):
    dead = []

    for pid, ws in list(connections.items()):
        if pid == exclude:
            continue
        try:
            await ws.send_json(message)
        except Exception:
            dead.append(pid)

    for pid in dead:
        connections.pop(pid, None)
        players.pop(pid, None)


@app.websocket("/ws")
async def game_socket(ws: WebSocket, name: str = "بازیکن"):
    await ws.accept()

    if len(connections) >= MAX_PLAYERS:
        await ws.close(code=1008)
        return

    player_id = uuid.uuid4().hex[:12]
    safe_name = "".join(
        c for c in name if c.isalnum() or c in " _-"
    )[:20] or "بازیکن"

    connections[player_id] = ws
    players[player_id] = {
        "name": safe_name,
        "x": 0,
        "z": 0
    }

    await ws.send_json({
        "type": "welcome",
        "id": player_id,
        "players": {
            pid: p for pid, p in players.items()
            if pid != player_id
        }
    })

    await broadcast({
        "type": "player_joined",
        "id": player_id,
        "player": players[player_id]
    }, exclude=player_id)

    await broadcast({
        "type": "count",
        "value": len(connections)
    })

    try:
        while True:
            data = await ws.receive_json()

            x = max(-45, min(45, float(data.get("x", 0))))
            z = max(-45, min(45, float(data.get("z", 0))))

            players[player_id]["x"] = x
            players[player_id]["z"] = z

            await broadcast({
                "type": "player_moved",
                "id": player_id,
                "x": x,
                "z": z
            }, exclude=player_id)

    except (WebSocketDisconnect, ValueError, TypeError):
        pass
    finally:
        connections.pop(player_id, None)
        players.pop(player_id, None)

        await broadcast({
            "type": "player_left",
            "id": player_id
        })

        await broadcast({
            "type": "count",
            "value": len(connections)
        })


# -----------------------------
# صدور توکن صوتی
# -----------------------------

class VoiceRequest(BaseModel):
    name: str
    room_code: str


@app.post("/api/voice-token")
async def voice_token(body: VoiceRequest):
    from livekit import api

    expected_code = os.getenv("VOICE_ROOM_CODE")
    server_url = os.getenv("LIVEKIT_URL")
    api_key = os.getenv("LIVEKIT_API_KEY")
    api_secret = os.getenv("LIVEKIT_API_SECRET")

    if not all([expected_code, server_url, api_key, api_secret]):
        raise HTTPException(
            status_code=503,
            detail="تنظیمات سرویس صوتی هنوز کامل نشده است."
        )

    if body.room_code != expected_code:
        raise HTTPException(status_code=403, detail="رمز اتاق اشتباه است.")

    identity = uuid.uuid4().hex

    token = (
        api.AccessToken(api_key, api_secret)
        .with_identity(identity)
        .with_name("Student")
        .with_ttl(__import__("datetime").timedelta(minutes=30))
        .with_grants(api.VideoGrants(
            room_join=True,
            room=ROOM_NAME,
            can_publish=True,
            can_subscribe=True
        ))
    )

    return {
        "server_url": server_url,
        "token": token.to_jwt()
    }


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "players": len(connections),
        "room": ROOM_NAME
    }
