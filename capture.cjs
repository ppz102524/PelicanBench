// One isolated, offline browser per sample. The main UI receives pixels only.
'use strict';
const fs = require('fs');
const path = require('path');
const { chromium } = require(process.env.BENCH_PLAYWRIGHT);
const sleep = ms => new Promise(r => setTimeout(r, ms));
const main = async () => {
  const dir = process.argv[2];
  const { source, motion } = JSON.parse(fs.readFileSync(0, 'utf8'));
  const browser = await chromium.launch({
    executablePath: process.env.BENCH_BROWSER || undefined,
    chromiumSandbox: true, headless:true,
    args:['--disable-extensions','--disable-sync','--no-first-run','--disable-background-networking',
          '--disable-default-apps','--disable-component-update','--disable-breakpad','--no-pings',
          '--force-webrtc-ip-handling-policy=disable_non_proxied_udp','--host-resolver-rules=MAP * ~NOTFOUND']
  });
  try {
    const context = await browser.newContext({ viewport: {width:960,height:720},
      serviceWorkers:'block',offline:true,acceptDownloads:false,permissions:[],javaScriptEnabled:true });
    await context.route('**/*', route => route.abort());
    const page = await context.newPage();
    page.setDefaultTimeout(5000);
    page.on('dialog',d=>d.dismiss().catch(()=>{}));
    context.on('page', p=>{if (p!==page)p.close().catch(()=>{});});
    await page.route('https://render.invalid/', route => route.fulfill({contentType:'text/html',body:'<!doctype html><style>*{margin:0;border:0}iframe{display:block;width:100vw;height:100vh}</style><iframe sandbox="allow-scripts" referrerpolicy="no-referrer"></iframe>'}),{times:1});
    await page.goto('https://render.invalid/');
    // srcdoc lives on an opaque origin. No files, cookies, URLs, credentials or history are provided.
    const policy = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; media-src 'none'; font-src data:; base-uri 'none'; form-action 'none'; object-src 'none'; frame-src 'none'; connect-src 'none'; worker-src 'none'";
    const prefix = '<!doctype html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="'+policy+'"><meta name="referrer" content="no-referrer">';
    const body = motion ? source.replace(/<!doctype[^>]*>/ig, '') :
        '<style>body{margin:0;background:white}img{display:block;width:100vw;height:100vh;object-fit:contain}</style><img src="data:image/svg+xml;base64,'+Buffer.from(source).toString('base64')+'">';
    await page.evaluate(value=>{ document.querySelector('iframe').srcdoc = value; }, prefix+body);
    await sleep(motion ? 520 : 280);
    const start=Date.now(), times=[];
    for (let k=0;k<(motion?50:1);k++) {
      const wait=start+k*80-Date.now();
      if(wait>0) await sleep(wait);
      const data=await page.screenshot({type:'png',timeout:4000});
      times.push(Date.now()-start);
      fs.writeFileSync(path.join(dir,k+'.png'),data);
    }
    fs.writeFileSync(path.join(dir,'times.json'),JSON.stringify(times));
  }finally{await browser.close();}
};
main().catch(e=>{console.error(String(e.message).slice(-1650));process.exitCode=1});
