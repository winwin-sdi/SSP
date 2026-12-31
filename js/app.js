/* ════════════════════════════════════════════════════════
   SSP 수첩 — 앱 로직
   · 데이터는 data/*.json 에서 읽는다 (members.json 이 단일 원본 — 생일 메일 Actions 도 같은 파일을 사용)
   · 모든 클릭은 data-act 속성 + 이벤트 위임으로 처리 (인라인 onclick 없음)
   · 설정(PIN·버전)은 바로 아래 CONFIG 한 곳에서만 관리
════════════════════════════════════════════════════════ */
(function(){
'use strict';

const CONFIG={
  PIN_HASH:'',            // ← tools/set-pin.ps1 가 채웁니다. 비어 있으면 PIN 화면을 사용하지 않습니다.
  PIN_SALT:'SSP12:',
  VERSION:'202612311541',     // ← tools/bump-version.ps1 가 index.html 과 함께 갱신합니다.
  UPCOMING_DAYS:30,
  URL_MEMBERS:'data/members.json',
  URL_RULES:'data/rules.json',
  URL_NOTICES:'data/notices.json',
  URL_NEWS:'data/news.json'
};

/* ── 유틸 ── */
const $=(s,r)=>(r||document).querySelector(s);
const $$=(s,r)=>Array.from((r||document).querySelectorAll(s));
const esc=s=>s==null?'':String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const icon=(n,cls)=>`<svg class="ico ${cls||''}" aria-hidden="true"><use href="#i-${n}"/></svg>`;
const store={
  get(k,d){try{const v=localStorage.getItem(k);return v===null?d:JSON.parse(v);}catch(e){return d;}},
  set(k,v){try{localStorage.setItem(k,JSON.stringify(v));}catch(e){}},
  del(k){try{localStorage.removeItem(k);}catch(e){}}
};
const vibrate=p=>{try{if(navigator.vibrate&&!(navigator.userActivation&&!navigator.userActivation.hasBeenActive)) navigator.vibrate(p||[10]);}catch(e){}};
const reduceMotion=()=>window.matchMedia&&matchMedia('(prefers-reduced-motion: reduce)').matches;
const pad=n=>String(n).padStart(2,'0');
const dateKey=d=>d.getFullYear()+'-'+pad(d.getMonth()+1)+'-'+pad(d.getDate());

/* ── 분과 · 지역 설정 ── */
const DIVS=[
  {name:'소재극판',cls:'div-d',icon:'hex',    desc:'양극재·음극재·전해액·분리막·소재·설비',tab:'var(--blue)'},
  {name:'셀조립',  cls:'div-g',icon:'hexfill',desc:'CAN·CAP Assy·조립설비·검사장비·용접',  tab:'var(--g-solid)'},
  {name:'모듈팩',  cls:'div-p',icon:'diamond',desc:'BMS·Pack·Module·자동화설비·보호회로',  tab:'var(--p-solid)'}
];
const REGIONS={'02':'서울','031':'경기','032':'인천','033':'강원','041':'충남','042':'대전','043':'충북','044':'세종','051':'부산','052':'울산','053':'대구','054':'경북','055':'경남','061':'전남','062':'광주','063':'전북','064':'제주'};
const SORTS=[['name','가나다순'],['founded-asc','설립 오래된 순'],['founded-desc','설립 최근 순'],['anniv','창립기념일 가까운 순']];
const PAGES=['home','dir','rules','more'];

/* ── 상태 ── */
const S={
  members:[],byId:{},leaders:[],rules:null,notices:[],meta:{},
  page:'home',from:'home',curId:null,scroll:{},
  div:'전체',q:'',sort:'name',region:'전체',kind:'전체',onlyFav:false,
  favs:new Set(store.get('ssp_fav',[])),
  recent:store.get('ssp_recent_art',[]),
  recentM:store.get('ssp_recent_m',[]),kwCnt:null,news:[],newsAt:'',newsAll:false,
  openCh:new Set(),
  celebs:[],stale:false,ready:false,splashDone:false
};
let deferredPrompt=null;

/* ── 한글 초성 · 검색 ── */
const CHO=Array.from('ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ');
function choChar(c){const k=c.charCodeAt(0)-0xAC00;return(k>=0&&k<=11171)?CHO[Math.floor(k/588)]:c.toLowerCase();}
const choStr=s=>Array.from(String(s||'')).map(choChar).join('');
const isCho=t=>Array.from(t).every(c=>CHO.indexOf(c)>=0);
const tokens=q=>String(q||'').trim().toLowerCase().split(/\s+/).filter(Boolean);
const rx=t=>t.replace(/[.*+?^${}()|[\]\\]/g,'\\$&');
function hl(text,toks){
  text=String(text==null?'':text);
  const ts=(toks||[]).filter(t=>t&&!isCho(t)).sort((a,b)=>b.length-a.length).map(rx);
  if(!ts.length) return esc(text);
  const re=new RegExp(ts.join('|'),'gi');let out='',last=0,m;
  while((m=re.exec(text))){
    if(m[0]===''){re.lastIndex++;continue;}
    out+=esc(text.slice(last,m.index))+'<mark class="hl">'+esc(m[0])+'</mark>';
    last=m.index+m[0].length;
  }
  return out+esc(text.slice(last));
}
function searchMatch(m,toks){
  if(!toks.length) return {ok:true,hint:''};
  for(const t of toks){
    const ok=isCho(t)?m._cho.indexOf(t)>=0:m._hay.indexOf(t)>=0;
    if(!ok) return {ok:false};
  }
  let hint='';
  const coreCho=choStr(m.company+' '+m.ceo+' '+m.products);
  const coreOk=toks.every(t=>isCho(t)?coreCho.indexOf(t)>=0:m._core.indexOf(t)>=0);
  if(!coreOk){
    const s=m.staff.find(s=>toks.every(t=>isCho(t)?s._cho.indexOf(t)>=0:s._hay.indexOf(t)>=0));
    if(s) hint=(s.kind+' · '+s.name+' '+(s.position||'')).trim();
  }
  return {ok:true,hint};
}

/* ── 데이터 ── */
const initials=s=>String(s).replace(/\(주\)|\(유\)/g,'').trim().slice(0,2);
const nameKey=c=>String(c).replace(/\(주\)|\(유\)/g,'').trim();
const MAP_POS_KEYS=Object.values(REGIONS);
const regionOf=tel=>REGIONS[String(tel||'').split('-')[0]]||'기타';
function nextAnniv(m,now){
  now=now||new Date();
  const t0=new Date(now.getFullYear(),now.getMonth(),now.getDate());
  let y=t0.getFullYear();
  let d=new Date(y,m.anniversary_month-1,m.anniversary_day);
  if(d<t0){y++;d=new Date(y,m.anniversary_month-1,m.anniversary_day);}
  return {days:Math.round((d-t0)/864e5),years:y-m.founded_year,date:d};
}
function prep(raw){
  S.meta={term:raw.term||'',period:raw.period||'',updated:raw.updated||''};
  S.members=(raw.members||[]).map((r,i)=>{
    const m=Object.assign({},r);
    m.idx=i;
    m.staff=Array.isArray(r.staff)?r.staff:(r.staff?[r.staff]:[]);
    m.dv=DIVS.find(d=>d.name===m.division)||DIVS[0];
    m.region=(r.region&&MAP_POS_KEYS.includes(r.region))?r.region:regionOf(m.tel);
    m.displayTitle=m.title||m.role||'대표';
    m.annLabel=m.anniversary_month+'월 '+m.anniversary_day+'일';
    m._core=[m.company,m.ceo,m.products,m.role,m.title,m.region,m.tel,m.email,m.division].filter(Boolean).join(' ').toLowerCase();
    m.staff.forEach(s=>{
      s._hay=[s.kind,s.name,s.position,s.dept,s.tel,s.email].filter(Boolean).join(' ').toLowerCase();
      s._cho=choStr(s.name);
    });
    m._hay=m._core+' '+m.staff.map(s=>s._hay).join(' ');
    m._cho=choStr([m.company,m.ceo,m.products].join(' '))+' '+m.staff.map(s=>s._cho).join(' ');
    return m;
  });
  S.byId={};S.members.forEach(m=>{S.byId[m.id]=m;});
  S.leaders=(raw.leaders||[]).map(l=>Object.assign({},l,{m:S.members.find(x=>x.company===l.company)}));
  S.favs=new Set(Array.from(S.favs).filter(id=>S.byId[id]));
}
async function loadJSON(url,cacheKey){
  try{
    const r=await fetch(url,{cache:'no-cache'});
    if(!r.ok) throw new Error('HTTP '+r.status);
    const j=await r.json();
    store.set(cacheKey,j);
    return {data:j,stale:false};
  }catch(err){
    const c=store.get(cacheKey,null);
    if(c) return {data:c,stale:true};
    throw err;
  }
}

/* ── 공통 조각 ── */
function avatar(m,size){
  const ini=initials(m.company);
  const cls='av av-'+size+' '+m.dv.cls;
  if(m.logo) return `<div class="${cls} has-logo" data-ini="${esc(ini)}"><img src="${esc(m.logo)}" alt="" loading="lazy" decoding="async"></div>`;
  return `<div class="${cls}">${esc(ini)}</div>`;
}
const photoThumb=m=>m.photo?`<div class="ph ph-s"><img src="${esc(m.photo)}" alt="" loading="lazy" decoding="async"></div>`:'';
function rolePill(m){
  const r=m.role;if(!r) return '';
  const map={'회장':'pill-gold','부회장':'pill-slate','총무':'pill-blue','감사':'pill-red'};
  if(r.indexOf('분과장')>=0) return `<span class="pill pill-div">${esc(r)}</span>`;
  return map[r]?`<span class="pill ${map[r]}">${esc(r)}</span>`:'';
}
function leaderPill(l){
  const b=l.badge;
  const map={pg:'pill-gold',ps:'pill-slate',pb2:'pill-blue',pr:'pill-red'};
  const dmap={ds:'div-d',gs:'div-g',ms:'div-p'};
  if(dmap[b]) return `<span class="pill pill-div ${dmap[b]}">${esc(l.role)}</span>`;
  return `<span class="pill ${map[b]||'pill-blue'}">${esc(l.role)}</span>`;
}
const ddayPill=d=>d===0?'<span class="pill pill-today">오늘</span>':`<span class="pill pill-dday">D-${d}</span>`;
const empty=(ic,msg)=>`<div class="empty">${icon(ic)}<div>${esc(msg)}</div></div>`;

/* ── 토스트 · 모달 ── */
let toastTimer;
function toast(msg,dur,warn){
  const t=$('#toast');t.textContent=msg;
  t.classList.toggle('warn',!!warn);t.classList.add('show');
  clearTimeout(toastTimer);toastTimer=setTimeout(()=>t.classList.remove('show'),dur||2200);
}
const modalStack=[];let lastFocus=null;
function openModal(id){
  const el=$('#'+id);if(!el) return;
  lastFocus=document.activeElement;
  el.classList.add('show');
  if(modalStack.indexOf(id)<0) modalStack.push(id);
  const f=el.querySelector('button,input,[tabindex]');
  if(f&&id!=='lightbox') setTimeout(()=>{try{f.focus({preventScroll:true});}catch(e){}},60);
}
function closeModal(id){
  const el=$('#'+id);if(!el||!el.classList.contains('show')) return;
  el.classList.remove('show');
  const i=modalStack.lastIndexOf(id);if(i>=0) modalStack.splice(i,1);
  if(id==='lightbox') $('#lightbox-img').src='';
  if(lastFocus&&lastFocus.focus){try{lastFocus.focus({preventScroll:true});}catch(e){}}
}
function closeTopModal(){
  const id=modalStack[modalStack.length-1];
  if(!id) return false;
  closeModal(id);return true;
}
function openDlg(o){
  $('#dlg-icon').innerHTML=icon(o.icon);
  $('#dlg-title').textContent=o.title;
  $('#dlg-value').textContent=o.value;
  const box=$('#dlg-btns');box.innerHTML='';
  o.buttons.forEach(b=>{
    const el=document.createElement('button');
    el.className='btn '+(b.cls||'');el.textContent=b.label;
    if(b.full) el.style.gridColumn='1/-1';
    el.addEventListener('click',()=>{closeModal('dlg');if(b.fn) b.fn();});
    box.appendChild(el);
  });
  openModal('dlg');
}
function openSheet(html){
  $('#sheet').innerHTML='<div class="grab"></div>'+html;
  openModal('sheet-wrap');
}

/* ── 클립보드 · 전화 · 메일 · 웹 ── */
function copyText(text,label){
  vibrate([15]);
  const done=()=>toast((label||'')+' 복사됨');
  if(navigator.clipboard&&navigator.clipboard.writeText){
    navigator.clipboard.writeText(text).then(done).catch(()=>toast(text,3000));
  }else{
    const ta=document.createElement('textarea');ta.value=text;document.body.appendChild(ta);ta.select();
    try{document.execCommand('copy');done();}catch(e){toast(text,3000);}ta.remove();
  }
}
const telHref=t=>'tel:'+String(t).replace(/[^\d+]/g,'');
function callNum(tel){
  vibrate([10]);
  openDlg({icon:'phone',title:'전화하시겠습니까?',value:tel,buttons:[
    {label:'취소'},
    {label:'전화 연결',cls:'btn-dark',fn:()=>{vibrate([20,30,20]);location.href=telHref(tel);}},
    {label:'번호 복사',full:true,fn:()=>copyText(tel,'전화번호')}
  ]});
}
function sendMail(email){
  vibrate([10]);
  openDlg({icon:'mail',title:'이메일을 보내시겠습니까?',value:email,buttons:[
    {label:'취소'},
    {label:'이메일 열기',cls:'btn-dark',fn:()=>{vibrate([20]);location.href='mailto:'+email;}},
    {label:'주소 복사',full:true,fn:()=>copyText(email,'이메일')}
  ]});
}
function openWeb(url){
  vibrate([10]);
  openDlg({icon:'globe',title:'홈페이지를 여시겠습니까?',value:url,buttons:[
    {label:'취소'},
    {label:'열기',cls:'btn-dark',fn:()=>{window.open(url,'_blank','noopener,noreferrer');}},
    {label:'주소 복사',full:true,fn:()=>copyText(url,'주소')}
  ]});
}

/* ── 연락처 저장(vCard) · 공유 ── */
function vcard(c){
  const e=s=>String(s==null?'':s).replace(/\\/g,'\\\\').replace(/\r?\n/g,'\\n').replace(/,/g,'\\,').replace(/;/g,'\\;');
  const name=String(c.name||'');
  return ['BEGIN:VCARD','VERSION:3.0',
    'N:'+e(name.slice(0,1))+';'+e(name.slice(1))+';;;',
    'FN:'+e(name),
    'ORG:'+e(c.org),
    c.title?'TITLE:'+e(c.title):'',
    c.tel?'TEL;TYPE=WORK,VOICE:'+e(c.tel):'',
    c.email?'EMAIL;TYPE=INTERNET,WORK:'+e(c.email):'',
    c.url?'URL:'+c.url:'',
    c.note?'NOTE:'+e(c.note):'',
    'END:VCARD'].filter(Boolean).join('\r\n');
}
const ceoCard=m=>({name:m.ceo,org:m.company,title:m.displayTitle,tel:m.tel,email:m.email,url:m.website,note:'SSP 제12기 · '+m.division+' 분과 · 대표'});
const staffCard=(m,s)=>({name:s.name,org:m.company,title:s.position,tel:s.tel,email:s.email,url:m.website,note:'SSP '+s.kind+(s.dept?' · '+s.dept:'')});
function downloadBlob(fileName,type,text,msg){
  const blob=new Blob([text],{type});
  const url=URL.createObjectURL(blob);
  const a=document.createElement('a');a.href=url;a.download=fileName;
  document.body.appendChild(a);a.click();a.remove();
  setTimeout(()=>URL.revokeObjectURL(url),4000);
  vibrate([15]);toast(msg,3200);
}
function downloadVcf(fileName,cards){
  downloadBlob(fileName+'.vcf','text/vcard;charset=utf-8',cards.map(vcard).join('\r\n')+'\r\n','연락처 파일(.vcf)을 저장했습니다. 열어서 연락처에 추가하세요.');
}
/* 연락처 일괄 저장: 확인 창 → .vcf 한 파일로 */
function bulkVcf(list,withStaff,label){
  const cards=[];
  list.forEach(m=>{cards.push(ceoCard(m));if(withStaff) m.staff.forEach(s=>cards.push(staffCard(m,s)));});
  if(!cards.length){toast('저장할 회원사가 없습니다');return;}
  openDlg({icon:'userplus',title:'연락처 '+cards.length+'건을 저장할까요?',value:list.length+'개사 · '+(withStaff?'대표 + 담당자':'대표만')+' · 받은 파일을 열면 한 번에 추가됩니다',buttons:[
    {label:'취소'},
    {label:'저장',cls:'btn-dark',fn:()=>downloadVcf('SSP수첩_'+label,cards)}
  ]});
}
async function shareMember(m){
  const text=['['+m.company+']','대표: '+m.ceo+' '+m.displayTitle,'전화: '+m.tel,'이메일: '+m.email,'홈페이지: '+m.website,'주거래 품목: '+m.products].join('\n');
  const url=location.href.split('#')[0].split('?')[0]+'#'+m.id;
  if(navigator.share){
    try{await navigator.share({title:m.company,text,url});}catch(e){}
  }else copyText(text+'\n'+url,'회사 정보');
}

/* ── 즐겨찾기 ── */
function toggleFav(id){
  const m=S.byId[id];if(!m) return;
  if(S.favs.has(id)){S.favs.delete(id);toast('즐겨찾기에서 해제했습니다');}
  else{S.favs.add(id);toast('즐겨찾기에 추가했습니다');}
  store.set('ssp_fav',Array.from(S.favs));vibrate([10]);
  if(S.page==='detail'&&S.curId===id) renderDetail(m,true);
  if(S.page==='dir') renderList();
  renderFavs();refit();
  if(S.onlyFav&&S.page==='dir') updateFilterBadge();
}

/* ── 회사명 한 줄 맞춤: 칸에 안 들어가면 글자를 12px까지 줄이고, 그래도 넘치면 … 처리 ── */
function fitNames(root){
  (root||document).querySelectorAll('.fit1').forEach(el=>{
    if(!el.clientWidth) return;
    el.style.fontSize='';
    let s=parseFloat(getComputedStyle(el).fontSize);
    while(el.scrollWidth>el.clientWidth+0.5&&s>12){s-=0.5;el.style.fontSize=s+'px';}
  });
}
let fitT;
function refit(){cancelAnimationFrame(fitT);fitT=requestAnimationFrame(()=>fitNames());}
window.addEventListener('resize',()=>{clearTimeout(refit.t);refit.t=setTimeout(refit,120);});
/* ════ 공지·일정 ════ */
const WD=['일','월','화','수','목','금','토'];
const pd=s=>{const m=/^\s*(\d{4})-(\d{1,2})-(\d{1,2})\s*$/.exec(String(s||''));if(!m) return null;const d=new Date(+m[1],+m[2]-1,+m[3]);return(d.getMonth()===+m[2]-1&&d.getDate()===+m[3])?d:null;};
const todayD=()=>{const d=new Date();return new Date(d.getFullYear(),d.getMonth(),d.getDate());};
const nType=n=>n.type||((n.time||n.place)?'일정':'공지');
const nEnd=n=>pd(n.end)||pd(n.date);
function nDateLabel(n){
  const d=pd(n.date);if(!d) return n.date||'';
  let s=(d.getMonth()+1)+'월 '+d.getDate()+'일('+WD[d.getDay()]+')';
  const e=pd(n.end);if(e&&e>d) s+=' ~ '+(e.getMonth()+1)+'월 '+e.getDate()+'일('+WD[e.getDay()]+')';
  if(n.time) s+=' '+n.time;
  return s;
}
function noticeSets(){
  const t=todayD();
  const all=S.notices.map((n,i)=>Object.assign({},n,{i}));
  const ev=all.filter(n=>nType(n)==='일정'&&pd(n.date));
  return {
    up:ev.filter(n=>nEnd(n)>=t).sort((a,b)=>pd(a.date)-pd(b.date)),
    past:ev.filter(n=>nEnd(n)<t).sort((a,b)=>pd(b.date)-pd(a.date)).slice(0,5),
    notes:all.filter(n=>nType(n)!=='일정'||!pd(n.date)).sort((a,b)=>(b.pin?1:0)-(a.pin?1:0)||String(b.date||'').localeCompare(String(a.date||'')))
  };
}
function renderNoticeHome(){
  const el=$('#home-notice');if(!el) return;
  const {up,notes}=noticeSets(),t=todayD(),rows=[];
  up.slice(0,2).forEach(n=>{
    const d=pd(n.date),days=Math.round((d-t)/864e5);
    rows.push(`<button class="up-row nt-row" data-act="goto-more">
      <span class="nt-d ev"><b>${d.getDate()}</b><small>${d.getMonth()+1}월</small></span>
      <span class="ub"><b class="fit1">${esc(n.title)}</b><span>${esc(nDateLabel(n))}${n.place?' · '+esc(n.place):''}</span></span>
      ${days>=0?ddayPill(days):'<span class="pill pill-div">진행 중</span>'}</button>`);
  });
  const latest=notes.find(n=>{const d=pd(n.date);return n.pin||!d||(t-d)/864e5<=45;});
  if(latest) rows.push(`<button class="up-row nt-row" data-act="goto-more"><span class="nt-d">${icon('bell')}</span><span class="ub"><b class="fit1">${esc(latest.title)}</b><span>공지${latest.date?' · '+esc(latest.date):''}</span></span>${icon('right','chev')}</button>`);
  el.innerHTML=rows.length?`<div class="stitle">공지 · 일정<small>전체는 더보기 탭</small></div>`+rows.join(''):'';
}
function noticeMoreHtml(){
  const {up,past,notes}=noticeSets();
  if(!up.length&&!past.length&&!notes.length) return `<div class="nt"><p>등록된 공지·일정이 없습니다.</p></div>`;
  const link=n=>/^https?:\/\//.test(n.link||'')?`<a class="btn btn-sm" href="${esc(n.link)}" target="_blank" rel="noopener noreferrer">자세히 보기</a>`:'';
  const ev=(n,isPast)=>`<div class="nt${isPast?' past':''}"><div class="nd">${esc(nDateLabel(n))}${n.place?' · '+esc(n.place):''}</div><b>${esc(n.title)}</b>${n.body?`<p>${esc(n.body)}</p>`:''}<div class="nt-btns">${isPast?'':`<button class="btn btn-sm" data-act="ics" data-i="${n.i}">${icon('calendar')}캘린더에 추가</button>`}${link(n)}</div></div>`;
  const nt=n=>`<div class="nt"><div class="nd">${n.pin?'📌 ':''}${esc(n.date||'')}</div><b>${esc(n.title)}</b>${n.body?`<p>${esc(n.body)}</p>`:''}${link(n)?`<div class="nt-btns">${link(n)}</div>`:''}</div>`;
  return (up.length?`<div class="nt-h">다가오는 일정</div>`+up.map(n=>ev(n,false)).join(''):'')
    +(notes.length?`<div class="nt-h">공지</div>`+notes.map(nt).join(''):'')
    +(past.length?`<div class="nt-h">지난 일정</div>`+past.map(n=>ev(n,true)).join(''):'');
}
/* 일정 → 캘린더 파일(.ics): 시간이 있으면 시간 일정, 없으면 종일 일정 · 하루 전 알림 포함 */
const pad2=n=>String(n).padStart(2,'0');
const icsD=d=>d.getFullYear()+pad2(d.getMonth()+1)+pad2(d.getDate());
const icsEsc=s=>String(s||'').replace(/\\/g,'\\\\').replace(/\r?\n/g,'\\n').replace(/,/g,'\\,').replace(/;/g,'\\;');
function downloadIcs(n){
  const d=pd(n.date);if(!d) return;
  const e=pd(n.end)||d,TM=/^\d{1,2}:\d{2}$/;
  let start,end;
  if(TM.test(n.time||'')){
    const [h,mi]=n.time.split(':').map(Number);
    const s=new Date(d.getFullYear(),d.getMonth(),d.getDate(),h,mi);
    const et=TM.test(n.endTime||'')?n.endTime.split(':').map(Number):null;
    const en=et?new Date(e.getFullYear(),e.getMonth(),e.getDate(),et[0],et[1]):new Date(s.getTime()+2*3600e3);
    const f=x=>icsD(x)+'T'+pad2(x.getHours())+pad2(x.getMinutes())+'00';
    start='DTSTART:'+f(s);end='DTEND:'+f(en);
  }else{
    start='DTSTART;VALUE=DATE:'+icsD(d);
    end='DTEND;VALUE=DATE:'+icsD(new Date(e.getFullYear(),e.getMonth(),e.getDate()+1));
  }
  const stamp=new Date().toISOString().replace(/[-:]/g,'').replace(/\.\d+Z$/,'Z');
  const lines=['BEGIN:VCALENDAR','VERSION:2.0','PRODID:-//SSP//Notebook//KO','CALSCALE:GREGORIAN','BEGIN:VEVENT',
    'UID:ssp-'+n.date+'-'+n.i+'@ssp','DTSTAMP:'+stamp,start,end,'SUMMARY:'+icsEsc(n.title),
    n.place?'LOCATION:'+icsEsc(n.place):'',n.body?'DESCRIPTION:'+icsEsc(n.body):'',
    'BEGIN:VALARM','TRIGGER:-P1D','ACTION:DISPLAY','DESCRIPTION:'+icsEsc(n.title),'END:VALARM','END:VEVENT','END:VCALENDAR'].filter(Boolean);
  downloadBlob('SSP_'+n.date+'.ics','text/calendar;charset=utf-8',lines.join('\r\n')+'\r\n','일정 파일(.ics)을 저장했습니다. 열면 캘린더에 추가됩니다.');
}

/* ════ 최근 본 회원사 · 품목 키워드 ════ */
const shortName=s=>String(s).replace(/\((주|유)\)/g,'').trim();
function pushRecentM(id){
  S.recentM=[id].concat(S.recentM.filter(x=>x!==id)).slice(0,6);
  store.set('ssp_recent_m',S.recentM);renderRecentM();
}
function recentChipsHtml(from){
  const l=S.recentM.map(id=>S.byId[id]).filter(Boolean);
  return l.length?`<div class="rc-row">${l.map(m=>`<button class="rc-chip ${m.dv.cls}" data-act="open" data-id="${m.id}" data-from="${from}">${avatar(m,'xs')}<span>${esc(shortName(m.company))}</span></button>`).join('')}</div>`:'';
}
function renderRecentM(){
  const h=$('#home-recent');
  if(h){const c=recentChipsHtml('home');h.innerHTML=c?`<div class="stitle">최근 본 회원사<small><button class="lnk-x" data-act="clear-recent">지우기</button></small></div>`+c:'';}
  renderQuick();
}
/* 품목 키워드: 분과별 목록 (선택한 분과 업체 안에서 1곳 이상 해당하는 키워드만, 건수도 그 분과 기준) */
const KW_BY_DIV={
  '전체':['양극','음극','전해액','분리막','CAN','CAP','검사','설비','BMS','PCM','OLED'],
  '소재극판':['양극','음극','활물질','전해액','분리막','동박','CAN','설비','OLED'],
  '셀조립':['CAN','CAP','검사','프레스','사출','용접','포메이션','권취','설비'],
  '모듈팩':['BMS','PCM','ESS','자동화','HVC','충방전','냉각','보호회로','설비']
};
function kwHtml(){
  const dv=S.div||'전체';
  /* 분과·지역·담당·즐겨찾기 필터를 모두 반영한 범위 안에서 센다 (눌렀을 때 결과가 0곳이 되지 않도록) */
  const pool=S.members.filter(m=>(dv==='전체'||m.division===dv)&&(S.region==='전체'||m.region===S.region)
    &&(S.kind==='전체'||m.staff.some(s=>s.kind===S.kind))&&(!S.onlyFav||S.favs.has(m.id)));
  const kws=(KW_BY_DIV[dv]||KW_BY_DIV['전체']).map(k=>({k,n:pool.filter(m=>searchMatch(m,tokens(k)).ok).length})).filter(x=>x.n>0);
  const cur=S.q.trim().toLowerCase();
  if(!kws.length) return '';
  return `<div class="qk-l">품목 키워드</div><div class="rc-row kw-row">${kws.map(x=>`<button class="chip" data-act="kw" data-v="${esc(x.k)}" aria-pressed="${cur===x.k.toLowerCase()}">${esc(x.k)} <small>${x.n}</small></button>`).join('')}</div>`;
}
function renderQuick(){
  const el=$('#dir-quick');if(!el||!S.ready) return;
  const kr=el.querySelector('.kw-row'),sl=kr?kr.scrollLeft:0;
  const rc=(!S.q&&!activeFilters().length&&S.div==='전체')?recentChipsHtml('dir'):'';
  el.innerHTML=(rc?`<div class="qk-l">최근 본 회원사</div>`+rc:'')+kwHtml();
  const k2=el.querySelector('.kw-row');if(k2) k2.scrollLeft=sl;
}
/* ════ 길찾기 · 홈 화면 추가 카드 ════ */
function openNav(m){
  const q=encodeURIComponent(m.address||shortName(m.company));
  const a=(href,label,cls)=>`<a class="btn ${cls||''} btn-block" href="${esc(href)}" target="_blank" rel="noopener noreferrer">${label}</a>`;
  openSheet(`<div class="guide-head"><b>${esc(m.company)}</b><span>지도 · 길찾기</span></div>
    <div class="sub">${m.address?esc(m.address):'회사명으로 지도 앱에서 검색합니다 (정확한 주소는 지도에서 확인하세요)'}</div>
    <div class="nav-btns">${a('https://map.naver.com/p/search/'+q,'네이버지도 열기','btn-primary')}${a('https://map.kakao.com/link/search/'+q,'카카오맵 열기')}${a('https://www.google.com/maps/search/?api=1&query='+q,'구글지도 열기')}</div>
    <button class="btn btn-block" data-act="close-sheet" style="margin-top:8px">닫기</button>`);
}
function renderInstallCard(){
  const el=$('#home-install');if(!el) return;
  if(isStandalone()||store.get('ssp_install_card_hide',0)){el.innerHTML='';return;}
  el.innerHTML=`<div class="ins-card">${icon('phone-app')}<div class="ins-t"><b>홈 화면에 추가하세요</b><small>앱처럼 한 번에 열 수 있어요</small></div><button class="btn btn-primary btn-sm" data-act="install">추가 방법</button><button class="icon-btn" data-act="ins-x" aria-label="닫기">${icon('x')}</button></div>`;
}

/* ════ 회원사 뉴스 (data/news.json · Actions가 하루 2번 갱신) ════ */
/* 새 기사 표시: 마지막으로 "회원사 뉴스" 탭을 본 뒤 추가된 기사 수 (처음 방문 시에는 기준만 저장) */
function initHomeTab(){
  if(S.homeTab) return;
  let v='';try{v=sessionStorage.getItem('ssp_home_tab')||'';}catch(e){}
  S.homeTab=(v==='members'||v==='news')?v:'leaders';
}
function updateNewsBadge(){
  initHomeTab();
  const btn=document.querySelector('.htabs [data-v="news"]');if(!btn) return;
  const items20=(S.news||[]).filter(n=>/^https?:\/\//.test(n.link||'')).slice(0,20);
  const links=items20.map(n=>n.link);
  /* NEW·뱃지는 기사 날짜가 최근 3일 이내일 때만 (늦게 수집된 옛 기사는 제외) */
  const cut=new Date(Date.now()-3*864e5),pad=x=>('0'+x).slice(-2);
  const cutStr=cut.getFullYear()+'-'+pad(cut.getMonth()+1)+'-'+pad(cut.getDate());
  const recent=new Set(items20.filter(n=>String(n.date||'')>=cutStr).map(n=>n.link));
  let b=btn.querySelector('.nbadge');
  if(!links.length){if(b) b.remove();return;}
  /* 기준(ssp_news_seen)은 최초 방문 때만 저장. 이후 기준에 없던 기사는 직접 눌러 읽기 전까지 배지·NEW 유지 */
  let seen=store.get('ssp_news_seen',null);
  if(!Array.isArray(seen)){store.set('ssp_news_seen',links);seen=links;}
  const read=store.get('ssp_news_read',[]);
  const fr=links.filter(l=>seen.indexOf(l)<0&&read.indexOf(l)<0&&recent.has(l));
  S.newsFresh=new Set(fr);
  const n=fr.length;
  if(n>0){
    if(!b){b=document.createElement('i');b.className='nbadge';btn.appendChild(b);}
    b.textContent=n>9?'9+':String(n);b.setAttribute('aria-label','새 기사 '+n+'건');
  }else if(b) b.remove();
}
/* 'YYYY-MM-DD HH:MM'(한국 시간) → '방금 / N분 전 / N시간 전 / N일 전' */
function agoText(s){
  const t=Date.parse(String(s||'').replace(' ','T')+':00+09:00');if(isNaN(t)) return '';
  const m=Math.floor((Date.now()-t)/60000);
  if(m<2) return '방금';if(m<60) return m+'분 전';
  const h=Math.floor(m/60);if(h<24) return h+'시간 전';
  return Math.floor(h/24)+'일 전';
}
/* 뉴스 파일만 다시 불러와 화면 갱신 (주소에 시각을 붙여 중간 캐시를 건너뜀) */
async function refreshNews(force){
  if(!S.ready||S.newsBusy) return false;
  const now=Date.now();
  if(!force&&now-(S.newsFetchedAt||0)<5*60*1000) return false;
  S.newsBusy=true;
  try{
    const r=await fetch(CONFIG.URL_NEWS+'?t='+now,{cache:'no-store'});
    if(!r.ok) throw new Error('HTTP '+r.status);
    const j=await r.json();
    const changed=(j.updated||'')!==S.newsAt;
    store.set('ssp_cache_news',j);
    S.news=j.items||[];S.newsAt=j.updated||'';S.newsFetchedAt=now;
    renderNewsHome();
    return changed;
  }catch(e){return null;}
  finally{S.newsBusy=false;}
}
function renderNewsHome(){
  updateNewsBadge();
  const el=$('#home-news');if(!el) return;
  const all=(S.news||[]).filter(n=>/^https?:\/\//.test(n.link||''));
  if(!all.length){el.innerHTML=S.homeTab==='news'?`<div class="stitle">회원사 뉴스</div><div class="note-line">표시할 뉴스가 아직 없습니다.</div>`:'';return;}
  const nOnly=S.homeTab==='news',N=5,showAll=S.newsAll||nOnly,fr0=S.newsFresh||new Set();
  /* 접힌 상태에서도 뱃지에 잡힌 새 기사는 순서 상관없이 항상 목록에 보이게 함 */
  const list=showAll?all.slice(0,20):all.slice(0,20).filter((n,i)=>i<N||fr0.has(n.link));
  const md=d=>{const a=String(d||'').split('-');return a.length>2?(+a[1])+'.'+(+a[2]):'';};
  const more=(all.length>3&&!nOnly)?`<button class="up-more" data-act="news-more" aria-expanded="${S.newsAll}">${S.newsAll?'접기':'뉴스 더 보기'}</button>`:'';
  const ago=agoText(S.newsAt),fresh=S.newsFresh||new Set();
  el.innerHTML=`<div class="stitle">회원사 뉴스<small>${S.newsAt?esc(S.newsAt.slice(5,16))+' 갱신'+(ago?' · '+ago:''):'최근 기사'}<button type="button" class="news-rf" data-act="news-refresh" aria-label="뉴스 새로고침" title="뉴스 새로고침">↻</button></small></div>`
    +`<div class="news-list${showAll?' all':''}">`+list.map(n=>`<a class="news-row${fresh.has(n.link)?' is-new':''}" href="${esc(n.link)}" target="_blank" rel="noopener noreferrer"><b>${fresh.has(n.link)?'<em class="news-new">NEW</em>':''}${esc(n.title)}</b><span>${esc(shortName(n.company))}${n.source?' · '+esc(n.source):''} · ${md(n.date)}</span></a>`).join('')+`</div>`+more;
}
/* ════ 홈 ════ */
function renderHome(){
  const total=S.members.length;
  const counts=DIVS.map(d=>({d,n:S.members.filter(m=>m.division===d.name).length}));
  $('#home-body').innerHTML='';
  const hd=$('#hero-div');
  if(hd) hd.innerHTML=`<div class="hbar" aria-hidden="true">${counts.map(c=>`<i class="${c.d.cls}" style="flex:${c.n||0}"></i>`).join('')}</div>`
    +`<div class="hdv">${counts.map(c=>`<button class="hdi ${c.d.cls}" style="flex:${c.n||1}" data-act="goto-div" data-v="${c.d.name}" aria-label="${c.d.name} 분과 ${c.n}개사 보기"><span class="hdn"><span class="hdd"></span>${c.d.name}</span><b id="cnt-div-${c.d.cls}">${c.n}<small>개사</small></b></button>`).join('')}</div>`;
  $('#home-top').innerHTML=`<div id="home-install"></div><div id="home-notice"></div>`;
  $('#home-left').innerHTML=`
    <div id="home-up"></div>
    <div id="home-favs"></div>
    <div id="home-recent"></div>`;
  renderInstallCard();renderNoticeHome();renderUpcoming();renderFavs();renderRecentM();renderNewsHome();renderLeaders();renderMap();refit();
  $('#home-note').textContent=(S.stale?'오프라인 · 마지막으로 저장된 데이터입니다. ':'')+(S.meta.updated?'데이터 기준일 '+S.meta.updated:'');
}
function renderUpcoming(){
  const now=new Date();
  const arr=S.members.map(m=>Object.assign({m},nextAnniv(m,now))).sort((a,b)=>a.days-b.days);
  let list=arr.filter(x=>x.days<=CONFIG.UPCOMING_DAYS);
  let small='앞으로 '+CONFIG.UPCOMING_DAYS+'일 이내';
  if(!list.length){list=arr.slice(0,3);small='가장 가까운 순';}
  const MAXUP=2,total=list.length,more=!S.upAll&&total>MAXUP;
  if(more) list=list.slice(0,MAXUP);
  const moreBtn=total>MAXUP?`<button class="up-more" data-act="up-more" aria-expanded="${!more}">${more?'외 '+(total-MAXUP)+'곳 더 보기':'접기'}</button>`:'';
  $('#home-up').innerHTML=`<div class="stitle">다가오는 창립기념일<small>${small}</small></div>`+list.map(x=>`
    <button class="up-row ${x.m.dv.cls}" data-act="open" data-id="${x.m.id}" data-from="home">
      ${avatar(x.m,'s')}
      <span class="ub"><b class="fit1">${esc(x.m.company)}</b><span>${x.m.annLabel} · 창립 ${x.years}주년</span></span>
      ${ddayPill(x.days)}
    </button>`).join('')+moreBtn;
}
function renderFavs(){
  const el=$('#home-favs');if(!el) return;
  const list=S.members.filter(m=>S.favs.has(m.id)).sort((a,b)=>nameKey(a.company).localeCompare(nameKey(b.company),'ko'));
  if(!list.length){el.innerHTML='';return;}
  el.innerHTML=`<div class="stitle">즐겨찾기<small>${list.length}개사</small></div>`+list.map(m=>`
    <button class="up-row ${m.dv.cls}" data-act="open" data-id="${m.id}" data-from="home">
      ${avatar(m,'s')}
      <span class="ub"><b class="fit1">${esc(m.company)}</b><span>${esc(m.ceo)} ${esc(m.displayTitle)}</span></span>
      <span class="pill pill-div">${esc(m.division)}</span>
    </button>`).join('');
}
function renderLeaders(){
  initHomeTab();
  const pg=$('#page-home'),mode=S.homeTab,mem=mode==='members';
  if(pg){pg.classList.toggle('home-mem',mem);pg.classList.toggle('home-newsonly',mode==='news');}
  document.querySelectorAll('.htabs [data-act="home-tab"]').forEach(b=>{const on=b.dataset.v===mode;b.classList.toggle('on',on);b.setAttribute('aria-selected',on);b.tabIndex=on?0:-1;});
  if(mode==='news'){$('#home-leaders').innerHTML='';return;}
  if(mem){
    $('#home-leaders').innerHTML=S.members.slice().sort((a,b)=>nameKey(a.company).localeCompare(nameKey(b.company),'ko')).map(m=>
      `<div class="lr ${m.dv.cls}" role="button" tabindex="0" data-act="open" data-id="${m.id}" data-from="home" aria-label="${esc(m.company)} 상세 보기">
      ${avatar(m,'s')}
      <div class="lc"><b class="fit1">${esc(m.company)}</b><div class="lm"><span class="ln">${esc(m.ceo||'')}</span><span class="pill pill-div ${m.dv.cls}">${esc(m.dv.name)}</span>${m.tel?`<span class="tel-link" role="link" tabindex="0" data-act="call" data-v="${esc(m.tel)}">${esc(m.tel)}</span>`:''}</div></div>
      ${photoThumb(m)}
    </div>`).join('');
    return;
  }
  $('#home-leaders').innerHTML=S.leaders.map(l=>{
    const m=l.m;
    const act=m?` role="button" tabindex="0" data-act="open" data-id="${m.id}" data-from="home" aria-label="${esc(l.company)} 상세 보기"`:'';
    return `<div class="lr ${l.chair?'chair':''} ${m?m.dv.cls:''}"${act}>
      ${m?avatar(m,'s'):`<div class="av av-s">${esc(initials(l.company))}</div>`}
      <div class="lc"><b class="fit1">${esc(l.company)}</b><div class="lm"><span class="ln">${esc(l.name)}</span>${leaderPill(l)}<span class="tel-link" role="link" tabindex="0" data-act="call" data-v="${esc(l.tel)}">${esc(l.tel)}</span></div></div>
      ${m?photoThumb(m):''}
    </div>`;
  }).join('');
}
/* ── 회원사 위치 지도 (전화 지역번호 기준 · 외부 지도 서비스 없이 내장 SVG) ── */
const MAP_OUTLINE=[[128.37,38.62],[128.55,38.30],[128.65,38.15],[128.95,37.78],[129.10,37.60],[129.20,37.38],[129.42,37.05],[129.45,36.75],[129.43,36.40],[129.50,36.15],[129.58,36.05],[129.45,35.85],[129.45,35.55],[129.30,35.38],[129.20,35.15],[129.05,35.05],[128.85,35.08],[128.65,35.07],[128.50,34.92],[128.30,34.90],[128.05,34.95],[127.85,34.90],[127.72,34.75],[127.60,34.72],[127.45,34.55],[127.30,34.45],[127.05,34.45],[126.80,34.42],[126.55,34.30],[126.35,34.45],[126.30,34.70],[126.35,34.85],[126.30,35.05],[126.45,35.25],[126.45,35.45],[126.55,35.62],[126.60,35.85],[126.75,35.98],[126.55,36.10],[126.50,36.35],[126.45,36.55],[126.15,36.75],[126.40,36.95],[126.62,36.90],[126.75,37.00],[126.80,37.15],[126.65,37.30],[126.60,37.45],[126.45,37.60],[126.25,37.65],[126.45,37.80],[126.70,37.80],[126.75,37.95],[127.05,38.10],[127.30,38.30],[127.60,38.28],[127.95,38.30],[128.15,38.40]];
const MAP_POS={'서울':[126.98,37.56],'경기':[127.45,37.25],'인천':[126.5,37.45],'강원':[128.3,37.75],'충남':[126.85,36.55],'대전':[127.38,36.3],'충북':[127.8,36.75],'세종':[127.28,36.5],'부산':[129.05,35.17],'울산':[129.3,35.55],'대구':[128.58,35.85],'경북':[128.9,36.35],'경남':[128.3,35.35],'전남':[126.95,34.85],'광주':[126.85,35.16],'전북':[127.1,35.75],'제주':[126.55,33.38]};
const MAP_X=lon=>+((lon-125.9)*48.6+4).toFixed(1),MAP_Y=lat=>+((38.75-lat)*60+4).toFixed(1);
function mapLand(){
  const land=MAP_OUTLINE.map((p,i)=>(i?'L':'M')+MAP_X(p[0])+' '+MAP_Y(p[1])).join('')+'Z';
  const jeju=`<ellipse cx="${MAP_X(126.55)}" cy="${MAP_Y(33.38)}" rx="${(0.36*48.6).toFixed(1)}" ry="${(0.15*60).toFixed(1)}"/>`;
  return `<g class="mp-land"><path d="${land}"/>${jeju}</g>`;
}
/* 지역별 회원사 수 + 분과별 구성 */
function regionStats(){
  const st={};
  S.members.forEach(m=>{
    const o=st[m.region]||(st[m.region]={n:0,div:{}});
    o.n++;o.div[m.division]=(o.div[m.division]||0)+1;
  });
  return st;
}
/* 원 하나를 분과 구성 비율의 링으로 그림 (회원사가 많은 지역은 구성이 한눈에 보임) */
function ringBubble(r,cx,cy,o,extra){
  const rad=6.5+2*Math.sqrt(o.n),sw=4.2,rm=rad-sw/2,C=2*Math.PI*rm;
  /* 지역명 위치: 기본은 원 아래, 겹치는 곳만 위(t)·오른쪽(r) */
  const side=({'서울':'t','경북':'t','경기':'r','대구':'r'})[r]||'b';
  let lx=cx,ly=+(cy+rad+10).toFixed(1),la='middle';
  if(side==='t') ly=+(cy-rad-3).toFixed(1);
  if(side==='r'){lx=+(cx+rad+2).toFixed(1);ly=+(cy+3).toFixed(1);la='start';}
  let off=0;
  const arcs=DIVS.filter(d=>o.div[d.name]).map(d=>{
    const len=o.div[d.name]/o.n*C;
    const s=`<circle class="${d.cls}" cx="${cx}" cy="${cy}" r="${rm.toFixed(2)}" fill="none" stroke-width="${sw}" stroke-dasharray="${len.toFixed(2)} ${(C-len).toFixed(2)}" stroke-dashoffset="${(-off).toFixed(2)}" transform="rotate(-90 ${cx} ${cy})" style="stroke:var(--solid)"/>`;
    off+=len;return s;
  }).join('');
  return `<g class="mp-b${extra||''}" data-act="map-region" data-v="${r}" role="button" tabindex="0" aria-label="${r} ${o.n}개사 보기"><circle class="mp-bg" cx="${cx}" cy="${cy}" r="${rad.toFixed(1)}"/>${arcs}<text x="${cx}" y="${(cy+4.6).toFixed(1)}" text-anchor="middle">${o.n}</text><text class="mp-rn" x="${lx}" y="${ly}" text-anchor="${la}">${r}</text></g>`;
}
function renderMap(){
  const el=$('#home-map');if(!el) return;
  const st=regionStats();
  const bubbles=Object.keys(MAP_POS).filter(r=>st[r]).sort((a,b)=>st[b].n-st[a].n).map(r=>ringBubble(r,MAP_X(MAP_POS[r][0]),MAP_Y(MAP_POS[r][1]),st[r])).join('');
  const rows=Object.entries(st).sort((a,b)=>b[1].n-a[1].n||a[0].localeCompare(b[0],'ko')).map(([r,o])=>
    `<button class="mp-row" data-act="map-region" data-v="${r}"><span class="mp-nm">${r}</span><b>${o.n}</b></button>`).join('');
  const legend=DIVS.map(d=>`<span class="mp-lg ${d.cls}"><i></i>${d.name}</span>`).join('');
  el.innerHTML=`<div class="stitle">회원사 위치</div>
    <div class="map-card">
      <svg class="mp-svg" viewBox="0 0 190 352" role="img" aria-label="대한민국 지도에 표시한 지역별 회원사 수">${mapLand()}${bubbles}</svg>
      <div class="mp-side"><div class="mp-list">${rows}</div><div class="mp-legend">${legend}</div></div>
    </div>`;
}
/* 회원사 목록: 지역을 고르면 지도 + 회원사별 점을 함께 표시 */
function renderDirMap(){
  const el=$('#dir-map');if(!el) return;
  const reg=S.region,pos=MAP_POS[reg];
  if(reg==='전체'||!pos){el.hidden=true;el.innerHTML='';return;}
  const st=regionStats(),o=st[reg];
  if(!o){el.hidden=true;el.innerHTML='';return;}
  const members=S.members.filter(m=>m.region===reg).sort((a,b)=>nameKey(a.company).localeCompare(nameKey(b.company),'ko'));
  const shown=new Set(visible().list.map(x=>x.m.id));
  const cx=MAP_X(pos[0]),cy=MAP_Y(pos[1]),n=members.length;
  const step=n>1?Math.min(10,38/Math.sqrt(n)):0;
  const dots=members.map((m,i)=>{
    const a=i*2.399963,rr=step*Math.sqrt(i+.5)*(n>1?1:0);
    const x=(cx+rr*Math.cos(a)).toFixed(1),y=(cy+rr*Math.sin(a)).toFixed(1);
    return `<circle class="md ${m.dv.cls}${shown.has(m.id)?'':' dim'}" cx="${x}" cy="${y}" r="4.6" data-act="open" data-id="${m.id}" data-from="dir" role="button" tabindex="0" aria-label="${esc(m.company)} 상세 보기"><title>${esc(m.company)}</title></circle>`;
  }).join('');
  const others=Object.keys(MAP_POS).filter(r=>r!==reg&&st[r]).map(r=>`<circle class="mp-ctx" cx="${MAP_X(MAP_POS[r][0])}" cy="${MAP_Y(MAP_POS[r][1])}" r="3"/>`).join('');
  const half=84,vx=Math.max(0,Math.min(190-2*half,cx-half)),vy=Math.max(0,Math.min(352-2*half,cy-half));
  const brk=DIVS.filter(d=>o.div[d.name]).map(d=>`<span class="mp-lg ${d.cls}"><i></i>${d.name} <b>${o.div[d.name]}</b></span>`).join('');
  el.hidden=false;
  el.innerHTML=`<div class="dm-card">
    <svg class="dm-svg" viewBox="${vx.toFixed(1)} ${vy.toFixed(1)} ${2*half} ${2*half}" role="img" aria-label="${reg} 지역 회원사 위치">${mapLand()}${others}<circle class="mp-halo" cx="${cx}" cy="${cy}" r="${(14+step*Math.sqrt(n)).toFixed(1)}"/>${dots}</svg>
    <div class="dm-info">
      <div class="dm-title">${reg}<b>${n}개사</b></div>
      <div class="mp-legend col">${brk}</div>
      <button class="btn btn-ghost dm-reset" data-act="f-region" data-v="전체">전체 지역 보기</button>
    </div>
  </div>`;
}function animateHome(){
  const total=S.members.length;
  const targets=[['cnt-company',total,'개사','span']];
  document.querySelectorAll('#hero-div .hdi b[id^="cnt-div-"]').forEach(b=>{
    targets.push([b.id,parseInt(b.textContent,10)||0,'개사','small']);
  });
  const setCounts=p=>{
    targets.forEach(t=>{const el=document.getElementById(t[0]);if(el) el.innerHTML=Math.round(t[1]*p)+'<'+t[3]+'>'+t[2]+'</'+t[3]+'>';});
  };
  if(reduceMotion()){setCounts(1);return;}
  const t0=performance.now(),dur=1100;
  (function tick(now){
    const p=Math.min((now-t0)/dur,1),e=1-Math.pow(1-p,3);
    setCounts(e);if(p<1) requestAnimationFrame(tick);
  })(t0);
}
function renderHero(){
  const m=String(S.meta.period).match(/(\d{4})\D+(\d{1,2})\D+(\d{4})\D+(\d{1,2})/);
  if(m) $('#hero-period').textContent=m[1]+'년 '+(+m[2])+'월 — '+m[3]+'년 '+(+m[4])+'월';
  const b=$('.badge');
  if(b&&S.meta.term){b.textContent=S.meta.term;}
}

/* ════ 회원사 목록 ════ */
function visible(){
  const toks=tokens(S.q),list=[];
  S.members.forEach(m=>{
    if(S.div!=='전체'&&m.division!==S.div) return;
    if(S.region!=='전체'&&m.region!==S.region) return;
    if(S.kind!=='전체'&&!m.staff.some(s=>s.kind===S.kind)) return;
    if(S.onlyFav&&!S.favs.has(m.id)) return;
    const r=searchMatch(m,toks);if(!r.ok) return;
    list.push({m,hint:r.hint});
  });
  list.sort((x,y)=>{
    const a=x.m,b=y.m;
    if(S.sort==='founded-asc'&&a.founded_year!==b.founded_year) return a.founded_year-b.founded_year;
    if(S.sort==='founded-desc'&&a.founded_year!==b.founded_year) return b.founded_year-a.founded_year;
    if(S.sort==='anniv'){const p=nextAnniv(a).days,q=nextAnniv(b).days;if(p!==q) return p-q;}
    if(S.sort==='name'&&S.div!=='전체'){
      const ac=(a.role||'').indexOf('분과장')>=0,bc=(b.role||'').indexOf('분과장')>=0;
      if(ac!==bc) return ac?-1:1;
    }
    return nameKey(a.company).localeCompare(nameKey(b.company),'ko');
  });
  return {list,toks};
}
function activeFilters(){
  const f=[];
  if(S.sort!=='name') f.push(SORTS.find(s=>s[0]===S.sort)[1]);
  if(S.region!=='전체') f.push('지역: '+S.region);
  if(S.kind!=='전체') f.push('담당: '+S.kind);
  if(S.onlyFav) f.push('즐겨찾기');
  return f;
}
function updateFilterBadge(){
  const n=activeFilters().length;
  $('#filter-btn').classList.toggle('on',n>0);
  const c=$('#filter-cnt');c.hidden=!n;c.textContent=n;
}
function card(m,hint,toks){
  const fav=S.favs.has(m.id);
  return `<article class="card mc ${m.dv.cls}" role="button" tabindex="0" data-act="open" data-id="${m.id}" data-from="dir" aria-label="${esc(m.company)} 상세 보기">
    ${avatar(m,'m')}
    <div class="mb">
      <div class="nm fit1">${hl(m.company,toks)}</div>
      <div class="sub"><span>${hl(m.ceo,toks)} ${esc(m.displayTitle)}</span>${rolePill(m)}</div>
      <div class="prod">${hl(m.products,toks)}</div>
      ${hint?`<div class="hint">${hl(hint,toks)}</div>`:''}
    </div>
    <div class="rt">
      <button class="icon-btn ${fav?'on':''}" data-act="fav" data-id="${m.id}" aria-pressed="${fav}" aria-label="${esc(m.company)} 즐겨찾기 ${fav?'해제':'추가'}">${icon('star')}</button>
      <span class="pill pill-div">${esc(m.division)}</span>
    </div>
    ${photoThumb(m)}
  </article>`;
}
function renderList(){
  if(!S.ready) return;
  const {list,toks}=visible();
  const f=activeFilters();
  $('#rc').innerHTML=`<span>${list.length}개사 표시</span>`+f.map(x=>`<span class="chip-x">${esc(x)}</span>`).join('');
  $('#ml').innerHTML=list.length?list.map(x=>card(x.m,x.hint,toks)).join(''):empty('search','검색 결과가 없습니다');
  updateFilterBadge();renderDirMap();renderQuick();refit();
  const ci=$('#si-clear');ci.hidden=!S.q;
}
function renderTabs(){
  const items=[{name:'전체',cls:'',n:S.members.length}].concat(DIVS.map(d=>({name:d.name,cls:d.cls,n:S.members.filter(m=>m.division===d.name).length,tab:d.tab})));
  $('#tabs').innerHTML=items.map(t=>`<button class="tab ${t.cls}" role="tab" aria-selected="${S.div===t.name}" data-act="div-tab" data-v="${t.name}">${t.name} (${t.n})</button>`).join('')+'<div class="tab-underline" id="tab-ul"></div>';
  requestAnimationFrame(moveUnderline);
}
function moveUnderline(){
  const ul=$('#tab-ul'),sel=$('#tabs .tab[aria-selected="true"]');
  if(!ul||!sel||!sel.offsetWidth) return;
  ul.style.left=sel.offsetLeft+'px';ul.style.width=sel.offsetWidth+'px';
  const dv=DIVS.find(d=>d.name===S.div);ul.style.background=dv?dv.tab:'var(--blue)';
}
function setDivision(name,animate){
  const names=['전체'].concat(DIVS.map(d=>d.name));
  const dir=names.indexOf(name)>names.indexOf(S.div)?'l':'r';
  S.div=name;
  $$('#tabs .tab').forEach(t=>t.setAttribute('aria-selected',String(t.dataset.v===name)));
  moveUnderline();
  const ml=$('#ml');
  if(animate&&!reduceMotion()){
    ml.classList.add('out-'+dir);
    setTimeout(()=>{renderList();ml.classList.remove('out-l','out-r');$('#page-dir').scrollTop=0;},130);
  }else{renderList();$('#page-dir').scrollTop=0;}
}
function clearSearch(){
  const si=$('#si');si.value='';S.q='';renderList();si.focus();
}
function setQuery(v){S.q=v;renderList();$('#page-dir').scrollTop=0;}
let qTimer;

/* ── 필터 시트 ── */
function openFilter(){
  fillFilter();openModal('sheet-wrap');
}
function fillFilter(){
  const regions=Object.entries(S.members.reduce((o,m)=>{o[m.region]=(o[m.region]||0)+1;return o;},{})).sort((a,b)=>b[1]-a[1]);
  const kinds=Array.from(new Set(S.members.flatMap(m=>m.staff.map(s=>s.kind)).filter(Boolean)));
  const chip=(act,v,label,on)=>`<button class="chip" data-act="${act}" data-v="${esc(v)}" aria-pressed="${on}">${esc(label)}</button>`;
  const n=visible().list.length;
  $('#sheet').innerHTML=`<div class="grab"></div><h3>필터 · 정렬</h3>
    <div class="grp">정렬</div>
    <div class="chips">${SORTS.map(s=>chip('f-sort',s[0],s[1],S.sort===s[0])).join('')}</div>
    <div class="grp">지역</div>
    <div class="chips">${chip('f-region','전체','전체',S.region==='전체')}${regions.map(r=>chip('f-region',r[0],r[0]+' '+r[1],S.region===r[0])).join('')}</div>
    <div class="grp">담당자 구분</div>
    <div class="chips">${chip('f-kind','전체','전체',S.kind==='전체')}${kinds.map(k=>chip('f-kind',k,k,S.kind===k)).join('')}</div>
    <div class="grp">보기</div>
    <div class="tog"><span id="lbl-fav">즐겨찾기만 보기</span><button class="switch" role="switch" aria-labelledby="lbl-fav" aria-checked="${S.onlyFav}" data-act="f-fav"></button></div>
    <div class="grp">연락처 일괄 저장 · 현재 목록 ${n}개사</div>
    <div class="bulk-row"><button class="btn" data-act="bulk-ceo">${icon('userplus')}대표만</button><button class="btn" data-act="bulk-all">${icon('userplus')}담당자 포함</button></div>
    <div class="foot"><button class="btn" data-act="f-reset">초기화</button><button class="btn btn-primary" data-act="close-sheet">${n}개사 보기</button></div>`;
}
function filterChanged(){renderList();fillFilter();$('#page-dir').scrollTop=0;}

/* ════ 상세 ════ */
function renderDetail(m,keepScroll){
  const pg=$('#page-detail'),st=pg.scrollTop;
  const fav=S.favs.has(m.id),an=nextAnniv(m);
  const yrs=new Date().getFullYear()-m.founded_year;
  const staff=m.staff.length?`<div class="stitle">업무담당자</div>`+m.staff.map((s,i)=>`
    <div class="sb2">
      <div class="sh"><span class="pill pill-div">${esc(s.kind)}</span><span class="sn">${esc(s.name)}</span><span class="so">${esc(s.position)}</span></div>
      <div class="sd">${esc(s.dept)}</div>
      <div class="sc">
        <button class="act act-tel" data-act="call" data-v="${esc(s.tel)}">${icon('phone')}<span class="al"><small>전화 연결</small><b>${esc(s.tel)}</b></span></button>
        <button class="act act-mail" data-act="mail" data-v="${esc(s.email)}">${icon('mail')}<span class="al"><small>이메일</small><b>${esc(s.email)}</b></span></button>
        <button class="icon-btn" data-act="vcard" data-id="${m.id}" data-i="${i}" aria-label="${esc(s.name)} 연락처 저장" title="연락처 저장">${icon('userplus')}</button>
      </div>
    </div>`).join(''):'';
  $('#dc2').innerHTML=`<div class="${m.dv.cls}">
    <div class="dh">
      <div class="dh-top">
        ${avatar(m,'l')}
        <div class="dt">
          <div class="tags"><span class="tag tag-go" role="button" tabindex="0" data-act="goto-div" data-v="${esc(m.division)}" aria-label="${esc(m.division)} 분과 회원사 보기">${esc(m.division)} 분과</span>${m.role?`<span class="tag">${esc(m.role)}</span>`:''}</div>
          <h2>${esc(m.company)}</h2>
          <div class="ceo">${esc(m.displayTitle)} ${esc(m.ceo)}</div>
        </div>
        ${m.photo?`<button class="ph ph-l" data-act="photo" data-v="${esc(m.photo)}" aria-label="${esc(m.ceo)} 대표 사진 확대"><img src="${esc(m.photo)}" alt=""></button>`:''}
      </div>
      <div class="prod-box"><small>삼성SDI 주거래 품목</small><b>${esc(m.products)}</b></div>
    </div>
    <div class="act-grid">
      <button class="act act-tel" data-act="call" data-v="${esc(m.tel)}">${icon('phone')}<span class="al"><small>전화 연결</small><b>${esc(m.tel)}</b></span></button>
      <button class="act act-mail" data-act="mail" data-v="${esc(m.email)}">${icon('mail')}<span class="al"><small>이메일</small><b>${esc(m.email)}</b></span></button>
    </div>
    <div class="act-grid three">
      <button class="act" data-act="vcard-all" data-id="${m.id}">${icon('userplus')}<b>연락처 저장</b></button>
      <button class="act" data-act="share" data-id="${m.id}">${icon('share')}<b>공유</b></button>
      <button class="act ${fav?'on':''}" data-act="fav" data-id="${m.id}" aria-pressed="${fav}">${icon('star')}<b>${fav?'즐겨찾기 해제':'즐겨찾기'}</b></button>
    </div>
    <button class="info" data-act="web" data-v="${esc(m.website)}">${icon('globe')}<span><small>웹사이트</small><b class="lnk">${esc(m.website)}</b></span></button>
    <button class="info" data-act="nav" data-id="${m.id}">${icon('pin')}<span><small>위치 (길찾기)</small><b class="lnk">${esc(m.region)}${m.address?' · '+esc(m.address):''}</b></span></button>
    <div class="info">${icon('calendar')}<span><small>설립년도</small><b>${m.founded_year}년 <span style="font-weight:500;color:var(--dim)">· 업력 ${yrs}년</span></b></span></div>
    <div class="info">${icon('gift')}<span><small>창립기념일</small><b>${esc(m.annLabel)} <span style="font-weight:500;color:var(--dim)">· ${an.days===0?'오늘 '+an.years+'주년':'다음 '+an.years+'주년 D-'+an.days}</span></b></span></div>
    ${staff}
  </div>`;
  pg.scrollTop=keepScroll?st:0;
}
function openDetail(id,from){
  const m=S.byId[id];if(!m) return;
  vibrate([15]);
  S.from=from||'dir';S.curId=id;
  renderDetail(m);
  showPage('detail');
  pushRecentM(id);
}
function goBack(){
  vibrate([10]);
  showPage(S.from||'home');
}

/* ════ 회칙 ════ */
function renderRules(){
  const R=S.rules;
  if(!R){$('#ru').innerHTML=`<div class="fail">${icon('alert')}<h3>회칙을 불러오지 못했습니다</h3><button class="btn btn-primary" data-act="retry">다시 시도</button></div>`;return;}
  $('#rules-title').textContent=R.title||'SSP 회칙';
  const total=R.chapters.reduce((n,c)=>n+c.articles.length,0);
  $('#rules-sub').textContent='총 '+R.chapters.length+'장 '+total+'조 · '+(R.applied||'');
  const q=$('#rq').value;const toks=tokens(q);
  $('#rq-clear').hidden=!q;
  let shown=0;
  let html=R.chapters.map((ch,ci)=>{
    const arts=ch.articles.filter(a=>{if(!toks.length) return true;const h=(a.no+' '+a.title+' '+a.body).toLowerCase(),hc=choStr(h);return toks.every(t=>(isCho(t)?hc:h).indexOf(t)>=0);});
    if(toks.length&&!arts.length) return '';
    shown+=arts.length;
    const open=toks.length?true:S.openCh.has(ci);
    return `<div style="margin-bottom:8px">
      <button class="ch" id="ch${ci}" data-act="ch" data-i="${ci}" aria-expanded="${open}" aria-controls="cb${ci}">
        <span class="ct2">${hl(ch.title,toks)}</span>
        <span class="meta">${arts.length}조 ${icon('right')}</span>
      </button>
      <div class="cb2" id="cb${ci}" ${open?'':'hidden'}>
        ${arts.map(a=>`<div class="art" role="button" tabindex="0" data-act="art" data-no="${esc(a.no)}" id="art-${esc(a.no)}">
          <div class="ah"><span class="an">${hl(a.no,toks)}</span><span class="at">${hl(a.title,toks)}</span></div>
          <div class="ab">${hl(a.body,toks)}</div></div>`).join('')}
      </div></div>`;
  }).join('');
  const ap=R.appendix;
  if(ap){
    const apText=(ap.title+' '+ap.rows.map(r=>r.join(' ')).join(' ')+' '+(ap.note||'')).toLowerCase();
    const apCho=choStr(apText);
    if(!toks.length||toks.every(t=>(isCho(t)?apCho:apText).indexOf(t)>=0)){
      shown++;
      html+=`<div class="adb"><div class="adt">${icon('info')} ${esc(ap.title)}</div>
        <table class="kt"><thead><tr>${ap.columns.map(c=>`<th>${esc(c)}</th>`).join('')}</tr></thead>
        <tbody>${ap.rows.map(r=>'<tr>'+r.map((c,i)=>`<td class="${i===2?'mo':''}">${esc(c)}</td>`).join('')+'</tr>').join('')}</tbody></table>
        <div class="adn">${esc(ap.note||'')}</div></div>`;
    }
  }
  $('#ru').innerHTML=shown?html:empty('search','일치하는 조항이 없습니다');
  renderRecent();
}
function renderRecent(){
  const el=$('#rules-recent');
  const list=S.recent.filter(no=>S.rules&&S.rules.chapters.some(c=>c.articles.some(a=>a.no===no)));
  if(!list.length){el.hidden=true;return;}
  el.hidden=false;
  el.innerHTML='<small>최근 본 조항</small>'+list.map(no=>`<button class="chip" data-act="goto-art" data-no="${esc(no)}">${esc(no)}</button>`).join('');
}
function gotoArticle(no){
  $('#rq').value='';
  const ci=S.rules.chapters.findIndex(c=>c.articles.some(a=>a.no===no));
  if(ci<0) return;
  S.openCh.add(ci);renderRules();
  const el=document.getElementById('art-'+no);
  if(el){el.scrollIntoView({block:'center',behavior:reduceMotion()?'auto':'smooth'});el.classList.remove('flash');void el.offsetWidth;el.classList.add('flash');}
}

/* ════ 더보기 ════ */
function renderMore(){
  const theme=store.get('ssp_theme','auto'),size=store.get('ssp_size','md');
  const seg=(act,cur,opts)=>`<div class="seg" role="group">${opts.map(o=>`<button data-act="${act}" data-v="${o[0]}" aria-pressed="${cur===o[0]}">${o[1]}</button>`).join('')}</div>`;
  const nHtml=noticeMoreHtml();
  $('#more-body').innerHTML=`
    <div class="stitle" style="margin-top:4px"><span>${icon('bell')} 공지 · 일정</span></div>
    <div class="set-card">${nHtml}</div>
    <div class="stitle">화면 설정</div>
    <div class="set-card">
      <div class="set-row">${icon('moon')}<div class="sl"><b>테마</b><small>자동은 기기 설정을 따릅니다</small></div>${seg('theme',theme,[['auto','자동'],['light','라이트'],['dark','다크']])}</div>
      <div class="set-row">${icon('type')}<div class="sl"><b>글자 크기</b><small>전체 화면에 적용됩니다</small></div>${seg('size',size,[['md','보통'],['lg','크게'],['xl','아주 크게']])}</div>
    </div>
    <div class="stitle">도구</div>
    <div class="set-card">
      <button class="set-row" data-act="install">${icon('phone-app')}<span class="sl"><b>홈 화면에 앱 설치</b><small>바로가기 아이콘으로 빠르게 실행</small></span>${icon('right','chev')}</button>
      <button class="set-row" data-act="bulk-every">${icon('userplus')}<span class="sl"><b>전체 연락처 저장</b><small>회원사 대표·담당자를 한 번에 저장합니다</small></span>${icon('right','chev')}</button>
      <button class="set-row" data-act="share-app">${icon('share')}<span class="sl"><b>이 앱 공유하기</b><small>수첩 주소를 전달합니다</small></span>${icon('right','chev')}</button>
      <button class="set-row" data-act="reload">${icon('refresh')}<span class="sl"><b>최신 데이터로 새로고침</b><small>캐시를 비우고 다시 불러옵니다</small></span>${icon('right','chev')}</button>
      ${CONFIG.PIN_HASH?`<button class="set-row" data-act="lock">${icon('lock')}<span class="sl"><b>이 기기 잠그기</b><small>다음 접속부터 PIN을 다시 입력합니다</small></span>${icon('right','chev')}</button>`:''}
    </div>
    <div class="stitle">정보</div>
    <div class="set-card">
      <div class="kv"><span>기수</span><b>${esc(S.meta.term)}</b></div>
      <div class="kv"><span>임기</span><b>${esc(S.meta.period)}</b></div>
      <div class="kv"><span>회원사</span><b>${S.members.length}개사</b></div>
      <div class="kv"><span>데이터 기준일</span><b>${esc(S.meta.updated||'-')}</b></div>
      <div class="kv"><span>앱 버전</span><b>${CONFIG.VERSION}</b></div>
    </div>`;
}
function applyTheme(mode){
  store.set('ssp_theme',mode);
  const dark=mode==='dark'||(mode==='auto'&&window.matchMedia&&matchMedia('(prefers-color-scheme: dark)').matches);
  document.documentElement.setAttribute('data-theme',dark?'dark':'light');
  const meta=$('meta[name="theme-color"]');if(meta) meta.content=dark?'#0E121B':'#1B2A63';
}
function applySize(s){
  store.set('ssp_size',s);
  if(s==='lg'||s==='xl') document.documentElement.setAttribute('data-size',s);
  else document.documentElement.removeAttribute('data-size');
  requestAnimationFrame(moveUnderline);refit();
}

/* ════ 창립기념일 ════ */
function checkBirthday(){
  const now=new Date();
  S.celebs=S.members.filter(m=>m.anniversary_month===now.getMonth()+1&&m.anniversary_day===now.getDate());
  const slot=$('#bday-banner-slot');
  if(!S.celebs.length){slot.innerHTML='';return;}
  slot.innerHTML=`<button class="bday-banner" data-act="bday-open">${icon('gift')}<span><strong>${S.celebs.map(m=>esc(m.company)).join(', ')}</strong><span>${now.getMonth()+1}월 ${now.getDate()}일 창립기념일을 축하합니다!</span></span></button>`;
}
function maybeShowBdayModal(){
  if(!S.celebs.length) return;
  const key=dateKey(new Date());
  if(store.get('ssp_bday_seen','')===key) return;
  store.set('ssp_bday_seen',key);
  $('#bday-names').innerHTML=S.celebs.map(m=>`<button data-act="open" data-id="${m.id}" data-from="home">${esc(m.company)}</button>`).join('<br>');
  openModal('bday-modal');
}

/* ════ 화면 전환 · 히스토리 ════ */
function showPage(p){
  const prev=$('.page.active'),next=$('#page-'+p);
  if(!next) return;
  if(prev) S.scroll[prev.id]=prev.scrollTop;
  $$('.page').forEach(e=>e.classList.remove('active','enter','enter-detail'));
  next.classList.add('active');
  if(!reduceMotion()) next.classList.add(p==='detail'?'enter-detail':'enter');
  next.scrollTop=p==='detail'?0:(S.scroll[next.id]||0);
  S.page=p;
  const key=p==='detail'?S.from:p;
  $$('.nb').forEach(b=>{if(b.dataset.v===key) b.setAttribute('aria-current','page');else b.removeAttribute('aria-current');});
  if(p==='dir') requestAnimationFrame(moveUnderline);
  if(p==='home'&&!S.splashDone) animateHome();   /* 숫자 올라가는 효과는 앱을 처음 열 때 한 번만 (다른 메뉴에서 홈으로 돌아올 때는 생략) */
  refit();
}
function showTab(p){vibrate([10]);showPage(p);}
function setupHistory(){
  const push=()=>{try{history.pushState({p:'ssp'},'');}catch(e){}};
  push();push();
  document.addEventListener('touchstart',function f(){push();push();document.removeEventListener('touchstart',f);},{once:true,passive:true});
  let armed=false,timer=null;
  window.addEventListener('popstate',()=>{
    if(armed) return;
    push();
    if(closeTopModal()) return;
    if(S.page==='dir'&&S.q){clearSearch();return;}
    if(S.page==='rules'&&$('#rq').value){$('#rq').value='';renderRules();return;}
    if(S.page==='detail'){goBack();return;}
    if(S.page!=='home'){showPage('home');return;}   // 다른 화면에서는 홈으로만 이동 (종료 안내는 홈에서만)
    vibrate([10,30,10]);
    toast('뒤로가기를 한번 더 누르면 앱이 종료됩니다',2000,true);
    armed=true;clearTimeout(timer);timer=setTimeout(()=>{armed=false;},2000);
  });
}
function setupSwipe(){
  let tx=0,ty=0,skip=false;
  const el=$('#pages');
  el.addEventListener('touchstart',e=>{
    tx=e.touches[0].clientX;ty=e.touches[0].clientY;
    skip=!!e.target.closest('input,.tabs,.sheet,.seg');
  },{passive:true});
  el.addEventListener('touchend',e=>{
    if(skip) return;
    const dx=e.changedTouches[0].clientX-tx,dy=e.changedTouches[0].clientY-ty;
    if(Math.abs(dx)<60||Math.abs(dy)>Math.abs(dx)*.7) return;
    const i=PAGES.indexOf(S.page);if(i<0) return;
    showTab(PAGES[(i+(dx<0?1:PAGES.length-1))%PAGES.length]);
  },{passive:true});
}
function setupPullRefresh(){
  const ind=$('#ptr'),txt=$('#ptr-text'),TH=70;
  let startY=0,pulling=false,dragging=false,busy=false;
  const page=()=>$('.page.active')||document.documentElement;
  document.addEventListener('touchstart',e=>{
    if(busy||modalStack.length) return;
    if(page().scrollTop>0){pulling=false;return;}
    startY=e.touches[0].clientY;pulling=true;dragging=false;
  },{passive:true});
  document.addEventListener('touchmove',e=>{
    if(!pulling||busy) return;
    const dy=e.touches[0].clientY-startY;if(dy<=0) return;
    dragging=true;const pull=Math.min(dy*.5,100);
    ind.style.transition='none';ind.style.transform='translate(-50%,'+(pull-60)+'px)';
    txt.textContent=pull>=TH?'놓으면 새로고침':'당겨서 새로고침';
  },{passive:true});
  document.addEventListener('touchend',e=>{
    if(!pulling||!dragging||busy){pulling=false;dragging=false;return;}
    pulling=false;dragging=false;
    const pull=Math.min((e.changedTouches[0].clientY-startY)*.5,100);
    if(pull>=TH){
      busy=true;ind.style.transition='transform .15s';ind.style.transform='translate(-50%,10px)';
      ind.classList.add('spin');txt.textContent='새로고침 중...';
      setTimeout(()=>{location.href=location.pathname+'?_r='+Date.now();},300);
    }else{
      ind.style.transition='transform .2s';ind.style.transform='translate(-50%,-100%)';
    }
  },{passive:true});
}

/* ════ 설치 안내 ════ */
const UA=navigator.userAgent;
const ENV={
  ios:/iPhone|iPad|iPod/i.test(UA),
  samsung:/SamsungBrowser/i.test(UA),
  naver:/NAVER/i.test(UA),
  daum:/DaumApps/i.test(UA)
};
ENV.chrome=/Chrome\/\d/i.test(UA)&&!/SamsungBrowser|Edg\/|OPR\/|NAVER|DaumApps|KAKAOTALK/i.test(UA);
const isStandalone=()=>(window.matchMedia&&matchMedia('(display-mode: standalone)').matches)||navigator.standalone===true;
function guideContent(){
  if(ENV.ios) return {sub:'아이폰·아이패드(사파리)에서 아래 방법으로 설치하세요',steps:['하단 가운데 <strong>공유 버튼 (□↑)</strong> 탭','<strong>홈 화면에 추가</strong> 선택','우측 상단 <strong>추가</strong> 탭하면 완료!']};
  if(ENV.samsung) return {sub:'삼성 인터넷에서 아래 방법으로 설치하세요',img:'samsung',label:'▲ 메뉴에서 현재 페이지 추가 선택',steps:['화면 하단 오른쪽 <strong>⋮ 버튼</strong> 탭','<strong>현재 페이지 추가</strong> 선택','<strong>추가</strong> 탭하면 완료!']};
  if(ENV.naver) return {sub:'네이버 앱에서 아래 방법으로 설치하세요',img:'naver',label:'▲ 메뉴에서 홈 화면에 추가 선택',steps:['화면 하단 오른쪽 <strong>≡ 버튼</strong> 탭','<strong>홈 화면에 추가</strong> 선택','<strong>추가</strong> 탭하면 완료!']};
  if(ENV.daum) return {sub:'다음 앱에서 아래 방법으로 설치하세요',img:'daum',label:'▲ 메뉴에서 홈 화면에 추가 선택',steps:['화면 하단 오른쪽 <strong>··· 버튼</strong> 탭','<strong>홈 화면에 추가</strong> 선택','<strong>추가</strong> 탭하면 완료!']};
  return {sub:'브라우저 메뉴에서 홈 화면에 추가할 수 있습니다',steps:['상단 또는 하단 <strong>⋮ / ··· 메뉴</strong> 탭','<strong>홈 화면에 추가</strong> 또는 <strong>현재 페이지 추가</strong> 선택','<strong>추가</strong> 탭하면 완료!']};
}
function showInstallGuide(){
  const g=guideContent();
  openSheet(`<div class="guide-head"><b>홈 화면 바로가기 아이콘</b><span>설치 방법</span></div>
    <div class="sub">${g.sub}</div>
    ${g.steps.map((s,i)=>`<div class="step"><span class="bn">${i+1}</span><span>${s}</span></div>`).join('')}
    ${g.img?`<img class="guide-img" src="img/guide/${g.img}.jpg" alt="설치 방법 화면 예시"><div style="font-size:var(--fs-sm);color:var(--accent);font-weight:700;text-align:center;margin-bottom:8px">${g.label}</div>`:''}
    <label class="check"><input type="checkbox" id="guide-hide">다음부터는 표시 안 함</label>
    <button class="btn btn-primary btn-block" data-act="guide-ok">확인했습니다</button>`);
}
function doInstall(){
  if(deferredPrompt){
    deferredPrompt.prompt();
    deferredPrompt.userChoice.then(()=>{deferredPrompt=null;});
  }else showInstallGuide();
}
function maybeAutoInstall(){
  if(isStandalone()||store.get('ssp_install_popup_hide',0)) return;
  if(ENV.chrome&&!ENV.ios) return;          // 크롬은 beforeinstallprompt 이벤트로 안내
  setTimeout(showInstallGuide,400);
}
window.addEventListener('beforeinstallprompt',e=>{
  e.preventDefault();deferredPrompt=e;
  if(isStandalone()||store.get('ssp_install_popup_hide',0)) return;
  const show=()=>openSheet(`<div class="guide-head"><b>홈 화면에 추가</b><span>앱처럼 바로 실행할 수 있어요</span></div>
    <label class="check"><input type="checkbox" id="guide-hide">다음부터는 표시 안 함</label>
    <div class="foot" style="grid-template-columns:1fr 1fr"><button class="btn" data-act="guide-ok">나중에</button><button class="btn btn-primary" data-act="install-now">추가하기</button></div>`);
  if(S.splashDone) show();else window.__showInstall=show;
});
window.addEventListener('appinstalled',()=>{closeModal('sheet-wrap');toast('홈 화면에 추가되었습니다');});

/* ════ PIN ════ */
const K256=[0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2];
function sha256js(bytes){
  const rr=(x,n)=>(x>>>n)|(x<<(32-n));
  const l=bytes.length,bitHi=Math.floor(l/0x20000000),bitLo=(l<<3)>>>0;
  const n=((l+9+63)>>6)<<6,buf=new Uint8Array(n);
  buf.set(bytes);buf[l]=0x80;
  const dv=new DataView(buf.buffer);dv.setUint32(n-8,bitHi);dv.setUint32(n-4,bitLo);
  let h=[0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19];
  const w=new Array(64);
  for(let o=0;o<n;o+=64){
    for(let i=0;i<16;i++) w[i]=dv.getUint32(o+i*4);
    for(let i=16;i<64;i++){
      const s0=rr(w[i-15],7)^rr(w[i-15],18)^(w[i-15]>>>3),s1=rr(w[i-2],17)^rr(w[i-2],19)^(w[i-2]>>>10);
      w[i]=(w[i-16]+s0+w[i-7]+s1)>>>0;
    }
    let [a,b,c,d,e,f,g,hh]=h;
    for(let i=0;i<64;i++){
      const S1=rr(e,6)^rr(e,11)^rr(e,25),ch=(e&f)^(~e&g),t1=(hh+S1+ch+K256[i]+w[i])>>>0;
      const S0=rr(a,2)^rr(a,13)^rr(a,22),mj=(a&b)^(a&c)^(b&c),t2=(S0+mj)>>>0;
      hh=g;g=f;f=e;e=(d+t1)>>>0;d=c;c=b;b=a;a=(t1+t2)>>>0;
    }
    h=[h[0]+a,h[1]+b,h[2]+c,h[3]+d,h[4]+e,h[5]+f,h[6]+g,h[7]+hh].map(x=>x>>>0);
  }
  return h.map(x=>x.toString(16).padStart(8,'0')).join('');
}
function sha256(str){
  const data=new TextEncoder().encode(str);
  if(window.crypto&&crypto.subtle){
    return crypto.subtle.digest('SHA-256',data).then(b=>Array.from(new Uint8Array(b)).map(x=>x.toString(16).padStart(2,'0')).join('')).catch(()=>sha256js(data));
  }
  return Promise.resolve(sha256js(data));
}
function setupGate(){
  let fails=0,lockUntil=0;
  const form=$('#gate-form'),inp=$('#gate-pin'),err=$('#gate-err');
  form.addEventListener('submit',async e=>{
    e.preventDefault();
    const now=Date.now();
    if(now<lockUntil){err.textContent=Math.ceil((lockUntil-now)/1000)+'초 후에 다시 시도해 주세요.';return;}
    const hash=await sha256(CONFIG.PIN_SALT+inp.value.trim());
    if(hash===CONFIG.PIN_HASH){
      store.set('ssp_unlock',CONFIG.PIN_HASH);
      $('#gate').classList.remove('show');inp.value='';err.textContent='';
      boot();
    }else{
      fails++;inp.value='';vibrate([30,40,30]);
      if(fails>=5){lockUntil=Date.now()+30000;fails=0;err.textContent='5회 틀렸습니다. 30초 후 다시 시도해 주세요.';}
      else err.textContent='비밀번호가 올바르지 않습니다. ('+fails+'/5)';
    }
  });
}
const isUnlocked=()=>!CONFIG.PIN_HASH||store.get('ssp_unlock','')===CONFIG.PIN_HASH;

/* ════ 클릭 처리 (이벤트 위임) ════ */
const ACT={
  'tab':t=>showTab(t.dataset.v),
  'go-home':()=>{while(closeTopModal());S.scroll['page-home']=0;showTab('home');const h=$('#page-home');if(h) h.scrollTop=0;},
  'open':t=>{closeModal('bday-modal');openDetail(t.dataset.id,t.dataset.from);},
  'back':goBack,
  'call':t=>callNum(t.dataset.v),
  'mail':t=>sendMail(t.dataset.v),
  'web':t=>openWeb(t.dataset.v),
  'fav':t=>toggleFav(t.dataset.id),
  'vcard':t=>{const m=S.byId[t.dataset.id],s=m.staff[+t.dataset.i];downloadVcf(s.name,[staffCard(m,s)]);},
  'vcard-all':t=>{const m=S.byId[t.dataset.id];downloadVcf(m.company.replace(/[\\/:*?"<>|]/g,''),[ceoCard(m)].concat(m.staff.map(s=>staffCard(m,s))));},
  'share':t=>shareMember(S.byId[t.dataset.id]),
  'photo':t=>{$('#lightbox-img').src=t.dataset.v;openModal('lightbox');},
  'close-lightbox':()=>closeModal('lightbox'),
  'map-region':t=>{S.q='';$('#si').value='';S.region=t.dataset.v;setDivision('전체',false);renderList();showTab('dir');},
  'goto-more':()=>showTab('more'),
  'ics':t=>{const n=S.notices[+t.dataset.i];if(n) downloadIcs(Object.assign({},n,{i:+t.dataset.i}));},
  'nav':t=>{const m=S.byId[t.dataset.id];if(m) openNav(m);},
  'kw':t=>{const v=t.dataset.v;S.q=(S.q.trim().toLowerCase()===v.toLowerCase())?'':v;$('#si').value=S.q;renderList();$('#page-dir').scrollTop=0;},
  'bulk-ceo':()=>{closeModal('sheet-wrap');bulkVcf(visible().list.map(x=>x.m),false,'현재목록_대표');},
  'bulk-all':()=>{closeModal('sheet-wrap');bulkVcf(visible().list.map(x=>x.m),true,'현재목록_담당자포함');},
  'bulk-every':()=>bulkVcf(S.members,true,'전체'),
  'clear-recent':()=>{S.recentM=[];store.set('ssp_recent_m',[]);renderRecentM();},
  'ins-x':()=>{store.set('ssp_install_card_hide',1);renderInstallCard();},
  'hsearch':()=>{showTab('dir');setTimeout(()=>{const i=$('#si');if(i)i.focus();},120);},
  'up-more':()=>{S.upAll=!S.upAll;renderUpcoming();refit();},
  'news-more':()=>{S.newsAll=!S.newsAll;renderNewsHome();},
  'news-refresh':async t=>{
    t.classList.add('spin');
    const before=S.newsAt,r=await refreshNews(true);
    const b=document.querySelector('.news-rf');if(b) b.classList.remove('spin');
    if(r===null) toast('뉴스를 불러오지 못했습니다. 잠시 후 다시 시도해 주세요',2600,true);
    else toast(r?'새 뉴스를 불러왔습니다':'이미 최신입니다 · '+(S.newsAt||before||'').slice(5,16)+' 갱신',2200);
  },
  'home-tab':t=>{S.homeTab=['members','news'].includes(t.dataset.v)?t.dataset.v:'leaders';try{sessionStorage.setItem('ssp_home_tab',S.homeTab);}catch(e){}renderLeaders();renderNewsHome();refit();},
  'goto-div':t=>{S.q='';$('#si').value='';S.region='전체';S.kind='전체';S.onlyFav=false;setDivision(t.dataset.v,false);showTab('dir');},
  'div-tab':t=>{vibrate([10]);setDivision(t.dataset.v,true);},
  'clear-search':clearSearch,
  'open-filter':openFilter,
  'close-sheet':()=>closeModal('sheet-wrap'),
  'f-sort':t=>{S.sort=t.dataset.v;filterChanged();},
  'f-region':t=>{S.region=t.dataset.v;filterChanged();},
  'f-kind':t=>{S.kind=t.dataset.v;filterChanged();},
  'f-fav':()=>{S.onlyFav=!S.onlyFav;filterChanged();},
  'f-reset':()=>{S.sort='name';S.region='전체';S.kind='전체';S.onlyFav=false;filterChanged();},
  'ch':t=>{
    vibrate([10]);const i=+t.dataset.i,open=t.getAttribute('aria-expanded')!=='true';
    t.setAttribute('aria-expanded',String(open));$('#cb'+i).hidden=!open;
    if(open) S.openCh.add(i);else S.openCh.delete(i);
  },
  'art':t=>{
    const no=t.dataset.no;
    S.recent=[no].concat(S.recent.filter(x=>x!==no)).slice(0,5);
    store.set('ssp_recent_art',S.recent);renderRecent();
  },
  'goto-art':t=>gotoArticle(t.dataset.no),
  'clear-rq':()=>{$('#rq').value='';renderRules();$('#rq').focus();},
  'theme':t=>{applyTheme(t.dataset.v);renderMore();},
  'size':t=>{applySize(t.dataset.v);renderMore();},
  'install':doInstall,
  'install-now':()=>{closeModal('sheet-wrap');doInstall();},
  'guide-ok':()=>{const c=$('#guide-hide');if(c&&c.checked) store.set('ssp_install_popup_hide',1);closeModal('sheet-wrap');},
  'share-app':async()=>{
    const url=location.href.split('#')[0].split('?')[0];
    if(navigator.share){try{await navigator.share({title:'제12기 SSP 수첩',url});}catch(e){}}else copyText(url,'주소');
  },
  'reload':()=>{location.href=location.pathname+'?_r='+Date.now();},
  'lock':()=>{store.del('ssp_unlock');location.reload();},
  'bday-open':()=>{
    if(S.celebs.length===1) openDetail(S.celebs[0].id,'home');
    else{$('#bday-names').innerHTML=S.celebs.map(m=>`<button data-act="open" data-id="${m.id}" data-from="home">${esc(m.company)}</button>`).join('<br>');openModal('bday-modal');}
  },
  'bday-ok':()=>{
    closeModal('bday-modal');
    if(S.celebs.length===1) openDetail(S.celebs[0].id,'home');
  },
  'retry':()=>{location.href=location.pathname+'?_r='+Date.now();}
};
let lpTimer=null,lpFired=false,lpX=0,lpY=0;
function setupEvents(){
  document.addEventListener('click',e=>{   // 새 기사를 눌러 읽으면 NEW·배지에서 제외
    const a=e.target.closest&&e.target.closest('a.news-row.is-new');if(!a) return;
    const href=a.getAttribute('href'),rd=store.get('ssp_news_read',[]);
    if(rd.indexOf(href)<0){rd.push(href);store.set('ssp_news_read',rd.slice(-200));}
    a.classList.remove('is-new');const m=a.querySelector('.news-new');if(m) m.remove();
    updateNewsBadge();
  },true);
  document.addEventListener('click',e=>{
    if(e.target.classList&&e.target.classList.contains('modal')&&e.target.id!=='lightbox'){closeModal(e.target.id);return;}
    const t=e.target.closest('[data-act]');if(!t) return;
    if(lpFired&&(t.dataset.act==='call'||t.dataset.act==='mail')){lpFired=false;e.preventDefault();return;}
    const fn=ACT[t.dataset.act];if(fn){e.stopPropagation();fn(t,e);}
  });
  document.addEventListener('keydown',e=>{
    if((e.key==='Enter'||e.key===' ')&&e.target.matches&&e.target.matches('[role="button"],[role="link"]')){e.preventDefault();e.target.click();}
    if(e.key==='Escape') closeTopModal();
  });
  /* 전화·메일 버튼 길게 누르면 복사 */
  document.addEventListener('pointerdown',e=>{
    const t=e.target.closest('[data-act="call"],[data-act="mail"]');if(!t) return;
    lpFired=false;lpX=e.clientX;lpY=e.clientY;
    lpTimer=setTimeout(()=>{lpFired=true;copyText(t.dataset.v,t.dataset.act==='call'?'전화번호':'이메일');},650);
  });
  const clr=()=>clearTimeout(lpTimer);
  document.addEventListener('pointerup',clr);document.addEventListener('pointercancel',clr);
  document.addEventListener('pointermove',e=>{if(lpTimer&&(Math.abs(e.clientX-lpX)>10||Math.abs(e.clientY-lpY)>10)) clr();});
  /* 로고 이미지가 없거나 깨졌을 때 이니셜로 대체 */
  const fallback=e=>{
    const img=e.target;if(!img||img.tagName!=='IMG') return;
    const p=img.parentElement;if(!p||!p.classList.contains('has-logo')) return;
    if(e.type==='load'&&(img.naturalWidth>=5||img.naturalHeight>=5)) return;
    p.classList.remove('has-logo');p.textContent=p.dataset.ini||'';
  };
  document.addEventListener('error',fallback,true);document.addEventListener('load',fallback,true);
  /* 검색 */
  $('#si').addEventListener('input',e=>{clearTimeout(qTimer);const v=e.target.value;qTimer=setTimeout(()=>setQuery(v),90);$('#si-clear').hidden=!v;});
  $('#rq').addEventListener('input',()=>{clearTimeout(qTimer);qTimer=setTimeout(renderRules,90);$('#rq-clear').hidden=!$('#rq').value;});
  window.addEventListener('hashchange',()=>{const id=(location.hash||'').slice(1);if(S.ready&&S.byId[id]) openDetail(id,'dir');});
  window.addEventListener('resize',()=>{moveUnderline();setVH();});
  window.addEventListener('orientationchange',()=>setTimeout(setVH,200));
  if(window.matchMedia) matchMedia('(prefers-color-scheme: dark)').addEventListener&&matchMedia('(prefers-color-scheme: dark)').addEventListener('change',()=>{if(store.get('ssp_theme','auto')==='auto') applyTheme('auto');});
}
function setVH(){
  $('#app').style.height=Math.round(window.innerHeight)+'px';
}

/* ════ 시작 ════ */
function renderAll(){
  renderHero();renderTabs();renderList();renderHome();renderRules();renderMore();checkBirthday();
}
function showFail(){
  const msg=`<div class="fail">${icon('alert')}<h3>데이터를 불러오지 못했습니다</h3><p>네트워크 연결을 확인한 뒤 다시 시도해 주세요.</p><button class="btn btn-primary" data-act="retry">다시 시도</button></div>`;
  $('#home-body').innerHTML=msg;$('#ml').innerHTML=msg;$('#ru').innerHTML='';
}
function hideSplash(){
  const sp=$('#splash');if(S.splashDone) return;
  sp.classList.add('hide');
  setTimeout(()=>{
    sp.style.display='none';S.splashDone=true;
    animateHome();maybeShowBdayModal();
    if(typeof window.__showInstall==='function'){window.__showInstall();window.__showInstall=null;}
    else maybeAutoInstall();
  },0);
}
/* 헤더 감사 문구 효과 3종(g1 은은 / g2 보통 / g3 반짝임)을 앱을 열 때마다 하나씩 돌아가며 적용 */
function rotateSlogan(){
  const el=document.querySelector('.slogan .sg');if(!el) return;
  let n;
  try{n=((parseInt(localStorage.getItem('ssp_sg'),10)||0)+1)%3;localStorage.setItem('ssp_sg',String(n));}
  catch(e){n=Math.floor(Math.random()*3);}
  el.classList.remove('g1','g2','g3');el.classList.add('g'+(n+1));
}
async function boot(){
  rotateSlogan();
  S.splashDone=false;   /* 시작 화면은 CSS 로 숨김 — 대기 시간 없이 바로 진행 */
  try{
    const [mem,rules,notes,news]=await Promise.all([
      loadJSON(CONFIG.URL_MEMBERS,'ssp_cache_members'),
      loadJSON(CONFIG.URL_RULES,'ssp_cache_rules').catch(()=>null),
      loadJSON(CONFIG.URL_NOTICES,'ssp_cache_notices').catch(()=>null),
      loadJSON(CONFIG.URL_NEWS,'ssp_cache_news').catch(()=>null)
    ]);
    prep(mem.data);S.stale=mem.stale;
    S.rules=rules?rules.data:null;
    S.notices=(notes&&notes.data&&notes.data.notices)||[];
    S.news=(news&&news.data&&news.data.items)||[];S.newsAt=(news&&news.data&&news.data.updated)||'';
    S.newsFetchedAt=Date.now();
    S.ready=true;renderAll();
    if(S.stale) setTimeout(()=>toast('오프라인 상태 · 마지막으로 저장된 데이터를 표시합니다',3200,true),1800);
    const hid=(location.hash||'').slice(1);
    if(hid&&S.byId[hid]){S.from='dir';S.curId=hid;renderDetail(S.byId[hid]);showPage('detail');}
  }catch(err){
    S.ready=false;showFail();
  }
  hideSplash();
}
function init(){
  applyTheme(store.get('ssp_theme','auto'));
  applySize(store.get('ssp_size','md'));
  setVH();setupEvents();setupHistory();setupSwipe();setupPullRefresh();setupGate();
  $('#splash').addEventListener('click',()=>{if(S.ready) hideSplash();});
  /* 앱을 다시 열었을 때 'D-day'와 오늘 창립기념일 표시를 최신 날짜로 갱신 */
  document.addEventListener('visibilitychange',()=>{if(!document.hidden&&S.ready&&$('#home-up')){renderUpcoming();checkBirthday();}});
  if(!isUnlocked()){
    $('#splash').style.display='none';
    $('#gate').classList.add('show');
    setTimeout(()=>$('#gate-pin').focus(),100);
  }else boot();
  /* 오프라인 지원: 서비스 워커 등록 (https · localhost 에서만 동작) */
  if('serviceWorker' in navigator && (location.protocol==='https:'||location.hostname==='localhost'||location.hostname==='127.0.0.1')){
    window.addEventListener('load',()=>{navigator.serviceWorker.register('sw.js?v='+encodeURIComponent(document.documentElement.dataset.ver||'0')).catch(()=>{});});
  }
  /* 회원사 뉴스 자동 갱신: 앱으로 돌아왔을 때 · 화면을 켜 둔 채 10분마다 */
  document.addEventListener('visibilitychange',()=>{if(!document.hidden){if(S.ready) renderNewsHome();refreshNews(false);}});
  window.addEventListener('online',()=>refreshNews(true));
  setInterval(()=>{if(!document.hidden) refreshNews(false);},10*60*1000);
  /* 탭(회장단·회원사·회원사 뉴스) 방향키 이동 */
  document.addEventListener('keydown',e=>{
    const t=e.target;if(!t||!t.closest||!t.closest('.htabs')) return;
    const bs=[...document.querySelectorAll('.htabs [role="tab"]')],i=bs.indexOf(t);if(i<0) return;
    let n=-1;
    if(e.key==='ArrowRight') n=(i+1)%bs.length;
    else if(e.key==='ArrowLeft') n=(i-1+bs.length)%bs.length;
    else if(e.key==='Home') n=0;
    else if(e.key==='End') n=bs.length-1;
    if(n<0) return;
    e.preventDefault();bs[n].click();
    const nb=[...document.querySelectorAll('.htabs [role="tab"]')][n];if(nb) nb.focus();
  });
  /* 새 버전이 배포되면 자동 새로고침 */
  setTimeout(()=>{
    fetch(location.pathname+'?_='+Date.now(),{cache:'no-store'}).then(r=>r.text()).then(html=>{
      const m=html.match(/data-ver="([^"]+)"/);
      if(m&&m[1]&&m[1]!==document.documentElement.dataset.ver) location.reload();
    }).catch(()=>{});
  },30000);
}
window.SSP_DEBUG={S,sha256js,nextAnniv,vcard,ceoCard,staffCard,checkBirthday,maybeShowBdayModal,renderUpcoming,renderMore,renderNoticeHome,renderQuick,renderNewsHome};  // 점검용(화면 동작에는 영향 없음)
if(document.readyState==='loading') document.addEventListener('DOMContentLoaded',init);else init();
})();
