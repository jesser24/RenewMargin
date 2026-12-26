'use strict';
document.addEventListener('DOMContentLoaded',()=>{
  const E=window.RenewMargin,$=id=>document.getElementById(id);
  const number=x=>new Intl.NumberFormat('fr-FR').format(x);
  const signed=x=>(x<0?'−':x>0?'+':'')+number(Math.abs(x))+' h';
  const day=h=>'J+'+Math.floor(h/24)+(h%24?' '+String(h%24).padStart(2,'0')+' h':'');
  const duration=h=>number(Math.floor(Math.abs(h)/24))+' j '+(Math.abs(h)%24?number(Math.abs(h)%24)+' h':'');
  const presets={
    late:{validity_days:64,first_attempt:60,failures:5,interval_hours:24,deployment_hours:0,minimum_hours:48},
    adjusted:{validity_days:64,first_attempt:'two_thirds',failures:5,interval_hours:24,deployment_hours:0,minimum_hours:48},
    short:{validity_days:45,first_attempt:'two_thirds',failures:5,interval_hours:24,deployment_hours:0,minimum_hours:48},
    boundary:{validity_days:64,first_attempt:60,failures:0,interval_hours:24,deployment_hours:48,minimum_hours:48}
  };
  const defaultPortfolio=()=>[
    {name:'Portail client',scenario:{...presets.late}},
    {name:'API publique',scenario:{validity_days:90,first_attempt:'two_thirds',failures:2,interval_hours:24,deployment_hours:4,minimum_hours:48}},
    {name:'Passerelle interne',scenario:{validity_days:45,first_attempt:'two_thirds',failures:3,interval_hours:12,deployment_hours:8,minimum_hours:72}}
  ];
  const storage={get(k){try{return localStorage.getItem('renewmargin-'+k)}catch{return null}},set(k,v){try{localStorage.setItem('renewmargin-'+k,v)}catch{}}};
  let active={...presets.late},result=null,alt=null,valid=true,services=defaultPortfolio(),toastTimer,playTimers=[],portfolioRows=[];
  try{const saved=storage.get('portfolio');if(saved)services=E.validatePortfolio(JSON.parse(saved))}catch{}
  const theme=storage.get('theme')||'dark';
  function setTheme(t){document.documentElement.dataset.theme=t==='light'?'light':'dark';$('theme').setAttribute('aria-label',t==='light'?'Activer le mode sombre':'Activer le mode clair');$('theme').title=t==='light'?'Mode sombre':'Mode clair';storage.set('theme',t);particlesDirty=true}
  let particlesDirty=true;
  setTheme(theme);$('theme').addEventListener('click',()=>setTheme(document.documentElement.dataset.theme==='dark'?'light':'dark'));
  function toast(message){$('toast').textContent=message;$('toast').hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>$('toast').hidden=true,3200)}
  function writeText(id,s){$(id).textContent=s}
  function make(tag,cls,txt){let el=document.createElement(tag);if(cls)el.className=cls;if(txt!==undefined)el.textContent=txt;return el}
  function download(name,data,type='application/json'){const url=URL.createObjectURL(new Blob([data],{type})),a=document.createElement('a');a.href=url;a.download=name;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),2000)}
  function jsonDownload(name,obj){download(name,JSON.stringify(obj,null,2)+'\n')}
  function csvDownload(name,rows){download(name,rows.map(r=>r.map(E.csvCell).join(',')).join('\r\n')+'\r\n','text/csv;charset=utf-8')}
  function syncInputs(s){$('start-rule').value=s.first_attempt==='two_thirds'?'two_thirds':'fixed';for(const k of Object.keys(E.bounds)){const value=k==='first_attempt'&&s[k]==='two_thirds'?Math.ceil(2*s.validity_days/3):s[k];$(k).value=value;document.querySelector('[data-for="'+k+'"]').value=value}
    toggleRule();validateAndRender()}
  function toggleRule(){let disabled=$('start-rule').value==='two_thirds';$('first_attempt').disabled=disabled;document.querySelector('[data-for="first_attempt"]').disabled=disabled}
  function getInput(){let out={};for(const k of Object.keys(E.bounds)){const el=$(k);if(k==='first_attempt'&&$('start-rule').value==='two_thirds'){out[k]='two_thirds';continue}if(el.value===''||!el.validity.valid)throw new Error('Vérifiez les limites de chaque paramètre.');out[k]=el.valueAsNumber}return E.validate(out)}
  function setValid(isValid){valid=isValid;for(const k of ['export','report','stress-csv','apply-alternative','add-service','play','copy-command'])$(k).disabled=!valid}
  function validateAndRender(){try{active=getInput();if(active.first_attempt==='two_thirds'){let first=Math.ceil(2*active.validity_days/3);$('first_attempt').value=first;document.querySelector('[data-for="first_attempt"]').value=first}setValid(true);$('input-error').hidden=true;render()}catch(e){setValid(false);$('input-error').hidden=false;$('input-error').textContent='Paramètres invalides. Les résultats affichés restent ceux du dernier scénario valide. '+e.message}}
  document.querySelectorAll('input[data-for]').forEach(r=>r.addEventListener('input',()=>{$(r.dataset.for).value=r.value;validateAndRender()}));
  Object.keys(E.bounds).forEach(k=>$(k).addEventListener('input',()=>{if($(k).validity.valid&&$(k).value!=='')document.querySelector('[data-for="'+k+'"]').value=$(k).value;validateAndRender()}));
  $('start-rule').addEventListener('change',()=>{toggleRule();validateAndRender()});
  $('scenario-form').addEventListener('submit',e=>e.preventDefault());
  document.querySelectorAll('[data-preset]').forEach(b=>b.addEventListener('click',()=>syncInputs({...presets[b.dataset.preset]})));
  $('reset').addEventListener('click',()=>syncInputs({...presets.late}));
  $('apply-alternative').addEventListener('click',()=>syncInputs({...active,first_attempt:'two_thirds'}));
  async function readJson(file){if(!file||file.size>65536)throw new Error('Fichier JSON de 64 Kio maximum.');return JSON.parse(await file.text())}
  $('import').addEventListener('click',()=>$('import-file').click());
  $('import-file').addEventListener('change',async()=>{try{syncInputs(E.validate(await readJson($('import-file').files[0])));toast('Scénario importé.')}catch(e){toast('Import refusé : '+e.message)}finally{$('import-file').value=''}});
  $('export').addEventListener('click',()=>valid&&jsonDownload('scenario.json',active));
  $('report').addEventListener('click',()=>valid&&jsonDownload('simulation-renewmargin.json',{scenario:active,result,alternative:alt,plan:E.plan(active),attempts:E.attempts(active)}));
  $('copy-command').addEventListener('click',async()=>{let cmd='python -m renewmargin scenario.json --compare --plan --attempts';try{await navigator.clipboard.writeText(cmd);toast('Commande copiée.')}catch{toast('Copiez la commande affichée dans le terminal.')}});
  function render(){
    result=E.calculate(active);alt=E.calculate(active,{first_attempt:'two_thirds'});let p=E.plan(active),r=result,required=Math.max(1,active.minimum_hours);
    $('verdict').classList.toggle('is-bad',!r.passed);$('verdict-status').className='status '+(r.passed?'good':'bad');$('verdict-status').replaceChildren(make('span'),document.createTextNode(r.passed?'Marge conforme':r.margin_hours<=0?'Expiration atteinte':'Marge insuffisante'));
    writeText('verdict-code','CODE CI '+(r.passed?0:1));writeText('margin',signed(r.margin_hours));writeText('margin-days',r.margin_hours>0?duration(r.margin_hours)+' disponibles':r.margin_hours===0?'Mise en service à l’expiration':duration(r.margin_hours)+' de retard');
    $('gauge').style.setProperty('--progress',Math.min(100,r.deployed_hour/r.expiry_hour*100)+'%');$('gauge').style.setProperty('--gauge',r.passed?'var(--good)':'var(--bad)');writeText('gauge-label',day(r.deployed_hour));
    writeText('verdict-desc',r.passed?'Le nouveau certificat serait mis en service '+number(r.margin_hours)+' h avant l’expiration. Le seuil de '+required+' h est respecté.':r.margin_hours<=0?'La mise en service arrive à l’expiration ou après. Avancez le renouvellement, réduisez le délai ou prévoyez davantage de marge.':'Le certificat serait remplacé avant expiration, mais il manquerait '+number(required-r.margin_hours)+' h par rapport au seuil de '+required+' h.');
    writeText('result-first',day(r.first_hour));writeText('result-success',day(r.success_hour));writeText('result-expiry',day(r.expiry_hour));
    const gain=alt.margin_hours-r.margin_hours;
    writeText('alternative-gain',signed(gain));$('alternative-gain').className=gain>=0?'good-text':'danger-text';
    writeText('alternative-text','Départ '+day(alt.first_hour)+', mise en service '+day(alt.deployed_hour)+' : marge '+signed(alt.margin_hours)+' · '+(alt.passed?'seuil respecté.':'seuil non respecté.'));
    $('apply-alternative').disabled=active.first_attempt==='two_thirds';
    const list=$('attempts');list.replaceChildren();let prev=0;
    for(const a of E.attempts(active)){if(a.number>prev+1){const tr=make('tr'),td=make('td','muted','… '+(a.number-prev-1)+' essai(s) intermédiaire(s)');td.colSpan=4;tr.append(td);list.append(tr)}
      const tr=make('tr');tr.append(make('td','',a.number),make('td','',day(a.hour)),make('td',a.succeeded?'good-text':'danger-text',a.succeeded?'Succès':'Échec'),make('td',a.would_pass?'good-text':'danger-text',signed(a.margin_if_success_hours)));list.append(tr);prev=a.number;}
    const lim=$('limits');lim.replaceChildren();
    const pairs=[['Dernier jour de départ',p.latest_start_day===null?'Impossible':'J+'+p.latest_start_day],['Échecs tolérés',p.max_failures??'Impossible'],['Déploiement maximal',p.max_deployment_hours===null?'Impossible':number(p.max_deployment_hours)+' h'],['Intervalle maximal',p.max_interval_hours===null?(active.failures===0?'Sans objet':'Impossible'):number(p.max_interval_hours)+' h'],['Validité minimale',p.min_validity_days+' j'],['Dernier succès acceptable',p.latest_success_hour===null?'Impossible':day(p.latest_success_hour)],['Marge manquante',number(p.shortfall_hours)+' h']];
    for(const [label,value] of pairs){let row=make('div');row.append(make('dt','',label),make('dd','',value));lim.append(row)}
    writeText('command','$ python -m renewmargin scenario.json --compare --plan --attempts');writeText('terminal-output',(r.passed?'OK':'ÉCHEC')+' | Marge '+signed(r.margin_hours)+' | Seuil '+active.minimum_hours+' h');
    document.querySelectorAll('[data-preset]').forEach(b=>{const s=presets[b.dataset.preset];const match=Object.keys(s).every(k=>active[k]===s[k]);b.classList.toggle('active',match);b.setAttribute('aria-pressed',String(match))});
    renderTimeline();renderStress();
  }
  function renderTimeline(){
    stopReplay();const r=result, max=Math.max(r.expiry_hour,r.deployed_hour,24)*1.045, pct=h=>Math.max(0,Math.min(100,h/max*100))+'%';const wrap=$('timeline'),track=make('div','time-track');wrap.replaceChildren(track);wrap.setAttribute('aria-label','Émission J+0, premier essai '+day(r.first_hour)+', succès '+day(r.success_hour)+', déploiement '+day(r.deployed_hour)+', expiration '+day(r.expiry_hour));
    const v=make('div','time-valid');v.style.width=pct(r.expiry_hour);track.append(v);
    const reserve=make('div','time-reserve');const from=Math.max(0,r.expiry_hour-Math.max(1,active.minimum_hours));reserve.style.left=pct(from);reserve.style.width=(r.expiry_hour-from)/max*100+'%';track.append(reserve);
    const items=[];function marker(h,type,name,replay=false){let m=make('span','time-marker '+type);m.style.left=pct(h);m.title=name+' · '+day(h);m.setAttribute('aria-hidden','true');if(replay){m.dataset.hour=h;m.dataset.event=name+' · '+day(h);items.push(m)}track.append(m);return m}
    marker(r.expiry_hour,'expiry','Expiration');
    for(let i=0;i<active.failures;i++)marker(r.first_hour+i*active.interval_hours,'fail','Échec '+(i+1),true);
    marker(r.success_hour,'success','Premier succès',true);marker(r.deployed_hour,'deploy','Déploiement',true);
    let start=make('span','time-label start','J+0');track.append(start);
    // Expiration and deployment labels use different rows to avoid overlap.
    let ex=make('span','time-label end','Expire '+day(r.expiry_hour));ex.style.left=pct(r.expiry_hour);track.append(ex);
    let end=make('span','time-label bottom end','Déployé '+day(r.deployed_hour));end.style.left=pct(r.deployed_hour);track.append(end);
    for(let k=0;k<4;k++){const h=Math.floor(r.expiry_hour/4*k/24)*24;const l=make('span','time-tick',day(h));l.style.left=pct(h);if(k===0)l.style.transform='none';track.append(l)}
    writeText('play-status','Les points rouges représentent les essais échoués.');
  }
  function stopReplay(){playTimers.forEach(clearTimeout);playTimers=[];$('play').textContent='▶ Rejouer'}
  $('play').addEventListener('click',()=>{if(playTimers.length){renderTimeline();return}const nodes=[...$('timeline').querySelectorAll('[data-event]')];nodes.forEach(n=>n.classList.add('replay-hidden'));$('play').textContent='■ Arrêter';const reduced=matchMedia('(prefers-reduced-motion: reduce)').matches;let delay=reduced?10:Math.min(380,Math.floor(4200/Math.max(1,nodes.length)));nodes.forEach((n,i)=>playTimers.push(setTimeout(()=>{n.classList.remove('replay-hidden');n.classList.add('replay-show');writeText('play-status',n.dataset.event);if(i===nodes.length-1){playTimers=[];$('play').textContent='▶ Rejouer'}},delay*(i+1))))});
  function stressData(){let n=Math.min(100,Math.max(10,active.failures+3)),arr=[];for(let i=0;i<=n;i++)arr.push([i,E.calculate(active,{failures:i}).margin_hours,E.calculate(active,{failures:i,first_attempt:'two_thirds'}).margin_hours]);return arr}
  function renderStress(){const all=stressData(),data=all.length>17?all.filter((x,i)=>i%Math.ceil(all.length/15)===0||i===all.length-1||x[0]===active.failures):all;const values=all.flatMap(x=>x.slice(1));let min=Math.min(0,...values),max=Math.max(0,...values);if(min===max)max++;const pos=x=>(x-min)/(max-min)*100;const chart=$('stress-chart');chart.replaceChildren();for(const [i,base,alternative] of data){const row=make('div','chart-row');row.append(make('span','',i+' échec'+(i!==1?'s':'')));const bars=make('div','chart-bars'),axis=make('span','chart-axis');axis.style.left=pos(0)+'%';bars.append(axis);for(const [val,cls] of [[base,'current'],[alternative,'alt']]){const bar=make('span','chart-bar '+cls);bar.style.left=Math.min(pos(0),pos(val))+'%';bar.style.width=Math.max(.15,Math.abs(pos(val)-pos(0)))+'%';bar.title=signed(val);bars.append(bar)}row.append(bars);const nums=make('div','chart-values');nums.append(make('span','',signed(base)),make('span','',signed(alternative)));row.append(nums);chart.append(row)}}
  $('stress-csv').addEventListener('click',()=>valid&&csvDownload('resilience.csv',[['echecs','marge_actuelle_h','marge_deux_tiers_h'],...stressData()]));
  function persist(){storage.set('portfolio',JSON.stringify({services}))}
  function renderPortfolio(){
    const body=$('portfolio-rows');const stress=$('portfolio-stress').valueAsNumber;
    if(!Number.isSafeInteger(stress)||stress<0||stress>100){$('portfolio-error').hidden=false;writeText('portfolio-error','Indiquez un nombre d’échecs entre 0 et 100.');$('portfolio-csv').disabled=true;return}
    $('portfolio-error').hidden=true;$('portfolio-csv').disabled=!services.length;$('portfolio-export').disabled=!services.length;portfolioRows=services.length?E.portfolio({services},stress):[];
    writeText('portfolio-total',services.length);writeText('portfolio-good',portfolioRows.filter(x=>x.passed).length);writeText('portfolio-bad',portfolioRows.filter(x=>!x.passed).length);body.replaceChildren();
    if(!portfolioRows.length){let tr=make('tr'),td=make('td','empty','Aucun service. Ajoutez la simulation ou chargez les exemples.');td.colSpan=7;tr.append(td);body.append(tr)}
    for(const x of portfolioRows){let tr=make('tr'),r=x.baseline,test=x.stress,an=x.stress_two_thirds;tr.append(make('td','',x.name),make('td','',x.scenario.validity_days+' j'),make('td',r.passed?'good-text':'danger-text',signed(r.margin_hours)),make('td',test.passed?'good-text':'danger-text',signed(test.margin_hours)),make('td',an.passed?'good-text':'danger-text',signed(an.margin_hours)),make('td',x.passed?'good-text':'danger-text',x.passed?'Conforme':'À risque'));
      const td=make('td','table-actions');const load=make('button','','Simuler'),apply=make('button','','2/3'),del=make('button','remove','Retirer');load.type=apply.type=del.type='button';load.setAttribute('aria-label','Simuler '+x.name);apply.setAttribute('aria-label','Appliquer deux tiers à '+x.name);del.setAttribute('aria-label','Retirer '+x.name);load.addEventListener('click',()=>{syncInputs(x.scenario);$('simulateur').scrollIntoView();toast('Scénario chargé : '+x.name)});apply.addEventListener('click',()=>{services[x.index]={...services[x.index],scenario:{...x.scenario,first_attempt:'two_thirds'}};persist();renderPortfolio()});del.addEventListener('click',()=>{services.splice(x.index,1);persist();renderPortfolio()});td.append(load,apply,del);tr.append(td);body.append(tr)}
  }
  $('portfolio-stress').addEventListener('input',renderPortfolio);
  $('portfolio-reset').addEventListener('click',()=>{services=defaultPortfolio();$('portfolio-stress').value=8;persist();renderPortfolio();toast('Exemples chargés.')});
  $('add-service').addEventListener('click',()=>{if(!valid)return;if(services.length>=100){toast('Limite de 100 services.');return}let n=1;while(services.some(x=>x.name==='Service '+n))n++;let name=window.prompt('Nom du service à ajouter (80 caractères maximum)','Service '+n);if(name===null)return;try{services=E.validatePortfolio({services:[...services,{name:name.trim(),scenario:{...active}}]});persist();renderPortfolio();toast('Service ajouté.')}catch(e){toast(e.message)}});
  $('portfolio-import').addEventListener('click',()=>$('portfolio-file').click());
  $('portfolio-file').addEventListener('change',async()=>{try{services=E.validatePortfolio(await readJson($('portfolio-file').files[0]));persist();renderPortfolio();toast('Portefeuille importé.')}catch(e){toast('Import refusé : '+e.message)}finally{$('portfolio-file').value=''}});
  $('portfolio-export').addEventListener('click',()=>services.length&&jsonDownload('portfolio.json',{services}));
  $('portfolio-csv').addEventListener('click',()=>csvDownload('portfolio.csv',[['service','margin_hours','two_thirds_hours','stress_hours','worst_margin_hours','max_failures','passed'],...portfolioRows.map(x=>[x.name,x.baseline.margin_hours,x.two_thirds.margin_hours,x.stress.margin_hours,x.worst_margin_hours,x.plan.max_failures,x.passed])]));
  let videoObject=null;
  function showVideo(url){$('video-placeholder').hidden=true;$('demo-video').hidden=false;$('video-error').hidden=true;$('demo-video').src=url}
  $('demo-video').addEventListener('error',()=>{$('demo-video').hidden=true;$('video-placeholder').hidden=false;$('video-error').hidden=false;writeText('video-error','Vidéo indisponible. Vérifiez le chemin ou choisissez un fichier local.')});
  $('video-local').addEventListener('click',()=>$('video-file').click());
  $('video-file').addEventListener('change',()=>{let f=$('video-file').files[0];if(!f)return;if(videoObject)URL.revokeObjectURL(videoObject);videoObject=URL.createObjectURL(f);showVideo(videoObject);$('video-file').value=''});
  if(typeof window.RENEWMARGIN_VIDEO==='string'&&window.RENEWMARGIN_VIDEO.trim()){try{const url=new URL(window.RENEWMARGIN_VIDEO,location.href);if(['https:','http:','file:'].includes(url.protocol))showVideo(url.href)}catch{}}
  syncInputs(active);renderPortfolio();
  // Lightweight canvas background that reacts to the pointer without blocking controls.
  const canvas=$('particles');const ctx=canvas.getContext('2d');const reduce=matchMedia('(prefers-reduced-motion: reduce)');
  if(ctx){let width,height,dpr,particles=[],cursor={x:-10000,y:-10000},raf=0,last=0;
    function resize(){dpr=Math.min(devicePixelRatio||1,2);width=innerWidth;height=innerHeight;canvas.width=Math.floor(width*dpr);canvas.height=Math.floor(height*dpr);ctx.setTransform(dpr,0,0,dpr,0,0);let n=Math.min(90,Math.max(20,Math.floor(width*height/21000)));particles=Array.from({length:n},()=>({x:Math.random()*width,y:Math.random()*height,vx:(Math.random()-.5)*.24,vy:(Math.random()-.5)*.24,r:.8+Math.random()*1.5}));particlesDirty=true}
    function draw(now){if(reduce.matches||document.hidden){raf=0;return}const dt=Math.min(2,(now-last)/16.67||1);last=now;if(particlesDirty){particlesDirty=false;}const color=getComputedStyle(document.documentElement).getPropertyValue('--particle').trim();ctx.clearRect(0,0,width,height);for(const p of particles){let dx=p.x-cursor.x,dy=p.y-cursor.y,dist=Math.hypot(dx,dy);let rep=dist>0&&dist<120?(120-dist)/120*.8:0;p.x+=(p.vx+dx/(dist||1)*rep)*dt;p.y+=(p.vy+dy/(dist||1)*rep)*dt;if(p.x<0)p.x=width;if(p.x>width)p.x=0;if(p.y<0)p.y=height;if(p.y>height)p.y=0;ctx.fillStyle='rgba('+color+',.48)';ctx.beginPath();ctx.arc(p.x,p.y,p.r,0,Math.PI*2);ctx.fill()}
      for(let i=0;i<particles.length;i++)for(let j=i+1;j<particles.length;j++){let a=particles[i],b=particles[j],dist=Math.hypot(a.x-b.x,a.y-b.y);if(dist<105){ctx.strokeStyle='rgba('+color+','+(.16*(1-dist/105))+')';ctx.beginPath();ctx.moveTo(a.x,a.y);ctx.lineTo(b.x,b.y);ctx.stroke()}}raf=requestAnimationFrame(draw)}
    function start(){if(!raf&&!reduce.matches&&!document.hidden)raf=requestAnimationFrame(draw)}resize();start();addEventListener('resize',()=>{resize();start()});addEventListener('pointermove',ev=>{cursor={x:ev.clientX,y:ev.clientY}},{passive:true});addEventListener('pointerleave',()=>cursor={x:-10000,y:-10000});document.addEventListener('visibilitychange',start);reduce.addEventListener('change',()=>{if(reduce.matches){cancelAnimationFrame(raf);raf=0;ctx.clearRect(0,0,width,height)}else start()});
  }
});
