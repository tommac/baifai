const $ = id => document.getElementById(id);
const view = $('view'), coarse = matchMedia('(pointer:coarse)').matches;
const names = ['Meadow','Limestone','Cedar planks','Red brick','Jade leaves','Coral bloom','Sand','Lantern'];
const keys = new Set(), edits = new Map(), historyLog = [];
const saveKey = 'skyreef.islands.v1';
const seed = 16;
const {cells, stones} = makeWorld(seed);
let position, velocity=0n, yaw, pitch, flying=false, slot=1, soundOn=true;
let started=false, paused=false, canSave=true, lastSave=0, activeTime=0;
let toastTimer, audio, held=0, nextEdit=0, drag=null, fallback=false;

function toast(message, duration=2100) {
  $('toast').textContent=message;
  $('toast').hidden=false;
  clearTimeout(toastTimer);
  toastTimer=setTimeout(()=>$('toast').hidden=true,duration);
}
function tone(freq, duration=.12, gain=.065, delay=0, end=freq) {
  if (!soundOn || !audio) return;
  const osc=audio.createOscillator(), volume=audio.createGain(), t=audio.currentTime+delay;
  osc.type='triangle'; osc.frequency.setValueAtTime(freq,t);
  osc.frequency.exponentialRampToValueAtTime(end,t+duration);
  volume.gain.setValueAtTime(gain,t);
  volume.gain.exponentialRampToValueAtTime(.0001,t+duration);
  osc.connect(volume).connect(audio.destination);
  osc.start(t); osc.stop(t+duration);
}
function enableAudio() {
  if (!soundOn || !window.AudioContext) return;
  audio ||= new AudioContext();
  if (audio.state==='suspended') audio.resume();
}
function showSound() {
  $('sound').classList.toggle('silent',!soundOn);
  $('sound').setAttribute('aria-label',soundOn?'Mute sound':'Enable sound');
}
function toggleSound() {
  soundOn=!soundOn; showSound(); enableAudio(); tone(660); save();
}

// Small isometric swatches in the same material palette as the ray tracer.
function swatch(id) {
  const c=document.createElement('canvas'),ctx=c.getContext('2d');
  c.width=48; c.height=52;
  const rgb=['','78cd4c','ebd2a0','c27b43','d65332','39ac72','fa776f','ffd991','ffab29'];
  function face(i,origin,u,v) {
    ctx.setTransform(...u,...v,...origin);
    for (let y=0;y<8;y++) for (let x=0;x<8;x++) {
      let base=rgb[id], shade=[1.12,.9,.68][i];
      if (i && id===1 && y>=2+(x%3===1?1:0)) base='a46741';
      if (id===3 && (y%3===0 || x===(y<3?5:2))) shade*=.69;
      if (id===4 && (y%3===0 || x%4===(y<3?2:0))) base='eca078';
      if (id===8 && Math.abs(x-3.5)+Math.abs(y-3.5)<=3) base='fffdb4';
      shade*=.91+((x*23+y*87+x*y*17)%29)/140;
      ctx.fillStyle='#'+base.match(/../g).map(p=>Math.min(255,Math.round(parseInt(p,16)*shade)).toString(16).padStart(2,'0')).join('');
      ctx.fillRect(x,y,1.1,1.1);
    }
  }
  face(1,[1,14],[2.85,1.48],[0,2.96]);
  face(2,[24,26],[2.85,-1.48],[0,2.96]);
  face(0,[24,2],[2.85,1.48],[-2.85,1.48]);
  return c;
}
names.forEach((name,i)=>{
  const button=document.createElement('button');
  button.className='slot'; button.title=name+' ('+(i+1)+')';
  button.setAttribute('aria-label',name);
  const number=document.createElement('small'); number.textContent=i+1;
  button.append(swatch(i+1),number);
  button.onclick=()=>{choose(i+1); button.blur()};
  $('belt').append(button);
});
function choose(id) {
  slot=id;
  [...$('belt').children].forEach((b,i)=>b.setAttribute('aria-pressed',i+1===id));
  $('material').textContent=names[id-1];
  tone(340+id*28,.07,.036);
}
function stoneCount() {
  let count=0n;
  for (const v of stones) if (cells[index(...v)]!==10) count=bf.collect(count,10n);
  $('count').textContent=count+' / 3';
  return Number(count);
}
function home() {
  yaw=.025; pitch=-.125; flying=false; velocity=0n;
  // Start on the original hill. Find a free pair of cells if it has been built over.
  for (let k=0;k<plane;k++) {
    const x=(62+k)%size,z=(84+Math.floor(k/size))%size;
    for(let y=46;y>=1;y--) {
      const candidate=fixed([x+.5,y,z+.5]);
      if(cells[index(x,y-1,z)]<16 && cells[index(x,y-1,z)]!==0 && bf.clear(cells,...candidate)) {
        position=candidate;
        $('flight').hidden=true;
        return;
      }
    }
  }
  toast('The home ridge is blocked');
}
function save() {
  if (!canSave || !position) return;
  try {
    localStorage.setItem(saveKey,JSON.stringify({edits:[...edits],position:numbers(position),yaw,pitch,flying,slot,soundOn}));
  } catch {
    canSave=false;
    toast('Storage unavailable · session only');
  }
}
function restore() {
  let data;
  try { data=JSON.parse(localStorage.getItem(saveKey)) }
  catch { canSave=false }
  if (data && Array.isArray(data.edits)) {
    for (const pair of data.edits) {
      if (!Array.isArray(pair)) continue;
      const [i,id]=pair;
      if (Number.isInteger(i) && i>=plane && i<cells.length && Number.isInteger(id) && id>=0 && id<=8) {
        edits.set(i,id); cells[i]=id;
      }
    }
    if (Number.isInteger(data.slot) && data.slot>=1 && data.slot<=8) slot=data.slot;
    soundOn=data.soundOn!==false;
    if (Array.isArray(data.position) && data.position.length===3 && data.position.every(Number.isSafeInteger)
        && bf.clear(cells,...integers(data.position)) && Number.isFinite(data.yaw)
        && Number.isFinite(data.pitch) && Math.abs(data.pitch)<=1.56) {
      position=integers(data.position); yaw=data.yaw; pitch=data.pitch; flying=!!data.flying;
    }
  }
  if(!position) home();
  choose(slot); showSound(); stoneCount();
  $('flight').hidden=!flying;
}
restore();
const gpu=renderer(view,cells,stones);
const eye=()=>[position[0],position[1]+6580n,position[2]];
const forward=()=>bf['vec3.normalize'](fixed([Math.sin(yaw)*Math.cos(pitch),Math.sin(pitch),-Math.cos(yaw)*Math.cos(pitch)]));
const aim=()=>bf.pick(cells,eye(),forward());

function write(v,id,previous) {
  const i=index(...v);
  cells[i]=id;
  if (previous===undefined) edits.delete(i); else edits.set(i,previous);
  gpu.update(...v);
}
function edit(place,repeat=false) {
  if (!started || paused) return;
  const [found,hit,near]=aim();
  if (!found) {
    if(!repeat) toast('Aim at a block within reach',1100);
    return;
  }
  const target=place ? near : hit, v=numbers(target);
  const current=bf.cell(cells,...target);
  const change=bf.edit(position,target,current,place ? BigInt(slot) : 0n);
  if (change<0n) {
    if(!repeat) toast(place?'Leave room for yourself':'The island floor is solid',1000);
    return;
  }
  const undo=[];
  function apply(p,id) {
    const i=index(...p);
    undo.push([p,cells[i],edits.get(i)]);
    write(p,id,id);
  }
  apply(v,Number(change));
  const above=[v[0],v[1]+1,v[2]];
  if (!place && cells[index(...above)]>=16) apply(above,0);
  historyLog.push(undo);
  if(historyLog.length>128) historyLog.shift();
  if (current===10n) {
    const total=stoneCount();
    toast(total===3?'All three sunstones found!':'Sunstone collected · '+total+' / 3',3400);
    [440,554,659,880,1108].slice(0,total===3?5:3).forEach((f,i)=>tone(f,.72,.18,i*.12));
    held=0;
  } else if (place) tone(370,.115,.12,0,102);
  else { tone(186,.16,.15,0,55); tone(95,.11,.1,.036,41) }
  save();
}
function undo() {
  const group=historyLog.at(-1);
  if (!group) return toast('No recent edits');
  for (const [p,id] of group) {
    if (id && id<16 && bf.edit(position,integers(p),0n,1n)<0n)
      return toast('Step away from the block to undo');
  }
  for (const change of historyLog.pop()) write(...change);
  stoneCount(); save(); tone(440); toast('Edit undone',850);
}
function look(dx,dy) {
  yaw=(yaw+dx)%(2*Math.PI);
  pitch=Math.max(-1.555,Math.min(1.555,pitch-dy));
}
const pressed=key=>Number(keys.has(key));
function tick() {
  look(.038*(pressed('ArrowRight')-pressed('ArrowLeft')),.035*(pressed('ArrowDown')-pressed('ArrowUp')));
  const a=pressed('KeyW')-pressed('KeyS'), b=pressed('KeyD')-pressed('KeyA');
  const move=bf['vec3.normalize'](fixed([Math.sin(yaw)*a+Math.cos(yaw)*b,0,-Math.cos(yaw)*a+Math.sin(yaw)*b]));
  const shift=keys.has('ShiftLeft') || keys.has('ShiftRight');
  const lift=BigInt(pressed('Space')-Number(shift && flying));
  [position,velocity]=bf.tick(cells,position,velocity,move,lift,flying,shift);
}
function flight() {
  flying=!flying; velocity=0n;
  $('flight').hidden=!flying;
  toast(flying ? (coarse?'Jump to rise · tap Fly to land':'Space to rise · Shift to descend'):'Walking');
  tone(flying?494:280);
}
function release() { keys.clear(); held=0; drag=null }
function pause() {
  release(); paused=true;
  if (document.pointerLockElement) document.exitPointerLock();
  save();
  $('pause').hidden=false;
  $('resume').textContent=started?'Resume':'Explore';
  $('save').textContent=canSave?'Saved in this browser · Built with BAIFAI':'Session only · Browser storage unavailable';
  $('resume').focus();
}
function start(lock) {
  started=true; paused=false;
  $('pause').hidden=true; $('entry').hidden=true;
  $('material').hidden=false; $('touch').hidden=false;
  document.activeElement?.blur();
  enableAudio();
  if (lock && !coarse && !document.pointerLockElement) {
    if (!view.requestPointerLock) return noLock();
    try {view.requestPointerLock()?.catch(noLock)} catch {noLock()}
  }
}
function noLock() {
  fallback=true;
  toast('Drag to look · Click to mine · Right-click to place',3200);
}
document.addEventListener('pointerlockchange',()=>{
  if(document.pointerLockElement===view) fallback=false;
  else if(started && !paused) pause();
});
document.addEventListener('pointerlockerror',noLock);
document.addEventListener('mousemove',e=>{
  if (document.pointerLockElement===view && !paused) look(e.movementX*.0024,e.movementY*.0024);
});
view.oncontextmenu=e=>e.preventDefault();
view.onpointerdown=e=>{
  if (paused) return;
  if (!started || (!coarse && !document.pointerLockElement && !fallback)) {
    start(true);
    if (e.pointerType!=='touch') return;
  }
  if (e.pointerType==='touch' || fallback) {
    view.setPointerCapture(e.pointerId);
    drag={x:e.clientX,y:e.clientY,id:e.pointerId,distance:0,button:e.ctrlKey?2:e.button};
  } else if (e.button===0 || e.button===2) {
    const place=e.button===2 || e.ctrlKey;
    held=place?2:1; nextEdit=performance.now()+360;
    edit(place);
  }
};
view.onpointermove=e=>{
  if (drag && e.pointerId===drag.id) {
    drag.distance+=Math.hypot(e.clientX-drag.x,e.clientY-drag.y);
    look((e.clientX-drag.x)*.005,(e.clientY-drag.y)*.005);
    drag.x=e.clientX; drag.y=e.clientY;
  }
};
function endPointer(e) {
  if(drag?.id===e.pointerId) {
    if(e.type==='pointerup' && e.pointerType==='mouse' && drag.distance<4 &&
       (drag.button===0 || drag.button===2)) edit(drag.button===2);
    drag=null;
  }
  if(e.pointerType==='mouse') held=0;
}
window.addEventListener('pointerup',endPointer);
window.addEventListener('pointercancel',endPointer);
window.addEventListener('wheel',e=>{
  if (!paused && e.deltaY) choose(1+(slot-1+(e.deltaY>0?1:7))%8);
},{passive:true});
window.addEventListener('keydown',e=>{
  const k=e.code;
  if(e.metaKey || e.altKey || e.ctrlKey) return;
  if (['Escape','KeyH','KeyP'].includes(k)) {
    if (!e.repeat) paused?start(false):pause();
    return;
  }
  if (paused) return;
  if (k==='KeyM') {if (!e.repeat) toggleSound();return}
  if (/^Digit[1-8]$/.test(k)) { choose(Number(k.at(-1))); return }
  if (!/^(Key[WASDQEFRZ]|Space|ShiftLeft|ShiftRight|Arrow(Up|Down|Right|Left))$/.test(k)) return;
  e.preventDefault();
  if (e.repeat) return;
  if(!started) start(false);
  keys.add(k);
  if(k==='KeyF') flight();
  if(k==='KeyQ' || k==='KeyE') edit(k==='KeyE');
  if(k==='KeyZ') undo();
  if(k==='KeyR') {home();toast('Back at the meadow')}
});
window.addEventListener('keyup',e=>keys.delete(e.code));
window.addEventListener('blur',()=>{release(); if(started) save()});
window.addEventListener('pagehide',save);
document.addEventListener('visibilitychange',()=>{if (document.hidden && started) pause()});
$('home').onclick=()=>{home(); start(true)};
$('resume').onclick=$('entry').onclick=()=>start(true);
$('sound').onclick=()=>{toggleSound(); $('sound').blur()};
$('help').onclick=$('quest').onclick=pause;
$('fullscreen').onclick=async()=>{
  try {
    if(document.fullscreenElement) await document.exitFullscreen();
    else await document.documentElement.requestFullscreen();
  } catch {toast('Fullscreen unavailable')}
  $('fullscreen').blur();
};
if (!document.fullscreenEnabled) $('fullscreen').hidden=true;
if (coarse) $('entry').querySelector('span').textContent='Tap to explore';
for(const button of $('touch').querySelectorAll('button')) {
  const key=button.dataset.key;
  button.onpointerdown=e=>{
    button.setPointerCapture(e.pointerId);
    if(key==='KeyF') flight();
    else if(key) keys.add(key);
    else edit(button.dataset.action==='place');
  };
  button.onlostpointercapture=()=>keys.delete(key);
}

const compass=$('compass').getContext('2d');
compass.scale(2,2);
function bearing() {
  const ctx=compass, angle=yaw*180/Math.PI;
  const delta=v=>((v-angle+900)%360)-180;
  ctx.clearRect(0,0,424,58);
  ctx.textAlign='center';
  for (let i=0;i<48;i++) {
    const offset=delta(i*7.5);
    const x=212+offset*3;
    if (x<7 || x>417) continue;
    ctx.globalAlpha=Math.min(1,x/58,(424-x)/58);
    ctx.fillStyle='white';
    if(i%6===0) {
      ctx.font=i%12?'800 13px DM':'900 17px DM';
      ctx.fillText(['N','NE','E','SE','S','SW','W','NW'][i/6],x,18);
    }
    ctx.fillRect(x-1,24,2,i%6===0?10:i%3===0?7:4);
  }
  ctx.globalAlpha=1;
  const [px,,pz]=floating(position);
  for (const [x,y,z] of stones) {
    if (cells[index(x,y,z)]!==10) continue;
    const dir=Math.atan2(x+.5-px,pz-z-.5)*180/Math.PI;
    const sx=212+Math.max(-203,Math.min(203,delta(dir)*3));
    ctx.save();ctx.translate(sx,39);ctx.rotate(Math.PI/4);
    ctx.fillStyle='#ffd465';ctx.strokeStyle='#fff8ca';ctx.lineWidth=1.6;
    ctx.fillRect(-4,-4,8,8);ctx.strokeRect(-4,-4,8,8);ctx.restore();
  }
}
let previous=0,sim=0,drawn=-Infinity,resolution=840,avg=16;
function frame(ms) {
  const dt=Math.min(130,ms-previous); previous=ms;
  requestAnimationFrame(frame);
  if (paused) return;
  const playing=started && !document.hidden;
  if (playing) {
    sim+=dt;
    while(sim>=1000/60) { tick(); sim-=1000/60 }
    if (held && ms>=nextEdit) { nextEdit=ms+180;edit(held===2,true) }
    if (ms-lastSave>4000) {save();lastSave=ms}
    avg=avg*.92+dt*.08;
    if (avg>31) resolution=Math.max(345,resolution*.94);
    else if (avg<20) resolution=Math.min(885,resolution*1.012);
  } else if(ms-drawn<100) return;
  activeTime+=(ms-drawn===Infinity?0:Math.min(140,ms-drawn))/1000;
  drawn=ms;
  const [id,hit]=aim();
  gpu.draw(eye(),forward(),yaw,pitch,id?numbers(hit):[-1,-1,-1],activeTime,Math.round(resolution/45)*45);
  bearing();
}
requestAnimationFrame(frame);
