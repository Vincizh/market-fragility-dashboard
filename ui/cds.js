(() => {
  'use strict';
  const $ = id => document.getElementById('cds-'+id);
  const {series,issuers,through,start,asof,missing} = JSON.parse($('data').textContent);
  const star = JSON.parse(document.getElementById('desk-data').textContent).icons.star;
  const labels = {reported:'Reported', pay:'Buyer pays', receive:'Buyer receives', trades:'Trades'};
  const core = ['ORCL','CRWV','9984'], day = 86400000;
  const names = Object.fromEntries(issuers.map(i=>[i.id,i]));
  const span = (a,b)=>(Date.parse(a)-Date.parse(b))/day;
  const stale = d => span(asof,d)>7;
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
    const status=!last?'No data':stale(last.d)?'Stale':n<3?'Thin':'3+ prints';
    return {pts,last,value,n,status,pct,d5:change(5),d20:change(20)};
  };
  const all=Object.fromEntries(issuers.map(i=>[i.id,Object.fromEntries(Object.keys(labels).map(f=>[f,seriesFor(i.id,f)]))]));
  const preferred=k=>{
    const {reported:r,pay:p}=all[k];
    if(r.last&&!stale(r.last.d))return 'reported';
    if(p.last&&(!r.last||p.last.d>r.last.d))return 'pay';
    return r.last?'reported':'trades';
  };
  const health=span(asof,through)>1?'Stale archive':missing.length?'Partial archive':'DTCC SEC';
  $('through').textContent=health+' · Through '+through+' UTC · '+count('trades')+' of '+issuers.length+' entities traded · '+count('reported')+' with reported spreads in 1Y';
  $('quality').textContent=start+' to '+through+' · '+(365-missing.length)+'/365 daily files · '+count('pay')+' entities with at least one buyer-pays scenario. '+(missing.length?'Missing: '+missing.join(', '):'');
  let selected='ORCL', mode='reported', months=12;
  const color={reported:'#48deca',pay:'#f4be6b',receive:'#b1a0ff',trades:'#80b6ff'};
  const mini = (a,f) => {
    if(!a.length)return '';
    const vals=a.map(p=>p[f]),lo=Math.min(...vals),hi=Math.max(...vals);
    return '<svg viewBox="0 0 130 44" preserveAspectRatio="none" aria-hidden="true">'+a.map(p=>
      '<circle cx="'+(3+124*span(p.d,start)/364)+'" cy="'+(40-36*(hi===lo?.5:(p[f]-lo)/(hi-lo)))+'" r="1.6" fill="'+color[f]+'"/>').join('')+'</svg>';
  };
  function cards(){
    $('core').innerHTML=core.map(k=>{
      const i=names[k], f=preferred(k), a=all[k][f];
      const title=f==='pay'?'Model · buyer pays':labels[f];
      return '<button data-key="'+k+'" class="box" aria-pressed="'+(k===selected)+'"><span class="core-label">'+escape(i.name)+'<small>'+i.ccy+'</small></span>'+
        '<span class="core-line"><b>'+fmt(a.value,f)+(a.last?unit(f):'')+'</b>'+mini(a.pts,f)+'</span>'+
        (f==='pay'?'<span class="other-case reverse">Buyer receives: '+(a.last.receive!=null?fmt(a.last.receive)+' bp':'no feasible value')+'</span>':'<span class="other-case">'+(a.last?a.n+' qualifying print'+(a.n===1?'':'s'):'No observation')+'</span>')+
        '<span class="core-foot"><span style="color:'+color[f]+'">'+title+'</span><span>'+(a.last?a.last.d+' · '+a.status:'No print')+'</span></span></button>';
    }).join('');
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
    document.querySelectorAll('#cds button[data-mode]').forEach(b=>b.setAttribute('aria-pressed',b.dataset.mode===mode));
    $('legend').innerHTML=(model?['pay','receive']:[mode]).map(f=>'<span style="color:'+color[f]+'">● '+labels[f]+(f==='trades'?'':' · bp')+'</span>').join('');
    const stats=[[model?'Model: buyer pays':mode==='trades'?'Latest trades':'Reported 5Y',last?fmt(a.value,mode)+unit(mode):'N/A'],
      ['5D change',signed(a.d5,mode)+(a.d5==null?'':unit(mode))],['20D change',signed(a.d20,mode)+(a.d20==null?'':unit(mode))],
      ['1Y percentile',a.pct==null?'N/A':a.pct+'%'],['Prints on date',a.n??'N/A'],['Days in 1Y',a.pts.length]];
    $('metrics').innerHTML=stats.map(([label,v])=>'<div><small>'+label+'</small><b>'+v+'</b></div>').join('');
    $('metrics').classList.toggle('cds-muted',a.status==='Stale');
    $('note').textContent=(last?last.d+' · '+a.status+' · ':'')+(model?
      'Model only. Buyer receives on the same day: '+(last?.receive!=null?fmt(last.receive)+' bp':'N/A')+'. 付款方向未知，两种估算均非报价。':
      mode==='trades'?'Eligible trades, including unpriced prints. 成交笔数不代表信用利差。':
      'Daily median, not a closing quote. '+(last?'不足三笔标为 Thin。':'无合格披露利差。切换模式查看预付款情景或成交活动。'));
    const summary=all[selected];
    $('audit').textContent=i.reference+' · '+summary.trades.pts.reduce((n,p)=>n+p.trades,0)+' screened prints · '+
      summary.reported.pts.length+' reported days · '+summary.pay.pts.length+' buyer-pays days · '+summary.receive.pts.length+' buyer-receives days.';
    draw();
  }
  function choose(key,scroll=true,f=null){
    if(!Object.hasOwn(names,key))return;
    selected=key; mode=f==='receive'?'pay':f||preferred(key);
    cards();detail();
    if(scroll)$('detail').scrollIntoView({block:'start'});
  }
  function go(key,f){
    if(location.hash!=='#cds-'+key)history.pushState(null,'','#cds-'+key);
    choose(key,true,f);
  }
  function anchor(){
    if(location.hash==='#cds-method'){if(!$('issuer').children.length)choose('ORCL',false);$('method').open=true;$('method').scrollIntoView();return;}
    const key=location.hash.slice(5);
    if(location.hash.startsWith('#cds-')&&Object.hasOwn(names,key))choose(key);
    else choose('ORCL',false);
  }
  window.addEventListener('hashchange',anchor);
  $('core').onclick=e=>{const b=e.target.closest('[data-key]');if(b)go(b.dataset.key);};
  $('detail').addEventListener('click',e=>{
    const b=e.target.closest('button');if(!b)return;
    if(b.dataset.months){
      months=Number(b.dataset.months);
      document.querySelectorAll('[data-months]').forEach(btn=>btn.setAttribute('aria-pressed',btn===b));draw();
    }
    if(b.dataset.mode){mode=b.dataset.mode;detail();}
  });
  new ResizeObserver(draw).observe($('plot'));
  for(const g of new Set(issuers.map(i=>i.group)))$('group').add(new Option(g,g));
  let sort='default',dir=-1,offset=0;
  const limit=12;
  function table(){
    const f=$('basis').value, query=$('q').value.toLowerCase().trim();
    const list=issuers.filter(i=>(!$('group').value||i.group===$('group').value)&&
      [i.name,i.reference,i.id,i.group].join(' ').toLowerCase().includes(query)).map(i=>{
        const a=all[i.id][f];
        return {...i,...a,date:a.last?.d,days:a.pts.length};
      });
    const ordered=list.sort((a,b)=>{
      if(sort==='default')return Number(!a.last)-Number(!b.last)||Number(!series[a.id]?.length)-Number(!series[b.id]?.length);
      if(a[sort]==null||b[sort]==null)return Number(a[sort]==null)-Number(b[sort]==null);
      return dir*(typeof a[sort]==='string'?a[sort].localeCompare(b[sort]):a[sort]-b[sort]);
    });
    $('count').textContent=list.length+' entities';
    $('table-note').textContent=(f==='reported'?'Reported only · no model substitution':f==='trades'?'All screened prints · counts, not spreads':'Hypothetical · '+labels[f])+
      ' · '+list.filter(i=>i.last).length+' with observations in 1Y · Select an issuer to explore.';
    const cols={name:'Issuer',value:f==='trades'?'Trades':'5Y bp',d5:'Δ 5D',d20:'Δ 20D',pct:'1Y %ile',n:'Prints',days:'Days',date:'Last obs.',status:'Sample'};
    if(f==='trades')delete cols.n;
    $('columns').innerHTML='<tr>'+Object.entries(cols).map(([k,title])=>'<th><button data-sort="'+k+'">'+title+(sort===k?dir===1?' ↑':' ↓':'')+'</button></th>').join('')+'</tr>';
    $('rows').innerHTML=ordered.slice(offset,offset+limit).map(i=>{
      const fields={name:'<button data-issuer="'+i.id+'">'+escape(i.name)+'<small>'+i.id+' · '+i.ccy+'</small></button>',
        value:fmt(i.value,f), d5:signed(i.d5,f),d20:signed(i.d20,f),pct:i.pct==null?'N/A':i.pct+'%',n:i.n??'N/A',days:i.days,date:i.date||'N/A',status:i.status};
      return '<tr class="'+(!i.last||i.status==='Stale'?'cds-muted':'')+'">'+Object.keys(cols).map(k=>
        '<td data-label="'+cols[k]+'">'+fields[k]+'</td>').join('')+'</tr>';
    }).join('');
    $('footer').innerHTML='<span>'+(list.length?(offset+1)+'–'+Math.min(offset+limit,list.length)+' / '+list.length:'No matches')+'</span>'+
      '<button data-step="-1" '+(offset?'':'disabled')+'>Previous</button><button data-step="1" '+(offset+limit>=list.length?'disabled':'')+'>Next</button>';
  }
  for(const id of ['q','group','basis'])$(id).oninput=()=>{offset=0;table();};
  $('columns').onclick=e=>{
    const key=e.target.dataset.sort;if(!key)return;
    dir=sort===key?-dir:key==='name'?1:-1;sort=key;offset=0;table();
  };
  $('rows').onclick=e=>{
    const key=e.target.closest('button')?.dataset.issuer, f=$('basis').value;
    if(key)go(key,all[key][f].last?f:preferred(key));
  };
  $('footer').onclick=e=>{if(e.target.dataset.step){offset+=Number(e.target.dataset.step)*limit;table();$('screen').scrollIntoView();}};
  table();anchor();
})();
