// Integration test of the actual standalone file. Only the test needs Playwright.
const { chromium } = require('playwright');
const { pathToFileURL } = require('node:url');
const assert = require('node:assert/strict');
const path = require('node:path');
const output = path.resolve(__dirname,'../../target/skyreef');
const url = pathToFileURL(path.join(output,'Skyreef.html')).href;

async function test(browser) {
  const errors = [];
  const page = await browser.newPage({viewport:{width:1280,height:800}});
  page.on('pageerror',e=>errors.push(e.message));
  page.on('request',req=>{ if(!req.url().startsWith('file:')) errors.push('Nonlocal request '+req.url()) });
  await page.goto(url);
  await page.waitForFunction(()=>Number.isFinite(drawn));
  await page.screenshot({path:path.join(output,'preview.png')});
  assert.deepEqual(errors,[]);
  assert.equal(await page.evaluate(()=>stones.length),3);
  assert.equal(await page.evaluate(()=>bf.clear(cells,...position)),true);
  assert.equal(await page.evaluate(()=>view.getContext('webgl2').getError()),0);
  await page.click('#entry');
  await page.waitForFunction(()=>document.pointerLockElement || fallback);
  const dragMode=await page.evaluate(()=>fallback);
  console.log('Mouse mode:',dragMode?'drag':'pointer lock');
  const yaw0=await page.evaluate(()=>yaw);
  await page.mouse.move(640,400);
  if(dragMode) await page.mouse.down();
  await page.mouse.move(684,428);
  if(dragMode) await page.mouse.up();
  await page.waitForFunction(y=>yaw!==y,yaw0);
  assert.equal(await page.evaluate(()=>edits.size),0);
  await page.mouse.move(640,400);
  await page.keyboard.press('4');
  assert.equal(await page.evaluate(()=>slot),4);
  await page.keyboard.press('f');
  const before = await page.evaluate(()=>numbers(position));
  await page.keyboard.down('Space');
  await page.waitForFunction(y=>Number(position[1])>y+440,before[1]);
  await page.keyboard.up('Space');
  await page.keyboard.down('w');
  await page.waitForFunction(z=>Number(position[2])<z-500,before[2]);
  await page.keyboard.up('w');
  await page.keyboard.press('r');
  assert.equal(await page.evaluate(()=>flying),false);

  // Use a fixed camera for an exact end-to-end edit and reload.
  const target = await page.evaluate(()=>{
    pitch=-.87; yaw=0;
    const [id,hit,near]=aim();
    return [Number(id),index(...numbers(hit)),index(...numbers(near))];
  });
  assert(target[0]>0);
  const read = i=>page.evaluate(i=>cells[i],i);
  const previous = await read(target[2]);
  await page.mouse.click(640,400,{button:'right'});
  assert.equal(await read(target[2]),4,'place with secondary mouse button');
  await page.mouse.click(640,400);
  assert.equal(await read(target[2]),0,'remove with primary mouse button');
  await page.keyboard.press('z');
  assert.equal(await read(target[2]),4);
  await page.keyboard.press('z');
  assert.equal(await read(target[2]),previous);
  await page.keyboard.press('q');
  assert.equal(await read(target[1]),0);
  await page.keyboard.press('z');
  assert.equal(await read(target[1]),target[0]);
  await page.keyboard.press('e');
  assert.equal(await read(target[2]),4);
  await page.keyboard.press('h');
  assert.equal(await page.isVisible('#pause'),true);
  await page.reload();
  assert.equal(await read(target[2]),4,'edited block persists');
  assert.equal(await page.evaluate(()=>slot),4);
  await page.keyboard.press('f');

  // Approach each pedestal from above its platform. Exercise real aiming and editing.
  for(let i=0;i<3;i++) {
    const aimId=await page.evaluate(i=>{
      const [x,y,z]=stones[i];
      position=fixed([x+.5,y-1,z+2.5]); velocity=0n; yaw=0; pitch=-.055;
      if(!bf.clear(cells,...position)) throw Error('blocked pedestal '+i);
      return Number(aim()[0]);
    },i);
    assert.equal(aimId,10);
    await page.keyboard.press('q');
    assert.equal(await page.textContent('#count'),(i+1)+' / 3');
  }
  await page.keyboard.press('z');
  assert.equal(await page.textContent('#count'),'2 / 3');
  await page.keyboard.press('q');
  await page.reload();
  assert.equal(await page.textContent('#count'),'3 / 3');

  const physics=await page.evaluate(()=>{
    const field=new Uint8Array(cells.length);
    field.fill(1,plane*9,plane*10);
    for(let y=10;y<=12;y++) field[index(6,y,4)]=2;
    const still=[0n,0n,0n], east=[4096n,0n,0n];
    let p=fixed([4.5,10,4.5]), v=0n;
    const run=(motion,jump)=>{[p,v]=bf.tick(field,p,v,motion,jump,false,false)};
    run(still,1n);
    const jumped=p[1]>40960n;
    for(let i=0;i<90;i++) run(still,0n);
    const landed=p[1]===40960n && v===0n;
    for(let i=0;i<60;i++) run(east,0n);
    const stopped=p[0]>5n*4096n && p[0]+1160n<6n*4096n;
    field.fill(0);
    for(let i=0;i<160;i++) run(still,0n);
    const afloat=Number(p[1]+6580n)/4096>8.58 && Number(p[1])/4096<8.58;
    return {jumped,landed,stopped,afloat};
  });
  assert.deepEqual(physics,{jumped:true,landed:true,stopped:true,afloat:true});
  assert.equal(await page.evaluate(()=>view.getContext('webgl2').getError()),0);
  assert.deepEqual(errors,[]);
  await page.close();

  const touch=await browser.newPage({hasTouch:true,isMobile:true,viewport:{width:390,height:844}});
  touch.on('pageerror',e=>errors.push(e.message));
  await touch.goto(url);
  await touch.tap('#entry');
  await touch.tap('[data-key=KeyF]');
  assert(await touch.evaluate(()=>flying));
  await touch.tap('button[aria-label="Coral bloom"]');
  assert.equal(await touch.evaluate(()=>slot),6);
  await touch.screenshot({path:path.join(output,'touch.png')});
  assert.deepEqual(errors,[]);
  await touch.close();
  console.log('Passed offline launch, input, flight, editing, undo, save/load, three shrines, physics and touch controls.');
}

(async()=>{
  const browser=await chromium.launch(process.argv.includes('--chromium')
    ? {channel:'chromium'} : {args:['--enable-unsafe-swiftshader','--use-angle=swiftshader']});
  try { await test(browser) } finally { await browser.close() }
})().catch(e=>{console.error(e);process.exitCode=1});
