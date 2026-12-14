// V5 release gate. Serve the static build at a subpath just like project Pages.
import assert from 'node:assert/strict';
import {createServer} from 'node:http';
import {readFile} from 'node:fs/promises';
import {resolve, extname} from 'node:path';
import {chromium} from 'playwright';

const folder = process.argv[2] || 'dist';
const remote = /^https?:/.test(folder);
const errors = [];
const server = createServer(async(req,res)=>{
  const rel = new URL(req.url,'http://localhost').pathname.slice('/mfd/'.length) || 'index.html';
  if(!/^(ui\/)?[\w.-]+$/.test(rel)){res.writeHead(404);res.end();return;}
  try {
    const data = await readFile(resolve(folder,rel));
    res.setHeader('Content-Type',({'.html':'text/html;charset=utf-8','.js':'text/javascript','.css':'text/css','.woff2':'font/woff2'})[extname(rel)]||'text/plain');
    res.end(data);
  } catch {res.writeHead(404);res.end();}
});
if(!remote) await new Promise(ok=>server.listen(0,'127.0.0.1',ok));
const base=remote?folder:'http://127.0.0.1:'+server.address().port+'/mfd/';
const browser=await chromium.launch();
try {
  for(const width of [1440,375]){
    const p=await browser.newPage({viewport:{width,height:900}});
    p.setDefaultTimeout(remote?25000:6000);
    p.on('pageerror',e=>errors.push([p.url(),e.message]));
    p.on('console',m=>{if(!remote && m.type()==='error') errors.push([p.url(),m.text()]);});
    p.on('response',r=>{if(r.status()>=400 && r.url().startsWith(base)) errors.push([r.url(),r.status()]);});
    await p.goto(base);
    const links=await p.locator('nav a').evaluateAll(a=>a.map(el=>el.getAttribute('href')));
    assert.equal(links.length,14);
    assert.equal(await p.locator('.link-stage').count(),5);
    assert.equal(await p.locator('.tile').count(),8);
    assert.equal(await p.locator('#hgex-state,#dash-state').count(),2);
    await p.locator('.risk').click();
    assert(await p.locator('#analysis .chain-grid').isVisible());
    await p.keyboard.press('Escape');
    if(await p.locator('.plot').count()){
      const curve=p.locator('.plot path[stroke]');
      const original=await curve.getAttribute('d');
      await p.locator('#timeframe button').first().click();
      assert.equal(await p.locator('#timeframe button').first().getAttribute('aria-pressed'),'true');
      assert(!(await curve.getAttribute('d')).includes('NaN') && original);
    }
    await p.locator('.periods button').first().click();
    assert.equal(await p.locator('.periods button').first().getAttribute('aria-pressed'),'true');
    await p.locator('.tile .pin').first().click();
    await p.locator('#menu').click();
    await p.locator('nav a[href="watchlist.html"]').click();
    await p.locator('#favorites .tile .pin').click();
    assert(await p.locator('.empty').isVisible());
    await p.locator('#add').click();
    await p.locator('#finder input').fill('SOFR IORB');
    await p.keyboard.press('Enter');
    await p.reload();
    await p.locator('#favorites [data-pin="chart-sofr-hero"][aria-pressed="true"]').click();
    assert(await p.locator('.empty').isVisible());
    await p.keyboard.press('Control+k');
    await p.locator('#finder input').fill('SOFR IORB');
    await p.keyboard.press('Enter');
    await p.waitForURL('**/funding.html#chart-sofr-hero');
    if(await p.locator('#chart-sofr-hero').count()){
      await p.locator('.sofr-hero-range').first().click();
      assert(await p.locator('#chart-sofr-hero .main-svg').count());
    }
    await p.locator('.sofr-range').first().click();
    assert(await p.locator('.sofr-range').first().evaluate(el=>el.classList.contains('active')));
    await p.locator('.fp-expand > summary').first().click();
    await p.goto(base);
    await p.locator('.link-stage').first().click();
    await p.waitForURL('**/liquidity.html#sec-lpi');
    assert(await p.locator('#sec-lpi').isVisible());
    await p.goto(base+'#sec-credit');
    await p.waitForURL('**/credit.html#sec-credit');
    for(const route of links) {
      await p.goto(base+route);
      await p.evaluate(()=>document.fonts.ready);
      assert.equal(await p.locator('nav [aria-current]').getAttribute('href'),route);
      const report=await p.evaluate(()=>{
        const absent=Array.from(document.querySelectorAll('.mfd-chart')).filter(x=>x.offsetWidth&&!x.querySelector('svg')&&!x.textContent.trim());
        return {overflow:document.documentElement.scrollWidth-innerWidth,absent:absent.map(x=>x.id)};
      });
      if(report.overflow>1 || report.absent.length) errors.push([width,route,report]);
      if(route==='recovery.html') assert(await p.locator('.confirm-counter').isVisible());
      if(route==='health.html') assert(await p.locator('.health-table tr').count()>1);
      if(route==='ai-credit.html'){
        const {series,asof,issuers,roster,gaps}=JSON.parse(await p.locator('#cds-data').textContent());
        const active=(id,f)=>series[id]?.some(row=>row[f]!=null && Date.parse(asof)-Date.parse(row.d)<=7*86400000);
        assert(!series.TSLA && !series.NVDA);
        assert.equal(await p.locator('#cds-screen,#cds table').count(),0);
        assert(await p.locator('#cds-gaps').isVisible());
        assert.equal(await p.locator('#cds-detail details[open],#cds-method[open]').count(),0);
        const shown=await p.locator('#cds-gaps [data-gap]').evaluateAll(nodes=>nodes.map(n=>n.dataset.gap));
        assert.deepEqual(shown.sort(),Object.keys(gaps).sort());
        assert.deepEqual([...shown,...Object.keys(series)].sort(),Object.keys(roster).sort());
        for(const key of shown){
          const row=p.locator('[data-status="'+gaps[key].status+'"] [data-gap="'+key+'"]');
          assert(await row.isVisible());
          assert((await row.innerText()).includes(roster[key].name));
        }
        await p.locator('#cds-jump').click();
        await p.waitForURL('**/ai-credit.html#cds-gaps');
        for(const key of ['NBIS','SHAZ','SHA']){
          const id=key==='SHA'?'SHAZ':key;
          if(!gaps[id])continue;
          await p.goto(base+route+'#cds-'+key);
          await p.locator('[data-gap="'+id+'"][aria-current]').waitFor();
          assert(await p.locator('#cds-detail').isHidden());
        }
        await p.goto(base+route+'#cds-gaps');
        if(issuers.length)await p.locator('#cds-detail').waitFor();
        const buttons=p.locator('#cds-core button, #cds-switch button');
        assert.deepEqual((await buttons.evaluateAll(b=>b.map(k=>k.dataset.key))).sort(),issuers.map(i=>i.id).sort());
        for(const {id} of issuers) assert(active(id,'reported')||active(id,'pay'));
        const extra=p.locator('#cds-switch button');
        if(active('ORCL','pay')){
          await p.goto(base+route+'?range=max&freq=quarterly&view=pay#cds-ORCL');
          await p.locator('#cds-plot[data-frequency="quarterly"]').waitFor();
          const stats=await p.locator('#cds-metrics').innerText();
          const oracle=series.ORCL;
          assert.equal(await p.locator('[data-mode="pay"]').getAttribute('aria-pressed'),'true');
          assert.equal(await p.locator('[data-months="0"]').getAttribute('aria-pressed'),'true');
          const quarter=d=>Number(d.slice(0,4))*4+Math.floor((Number(d.slice(5,7))-1)/3);
          const week=d=>Math.floor((Date.parse(d)-Date.parse('1970-01-05'))/604800000);
          for(const [freq,bucket] of [['quarterly',quarter],['weekly',week]]){
            await p.locator('[data-freq="'+freq+'"]').click();
            const expected=new Map(oracle.filter(r=>r.pay!=null).map(r=>[bucket(r.d),[r.d,r.pay]]));
            const shown=await p.locator('#cds-plot circle[data-field="pay"]').evaluateAll(ns=>ns.map(n=>[n.dataset.date,Number(n.dataset.value)]));
            assert.deepEqual(shown,[...expected.values()]);
            assert.equal(await p.locator('#cds-metrics').innerText(),stats);
            assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
          }
          await p.locator('[data-mode="trades"]').click();
          const sum=await p.locator('#cds-plot path[data-field="trades"]').evaluateAll(ns=>ns.reduce((a,n)=>a+Number(n.dataset.value),0));
          assert.equal(sum,oracle.reduce((a,n)=>a+n.trades,0));
          await p.locator('[data-months="36"]').click();
          await p.locator('[data-freq="daily"]').click();
          await p.locator('[data-months="12"]').click();
          await p.locator('[data-mode="pay"]').click();
          assert.equal(await p.locator('#cds-metrics').innerText(),stats);
          await p.goto(base+route);
        }
        if(series.SPCX){
          await p.locator('#cds-switch [data-key="SPCX"]').click();
          assert.match(await p.locator('#cds-issuer').innerText(),/SpaceX[\s\S]*SPCX · USD/);
          assert.equal(await p.locator('#cds-tabs [aria-pressed=true]').getAttribute('data-mode'),active('SPCX','reported')?'reported':'pay');
          await p.locator('#cds-detail summary').click();
          assert(await p.locator('#cds-spcx-scope').isVisible());
          await p.locator('#cds-detail summary').click();
        }
        if(await extra.count()){
          await extra.first().click();
          assert.equal(await extra.first().getAttribute('aria-pressed'),'true');
          assert.match(await p.locator('#cds-context').innerText(),/Annual equivalent/);
          await p.locator('#cds-detail summary').click();
          assert.match(await p.locator('#cds-detail details').innerText(),/10,000/);
          await p.locator('#cds-detail summary').click();
        }
        const core=['ORCL','CRWV','9984'].filter(k=>active(k,'reported')||active(k,'pay'));
        assert.equal(await p.locator('#cds-core button').count(),core.length);
        if(active('CRWV','pay')){
          await p.locator('#cds-core [data-key="CRWV"]').click();
          await p.locator('[data-mode="pay"]').click();
          assert.equal((await p.locator('#cds-legend').innerText()).includes('receives'),active('CRWV','receive'));
          await p.locator('[data-mode="trades"]').click();
          assert(await p.locator('#cds-plot svg path').count()>4);
          await p.locator('[data-months="3"]').click();
        }
        if(issuers.length){
          const target=issuers.find(i=>i.id==='9984')||issuers[0];
          await p.locator('#cds-core [data-key="'+target.id+'"], #cds-switch [data-key="'+target.id+'"]').click();
          assert((await p.locator('#cds-issuer').innerText()).includes(target.ccy));
          await p.locator('#cds-issuer .pin').click();
          if(width===375)await p.locator('#menu').click();
          await p.locator('nav a[href="watchlist.html"]').click();
          await p.locator('a[href="ai-credit.html#cds-'+target.id+'"]').click();
          await p.locator('#cds-issuer [data-pin="cds-'+target.id+'"][aria-pressed="true"]').click();
          const search=issuers.find(i=>i.id==='MSFT')||issuers[0];
          await p.locator('#find').click();
          await p.locator('#finder input').fill(search.name+' '+search.id+' 5Y CDS');
          await p.keyboard.press('Enter');
          await p.locator('#cds-issuer [data-pin="cds-'+search.id+'"]').waitFor();
        }
        await p.locator('#cds-method summary').click();
        assert(await p.locator('#cds-quality').isVisible());
      }
      if(route==='calendar.html') assert(await p.locator('#chart-stress-cal').isVisible());
      if(['credit.html','rates.html','liquidity.html'].includes(route)){
        const range=p.locator('.mod-ranges button').first();
        if(await range.count()) await range.click();
        const about=p.locator('.metric-details summary:visible').first();
        if(await about.count()) await about.click();
      }
      if(route==='positioning.html'){
        for(const tab of await p.locator('.tabs button').all()) await tab.click();
        if(await p.locator('#cot-chart-UST10Y').count()){
          await p.locator('#find').click();
          await p.locator('#finder input').fill('UST10Y');
          await p.keyboard.press('Enter');
          await p.locator('#cot-chart-UST10Y').waitFor({state:'visible'});
        }
      }
    }
    console.log(width+'px: tested '+links.length+' pages, links, ranges, search, pins and dialogs');
    await p.close();
  }
  assert.deepEqual(errors,[]);
} finally {await browser.close();server.close();}
