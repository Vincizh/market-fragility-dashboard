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
        assert.equal(await p.locator('#cds-core button').count(),3);
        await p.locator('[data-key="CRWV"]').click();
        await p.locator('[data-mode="pay"]').click();
        assert(await p.locator('#cds-legend').innerText().then(x=>x.includes('receives')));
        await p.locator('[data-mode="trades"]').click();
        assert(await p.locator('#cds-plot svg path').count()>4);
        await p.locator('[data-months="3"]').click();
        await p.locator('#cds-basis').selectOption('trades');
        await p.locator('#cds-q').fill('SoftBank');
        await p.locator('[data-issuer="9984"]').click();
        assert.match(await p.locator('#cds-issuer').innerText(),/SoftBank Group.*[\s\S]*JPY/);
        await p.locator('#cds-issuer .pin').click();
        await p.goto(base+'watchlist.html');
        await p.locator('a[href="ai-credit.html#cds-9984"]').click();
        await p.locator('#cds-issuer [data-pin="cds-9984"][aria-pressed="true"]').click();
        await p.locator('#find').click();
        await p.locator('#finder input').fill('NVDA CDS');
        await p.keyboard.press('Enter');
        await p.locator('#cds-issuer [data-pin="cds-NVDA"]').waitFor();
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
