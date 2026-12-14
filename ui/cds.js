(() => {
  'use strict';
  const $ = id => document.getElementById('cds-'+id);
  const {series,issuers,through,start,asof,missing,maxAge,roster,gaps} = JSON.parse($('data').textContent);
  const star = JSON.parse(document.getElementById('desk-data').textContent).icons.star;
  const labels = {reported:'Reported', pay:'Buyer pays', receive:'Buyer receives', trades:'Trades'};
  const core = ['ORCL','CRWV','9984'], day = 86400000;
  const names = Object.fromEntries(issuers.map(i=>[i.id,i]));
  const span = (a,b)=>(Date.parse(a)-Date.parse(b))/day;
  const usable = (k,f) => (series[k]||[]).filter(p=>Number.isFinite(p[f]));
  const count = f => issuers.filter(i=>usable(i.id,f).length).length;
  const fmt = (v,f='reported')=>v==null?'N/A':v.toLocaleString('en-US',{maximumFractionDigits:f==='trades'?0:1});
  const unit = f => f==='trades'?' trades':' bp';
  const signed = (v,f)=>v==null?'N/A':(v>0?'+':'')+fmt(v,f);
  const escape = x=>String(x).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
  const seriesFor = (k,f)=> {
    const pts=usable(k,f), last=pts.at(-1), value=last?.[f];
    function change(n) {
      if(!last) return null;
      const d=new Date(last.d);
      while(n>0){d.setUTCDate(d.getUTCDate()-1); if(d.getUTCDay()%6!==0)n--;}
      const ref=pts.find(p=>p.d===d.toISOString().slice(0,10));
      return ref?Math.round((value-ref[f])*100)/100:null;
    }
    const pct=pts.length>=20?Math.round(100*pts.reduce((a,p)=>a+(p[f]<value?1:p[f]===value?.5:0),0)/pts.length):null;
    const n=last?.[f==='trades'?'trades':f+'N'];
    const status=n+' print'+(n===1?'':'s');
    return {pts,last,value,n,status,pct,d5:change(5),d20:change(20)};
  };
  const all=Object.fromEntries(issuers.map(i=>[i.id,Object.fromEntries(Object.keys(labels).map(f=>[f,seriesFor(i.id,f)]))]));
  const preferred=k=>{
    const {reported:r,pay:p}=all[k];
    return r.last?'reported':p.last?'pay':'trades';
  };
  const health=span(asof,through)>1?'Stale archive':missing.length?'Partial archive':'DTCC SEC';
  const featured=core.filter(k=>names[k]);
  const primary=featured[0]||issuers[0]?.id;
  $('through').textContent=health+' · 5Y CDS · '+through+' UTC · ≤ '+maxAge+'d';
  $('quality').textContent=start+' to '+through+' · '+(365-missing.length)+'/365 daily files · '+count('reported')+' with a reported spread · '+(issuers.length-count('reported'))+' model only. '+(missing.length?'Missing: '+missing.join(', '):'');
  let selected=primary, mode='reported', months=12;
  $('detail').hidden=!primary;
  const gapGroups={
    excluded:['Contract mismatch · 合约不符','Name matched, but no contract qualified. 匹配到参考实体，但合约未通过筛选。'],
    unpriced:['No usable spread · 利差不可用','Eligible trades, no current spread. 有合格成交，但缺少可用的近期利差或估算值。'],
    expired:['Stale spread · 利差过期','Last usable spread is over '+maxAge+' days old. 最近有效利差距发布日已超过 '+maxAge+' 天。'],
    unmatched:['No match · 未匹配到记录','No exact entity match in available files. 在可用公开记录中，未匹配到该法律实体的名称或别名。'],
    unknown:['Incomplete history · 缺少筛选记录','No eligible observations. 现有数据不足以判断具体原因。']
  };
  const explanations={
    product:'Product not classified as senior single-name corporate CDS · 合约未标为单一企业的优先债 CDS',
    terms:'Package or nonstandard terms · 组合交易、组合标记不明或条款非标准',
    currency:'Notional currency mismatch · 名义本金币种不符',
    tenor:'Wrong tenor or maturity date · 剩余期限不在 4.5 至 5.5 年内，或到期日不符',
    expiry:'Missing or invalid expiry · 到期日缺失或无效',
    spread_format:'Invalid unit or range · 按披露单位换算后，利差无效或超出允许范围',
    spread_terms:'Ambiguous spread · 缺少固定票息，无法判断是否为完整利差',
    no_upfront:'No usable upfront amount · 未披露可用的期初付款金额',
    notional:'No usable notional · 缺少可用的名义本金',
    coupon:'Missing or unsupported coupon · 票息缺失或不是 100 或 500 bp',
    model:'No valid estimate · 付款条件不符或模型无法得出有效估算'
  };
  function gapName(key){
    const suffix={SHAZ:' (SHAZ)',NBIS:' (NBIS)',AWS:' (AWS)'}[key]||'';
    return '<a data-gap="'+key+'" href="#cds-'+key+'">'+escape(roster[key].name+suffix)+'</a>';
  }
  function gapRow([key,g]){
    const why=(g.reasons||[]).map(code=>explanations[code]).filter(Boolean);
    const dates=g.lastMatch?['Last match 最近匹配 '+g.lastMatch]:g.lastTrade?
      ['Trade 最近成交 '+g.lastTrade,'Spread 最近有效利差 '+(g.lastSpread||'N/A')]:[];
    return '<div class="gap-row">'+gapName(key)+(dates.length?'<div class="gap-dates">'+dates.map(d=>'<small>'+escape(d)+'</small>').join('')+'</div>':'')+
      (why.length?'<span>'+why.join(' / ')+'</span>':'')+'</div>';
  }
  function renderGaps(){
    const entries=Object.entries(gaps);
    $('jump').textContent='Coverage gaps · 未纳入主图 ('+entries.length+') ↘';
    $('window').textContent=start+' 至 '+through+' UTC · '+(365-missing.length)+'/365 files';
    $('gap-summary').textContent=issuers.length+' on chart · '+entries.length+' without a current spread · 每日筛选 '+Object.keys(roster).length+
      ' 个标的。有效利差或估算值距发布日不超过 '+maxAge+' 天，就会自动进入主图。'+
      (missing.length?'Partial archive · 缺少 '+missing.length+' 天记录。':'')+
      (span(asof,through)>1?'Stale archive · 数据更新滞后。':'');
    $('reasons').innerHTML=Object.entries(gapGroups).map(([status,[title,desc]])=>{
      const group=entries.filter(([,g])=>g.status===status);
      if(!group.length)return '';
      group.sort((a,b)=>(b[1].lastSpread||'').localeCompare(a[1].lastSpread||''));
      const list=status==='unmatched'||status==='unknown';
      return '<section data-status="'+status+'"><div><h3>'+title+' <small>'+group.length+'</small></h3><p>'+desc+'</p></div>'+
        (list?'<div class="gap-list">'+group.map(([key])=>gapName(key)).join('')+'</div>':
          '<div>'+group.map(gapRow).join('')+'</div>')+'</section>';
    }).join('');
  }
  renderGaps();
  const extras=issuers.filter(i=>!featured.includes(i.id));
  $('switch').hidden=!extras.length;
  $('switch').innerHTML=extras.map(i=>'<button data-key="'+i.id+'" title="'+escape(i.id)+'">'+escape(i.id==='META'?'Meta':i.name)+'</button>').join('');
  const color={reported:'#48deca',pay:'#f4be6b',receive:'#b1a0ff',trades:'#80b6ff'};
  const mini = (a,f) => {
    if(!a.length)return '';
    const vals=a.map(p=>p[f]),lo=Math.min(...vals),hi=Math.max(...vals);
    return '<svg viewBox="0 0 130 44" preserveAspectRatio="none" aria-hidden="true">'+a.map(p=>
      '<circle cx="'+(3+124*span(p.d,start)/364)+'" cy="'+(40-36*(hi===lo?.5:(p[f]-lo)/(hi-lo)))+'" r="1.6" fill="'+color[f]+'"/>').join('')+'</svg>';
  };
  function cards(){
    $('core').innerHTML=featured.map(k=>{
      const i=names[k], f=preferred(k), a=all[k][f];
      const title=f==='pay'?'Model · buyer pays':labels[f];
      return '<button data-key="'+k+'" class="box" aria-pressed="'+(k===selected)+'"><span class="core-label">'+escape(i.name)+'<small>'+i.ccy+'</small></span>'+
        '<span class="core-line"><b>'+fmt(a.value,f)+(a.last?unit(f):'')+'</b>'+mini(a.pts,f)+'</span>'+
        (f==='pay'?'<span class="other-case reverse">Buyer receives: '+(a.last.receive!=null?fmt(a.last.receive)+' bp':'no feasible value')+'</span>':'<span class="other-case">Daily median · '+a.pts.length+' days in 1Y</span>')+
        '<span class="core-foot"><span style="color:'+color[f]+'">'+title+'</span><span>'+(a.last?a.last.d+' · '+a.status:'No print')+'</span></span></button>';
    }).join('');
  }
  function context(i,a){
    const recent=a.pts.filter(p=>span(through,p.d)<30).map(p=>p[mode]).sort((x,y)=>x-y);
    const n=recent.length,j=Math.floor(n/2);
    const ref=n>=3?(recent[j]+recent[Math.floor((n-1)/2)])/2:null;
    const sample=n+' observation day'+(n===1?'':'s');
    const scope=mode==='pay'?'Buyer pays · ':'';
    const baseline=scope+(ref==null?'30D · '+sample+' · No median':('30D median · '+fmt(ref,mode)+unit(mode)+' · '+sample));
    const amount=i.ccy==='JPY'?100000000:1000000;
    const money=v=>i.ccy+' '+Math.round(amount*v/10000).toLocaleString('en-US');
    const cost=mode==='trades'?'Includes prints without a disclosed spread. 含未披露利差的成交。':
      'Annual equivalent / '+i.ccy+(i.ccy==='JPY'?' 100m':' 1m')+' · '+
      (mode==='reported'?money(a.value):'Buyer pays: '+money(a.value)+(a.last.receive!=null?' · Buyer receives: '+money(a.last.receive):''));
    $('context').innerHTML='<span>'+baseline+'</span><span>'+cost+'</span>';
  }
  function draw(){
    const box=$('plot'), w=box.clientWidth, h=224, left=46, right=w-14;
    if(w<100)return;
    const end=Date.parse(through), from=months===12?Date.parse(start):end-Math.round(365*months/12)*day;
    const fields=mode==='pay'?['pay','receive']:[mode];
    const pts=(series[selected]||[]).filter(p=>Date.parse(p.d)>=from && fields.some(f=>p[f]!=null));
    if(!pts.length){
      box.innerHTML='<div class="cds-empty">No observations for this period · 该区间无合格记录</div>';
      box.onpointerdown=box.onpointermove=box.onkeydown=null;return;
    }
    const values=pts.flatMap(p=>fields.map(f=>p[f])).filter(Number.isFinite);
    const max=Math.max(...values),min=Math.min(...values),pad=Math.max(2,(max-min)*.1);
    const low=mode==='trades'?0:Math.max(0,min-pad), high=mode==='trades'?Math.max(4,Math.ceil(max/4)*4):max+pad;
    const x=d=>left+(right-left)*(Date.parse(d)-from)/(end-from);
    const y=v=>12+(h-12)*(1-(v-low)/(high-low));
    let g='';
    for(let j=0;j<=4;j++){
      const v=low+(high-low)*j/4, pos=y(v);
      g+='<path d="M'+left+' '+pos+'H'+right+'" stroke="#2b3544" stroke-dasharray="3 4"/><text x="'+(left-8)+'" y="'+(pos+4)+'" text-anchor="end">'+fmt(v,mode)+'</text>';
    }
    const ticks=w<490?3:7;
    for(let j=0;j<ticks;j++){
      const f=j/(ticks-1), d=new Date(from+f*(end-from));
      const label=d.toLocaleDateString('en-US',months<=3?{month:'short',day:'numeric',timeZone:'UTC'}:{month:'short',year:'2-digit',timeZone:'UTC'});
      g+='<text x="'+(left+f*(right-left))+'" y="248" text-anchor="'+(j===0?'start':j===ticks-1?'end':'middle')+'">'+label+'</text>';
    }
    for(const p of pts)for(const f of fields){
      if(p[f]==null)continue;
      if(f==='trades')g+='<path d="M'+x(p.d)+' '+h+'V'+y(p[f])+'" stroke="'+color[f]+'" stroke-width="'+Math.max(1,Math.min(8,(w-60)*day/(end-from)*.8))+'"/>';
      else g+='<circle cx="'+x(p.d)+'" cy="'+y(p[f])+'" r="'+(p[f+'N']>=3?3.4:2.5)+'" fill="'+color[f]+'" opacity="'+(p[f+'N']>=3?1:.77)+'"/>';
    }
    box.innerHTML='<svg viewBox="0 0 '+w+' 256" width="100%" height="256">'+g+'</svg><div class="cds-cursor" hidden><span></span></div>';
    const cursor=box.lastElementChild;
    let index=pts.length-1;
    function show(j){
      index=Math.max(0,Math.min(pts.length-1,j));const p=pts[index], px=x(p.d);
      cursor.hidden=false;cursor.style.left=px+'px';cursor.classList.toggle('back',px>w/2);
      cursor.firstChild.textContent=p.d+'\n'+fields.map(f=>labels[f]+': '+(p[f]==null?'N/A':fmt(p[f],f)+unit(f)+(f==='trades'?'':' · n='+p[f+'N']))).join('\n');
    }
    box.onpointermove=e=>{
      const px=e.clientX-box.getBoundingClientRect().left;
      show(pts.reduce((best,p,i)=>Math.abs(x(p.d)-px)<Math.abs(x(pts[best].d)-px)?i:best,0));
    };
    box.onpointerdown=box.onpointermove;
    box.onkeydown=e=>{if(['ArrowLeft','ArrowRight'].includes(e.key)){e.preventDefault();show(index+(e.key==='ArrowLeft'?-1:1));}};
    box.onpointerleave=box.onblur=()=>cursor.hidden=true;
  }
  function detail(){
    const i=names[selected], a=all[selected][mode], model=mode==='pay', last=a.last;
    $('issuer').innerHTML='<h2>'+escape(i.name)+'<button data-pin="cds-'+selected+'" class="pin ico">'+star+'</button></h2>'+
      '<small>'+escape(i.id)+' · '+i.ccy+' · 5Y senior CDS · '+escape(i.group)+'</small>';
    document.dispatchEvent(new Event('cds-selected'));
    for(const b of $('switch').children)b.setAttribute('aria-pressed',b.dataset.key===selected);
    context(i,a);
    document.querySelectorAll('#cds button[data-mode]').forEach(b=>{
      b.hidden=!all[selected][b.dataset.mode].last;
      b.setAttribute('aria-pressed',b.dataset.mode===mode);
    });
    $('legend').innerHTML=(model?['pay','receive']:[mode]).map(f=>'<span style="color:'+color[f]+'">● '+labels[f]+(f==='trades'?'':' · bp')+'</span>').join('');
    const stats=[[model?'Model: buyer pays':mode==='trades'?'Latest trades':'Reported 5Y',last?fmt(a.value,mode)+unit(mode):'N/A'],
      ['5D change',signed(a.d5,mode)+(a.d5==null?'':unit(mode))],['20D change',signed(a.d20,mode)+(a.d20==null?'':unit(mode))],
      ['1Y percentile',a.pct==null?'N/A':a.pct+'%'],['Prints on date',a.n??'N/A'],['Days in 1Y',a.pts.length]];
    $('metrics').innerHTML=stats.map(([label,v])=>'<div><small>'+label+'</small><b>'+v+'</b></div>').join('');
    $('note').textContent=last.d+' · '+(a.n<3?'Limited sample · 当日仅 '+a.n+' 笔，单日变化仅供参考。 ':'')+(model?
      'Model only. Buyer receives on the same day: '+(last?.receive!=null?fmt(last.receive)+' bp':'N/A')+'. 付款方向未知，两种估算均非报价。':
      mode==='trades'?'Eligible trades, including unpriced prints. 成交笔数不代表信用利差。':
      'Daily median, not a closing quote. 日中位数，不是收盘报价。');
    const summary=all[selected];
    $('spcx-scope').hidden=selected!=='SPCX';
    $('audit').textContent=i.reference+' · '+summary.trades.pts.reduce((n,p)=>n+p.trades,0)+' screened prints'+
      ['reported','pay','receive'].filter(f=>summary[f].last).map(f=>' · '+summary[f].pts.length+' '+labels[f]+' days').join('')+'.';
    draw();
  }
  function choose(key,scroll=true){
    if(!Object.hasOwn(names,key))return;
    selected=key; mode=preferred(key);
    cards();detail();
    $('detail').hidden=false;
    if(scroll)($('switch').hidden?$('detail'):$('switch')).scrollIntoView({block:'start'});
  }
  function go(key){
    if(location.hash!=='#cds-'+key)history.pushState(history.state,'','#cds-'+key);
    $('notice').hidden=true;
    $('reasons').querySelector('[aria-current]')?.removeAttribute('aria-current');
    choose(key);
  }
  function anchor(){
    $('reasons').querySelector('[aria-current]')?.removeAttribute('aria-current');
    $('notice').hidden=!!primary;
    if(!primary)$('notice').textContent='No qualifying 5Y CDS spreads · 暂无近期合格利差';
    if(location.hash==='#cds-gaps'){
      if($('detail').hidden||!$('issuer').children.length)choose(primary,false);
      $('gaps').scrollIntoView();return;
    }
    if(location.hash==='#cds-method'){if($('detail').hidden||!$('issuer').children.length)choose(primary,false);$('method').open=true;$('method').scrollIntoView();return;}
    const key=location.hash==='#cds-SHA'?'SHAZ':location.hash==='#cds-SPACEX'?'SPCX':location.hash.slice(5);
    if(location.hash.startsWith('#cds-')&&Object.hasOwn(names,key))choose(key);
    else {
      if(location.hash.startsWith('#cds-') && !document.getElementById(location.hash.slice(1))){
        const gap=Object.hasOwn(gaps,key)?$('reasons').querySelector('[data-gap="'+key+'"]'):null;
        $('notice').hidden=!!gap;
        if(!gap)$('notice').textContent='No current 5Y CDS spread. 暂无合格的近期利差。';
        selected=null;
        cards();
        for(const b of $('switch').children)b.setAttribute('aria-pressed','false');
        $('detail').hidden=true;
        if(gap){
          gap.setAttribute('aria-current','location');
          gap.closest('section').scrollIntoView({block:'center'});
        }
        return;
      }
      choose(primary,false);
    }
  }
  window.addEventListener('hashchange',anchor);
  for(const id of ['core','switch'])$(id).onclick=e=>{const b=e.target.closest('[data-key]');if(b)go(b.dataset.key);};
  $('detail').addEventListener('click',e=>{
    const b=e.target.closest('button');if(!b)return;
    if(b.dataset.months){
      months=Number(b.dataset.months);
      document.querySelectorAll('[data-months]').forEach(btn=>btn.setAttribute('aria-pressed',btn===b));draw();
    }
    if(b.dataset.mode){mode=b.dataset.mode;detail();}
  });
  new ResizeObserver(draw).observe($('plot'));
  anchor();
})();
