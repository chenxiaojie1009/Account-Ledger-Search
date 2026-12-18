// 离线触屏回归。仅提供临时样例，不连接现场服务器，也不改动本地目录。
'use strict';
const puppeteer = require('puppeteer-core');
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const root = path.resolve(__dirname, '..', 'www');
const output = path.resolve(__dirname, '..', '验证截图', '平板');
const exe = [process.env.TZ_BROWSER, 'C:/Program Files/Google/Chrome/Application/chrome.exe',
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'].find(p => p && fs.existsSync(p));
const names = ['生产运行记录','设备维护台账','风机巡检记录','安全教育培训','工程验收资料','技术监督档案',
  '海缆运行记录','应急演练记录','消防设备清册','升压站巡检记录','设备缺陷登记','年度检修计划','备品备件清单','运行分析报告','备用'];
const cabinets = Array.from({ length: 6 }, (_, i) => ({
  name: (i + 1) + '号柜', doorType: i % 3 === 2 ? 'single' : 'double',
  shelves: [names, names, names],
  codes: [0,1,2].map(s => names.map((_, j) => j === 14 ? '' : 'S' + (i+1) + s + String(j+1).padStart(2,'0'))),
  dates: [0,1,2].map(() => names.map(() => '2026'))
}));
const user = {username:'demo', displayName:'档案员',role:'viewer'};
const files = ['风机巡检记录表.txt','风电场设备验收报告.pdf','现场照片.jpg'].map((originalName,i) =>
  ({ originalName, mime:['text/plain','application/pdf','image/jpeg'][i], id:i+1, size:23840*(i+1),previewUrl:'/api/preview?ticket=demo',downloadable:false }));
const sample = {login:{token:'demo',user}, me:{user},catalog:{cabinets}, files:{files}, logout:{}};
const delay = ms => new Promise(resolve => setTimeout(resolve,ms));
async function run(browser) {
  fs.mkdirSync(output,{recursive:true});
  const page = await browser.newPage();
  const errors = [];
  page.on('pageerror', e => { errors.push(e.message); console.log(e.message); });
  const size = (width,height) => page.setViewport({width,height,deviceScaleFactor:1,isMobile:true,hasTouch:true});
  await size(1280,800);
  await page.setRequestInterception(true);
  page.on('request', req => {
    const url = new URL(req.url());
    if (url.protocol === 'data:') return req.continue();
    if (url.origin !== 'http://127.0.0.1:10600') return req.abort();
    const p = url.pathname;
    if (p === '/api/preview') return req.respond({contentType:'text/plain',body:'风机巡检记录表\n日期  2026 年 3 月 15 日\n设备运行正常。'});
    if (p.startsWith('/api/')) return req.respond({contentType:'application/json',body:JSON.stringify(sample[p.slice(5)] || {})});
    const file = path.resolve(root,p === '/' ? 'index.html' : p.slice(1));
    if (!file.startsWith(root + path.sep) || !fs.existsSync(file)) return req.respond({status:404});
    const mime = {'.html':'text/html','.css':'text/css','.js':'application/javascript','.png':'image/png','.svg':'image/svg+xml'};
    return req.respond({contentType:mime[path.extname(file)],body:fs.readFileSync(file)});
  });
  const shot = async name => {
    await delay(350);
    await page.screenshot({path:path.join(output,name+'.png')});
    console.log('Verified screen',name);
  };
  const tap = async sel => { await page.waitForSelector(sel,{visible:true,timeout:4000}); await page.tap(sel); };
  const text = sel => page.$eval(sel, el => el.innerText);
  const settled = () => page.waitForFunction(() => !Scene3D.debug().tweenCount,{timeout:6000});
  const fits = async sel => {
    const bad = await page.$$eval(sel, list => list.filter(el => {
      const r = el.getBoundingClientRect();
      return r.width && (r.left < -1 || r.right > innerWidth+1 || r.top < -1 || r.bottom > innerHeight+1);
    }).map(el => el.id || el.className));
    assert.deepEqual(bad, [],'布局越界 ' + bad);
  };
  const tapBox = async key => {
    await settled();
    const pt = await page.evaluate(k => {
      const d = Scene3D.debug(), pos = d.boxWorld(k);
      const p = d.projectWorld(pos[0], pos[1], .275);
      const r = document.querySelector('canvas').getBoundingClientRect();
      return [Math.round(r.x+(p.x+1)*r.width/2), Math.round(r.y+(1-p.y)*r.height/2)];
    }, key);
    await page.touchscreen.tap(...pt);
    await settled();
  };
  await page.goto('http://127.0.0.1:10600/');
  await page.waitForSelector('#loginOk',{timeout:10000});
  assert.equal(await page.$('#splash,#scene canvas,#connecting'),null);
  assert.equal(await page.$eval('#workspace',el=>getComputedStyle(el).visibility),'hidden');
  await page.$eval('#apiInput', el => {el.value='';});
  await shot('01-login');
  await size(960,540);
  await shot('01-login-compact');
  await fits('#loginOk,#apiInput,#userInput');
  await size(960,290);
  await shot('01-login-keyboard');
  await fits('#loginOk,#apiInput,#userInput');
  await size(1280,800);
  await page.evaluate(() => {
    document.querySelector('#userInput').value='demo';
    document.querySelector('#pwInput').value='test';
    document.querySelector('#apiInput').value='127.0.0.1';
  });
  await page.tap('#loginOk');
  await page.waitForFunction(() => window.__app.Scene3D.debug().boxCount === 270, {timeout:15000});
  await delay(3000);
  await shot('02-overview');
  // 双指操作中，即使一根手指停在盒子上也不能选中。
  await page.evaluate(() => {
    const canvas=document.querySelector('#scene canvas');
    const d=Scene3D.debug(), w=d.boxWorld('1-1-7'), pt=d.projectWorld(w[0],w[1],.275);
    const r=canvas.getBoundingClientRect();
    function fire(type,id) {
      canvas.dispatchEvent(new PointerEvent('pointer'+type,{pointerType:'touch',pointerId:id,isPrimary:id === 1,
        clientX:r.x+(pt.x+1)*r.width/2,clientY:r.y+(1-pt.y)*r.height/2,bubbles:true}));
    }
    fire('down',1); fire('down',2); fire('up',2); fire('up',1);
  });
  assert.equal(await page.$eval('#selection',el => el.hidden),true);
  assert.equal(await page.$eval('#btnHome',el => getComputedStyle(el).color),'rgb(255, 255, 255)');
  const distance = () => page.evaluate(() => Scene3D.debug().camera.pos[2]);
  const start = await distance();
  const originalBox = await page.evaluate(() => Scene3D.debug().boxWorld('1-1-7'));
  const checkReset = async () => {
    await settled();
    const state = await page.evaluate(() => {
      const d = Scene3D.debug();
      return [d.markerKey, d.focusKey, d.hoverKey, d.boxWorld('1-1-7'), document.querySelector('#searchInput').value];
    });
    assert.deepEqual(state,[null,null,null,originalBox,'']);
    assert.equal(await text('#viewTitle'),'档案柜总览');
    assert.ok(Math.abs((await distance())-start)<.02);
    assert.equal(await page.$eval('#selection',el=>el.hidden),true);
  };
  await tap('#zoomIn');
  console.log('Tapped zoom controls');
  await settled();
  assert.ok(await distance()<start);
  await tap('#fitView');
  console.log('Fitting overview');
  await settled();
  assert.ok(Math.abs((await distance())-start)<.02);
  assert.equal(await text('#userLabel'),'档案员');
  assert.equal(await page.evaluate(() => Store.find('15').length),18);
  const search = async q => {
    await tap('#searchInput');
    await page.$eval('#searchInput', el => {el.value='';});
    await page.keyboard.sendCharacter(q);
    await delay(250);
  };
  await search('风机');
  await shot('03-suggest');
  await tap('#btnSearch');
  await settled();
  await shot('03-search');
  assert.equal(await page.evaluate(() => Scene3D.debug().markerKey),'0-0-2');
  await tap('#pgNext');
  await settled();
  await tap('#btnBoxDetail');
  await shot('04-details');
  assert.match(await text('.detail-loc'), /第 2 层/);
  assert.equal(await page.$$eval('a[download]', a => a.length),0);
  await tap('[data-act=view]');
  await shot('05-viewer');
  assert.match(await text('.file-text'), /设备运行正常/);
  await page.keyboard.press('Escape');
  await tap('#detailClose');
  assert.match(await text('#pgText'), /2 \/ 18/);
  await tap('#btnClearSearch');
  await settled();
  assert.equal(await page.evaluate(() => Scene3D.debug().markerKey), null);
  await tap('#cabinetNav [data-cab="2"]');
  await settled();
  await shot('06-cabinet');
  await tap('#btnDirectory');
  await tap('[data-shelf="1"]');
  await shot('07-directory');
  await tap('[data-key="2-1-5"]');
  await settled();
  await shot('08-focused');
  assert.equal(await page.evaluate(() => Scene3D.debug().focusKey),'2-1-5');
  await tap('#pgNext');
  await settled();
  assert.equal(await page.evaluate(() => Scene3D.debug().focusKey),'2-1-6');
  await tapBox('2-1-6');
  assert.equal(await page.evaluate(() => Scene3D.debug().focusKey),null);
  await tap('#btnHome');
  await tapBox('1-1-7');
  assert.equal(await page.evaluate(() => Scene3D.debug().focusKey),'1-1-7');
  await tap('#zoomIn');
  await tap('#resetScene');
  await checkReset();
  await tapBox('1-1-7');
  await search('风机');
  await tap('#suggest-2');
  await settled();
  assert.equal(await page.evaluate(() => Scene3D.debug().markerKey),'0-2-2');
  assert.equal(await page.evaluate(() => Scene3D.debug().focusKey),null);
  await tap('#resetScene');
  await checkReset();
  // 安卓麦克风按钮只能请求当前输入法，不触发浏览器或系统识别服务。
  await page.evaluate(() => {
    window.keyboardRequests = 0;
    window.Capacitor = {platform:'android', Plugins:{LedgerInput:{
      showKeyboard: async () => {
        if (document.activeElement.id !== 'searchInput') throw Error('未聚焦搜索框');
        window.keyboardRequests++;
      }
    }}};
    window.SpeechRecognition = class {
      start() { window.webMic = this; }
      abort() { this.onerror({error:'aborted'}); this.onend(); }
    };
  });
  await tap('#btnVoice');
  assert.equal(await page.evaluate(() => window.keyboardRequests),1);
  assert.equal(await page.evaluate(() => !!window.webMic),false);
  assert.equal(await page.$eval('#voiceStatus',el=>el.hidden),true);
  assert.match(await text('#toastWrap'),/键盘上的麦克风/);
  await shot('11-keyboard');
  await page.keyboard.sendCharacter('风 机巡检记录。');
  await page.waitForSelector('#suggest-0',{visible:true});
  await tap('#btnSearch');
  await settled();
  assert.equal(await page.evaluate(() => Scene3D.debug().markerKey),'0-0-2');
  await tap('#btnVoice');
  assert.equal(await page.evaluate(() => window.keyboardRequests),2);
  assert.equal(await page.$eval('#searchInput',el=>el.value),'风机巡检记录');
  await page.keyboard.sendCharacter('S 1001。');
  await page.keyboard.press('Enter');
  await settled();
  assert.equal(await page.evaluate(() => Scene3D.debug().markerKey),'0-0-0');
  await tap('#resetScene');
  await checkReset();
  await page.evaluate(() => {delete window.Capacitor.Plugins.LedgerInput;});
  await tap('#btnVoice');
  assert.equal(await page.evaluate(() => !!window.webMic),false);
  assert.equal(await page.evaluate(() => document.activeElement.id),'searchInput');
  await tap('#resetScene');
  await page.evaluate(() => {delete window.Capacitor;});
  await tap('#btnVoice');
  assert.equal(await page.evaluate(() => webMic.lang),'zh-CN');
  await page.evaluate(() => {
    webMic.onresult({results:[{isFinal:true,0:{transcript:'S 1003'}}]});
    webMic.onend();
  });
  await settled();
  assert.equal(await page.evaluate(() => Scene3D.debug().markerKey),'0-0-2');
  await search('安全教育');
  await tap('#btnVoice');
  await page.evaluate(() => { webMic.onerror({error:'no-speech'}); webMic.onend(); });
  await settled();
  assert.equal(await page.evaluate(() => Scene3D.debug().markerKey),'0-0-2');
  await tap('#btnVoice');
  await page.keyboard.press('Escape');
  assert.equal(await page.$eval('#voiceStatus',el=>el.hidden),true);
  await tap('#resetScene');
  await checkReset();
  for (const [w,h] of [[1024,600],[800,480],[768,1024],[390,844]]) {
    await size(w,h);
    await settled();
    await shot('09-overview-'+w);
    await fits('#searchInput,#btnHome,#btnUser,#btnSearch,#btnDirectory,#btnVoice,#resetScene,#zoomIn');
    await tap('#btnVoice');
    await fits('#btnVoice,#voiceCancel,#voiceStatus');
    await tap('#resetScene');
    assert.equal(await page.$eval('#voiceStatus',el=>el.hidden),true);
    await settled();
    if (w>=800) assert.equal(await page.$$eval('#cabinetLabels button:not([hidden])',els=>els.length),6);
    await page.evaluate(() => window.__app.search('巡检'));
    await settled();
    await shot('10-selection-'+w);
    await fits('#foundTag,#btnBoxDetail,#pgPrev,#pgNext,#exitSelection');
    assert.ok(await page.evaluate(() =>
      ['#btnBoxDetail','#pgPrev','#pgNext','#exitSelection','#btnHome','#resetScene'].every(s => {
        const el = document.querySelector(s), r = el.getBoundingClientRect();
        return el.contains(document.elementFromPoint(r.left+r.width/2,r.top+r.height/2));
      })));
    await tap('#resetScene');
  }
  await size(1280,800);
  await page.reload();
  await page.waitForFunction(() => Scene3D.debug().boxCount===270,{timeout:10000});
  assert.equal(await page.$('#splash,#loginModal,#connecting'),null);
  assert.equal(await page.$$eval('#scene canvas',els=>els.length),1);
  await settled();
  assert.equal(await text('#userLabel'),'档案员');
  await tap('#cabinetLabels [data-cab="3"]');
  await settled();
  assert.equal(await text('#viewTitle'),'4号柜');
  await search('风机');
  await page.keyboard.press('ArrowDown');
  await page.keyboard.press('ArrowDown');
  await page.keyboard.press('Enter');
  await settled();
  assert.equal(await page.evaluate(() => Scene3D.debug().markerKey),'0-1-2');
  await page.evaluate(() => UI.goBack());
  await settled();
  assert.equal(await text('#viewTitle'),'4号柜');
  await page.evaluate(() => UI.goBack());
  await settled();
  assert.equal(await text('#viewTitle'),'档案柜总览');
  await page.evaluate(() => {
    Store.data.cabinets.pop();
    Store.data.cabinets[0].shelves[0][0] = '更新后的样例台账';
    Scene3D.rebuildAll(false);
  });
  await settled();
  assert.equal(await page.evaluate(() => Scene3D.debug().boxCount),225);
  assert.equal(await page.evaluate(() => Scene3D.boxInfo('0-0-0').name),'更新后的样例台账');
  await tap('#btnUser');
  await tap('#menuLogout');
  await page.waitForSelector('#loginOk',{timeout:4000});
  assert.equal(await page.evaluate(() => Scene3D.debug().boxCount),0);
  assert.deepEqual(errors, []);
}
(async () => {
  const browser = await puppeteer.launch({executablePath:exe,headless:true,protocolTimeout:30000,args:['--use-angle=swiftshader','--enable-unsafe-swiftshader','--hide-scrollbars','--mute-audio']});
  try { await run(browser); console.log('Tablet QA passed'); }
  finally { await browser.close(); }
})().catch(e => { console.error(e); process.exitCode=1; });
