
import * as THREE from 'https://cdn.jsdelivr.net/npm/three@0.160.0/build/three.module.js';

const $ = (id) => document.getElementById(id);
const canvas = $('gameCanvas');
const isTouch = matchMedia('(pointer:coarse)').matches || navigator.maxTouchPoints > 0;

const SKINS = {
  ocean: 0x397da8,
  forest: 0x477b50,
  royal: 0x7653a6,
  sunset: 0xc36d42,
  rose: 0xb65f79,
  gold: 0xb18a3d,
  violet: 0x5367a8
};

const BLOCK_COLORS = {
  grass: 0x64a844,
  stone: 0x888888,
  wood: 0x946331,
  brick: 0x9d4c3b,
  glass: 0x9ad8ed,
  sand: 0xd9c27a,
  planks: 0xb88a5f
};

let selectedSkin = 'ocean';
let selectedBlock = 'grass';
let localId = null;
let playerName = 'دانش‌آموز';

let socket = null;
let reconnectTimer = null;
let reconnectDelay = 1000;
let gameStarted = false;
let voiceEnabled = false;
let voiceStream = null;
let config = { iceServers: [] };

let yaw = 0;
let pitch = 0.22;
let jumpVelocity = 0;
let onGround = true;
let lastFrame = performance.now();
let lastNetwork = 0;
let toastTimer = null;

const keys = new Set();
const remotePlayers = new Map();
const blockMeshes = new Map();
const voicePeers = new Map();

const worldSolids = [];
const rayObjects = [];

const input = { x: 0, z: 0 };

const player = {
  x: 0,
  y: 0,
  z: 8,
  walk: false
};

// ------------------------------------
// Scene
// ------------------------------------

const scene = new THREE.Scene();

scene.background = new THREE.Color(0x91c8e3);
scene.fog = new THREE.Fog(0x91c8e3, 65, 155);

const camera = new THREE.PerspectiveCamera(
  72,
  innerWidth / innerHeight,
  0.1,
  220
);

const renderer = new THREE.WebGLRenderer({
  canvas,
  antialias: !isTouch,
  powerPreference: 'high-performance'
});

renderer.setPixelRatio(
  Math.min(devicePixelRatio, isTouch ? 1.25 : 1.7)
);

renderer.setSize(innerWidth, innerHeight, false);
renderer.shadowMap.enabled = !isTouch;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;
renderer.outputColorSpace = THREE.SRGBColorSpace;

scene.add(
  new THREE.HemisphereLight(
    0xe4f6ff,
    0x59664b,
    1.35
  )
);

const sun = new THREE.DirectionalLight(0xffe6bd, 1.2);

sun.position.set(-35, 65, 35);
sun.castShadow = !isTouch;
sun.shadow.mapSize.set(1024, 1024);

scene.add(sun);

// ------------------------------------
// Materials and objects
// ------------------------------------

function material(color, extra = {}) {
  return new THREE.MeshStandardMaterial({
    color,
    roughness: 0.88,
    ...extra
  });
}

const mats = {
  grass: material(0x5d9c40),
  grassTop: material(0x71ae4c),
  soil: material(0x795133),
  stone: material(0x888888),
  brick: material(0xa34b3c),
  wood: material(0x8b5a2e),
  plank: material(0xb78b5d),
  glass: material(0xa5dced, {
    transparent: true,
    opacity: 0.35
  }),
  dark: material(0x183a34),
  chalk: material(0x253b32),
  gold: material(0xd2a64e),
  white: material(0xe4dfd1),
  path: material(0xc0ad83)
};

const unitBox = new THREE.BoxGeometry(1, 1, 1);

function addBox(
  x, y, z,
  w, h, d,
  mat,
  collide = true,
  ray = true
) {
  const mesh = new THREE.Mesh(
    new THREE.BoxGeometry(w, h, d),
    mat
  );

  mesh.position.set(x, y, z);
  mesh.castShadow = true;
  mesh.receiveShadow = true;

  scene.add(mesh);

  if (collide) {
    worldSolids.push({
      minX: x - w / 2,
      maxX: x + w / 2,
      minY: y - h / 2,
      maxY: y + h / 2,
      minZ: z - d / 2,
      maxZ: z + d / 2
    });
  }

  if (ray) rayObjects.push(mesh);

  return mesh;
}

function addLabel(text, x, y, z, width = 5) {
  const c = document.createElement('canvas');

  c.width = 512;
  c.height = 128;

  const ctx = c.getContext('2d');

  ctx.fillStyle = '#132a2e';
  ctx.fillRect(0, 0, 512, 128);

  ctx.strokeStyle = '#e8c982';
  ctx.lineWidth = 7;
  ctx.strokeRect(4, 4, 504, 120);

  ctx.fillStyle = '#fff0c8';
  ctx.font = 'bold 54px Tahoma';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillText(text, 256, 66);

  const tex = new THREE.CanvasTexture(c);

  const sprite = new THREE.Sprite(
    new THREE.SpriteMaterial({
      map: tex,
      transparent: true
    })
  );

  sprite.position.set(x, y, z);
  sprite.scale.set(width, width * 0.25, 1);

  scene.add(sprite);

  return sprite;
}

// ------------------------------------
// School environment
// ------------------------------------

const ground = new THREE.Mesh(
  new THREE.PlaneGeometry(150, 150),
  mats.grass
);

ground.rotation.x = -Math.PI / 2;
ground.receiveShadow = true;

scene.add(ground);
rayObjects.push(ground);

// Entrance paths

addBox(0, 0.015, 8, 7, 0.035, 42, mats.path, false, true);
addBox(0, 0.02, -8, 28, 0.04, 8, mats.path, false, true);

// Main building

addBox(0, 2, -23, 34, 4, 0.7, mats.brick, true, true);
addBox(-17, 2, -10, 0.7, 4, 27, mats.brick, true, true);
addBox(17, 2, -10, 0.7, 4, 27, mats.brick, true, true);
addBox(-10, 2, 3, 14, 4, 0.7, mats.brick, true, true);
addBox(10, 2, 3, 14, 4, 0.7, mats.brick, true, true);

addBox(0, 4.1, -10, 34, 0.25, 27, mats.stone, true, true);
addBox(0, 4.35, -10, 35, 0.18, 28, mats.gold, false, true);

// Windows

for (const x of [-13, -8, 8, 13]) {
  addBox(x, 2.4, -23.42, 2.7, 1.8, 0.12, mats.glass, false, true);
  addBox(x, 2.4, 3.42, 2.7, 1.8, 0.12, mats.glass, false, true);
}

// Classroom

addBox(0, 2.3, -21.9, 8, 2.3, 0.25, mats.chalk, false, true);

addLabel('کلاس یادگیری', 0, 2.4, -21.72, 6);

addBox(0, 1, -18.5, 3.2, 0.25, 1.5, mats.wood, true, true);

for (let r = 0; r < 3; r++) {
  for (let c = 0; c < 4; c++) {
    const x = -10 + c * 6.7;
    const z = -15 + r * 5.2;

    addBox(x, 0.85, z, 2.2, 0.22, 1.35, mats.plank, true, true);

    addBox(x, 0.43, z, 0.16, 0.85, 0.16, mats.wood, true, false);

    addBox(
      x - 0.8,
      0.43,
      z,
      0.16,
      0.85,
      0.16,
      mats.wood,
      true,
      false
    );

    addBox(
      x,
      0.48,
      z + 1.35,
      1.4,
      0.18,
      0.9,
      mats.wood,
      true,
      true
    );
  }
}

// Garden

for (const x of [-12, 12]) {
  addBox(x, 0.16, 13, 5, 0.3, 4, mats.soil, false, true);

  for (let n = 0; n < 3; n++) {
    addBox(
      x - 1.3 + n * 1.3,
      0.38,
      13,
      0.75,
      0.22,
      0.75,
      mats.grassTop,
      false,
      true
    );
  }
}

// Trees

for (const x of [-23, -17, 17, 23]) {
  addBox(x, 1.25, 18, 0.7, 2.5, 0.7, mats.wood, true, true);
  addBox(x, 3.0, 18, 3.4, 2.4, 3.4, mats.grassTop, false, true);
  addBox(x, 4.2, 18, 2.2, 1.4, 2.2, mats.grass, false, true);
}

// Benches

for (const x of [-8, 0, 8]) {
  addBox(x, 0.55, 10, 3.8, 0.25, 1.1, mats.wood, true, true);
  addBox(x, 0.85, 10.45, 3.8, 0.5, 0.2, mats.wood, true, true);
}

addLabel('به VESAWORLD خوش آمدید', 0, 5, -25, 10);

// Guide board

addBox(7, 1.5, 5, 0.25, 3, 4, mats.wood, true, true);

addBox(
  6.82,
  1.7,
  5,
  0.08,
  2.3,
  3.5,
  mats.chalk,
  false,
  true
);

addLabel('ساخت و کشف', 6.5, 2.2, 4.85, 3.2);

// ------------------------------------
// Player avatar
// ------------------------------------

function makeAvatar(color, name) {
  const group = new THREE.Group();

  const skin = material(0xd9aa83);
  const shirt = material(color);
  const pants = material(0x273c59);
  const hair = material(0x493326);

  const eye = new THREE.MeshBasicMaterial({
    color: 0x171717
  });

  function part(w, h, d, mat, x, y, z) {
    const m = new THREE.Mesh(
      new THREE.BoxGeometry(w, h, d),
      mat
    );

    m.position.set(x, y, z);
    m.castShadow = true;

    group.add(m);

    return m;
  }

  part(0.62, 0.72, 0.34, shirt, 0, 1.08, 0);
  part(0.66, 0.66, 0.66, skin, 0, 1.8, 0);
  part(0.68, 0.16, 0.68, hair, 0, 2.17, 0);

  part(0.09, 0.08, 0.035, eye, -0.16, 1.86, -0.34);
  part(0.09, 0.08, 0.035, eye, 0.16, 1.86, -0.34);

  const armL = part(0.24, 0.68, 0.26, shirt, -0.43, 1.08, 0);
  const armR = part(0.24, 0.68, 0.26, shirt, 0.43, 1.08, 0);

  const legL = part(0.27, 0.7, 0.28, pants, -0.17, 0.35, 0);
  const legR = part(0.27, 0.7, 0.28, pants, 0.17, 0.35, 0);

  const labelCanvas = document.createElement('canvas');

  labelCanvas.width = 384;
  labelCanvas.height = 96;

  const ctx = labelCanvas.getContext('2d');

  ctx.fillStyle = '#10272d';
  ctx.fillRect(0, 0, 384, 96);

  ctx.fillStyle = '#f7e6bd';
  ctx.font = 'bold 38px Tahoma';
  ctx.textAlign = 'center';

  ctx.fillText(String(name).slice(0, 18), 192, 62);

  const tag = new THREE.Sprite(
    new THREE.SpriteMaterial({
      map: new THREE.CanvasTexture(labelCanvas),
      transparent: true
    })
  );

  tag.position.y = 2.65;
  tag.scale.set(2.4, 0.6, 1);

  group.add(tag);

  return {
    group,
    armL,
    armR,
    legL,
    legR
  };
}

const localAvatar = makeAvatar(SKINS.ocean, playerName);
scene.add(localAvatar.group);

// ------------------------------------
// Blocks
// ------------------------------------

function blockKey(b) {
  return `${b.x},${b.y},${b.z}`;
}

function addWorldBlock(b) {
  if (
    !b ||
    !Number.isInteger(b.x) ||
    !Number.isInteger(b.y) ||
    !Number.isInteger(b.z) ||
    !BLOCK_COLORS[b.kind]
  ) return;

  const key = blockKey(b);

  if (blockMeshes.has(key)) return;

  const mat = b.kind === 'glass'
    ? material(BLOCK_COLORS.glass, {
        transparent: true,
        opacity: 0.45
      })
    : material(BLOCK_COLORS[b.kind]);

  const mesh = new THREE.Mesh(unitBox, mat);

  mesh.position.set(b.x, b.y + 0.5, b.z);
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  mesh.userData.block = b;

  scene.add(mesh);

  rayObjects.push(mesh);
  blockMeshes.set(key, mesh);
}

function removeWorldBlock(x, y, z) {
  const key = `${x},${y},${z}`;
  const mesh = blockMeshes.get(key);

  if (!mesh) return;

  scene.remove(mesh);

  rayObjects.splice(rayObjects.indexOf(mesh), 1);

  mesh.geometry.dispose();
  mesh.material.dispose();

  blockMeshes.delete(key);
}

// ------------------------------------
// Remote players
// ------------------------------------

function createRemotePlayer(data) {
  if (!data || !data.id || data.id === localId) return;

  let p = remotePlayers.get(data.id);

  if (!p) {
    p = makeAvatar(
      Number(data.color) || SKINS[data.skin] || SKINS.ocean,
      data.name || 'بازیکن'
    );

    scene.add(p.group);

    remotePlayers.set(data.id, {
      ...p,
      id: data.id,
      name: data.name || 'بازیکن',
      voice: !!data.voice,
      target: {
        x: data.x || 0,
        y: data.y || 0,
        z: data.z || 0,
        yaw: data.yaw || 0
      }
    });
  } else {
    p.name = data.name || p.name;
    p.voice = !!data.voice;

    p.target = {
      x: data.x || 0,
      y: data.y || 0,
      z: data.z || 0,
      yaw: data.yaw || 0
    };
  }
}

function removeRemotePlayer(id) {
  const p = remotePlayers.get(id);

  if (!p) return;

  scene.remove(p.group);

  for (const child of p.group.children) {
    if (child.geometry) child.geometry.dispose();
  }

  remotePlayers.delete(id);
  closeVoicePeer(id);
}

// ------------------------------------
// UI helpers
// ------------------------------------

function showToast(message) {
  const el = $('toast');

  el.textContent = message;
  el.classList.add('show');

  clearTimeout(toastTimer);

  toastTimer = setTimeout(
    () => el.classList.remove('show'),
    2200
  );
}

function setStatus(message) {
  $('connectionStatus').textContent = message;
}

function updateOnline() {
  $('onlineCount').textContent = String(remotePlayers.size + 1);
}

function addChat(name, text, system = false) {
  const row = document.createElement('p');

  row.className = system ? 'system-message' : 'message';

  if (system) {
    row.textContent = text;
  } else {
    const b = document.createElement('b');
    const span = document.createElement('span');

    b.textContent = `${name}:`;
    span.textContent = text;

    row.append(b, span);
  }

  const box = $('messages');

  box.appendChild(row);

  while (box.children.length > 70) {
    box.removeChild(box.firstChild);
  }

  box.scrollTop = box.scrollHeight;
}

function send(data) {
  if (socket && socket.readyState === WebSocket.OPEN) {
    socket.send(JSON.stringify(data));
  }
}

// ------------------------------------
// Server connection
// ------------------------------------

async function getConfig() {
  try {
    const r = await fetch('/api/config', {
      cache: 'no-store'
    });

    if (r.ok) {
      config = await r.json();
    }
  } catch (e) {
    config = { iceServers: [] };
  }
}

function connect() {
  clearTimeout(reconnectTimer);

  if (!gameStarted) return;

  const protocol = location.protocol === 'https:'
    ? 'wss:'
    : 'ws:';

  const query = new URLSearchParams({
    name: playerName,
    skin: selectedSkin
  });

  socket = new WebSocket(
    `${protocol}//${location.host}/ws?${query}`
  );

  setStatus('در حال اتصال…');

  socket.addEventListener('open', () => {
    reconnectDelay = 1000;

    setStatus('متصل');
    showToast('به دنیا متصل شدی');
  });

  socket.addEventListener('message', async event => {
    let msg;

    try {
      msg = JSON.parse(event.data);
    } catch {
      return;
    }

    handleMessage(msg);
  });

  socket.addEventListener('close', () => {
    setStatus('ارتباط قطع شد؛ تلاش مجدد…');

    if (gameStarted) {
      reconnectTimer = setTimeout(connect, reconnectDelay);

      reconnectDelay = Math.min(
        reconnectDelay * 1.7,
        15000
      );
    }
  });

  socket.addEventListener('error', () => {
    setStatus('مشکل در اتصال');
  });
}

// ------------------------------------
// Server messages
// ------------------------------------

function handleMessage(msg) {
  switch (msg.type) {
    case 'welcome':
      localId = msg.id;

      for (const p of msg.players || []) {
        createRemotePlayer(p);
      }

      for (const b of msg.blocks || []) {
        addWorldBlock(b);
      }

      updateOnline();
      setStatus('آنلاین');
      break;

    case 'player_joined':
      createRemotePlayer(msg.player);
      updateOnline();

      addChat(
        'سامانه',
        `${msg.player?.name || 'بازیکن'} وارد دنیا شد.`,
        true
      );
      break;

    case 'player_left':
      removeRemotePlayer(msg.id);
      updateOnline();
      break;

    case 'state': {
      const p = remotePlayers.get(msg.id);

      if (p) {
        p.target = {
          x: msg.x,
          y: msg.y,
          z: msg.z,
          yaw: msg.yaw
        };
      }

      break;
    }

    case 'block_place':
      addWorldBlock(msg.block);
      break;

    case 'block_remove':
      removeWorldBlock(msg.x, msg.y, msg.z);
      break;

    case 'chat':
      addChat(msg.name || 'بازیکن', msg.text || '');
      break;

    case 'voice_state': {
      const p = remotePlayers.get(msg.id);

      if (p) p.voice = !!msg.enabled;

      if (!msg.enabled) {
        closeVoicePeer(msg.id);
      } else if (voiceEnabled && localId && localId < msg.id) {
        createVoicePeer(msg.id, true);
      }

      break;
    }

    case 'signal':
      handleSignal(msg.from, msg.signal);
      break;
  }
}

// ------------------------------------
// Movement
// ------------------------------------

function updateMovement(dt) {
  let forward =
    (keys.has('KeyW') || keys.has('ArrowUp') ? 1 : 0) -
    (keys.has('KeyS') || keys.has('ArrowDown') ? 1 : 0);

  let side =
    (keys.has('KeyD') || keys.has('ArrowRight') ? 1 : 0) -
    (keys.has('KeyA') || keys.has('ArrowLeft') ? 1 : 0);

  forward += input.z;
  side += input.x;

  const length = Math.hypot(forward, side);

  if (length > 1) {
    forward /= length;
    side /= length;
  }

  const speed =
    (keys.has('ShiftLeft') || keys.has('ShiftRight'))
      ? 9.5
      : 6.3;

  const dx =
    (-Math.sin(yaw) * forward + Math.cos(yaw) * side) *
    speed * dt;

  const dz =
    (-Math.cos(yaw) * forward - Math.sin(yaw) * side) *
    speed * dt;

  const radius = 0.32;

  const canMove = (x, z) => {
    if (Math.abs(x) > 68 || Math.abs(z) > 68) {
      return false;
    }

    for (const s of worldSolids) {
      if (player.y + 1.65 < s.minY || player.y > s.maxY) {
        continue;
      }

      if (
        x + radius > s.minX &&
        x - radius < s.maxX &&
        z + radius > s.minZ &&
        z - radius < s.maxZ
      ) {
        return false;
      }
    }

    return true;
  };

  if (canMove(player.x + dx, player.z)) {
    player.x += dx;
  }

  if (canMove(player.x, player.z + dz)) {
    player.z += dz;
  }

  if (keys.has('Space') && onGround) {
    jumpVelocity = 7.1;
    onGround = false;
  }

  player.y += jumpVelocity * dt;
  jumpVelocity -= 19 * dt;

  if (player.y <= 0) {
    player.y = 0;
    jumpVelocity = 0;
    onGround = true;
  }

  player.walk = length > 0.08;

  localAvatar.group.position.set(
    player.x,
    player.y,
    player.z
  );

  localAvatar.group.rotation.y = yaw;

  const stride = player.walk
    ? Math.sin(performance.now() * 0.012) * 0.38
    : 0;

  localAvatar.legL.rotation.x = stride;
  localAvatar.legR.rotation.x = -stride;

  localAvatar.armL.rotation.x = -stride * 0.7;
  localAvatar.armR.rotation.x = stride * 0.7;

  const distance = keys.has('ControlLeft') ? 8 : 6.5;

  const target = new THREE.Vector3(
    player.x + Math.sin(yaw) * distance,
    player.y + 3.1 + pitch * 2,
    player.z + Math.cos(yaw) * distance
  );

  const look = new THREE.Vector3(
    player.x,
    player.y + 1.35,
    player.z
  );

  camera.position.lerp(
    target,
    1 - Math.pow(0.0008, dt)
  );

  camera.lookAt(look);
}

// ------------------------------------
// Network state
// ------------------------------------

function sendState(now) {
  if (now - lastNetwork < 100) return;

  lastNetwork = now;

  send({
    type: 'state',
    x: player.x,
    y: player.y,
    z: player.z,
    yaw,
    walk: player.walk
  });
}

// ------------------------------------
// Block targeting and building
// ------------------------------------

const raycaster = new THREE.Raycaster();

function aim() {
  raycaster.setFromCamera(
    new THREE.Vector2(0, 0),
    camera
  );

  return raycaster
    .intersectObjects(rayObjects, false)
    .filter(hit => hit.object.visible);
}

function buildBlock(action) {
  if (
    !gameStarted ||
    !socket ||
    socket.readyState !== WebSocket.OPEN
  ) {
    return;
  }

  const hits = aim();

  if (!hits.length) {
    showToast('سطحی برای هدف‌گیری پیدا نشد');
    return;
  }

  const hit = hits[0];

  if (action === 'remove') {
    const b = hit.object.userData.block;

    if (!b) {
      showToast('فقط بلوک‌های ساخته‌شده حذف می‌شوند');
      return;
    }

    send({
      type: 'block_remove',
      x: b.x,
      y: b.y,
      z: b.z
    });

    return;
  }

  const normal = hit.face
    ? hit.face.normal.clone().transformDirection(hit.object.matrixWorld)
    : new THREE.Vector3(0, 1, 0);

  const point = hit.point.clone().add(
    normal.multiplyScalar(0.52)
  );

  const bx = Math.round(point.x);
  const by = Math.max(0, Math.floor(point.y + 0.001));
  const bz = Math.round(point.z);

  send({
    type: 'block_place',
    block: {
      x: bx,
      y: by,
      z: bz,
      kind: selectedBlock
    }
  });
}

// ------------------------------------
// Chat
// ------------------------------------

function openChat() {
  $('chatPanel').classList.remove('hidden');
  $('chatInput').focus();
}

function closeChat() {
  $('chatPanel').classList.add('hidden');
  $('chatInput').blur();
}

$('chatToggle').addEventListener('click', openChat);
$('closeChat').addEventListener('click', closeChat);

$('chatForm').addEventListener('submit', e => {
  e.preventDefault();

  const text = $('chatInput').value.trim();

  if (text) {
    send({
      type: 'chat',
      text
    });

    $('chatInput').value = '';
  }

  closeChat();
});

$('chatInput').addEventListener('keydown', e => {
  e.stopPropagation();
});

$('hotbar').addEventListener('click', e => {
  const btn = e.target.closest('[data-kind]');

  if (!btn) return;

  selectedBlock = btn.dataset.kind;

  document.querySelectorAll('.block-slot').forEach(el => {
    el.classList.toggle('selected', el === btn);
  });
});

// ------------------------------------
// Voice chat - WebRTC
// ------------------------------------

function closeVoicePeer(id) {
  const pc = voicePeers.get(id);

  if (pc) {
    pc.close();
    voicePeers.delete(id);
  }
}

function createVoicePeer(id, initiator) {
  if (
    !voiceEnabled ||
    !id ||
    id === localId ||
    voicePeers.has(id)
  ) {
    return;
  }

  const pc = new RTCPeerConnection({
    iceServers: config.iceServers || []
  });

  voicePeers.set(id, pc);

  if (voiceStream) {
    for (const track of voiceStream.getTracks()) {
      pc.addTrack(track, voiceStream);
    }
  } else {
    pc.addTransceiver('audio', {
      direction: 'recvonly'
    });
  }

  pc.onicecandidate = e => {
    if (e.candidate) {
      send({
        type: 'signal',
        to: id,
        signal: {
          candidate: e.candidate
        }
      });
    }
  };

  pc.ontrack = e => {
    let audio = document.getElementById(`audio-${id}`);

    if (!audio) {
      audio = document.createElement('audio');

      audio.id = `audio-${id}`;
      audio.autoplay = true;
      audio.playsInline = true;
      audio.style.display = 'none';

      document.body.appendChild(audio);
    }

    audio.srcObject = e.streams[0];
    audio.play().catch(() => {});
  };

  pc.onconnectionstatechange = () => {
    if (['failed', 'closed'].includes(pc.connectionState)) {
      closeVoicePeer(id);
    }
  };

  if (initiator) {
    pc.createOffer()
      .then(offer => pc.setLocalDescription(offer))
      .then(() => {
        send({
          type: 'signal',
          to: id,
          signal: {
            description: pc.localDescription
          }
        });
      })
      .catch(() => closeVoicePeer(id));
  }
}

async function handleSignal(from, signal) {
  if (!voiceEnabled || !from || !signal) return;

  let pc = voicePeers.get(from);

  if (!pc) {
    createVoicePeer(from, false);
  }

  pc = voicePeers.get(from);

  if (!pc) return;

  try {
    if (signal.description) {
      await pc.setRemoteDescription(signal.description);

      if (signal.description.type === 'offer') {
        const answer = await pc.createAnswer();

        await pc.setLocalDescription(answer);

        send({
          type: 'signal',
          to: from,
          signal: {
            description: pc.localDescription
          }
        });
      }
    } else if (signal.candidate) {
      await pc.addIceCandidate(signal.candidate);
    }
  } catch (e) {
    console.warn('Voice negotiation failed');
  }
}

$('voiceButton').addEventListener('click', async () => {
  if (!navigator.mediaDevices?.getUserMedia) {
    showToast('میکروفون در این مرورگر در دسترس نیست');
    return;
  }

  if (!voiceEnabled) {
    try {
      voiceStream = await navigator.mediaDevices.getUserMedia({
        audio: true
      });

      voiceEnabled = true;

      $('voiceButton').classList.add('active');
      $('voiceButton').textContent = '🎙 میکروفون روشن';

      send({
        type: 'voice_state',
        enabled: true
      });

      for (const [id, p] of remotePlayers) {
        if (p.voice && localId && localId < id) {
          createVoicePeer(id, true);
        }
      }
    } catch (e) {
      showToast('اجازه‌ی استفاده از میکروفون داده نشد');
    }
  } else {
    voiceEnabled = false;

    send({
      type: 'voice_state',
      enabled: false
    });

    if (voiceStream) {
      voiceStream.getTracks().forEach(t => t.stop());
    }

    voiceStream = null;

    for (const id of [...voicePeers.keys()]) {
      closeVoicePeer(id);
    }

    $('voiceButton').classList.remove('active');
    $('voiceButton').textContent = '🎙 میکروفون';
  }
});

// ------------------------------------
// Keyboard controls
// ------------------------------------

window.addEventListener('keydown', e => {
  if (e.target instanceof HTMLInputElement) return;

  if (e.code === 'KeyT') {
    openChat();
    return;
  }

  keys.add(e.code);

  if (
    [
      'Space',
      'ArrowUp',
      'ArrowDown',
      'ArrowLeft',
      'ArrowRight'
    ].includes(e.code)
  ) {
    e.preventDefault();
  }

  if (e.code.startsWith('Digit')) {
    const slot = document.querySelector(
      `.block-slot:nth-child(${Number(e.code.slice(5))})`
    );

    if (slot) slot.click();
  }
});

window.addEventListener('keyup', e => keys.delete(e.code));

window.addEventListener('blur', () => keys.clear());

// ------------------------------------
// Mouse controls
// ------------------------------------

canvas.addEventListener('click', () => {
  if (
    !isTouch &&
    gameStarted &&
    document.pointerLockElement !== canvas
  ) {
    canvas.requestPointerLock?.();
  }
});

document.addEventListener('pointerlockchange', () => {});

document.addEventListener('mousemove', e => {
  if (document.pointerLockElement === canvas) {
    yaw -= e.movementX * 0.0022;

    pitch = Math.max(
      -0.25,
      Math.min(0.75, pitch - e.movementY * 0.0018)
    );
  }
});

canvas.addEventListener('contextmenu', e => {
  e.preventDefault();
});

canvas.addEventListener('mousedown', e => {
  if (!isTouch && gameStarted) {
    if (e.button === 0) buildBlock('remove');
    if (e.button === 2) buildBlock('place');
  }
});

// ------------------------------------
// Touch camera controls
// ------------------------------------

let lookPointer = null;
let lastTouchX = 0;
let lastTouchY = 0;

canvas.addEventListener('pointerdown', e => {
  if (!isTouch || !gameStarted) return;

  if (e.clientX > innerWidth * 0.36) {
    lookPointer = e.pointerId;

    lastTouchX = e.clientX;
    lastTouchY = e.clientY;

    canvas.setPointerCapture(e.pointerId);
  }
});

canvas.addEventListener('pointermove', e => {
  if (!isTouch || e.pointerId !== lookPointer) return;

  const dx = e.clientX - lastTouchX;
  const dy = e.clientY - lastTouchY;

  lastTouchX = e.clientX;
  lastTouchY = e.clientY;

  yaw -= dx * 0.006;

  pitch = Math.max(
    -0.2,
    Math.min(0.7, pitch - dy * 0.004)
  );
});

canvas.addEventListener('pointerup', e => {
  if (e.pointerId === lookPointer) {
    lookPointer = null;
  }
});

// ------------------------------------
// Mobile joystick
// ------------------------------------

const joystick = $('joystick');
const knob = $('joystickKnob');

let joyPointer = null;

joystick.addEventListener('pointerdown', e => {
  joyPointer = e.pointerId;

  joystick.setPointerCapture(e.pointerId);
  moveJoy(e);
});

joystick.addEventListener('pointermove', e => {
  if (e.pointerId === joyPointer) {
    moveJoy(e);
  }
});

function moveJoy(e) {
  const r = joystick.getBoundingClientRect();

  const cx = r.left + r.width / 2;
  const cy = r.top + r.height / 2;

  let dx = e.clientX - cx;
  let dy = e.clientY - cy;

  const max = 36;
  const len = Math.hypot(dx, dy);

  if (len > max) {
    dx = dx / len * max;
    dy = dy / len * max;
  }

  knob.style.transform = `translate(${dx}px,${dy}px)`;

  input.x = dx / max;
  input.z = -dy / max;
}

function resetJoy() {
  joyPointer = null;

  input.x = 0;
  input.z = 0;

  knob.style.transform = 'translate(0,0)';
}

joystick.addEventListener('pointerup', resetJoy);
joystick.addEventListener('pointercancel', resetJoy);

// ------------------------------------
// Mobile buttons
// ------------------------------------

$('jumpButton').addEventListener('pointerdown', e => {
  e.preventDefault();
  keys.add('Space');
});

$('jumpButton').addEventListener('pointerup', () => {
  keys.delete('Space');
});

$('jumpButton').addEventListener('pointercancel', () => {
  keys.delete('Space');
});

$('breakButton').addEventListener('click', () => {
  buildBlock('remove');
});

$('placeButton').addEventListener('click', () => {
  buildBlock('place');
});

// ------------------------------------
// Login and start game
// ------------------------------------

$('skinPicker').addEventListener('click', e => {
  const btn = e.target.closest('[data-skin]');

  if (!btn) return;

  selectedSkin = btn.dataset.skin;

  document.querySelectorAll('.skin-option').forEach(x => {
    x.classList.toggle('selected', x === btn);
  });
});

$('enterButton').addEventListener('click', async () => {
  playerName = (
    $('playerName').value || 'دانش‌آموز'
  )
    .replace(/[<>]/g, '')
    .trim()
    .slice(0, 18) || 'دانش‌آموز';

  localAvatar.group.traverse(o => {
    if (
      o.isMesh &&
      o.material?.color &&
      o.material.color.getHex() === SKINS.ocean
    ) {
      o.material.color.setHex(SKINS[selectedSkin]);
    }
  });

  localAvatar.group.children[0].material.color.setHex(
    SKINS[selectedSkin]
  );

  // Rebuild local avatar with selected shirt color.

  scene.remove(localAvatar.group);

  const avatar = makeAvatar(
    SKINS[selectedSkin],
    playerName
  );

  localAvatar.group = avatar.group;
  localAvatar.armL = avatar.armL;
  localAvatar.armR = avatar.armR;
  localAvatar.legL = avatar.legL;
  localAvatar.legR = avatar.legR;

  scene.add(localAvatar.group);

  $('welcome').classList.add('hidden');
  $('hud').classList.remove('hidden');

  gameStarted = true;

  await getConfig();

  connect();

  if (isTouch) {
    $('desktopHelp').classList.add('hidden');
  }
});

$('leaveButton').addEventListener('click', () => {
  gameStarted = false;
  voiceEnabled = false;

  if (voiceStream) {
    voiceStream.getTracks().forEach(t => t.stop());
  }

  for (const id of [...voicePeers.keys()]) {
    closeVoicePeer(id);
  }

  clearTimeout(reconnectTimer);

  if (socket) socket.close();

  document.exitPointerLock?.();

  $('hud').classList.add('hidden');
  $('welcome').classList.remove('hidden');

  setStatus('خارج از بازی');
});

// ------------------------------------
// Game loop
// ------------------------------------

function animate(now) {
  requestAnimationFrame(animate);

  const dt = Math.min(
    0.05,
    (now - lastFrame) / 1000 || 0.016
  );

  lastFrame = now;

  if (gameStarted) {
    updateMovement(dt);
    sendState(now);

    for (const p of remotePlayers.values()) {
      const t = p.target;

      p.group.position.lerp(
        new THREE.Vector3(t.x, t.y, t.z),
        0.22
      );

      p.group.rotation.y = t.yaw;

      const moving =
        Math.hypot(
          p.group.position.x - t.x,
          p.group.position.z - t.z
        ) > 0.03;

      const stride = moving
        ? Math.sin(now * 0.012) * 0.32
        : 0;

      p.legL.rotation.x = stride;
      p.legR.rotation.x = -stride;
    }
  }

  renderer.render(scene, camera);
}

requestAnimationFrame(animate);

// ------------------------------------
// Window resize
// ------------------------------------

window.addEventListener('resize', () => {
  camera.aspect = innerWidth / innerHeight;

  camera.updateProjectionMatrix();

  renderer.setSize(innerWidth, innerHeight, false);
});

// ------------------------------------
// Browser compatibility
// ------------------------------------

if (!window.WebSocket) {
  $('fatalError').classList.remove('hidden');

  $('fatalError').textContent =
    'مرورگر شما از WebSocket پشتیبانی نمی‌کند. لطفاً از نسخه‌ی جدید مرورگر استفاده کن.';
}
