(() => {
  'use strict';
  const $ = (s, root = document) => root.querySelector(s);
  const $$ = (s, root = document) => Array.from(root.querySelectorAll(s));
  const {page, pages, items, primary, links, icons, fsiBand} = JSON.parse($('#desk-data').textContent);
  const safe = value => String(value).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
  const root = document.body;
  const get = key => { try { return localStorage.getItem('mfd.'+key); } catch { return null; } };
  const save = (key, value) => {
    try { localStorage.setItem('mfd.'+key,value); }
    catch { if (!$('.save-note')) $('article').insertAdjacentHTML('afterbegin',
      '<p class="save-note">Storage unavailable. Preferences will not persist in this browser.</p>'); }
  };
  const mobile = matchMedia('(max-width: 860px)');
  function rail(open) {
    root.classList.toggle('drawer', mobile.matches && open);
    root.classList.toggle('narrow', !mobile.matches && !open);
    $('#menu').setAttribute('aria-expanded', String(open));
    $('#rail').inert = mobile.matches && !open;
    if (mobile.matches && open) $('nav a[aria-current]').focus();
    window.dispatchEvent(new Event('resize'));
  }
  const initial = () => rail(!mobile.matches && get('rail') !== 'mini');
  initial();
  mobile.addEventListener('change', initial);
  $('#menu').onclick = () => {
    const open = $('#menu').getAttribute('aria-expanded') !== 'true';
    if (!mobile.matches) save('rail', open ? 'full':'mini');
    rail(open);
  };
  $('#shade').onclick = () => rail(false);
  for (const el of $$('[data-open]')) el.onclick = () => document.getElementById(el.dataset.open).showModal();
  for (const el of $$('[data-close]')) el.onclick = () => el.closest('dialog').close();
  for (const dlg of $$('dialog')) dlg.onclick = e => {
    if(e.target === dlg && !dlg.matches(':hover')) dlg.close();
  };

  const targets = [
    ...Object.entries(pages).map(([key,[name,zh]]) => [name,zh,key+'.html']),
    ...Object.entries(items).map(([id,item]) => [item.name, pages[item.page][0], item.page+'.html#'+id])
  ];
  const finder = $('#finder'), query = $('#finder input'), results = $('#results');
  const norm = s => s.toLowerCase().replace(/[^a-z0-9\u3400-\u9fff]/g,'');
  let active = 0, adding = false;
  function selectIndex(i) {
    const rows = $$('a', results);
    if (!rows.length) return;
    active = (i + rows.length) % rows.length;
    rows.forEach((a,j) => a.classList.toggle('selected',j===active));
    rows[active].scrollIntoView({block:'nearest'});
  }
  function search() {
    const words = query.value.trim().split(/\s+/).map(norm);
    const term=norm(query.value);
    const priority=([name]) => !term?0:norm(name)===term?0:norm(name).startsWith(term)?1:norm(name).includes(term)?2:3;
    results.innerHTML = targets.filter(([name,group,href]) =>
      (!adding || (href.includes('#') && !favorites.includes(href.split('#')[1]))) &&
      words.every(w=>norm(name+group+href).includes(w))).sort((a,b)=>priority(a)-priority(b)).map(([name,group,href]) =>
        '<a href="'+href+'"><span>'+safe(name)+'</span><small>'+safe(group)+'</small></a>').join('')
        || '<p>No matching indicator or page.</p>';
    selectIndex(0);
  }
  function find(add=false) {
    adding=add;
    query.placeholder=adding?'Add an indicator to Watchlist':'Search indicators and pages';
    finder.showModal(); query.value=''; search(); query.focus();
  }
  $('#find').onclick = () => find();
  query.oninput = search;
  results.onclick = e => {
    const a=e.target.closest('a');
    if (!a) return;
    if (adding) {
      e.preventDefault();
      favorites.push(a.hash.slice(1));
      save('stars', JSON.stringify(favorites));
      watch();
    }
    finder.close();
  };
  if (/Mac|iPhone|iPad/.test(navigator.platform)) $('kbd').textContent='⌘ K';
  document.addEventListener('keydown',e => {
    if (e.key === 'Escape' && !finder.open && root.classList.contains('drawer')) rail(false);
    if ((e.metaKey||e.ctrlKey) && e.key.toLowerCase()==='k') { e.preventDefault(); $('#find').click(); }
    if (!finder.open || e.target!==query) return;
    if (['ArrowDown','ArrowUp'].includes(e.key)) {e.preventDefault(); selectIndex(active+(e.key==='ArrowUp'?-1:1));}
    if (e.key==='Enter') {e.preventDefault(); $('a.selected', results)?.click();}
  });

  function jump() {
    const id=location.hash.slice(1);
    if (!id) return;
    if(page==='ai-credit' && id.startsWith('cds-')) return;
    const el=document.getElementById(id);
    if (!el) {
      const target = links[id] || items[id]?.page;
      if (target && target!==page) location.replace(target+'.html#'+id);
      return;
    }
    for(let parent=el;parent;parent=parent.parentElement) {
      if(parent.tagName==='DETAILS') parent.open=true;
      if(parent.matches('.tab-pane[hidden]')) $('.tabs button[data-i="'+parent.dataset.i+'"]')?.click();
    }
    const card=el.closest('.mc,.fast-card,.cot-card,.fsi-card,.sofr-hero,.chart-card,.mod-chart,.gex-card')||el;
    requestAnimationFrame(()=>{card.scrollIntoView({block:'start'});window.dispatchEvent(new Event('resize'));});
  }
  window.addEventListener('hashchange',jump);
  window.addEventListener('load', jump);

  let favorites = [];
  try {const stored=JSON.parse(get('stars')); if(Array.isArray(stored)) favorites=stored.filter(x=>/^[\w-]+$/.test(x));} catch {}
  const visiblePins=()=>favorites.filter(k=>!k.startsWith('cds-')||Object.hasOwn(items,k));
  const pin = id => '<button class="pin ico" data-pin="'+id+'">'+icons.star+'</button>';
  function stars(){
    for(const b of $$('[data-pin]')) {
      const on = favorites.includes(b.dataset.pin);
      b.setAttribute('aria-pressed', String(on));
      b.title = (on?'Remove from':'Add to')+' watchlist: '+(items[b.dataset.pin]?.name||b.dataset.pin);
      b.setAttribute('aria-label', b.title);
    }
  }
  document.addEventListener('cds-selected',stars);
  document.addEventListener('click', e=>{
    const b=e.target.closest('[data-pin]');
    if(!b) return;
    const id=b.dataset.pin;
    favorites=favorites.includes(id)?favorites.filter(k=>k!==id):favorites.concat(id);
    save('stars', JSON.stringify(favorites));
    if(page==='watchlist') watch();
    stars();
  });
  for(const [id, data] of Object.entries(items)) {
    const chart=document.getElementById(id);
    if (!chart || data.page!==page) continue;
    const container = chart.closest('.mc,.fast-card,.cot-card,.chart-card,.mod-chart,.sofr-hero,.fsi-card,.gex-card,.lpi-factor') || chart.parentElement;
    const title = $('.mc-top,.fast-card-top,.cot-card-head,.chart-title,.sh-title,.fsi-title,.mod-title,.gex-card-title',container);
    if (title && !$('.pin',title)) title.insertAdjacentHTML('beforeend',pin(id));
    else if(id!=='funding-pressure') chart.insertAdjacentHTML('beforebegin','<div class="pin-row">'+pin(id)+'</div>');
  }
  const day=86400000;
  const short = d=>new Date(d).toLocaleDateString('en-US',{month:'short',day:'numeric',timeZone:'UTC'});
  function format(v,u,change=false){
    if(!Number.isFinite(v)) return 'N/A';
    const digits = ({bp:0,ratio:3,score:1,contracts:0,'$B':1,'$T':3})[u]??2;
    const sign=v<0?'−':change && v>0?'+':'';
    const number = Math.abs(v).toLocaleString('en-US',{maximumFractionDigits:digits,minimumFractionDigits:digits});
    const suffix=({pct:'%',bp:' bp',pp:' pp',gex:'B / 1%',x:'×',contracts:' contracts','$T':'T','$B':'B'})[u]||'';
    return sign+(['gex','$T','$B','price'].includes(u)?'$':'')+number+suffix;
  }
  function delta(v,prev,unit) {
    return unit==='pct'? format((v-prev)*100,'bp',true) : format(v-prev,unit,true);
  }
  const line = (x,y,W,H,pad=3) => {
    const good=y.filter(Number.isFinite), lo=Math.min(...good),hi=Math.max(...good);
    return y.map((v,i)=>[pad+(W-pad*2)*(Date.parse(x[i])-Date.parse(x[0]))/Math.max(1,Date.parse(x.at(-1))-Date.parse(x[0])),
       v==null?null:H-pad-(H-pad*2)*(hi===lo?.5:(v-lo)/(hi-lo))]);
  };
  function path(points){
    return points.map(([x,y],i)=>y===null?'':(!i||points[i-1][1]===null?'M':'L')+x.toFixed(2)+' '+y.toFixed(2)).join(' ');
  }
  const titles = {'chart-lpi':'Liquidity pressure','mcc-oas-hy':'High yield OAS','mcc-dgs10':'10Y Treasury','fcc-tape-rsp':'RSP / SPY','gxc-spy':'SPY net GEX'};
  let period = '1M';
  function ticker(key){
    const data=items[key];
    if (!data) return '<div class="box tile">Saved indicator unavailable'+pin(key)+'</div>';
    const {name,x,y,page:owner,unit}=data;
    const label=safe(titles[key]||name);
    const end=x?.at(-1), last=y?.at(-1);
    let body='<div class="no-print">'+(data.linkOnly?'Open full chart ↗':'No current observation')+'</div>';
    if (data.unavailable) body='<div class="no-print">'+safe(data.unavailable)+' · '+(end||'N/A')+'</div>';
    else if (end && Number.isFinite(last)) {
      const cutoff=new Date(end);
      if (period==='1W') cutoff.setUTCDate(cutoff.getUTCDate()-7);
      else {
        const d=cutoff.getUTCDate();
        cutoff.setUTCDate(1); cutoff.setUTCMonth(cutoff.getUTCMonth()-(period==='1M'?1:3));
        const limit=new Date(cutoff); limit.setUTCMonth(limit.getUTCMonth()+1); limit.setUTCDate(0);
        cutoff.setUTCDate(Math.min(limit.getUTCDate(),d));
      }
      const i=x.findLastIndex(d=>Date.parse(d)<=+cutoff);
      const first=Math.max(0,i), points=line(x.slice(first), y.slice(first),195,44);
      const diff=i>=0&&Number.isFinite(y[i])?last-y[i]:null;
      const color=diff===null||!diff?'flat':diff>0?'rise':'fall';
      const change=diff===null?'N/A':delta(last,y[i],unit);
      const coords=path(points);
      const fill=points.some(p=>p[1]===null)?'': '<path d="'+coords+' L192 44 H3 Z" fill="url(#grad-'+key+')"/>';
      body='<div class="quote '+color+'"><strong>'+format(last,unit)+'</strong><span>'+change+'</span></div>'+
        '<svg class="mini '+color+'" viewBox="0 0 195 44" preserveAspectRatio="none" aria-hidden="true"><defs><linearGradient id="grad-'+key+'" x2="0" y2="1"><stop stop-color="currentColor" stop-opacity=".19"/><stop offset="1" stop-color="currentColor" stop-opacity="0"/></linearGradient></defs>'+
        fill+'<path d="'+coords+'" stroke="currentColor" fill="none" stroke-width="1.8" vector-effect="non-scaling-stroke" stroke-linejoin="round"/><circle cx="'+points.at(-1)[0]+'" cy="'+points.at(-1)[1]+'" r="2.5" fill="currentColor"/></svg>'+
        '<div class="asof">'+end+'<span>'+period+' change</span></div>';
    }
    return '<div class="box tile"><a href="'+owner+'.html#'+key+'"><div class="symbol">'+label+'</div>'+body+'</a>'+pin(key)+'</div>';
  }
  function drawIndicators() {
    $('#indicators').innerHTML=(page==='index'?primary:visiblePins()).map(ticker).join('');
    for (const b of $$('.periods button')) {
      b.setAttribute('aria-pressed',String(b.textContent===period));
      b.onclick=()=>{period=b.textContent;drawIndicators();};
    }
    stars();
  }
  function watch(){
    $('#favorites').innerHTML='<div class="panel-line"><button class="text-btn" id="add">'+icons.plus+' Add indicator</button><div class="periods"><button>1W</button><button>1M</button><button>3M</button></div></div>'+
      (visiblePins().length?'':'<div class="box empty"><h2>Your watchlist is empty</h2><p>Star a chart to keep it here on this browser.</p></div>')+'<div id="indicators" class="ticker-grid"></div>';
    $('#add').onclick=()=>find(true);
    drawIndicators();
  }
  function focus(){
    const el=$('#focus-chart'), data=items['chart-fsi'];
    if(!data?.x?.length || !Number.isFinite(data.y.at(-1)) || data.unavailable){
      el.textContent=data?.unavailable?'Stale data · Last observation '+data.x.at(-1):'Insufficient funding data for this update.';
      $('#timeframe').hidden=true;return;
    }
    const {x,y}=data;
    const end=Date.parse(x.at(-1));
    let range='1Y';
    function render(){
      const width=el.clientWidth;
      if(!width)return;
      const W=width-46,H=175;
      const start=range==='Max'?Date.parse(x[0]):Math.max(Date.parse(x[0]),end-({'3M':91,'6M':183,'1Y':365,'3Y':1095})[range]*day);
      const idx=x.findIndex(d=>Date.parse(d)>=start);
      const pts=x.slice(idx).map((d,i)=>[30+(Date.parse(d)-start)*W/Math.max(1,end-start),y[idx+i]==null?null:10+H*(1-y[idx+i]/100)]);
      const last=y.at(-1);
      const axis=[0,20,40,60,80,100].map(v=>{
        const h=10+H*(1-v/100);
        return '<text x="0" y="'+(h+4)+'">'+v+'</text><path class="rule" d="M30 '+h+'h'+W+'"/>';
      }).join('');
      const n=width<440?3:6;
      const dates=Array.from({length:n},(_,i)=>{
        const f=i/(n-1),d=new Date(start+(end-start)*f);
        const label=range==='3M'||range==='6M'?short(d):d.toLocaleDateString('en-US',{month:'short',year:'2-digit',timeZone:'UTC'});
        return '<text text-anchor="'+(!i?'start':i===n-1?'end':'middle')+'" x="'+(30+f*W)+'" y="208">'+label+'</text>';
      }).join('');
      const curve=path(pts);
      const fill=pts.some(p=>p[1]===null)?'':'<path fill="url(#wash)" d="'+curve+' V185 H'+pts[0][0]+' Z"/>';
      el.innerHTML='<div class="focus-number"><strong>'+last.toFixed(1)+'</strong><span class="flag '+fsiBand.toLowerCase()+'">'+safe(fsiBand.toLowerCase())+'</span><small>As of '+x.at(-1)+'</small></div>'+
        '<div class="plot" tabindex="0" role="img" aria-label="Funding Stress Index, '+range+'. Use arrow keys to inspect observations."><svg width="100%" height="218" viewBox="0 0 '+width+' 218"><defs><linearGradient id="wash" x2="0" y2="1"><stop stop-color="#38dbc5" stop-opacity=".32"/><stop offset="1" stop-color="#38dbc5" stop-opacity=".01"/></linearGradient></defs>'+
        axis+dates+fill+'<path stroke="var(--mint)" stroke-width="2.15" stroke-linejoin="round" fill="none" d="'+curve+'"/><circle cx="'+pts.at(-1)[0]+'" cy="'+pts.at(-1)[1]+'" r="4" stroke="var(--surface)" stroke-width="2" fill="var(--mint)"/></svg><div class="cross" hidden><span></span></div></div>'+
        '<div class="focus-note"><span>0–100 · Daily score</span><a class="text-btn" href="funding.html#chart-fsi">Funding details '+icons['arrow-up-right']+'</a></div>';
      const plot=$('.plot',el), cross=$('.cross',el);
      let cursor=pts.length-1;
      function show(i){
        cursor=Math.min(pts.length-1,Math.max(0,i));
        const [px]=pts[cursor];
        cross.hidden=false; cross.style.left=px+'px';
        cross.classList.toggle('flip',px>width/2);
        $('span',cross).textContent=x[idx+cursor]+' · '+(y[idx+cursor]??'N/A');
      }
      plot.onpointermove=e=>{
        const pos=e.clientX-plot.getBoundingClientRect().left;
        show(pts.reduce((best,p,i)=>Math.abs(p[0]-pos)<Math.abs(pts[best][0]-pos)?i:best,0));
      };
      plot.onkeydown=e=>{if(['ArrowLeft','ArrowRight'].includes(e.key)){e.preventDefault();show(cursor+(e.key==='ArrowLeft'?-1:1));}};
      plot.onblur=plot.onpointerleave=()=>cross.hidden=true;
      for(const b of $$('#timeframe button')){
        b.setAttribute('aria-pressed',String(b.textContent===range));
        b.onclick=()=>{range=b.textContent;render();};
      }
    }
    new ResizeObserver(render).observe(el);
    render();
  }
  if(page==='index'){focus();drawIndicators();}
  if(page==='watchlist') watch();
  stars();
  window.addEventListener('pageshow', e=>{if(e.persisted) location.reload();});
})();
