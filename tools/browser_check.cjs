const fs=require('node:fs');const path=require('node:path');const {spawn}=require('node:child_process');
const base=process.cwd(),mobile=process.argv.includes('mobile'),preview=process.argv.includes('preview');
const profile=path.join(base,'dist','cdp-'+(mobile?'mobile':'desktop')+(preview?'-preview':'')+'-'+Date.now());fs.mkdirSync(profile,{recursive:true});
const child=spawn(process.env.BROWSER||(process.platform==='win32'?'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe':'/usr/bin/google-chrome'),['--headless=new','--no-sandbox','--disable-gpu','--no-first-run','--disable-background-networking','--disable-extensions','--hide-scrollbars','--allow-file-access-from-files','--remote-debugging-port=0','--user-data-dir='+profile],{windowsHide:true,stdio:'ignore'});
const delay=ms=>new Promise(r=>setTimeout(r,ms));let ws;const waiters=new Map();let id=0;
async function send(method,params={},sessionId){const n=++id;return new Promise((resolve,reject)=>{waiters.set(n,{resolve,reject});ws.send(JSON.stringify({id:n,method,params,...(sessionId?{sessionId}:{})}));});}
async function main(){
 let lines;for(let i=0;i<100;i++){try{lines=fs.readFileSync(path.join(profile,'DevToolsActivePort'),'utf8').trim().split('\n');break;}catch{}await delay(100);}if(!lines)throw Error('Chrome debugging endpoint unavailable');
 ws=new WebSocket('ws://127.0.0.1:'+lines[0]+lines[1]);await new Promise((r,j)=>{ws.onopen=r;ws.onerror=j;});const errors=[];
 ws.onmessage=e=>{const m=JSON.parse(e.data);if(m.id){const w=waiters.get(m.id);if(w){waiters.delete(m.id);m.error?w.reject(Error(JSON.stringify(m.error))):w.resolve(m.result);}}else if(m.method==='Runtime.exceptionThrown')errors.push(m.params.exceptionDetails.text+' '+(m.params.exceptionDetails.exception?.description||''));};
 const {targetId}=await send('Target.createTarget',{url:'about:blank'});const {sessionId}=await send('Target.attachToTarget',{targetId,flatten:true});
 await send('Page.enable',{},sessionId);await send('Runtime.enable',{},sessionId);
 await send('Emulation.setDeviceMetricsOverride',{width:mobile?390:1440,height:mobile?1000:1200,deviceScaleFactor:1,mobile},sessionId);
 const file=preview?'docs/preview.html':'dist/browser-test.html';await send('Page.navigate',{url:'file:///'+path.join(base,file).replaceAll('\\','/')},sessionId);
 const evaluate=async expr=>(await send('Runtime.evaluate',{expression:expr,returnByValue:true},sessionId)).result.value;
 let results;for(let i=0;i<100;i++){await delay(100);if(preview){if(await evaluate('!!document.querySelector("ha-greenhouse-panel")?.shadowRoot.querySelector("[data-plot]")'))break;}else {const raw=await evaluate('document.querySelector("#test-results")?.textContent');if(raw){results=JSON.parse(raw);break;}}}
 const sizes=await evaluate('({width:innerWidth,scroll:document.documentElement.scrollWidth,card:document.querySelector("ha-greenhouse-panel").getBoundingClientRect().width})');
 if(!preview&&!results)throw Error('UI tests did not finish');
 const shot=await send('Page.captureScreenshot',{format:'png',captureBeyondViewport:false},sessionId);fs.writeFileSync(path.join(base,'dist','cdp-'+(mobile?'mobile':'desktop')+(preview?'-preview':'')+'.png'),Buffer.from(shot.data,'base64'));
 const report={viewport:sizes,errors,results};fs.writeFileSync(path.join(base,'dist','cdp-'+(mobile?'mobile':'desktop')+(preview?'-preview':'')+'.json'),JSON.stringify(report,null,2));
 if(results)results.forEach(r=>console.log((r.passed?'PASS ':'FAIL ')+r.name));
 console.log('Viewport',sizes,'JS errors:',errors.length);if(errors.length||sizes.scroll>sizes.width||results?.some(r=>!r.passed))process.exitCode=1;
 await send('Browser.close');ws.close();
}
main().catch(async e=>{console.error(e);process.exitCode=1;try{if(ws?.readyState===1)await send('Browser.close');}catch{}child.kill();});
setTimeout(()=>{child.kill();process.exit(1);},25000).unref();
