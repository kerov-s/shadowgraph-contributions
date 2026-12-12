const fs = require('node:fs');
const http = require('node:http');
const path = require('node:path');
const assert = require('node:assert/strict');
const { chromium } = require('playwright');
const repo=path.resolve(__dirname,'..');
const screenshots=fs.mkdtempSync(path.join(require('node:os').tmpdir(),'sg8-'));
const types = {'.html':'text/html; charset=utf-8','.css':'text/css','.js':'application/javascript','.mjs':'application/javascript','.json':'application/json','.webp':'image/webp','.png':'image/png','.svg':'image/svg+xml','.mp4':'video/mp4','.woff2':'font/woff2'};
const server = http.createServer((request,response)=>{
  const uri=decodeURIComponent(new URL(request.url,'http://localhost').pathname);
  if(!uri.startsWith('/shadowgraph/')) {response.writeHead(404).end();return}
  const name=uri.slice('/shadowgraph/'.length) || 'index.html';
  const file=path.resolve(repo,name);
  if (!file.startsWith(repo+path.sep) || !fs.existsSync(file) || !fs.statSync(file).isFile()){response.writeHead(404).end();return}
  response.writeHead(200,{'Content-Type':types[path.extname(file)]||'application/octet-stream'});
  fs.createReadStream(file).on('error',()=>response.destroy()).pipe(response);
});
(async()=>{
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
  const port=server.address().port;
  const root='http://127.0.0.1:'+port+'/shadowgraph/';
  const browser=await chromium.launch({channel:'chrome',headless:true,args:['--disable-dev-shm-usage']});
 const ctx=await browser.newContext({viewport:{width:1440,height:900},acceptDownloads:true});
 const p=await ctx.newPage(); p.setDefaultTimeout(7500);
 const js=[];
 p.on('pageerror',err=>js.push(err.message));
 const click=async s=>p.locator(s).click();
 const shot=async n=>p.screenshot({path:path.join(screenshots,'eight-'+n+'.png')});
 try{
 await p.goto(root);await p.locator('#entryLogin744').waitFor();
 await p.setViewportSize({width:375,height:720});
 await click('#entryRoot [data-arc=demo]');await p.waitForSelector('.arc-studio');
 assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
 await click('[data-arc=close]');
 await p.setViewportSize({width:1440,height:900});
 await click('#entryRoot [data-arc=demo]');await p.waitForTimeout(500);await shot('demo');
 await click('[data-mode8="1"]');await click('[data-mode8="2"]');await click('[data-mode8="3"]');await click('#arc-show');await click('#arc-exit');await click('[data-arc=close]');
 await click('#entryRegister744'); await p.fill('#accessName','Demo77'); await click('#submitKey');
 await p.check('#savedNewKey');await click('#enterWithNewKey');await p.waitForSelector('#homeUser67');await p.waitForTimeout(650);await shot('home');
 await p.keyboard.press('Control+k');await p.waitForSelector('.arc-results');await click('[data-arc=close]');
 await click('[data-arc=calendar]');await p.fill('.arc-plan input:first-child','Пример');await click('.arc-plan button');await p.waitForSelector('.arc-row label');await click('[data-arc=close]');
 await click('[data-arc=custom]');await click('[data-up="1"]');await click('#arc-save');await p.waitForSelector('.arc-panel',{state:'detached'});
 await click('[data-arc=automation]');await p.check('[value=report]');await click('#arc-apply');await p.waitForSelector('.arc-panel',{state:'detached'});
 const [file]=await Promise.all([p.waitForEvent('filechooser'),click('#homeImport67')]);
 await file.setFiles(path.join(repo,'docs/examples/demo-project.json'));
 await p.waitForFunction(()=>document.querySelector('#homeRoot67').hidden);
 await p.waitForTimeout(900);
 const dialog=async()=>{await p.locator('#moreTools').evaluate(el=>el.click());await click('#reportTool');await p.locator('#draft779').waitFor()};
 await p.locator('#graphView57').evaluate(el=>el.click());await click('.arc-launch');await p.waitForTimeout(500);await shot('studio');await click('[data-arc=close]');
 await click('#synapseToggle751');await click('#arc-chart');await p.waitForSelector('.arc-chart');await shot('chat');await click('#synapseClose751');
 await dialog();await click('.review779:has(#arc-private) summary');await p.fill('#arc-title','private-8');await p.fill('#reportSummary706','private-8');await p.check('#arc-private');await click('#arc-preview');
 await p.waitForFunction(()=>document.querySelector('.arc-preview .arc-strip span')?.innerText==='1 / 1');await shot('private');
 const [download]=await Promise.all([p.waitForEvent('download'),click('#arc-download')]);
 const text=await p.evaluate(async encoded=>{
   const pdf=await import('./public/vendor/pdf.mjs');
   pdf.GlobalWorkerOptions.workerSrc=new URL('./public/vendor/pdf.worker.mjs',location.href).href;
   const doc=await pdf.getDocument({data:Uint8Array.from(atob(encoded),c=>c.charCodeAt(0))}).promise;
   const page=await doc.getPage(1);
   const content=(await page.getTextContent()).items.map(item=>item.str).join(' ');
   await doc.cleanup();
   return content;
 },fs.readFileSync(await download.path()).toString('base64'));
 assert.match(text,/37/);
 assert.doesNotMatch(text,/Пример|Демонстрационная|Demo77|example\.com|private-8/i);
 console.log('Private report verified',screenshots);
 await click('#arc-edit');await click('.review779:has(#arc-private) summary');await p.uncheck('#arc-private');
 await p.fill('#arc-title','Тестовый заголовок');await p.fill('#arc-mark','Тест');
 for(const id of ['doc','html']){
   const [file]=await Promise.all([p.waitForEvent('download'),click('#arc-'+id)]);await file.saveAs(path.join(screenshots,'demo8.'+(id==='doc'?'docx':'html')));
 }
 await p.selectOption('#arc-theme','Research');await click('#brief779');await click('#arc-preview');await p.waitForFunction(()=>document.querySelector('.arc-preview .arc-strip span')?.innerText==='1 / 2');await shot('preview');await click('#arc-next');await p.waitForFunction(()=>document.querySelector('.arc-preview .arc-strip span')?.innerText==='2 / 2');await click('[data-arc=close]');
 await p.locator('#fileInput').setInputFiles({name:'demo8.txt',mimeType:'text/plain',buffer:Buffer.from('Местоположение: Примерск')});await click('#commitQueue');await p.waitForSelector('#doneImport');
 await shot('import');p.once('dialog',d=>d.accept());await p.getByText('Отменить импорт',{exact:true}).click();
 await p.waitForSelector('#doneImport',{state:'detached'});console.log('all passed',js);assert.deepEqual(js,[]);
 }catch(e){console.log(js);console.log((await p.locator('body').innerText()).slice(-660));await shot('error');throw e}
 finally{await browser.close();server.close()}
})().catch(err=>{console.error(err);process.exitCode=1});
