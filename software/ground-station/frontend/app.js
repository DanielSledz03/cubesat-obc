(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const API = '/api';
  const pages = {
    mission: ['OPERACJE POKŁADOWE', 'Centrum misji'], orbit: ['HARMONOGRAM AUTONOMICZNY', 'Symulacja orbity'],
    camera: ['ŁADUNEK UŻYTKOWY', 'Kamera i zdjęcia'], telemetry: ['DANE CZASU RZECZYWISTEGO', 'Telemetria'],
    diagnostics: ['NARZĘDZIA INŻYNIERSKIE', 'Diagnostyka']
  };
  let latest = null, ws = null, toastTimer = null, reconnectTimer = null;
  let activeFilter = 'all', showLogsAfter = 0, pendingCommandId = null, plottedHistory = {mcu: [], sd: []};
  let captureWorkflow = null, lastGalleryFile = null;

  const text = (id, value) => { const el = $(id); if (el) el.textContent = value == null ? '—' : String(value); };
  const finite = value => value !== null && value !== undefined && value !== '' && Number.isFinite(Number(value));
  const fmt = (value, n = 1) => finite(value) ? Number(value).toFixed(n).replace('.', ',') : '—';
  const seconds = ms => finite(ms) ? Math.max(0, Math.ceil(Number(ms) / 1000)) : null;
  const duration = s => {
    if (!finite(s)) return '—'; s = Math.max(0, Math.floor(Number(s)));
    const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), x = s % 60;
    return h ? `${h} h ${String(m).padStart(2,'0')} min` : `${String(m).padStart(2,'0')}:${String(x).padStart(2,'0')}`;
  };
  const countdown = ms => { const s = seconds(ms); return s == null ? '—' : s >= 60 ? `${Math.floor(s/60)}:${String(s%60).padStart(2,'0')}` : `00:${String(s).padStart(2,'0')}`; };
  const bytes = n => !finite(n) ? '—' : Number(n) >= 1024 ? `${fmt(Number(n)/1024,1)} kB` : `${n} B`;
  const fresh = (epoch, max = 4.5) => finite(epoch) && Date.now()/1000 - Number(epoch) < max;
  const boolLabel = (v, yes, no) => v === true || v === 1 ? yes : v === false || v === 0 ? no : '—';
  function toast(message, error = false) { const el=$('toast'); el.textContent=message; el.classList.toggle('error',error); el.classList.add('show'); clearTimeout(toastTimer); toastTimer=setTimeout(()=>el.classList.remove('show'),4500); }
  async function request(path, method='GET', payload) {
    let response; try { response = await fetch(API+path,{method,headers:payload?{'Content-Type':'application/json'}:{},body:payload?JSON.stringify(payload):undefined,cache:'no-store'}); }
    catch(e){ throw new Error('Brak połączenia z serwerem Python: '+e.message); }
    const data=await response.json(); if(!response.ok) throw new Error(data.detail||`HTTP ${response.status}`); return data;
  }

  function navigate(name) {
    if (!pages[name]) name='mission';
    document.querySelectorAll('.page').forEach(p=>p.classList.toggle('active',p.dataset.page===name));
    document.querySelectorAll('.nav-item').forEach(b=>b.classList.toggle('active',b.dataset.tab===name));
    text('pageEyebrow',pages[name][0]); text('pageTitle',pages[name][1]);
    history.replaceState(null,'','#'+name); closeMobileNav(); if(name==='camera') loadGallery(); if(name==='telemetry') setTimeout(drawChart,0);
  }
  function closeMobileNav(){ document.querySelector('.sidebar').classList.remove('open'); $('sidebarBackdrop').hidden=true; }
  document.querySelectorAll('[data-tab]').forEach(b=>b.addEventListener('click',()=>navigate(b.dataset.tab)));
  document.querySelectorAll('[data-go]').forEach(b=>b.addEventListener('click',()=>navigate(b.dataset.go)));
  $('mobileMenu').addEventListener('click',()=>{document.querySelector('.sidebar').classList.add('open');$('sidebarBackdrop').hidden=false;});
  $('sidebarBackdrop').addEventListener('click',closeMobileNav);

  async function loadPorts(){ const previous=$('portSelect').value; $('refreshPorts').disabled=true; try{const d=await request('/ports'); $('portSelect').replaceChildren(new Option('Wybierz port USB…','')); d.ports.forEach(p=>$('portSelect').add(new Option(`${p.device} · ${p.description}`,p.device))); if([...$('portSelect').options].some(o=>o.value===previous)) $('portSelect').value=previous; if(!$('portSelect').value&&d.ports.length===1)$('portSelect').value=d.ports[0].device; if(d.error)toast(d.error,true);}catch(e){toast(e.message,true);}finally{$('refreshPorts').disabled=false;}}
  async function connect(mode){const port=$('portSelect').value;if(mode==='serial'&&!port){toast('Wybierz port USB ESP32.',true);return;}try{await request('/connect','POST',{mode,port:mode==='serial'?port:null});captureWorkflow=null;toast(mode==='demo'?'Tryb demo: wszystkie wartości są oznaczoną symulacją.':'Połączono z '+port);$('connectionDrawer').hidden=true;}catch(e){toast(e.message,true);}}
  async function disconnect(){try{await request('/disconnect','POST');toast('Stacja została rozłączona.');}catch(e){toast(e.message,true);}}
  $('connectionTrigger').addEventListener('click',()=>{$('connectionDrawer').hidden=!$('connectionDrawer').hidden;});
  $('refreshPorts').addEventListener('click',loadPorts); $('connectBtn').addEventListener('click',()=>connect('serial')); $('demoBtn').addEventListener('click',()=>connect('demo')); $('disconnectBtn').addEventListener('click',disconnect);

  async function doCommand(name, extra={}, quiet=false){
    try {const result=await request('/command','POST',{name,...extra});pendingCommandId=result.id;text('commandNotice',`Wysłano ${name} · ${result.id}. Oczekiwanie na odpowiedź OBC…`);if(!quiet)toast(`Wysłano: ${name}`);return result.id;}
    catch(e){toast(e.message,true);text('commandNotice',e.message);throw e;}
  }
  function commandExtra(button){const name=button.dataset.command, extra={};if(button.dataset.mode)extra.mode=button.dataset.mode;if(button.dataset.value!==undefined)extra.value=Number(button.dataset.value);if(name==='get_photo'){const v=Number($('photoId').value);if(!Number.isInteger(v)||v<1||v>65535)throw new Error('ID zdjęcia musi należeć do zakresu 1–65535.');extra.value=v;}if(name==='set_battery_mv'){const v=Number($('batteryMv').value);if(!Number.isInteger(v)||v<2500||v>4500)throw new Error('Wartość symulowana: 2500–4500 mV.');extra.value=v;}return extra;}
  document.querySelectorAll('[data-command]').forEach(button=>button.addEventListener('click',async()=>{try{const extra=commandExtra(button),name=button.dataset.command;if(name==='set_blackout'&&extra.value===1&&!confirm('Włączyć symulowany blackout downlinku?'))return;if(name==='set_battery_mv'&&extra.value<3300&&!confirm('Ta wartość może przełączyć OBC w SAFE. Kontynuować?'))return;await doCommand(name,extra);}catch(e){toast(e.message,true);}}));

  async function capturePhoto(){
    if(!latest?.link?.connected)return toast('Najpierw połącz stację.',true);
    const mode=Number(latest.mission?.mode??latest.heartbeat?.mode);
    if(mode===3)return toast('W trybie SAFE wykonywanie zdjęć jest zablokowane przez firmware.',true);
    if(latest.mission?.sd_ready!==true)return toast('microSD nie jest gotowa — firmware odrzuci zdjęcie.',true);
    if(captureWorkflow)return toast('Operacja zdjęcia już trwa.',true);
    try{
      if(latest.relay?.armed===true){const id=await doCommand('take_photo',{},true);captureWorkflow={phase:'take',takeId:id};text('captureNotice','Polecenie przekazane do OBC. Oczekiwanie na potwierdzenie…');}
      else {const id=await doCommand('arm_camera',{value:1},true);captureWorkflow={phase:'arming',armId:id};text('captureNotice','Bezpieczne uzbrajanie przekaźnika…');}
    }catch(_){captureWorkflow=null;}
  }
  $('captureBtn').addEventListener('click',capturePhoto);

  function handleWorkflow(responses){
    if(!captureWorkflow)return;
    if(captureWorkflow.phase==='arming'){
      const r=responses.find(x=>x.id===captureWorkflow.armId);if(!r)return;
      if(r.status!=='ok'){text('captureNotice','Uzbrajanie odrzucone: '+(r.message||r.status));captureWorkflow=null;return;}
      captureWorkflow.phase='starting';text('captureNotice','Przekaźnik uzbrojony. Uruchamianie zdjęcia…');
      doCommand('take_photo',{},true).then(id=>{if(captureWorkflow){captureWorkflow={phase:'take',takeId:id};}}).catch(()=>captureWorkflow=null);
    } else if(captureWorkflow.phase==='take'){
      const r=responses.find(x=>x.id===captureWorkflow.takeId);if(!r)return;
      if(r.status==='ok'){captureWorkflow.phase='capturing';text('captureNotice','OBC rozpoczął sekwencję kamery.');}
      else {text('captureNotice','Zdjęcie odrzucone: '+(r.message||r.status));captureWorkflow=null;}
    }
  }

  function setTag(id,label,type=''){const el=$(id);if(!el)return;el.textContent=label;el.className='state-tag'+(type?' '+type:'');}
  function linkRender(s){
    const connected=!!s.link.connected, demo=s.link.mode==='demo', live=connected&&s.link.mode==='serial';
    const label=live?'ONLINE':demo?'DEMO':'ROZŁĄCZONO', type=live?'good':demo?'warn':'';
    $('sideLink').querySelector('span').textContent=label;$('sideLink').querySelector('i').className='status-dot '+type;
    $('connectionTrigger').querySelector('i').className='status-dot '+type;text('connectionTriggerText',live?'ESP32 połączone':demo?'Tryb demo':'Połącz stację');
    text('connectionDescription',s.link.error|| (live?`${s.link.port} · USB Serial · ${s.link.baud||921600} baud`:demo?'Dane demonstracyjne — bez sprzętu.':'Wybierz port USB albo uruchom tryb demonstracyjny.'));
    const age=finite(s.last_data_time)?Math.max(0,Math.round(Date.now()/1000-s.last_data_time)):null;const ageText=age==null?'Brak danych':`${age} s temu`;
    text('sideLastData','Ostatni pakiet: '+ageText);text('lastData',ageText);$('disconnectBtn').disabled=!connected&&s.link.mode!=='error';
    const mode=Number(s.mission?.mode??s.heartbeat?.mode),name={1:'BENCH',2:'AUTONOMOUS',3:'SAFE'}[mode]||'BRAK DANYCH';
    $('modeChip').querySelector('span').textContent=name;$('modeChip').querySelector('i').className='status-dot '+(mode===3?'danger':connected?(demo?'warn':'good'):'');
    const caps=s.capabilities||[];document.querySelectorAll('[data-command]').forEach(b=>{let ok=connected&&caps.includes(b.dataset.command);if(mode===3&&['take_photo','set_auto_photo'].includes(b.dataset.command))ok=false;b.disabled=!ok;});
    $('captureBtn').disabled=!connected||!caps.includes('take_photo')||mode===3||s.mission?.sd_ready!==true||!!captureWorkflow;
    text('usbState',live?'OTWARTY':demo?'DEMO':'OFFLINE');
  }

  function renderMission(s){
    const m=s.mission||{}, mode=Number(m.mode??s.heartbeat.mode),name={1:'BENCH',2:'AUTONOMOUS',3:'SAFE'}[mode]||'—';
    text('heroMode',name);$('heroModeDot').className='status-dot '+(mode===3?'danger':mode?'good':'');
    const descriptions={1:'Tryb stanowiskowy. Operator ma dostęp do ręcznego sterowania i wykonywania zdjęć.',2:'OBC samodzielnie realizuje harmonogram 90-sekundowej orbity i okien łączności.',3:`Tryb bezpieczny. ${m.safe_reason||'Przyczyna nie została odebrana w tej sesji.'}`};
    text('modeDescription',descriptions[mode]||'Połącz stację, aby odczytać stan komputera pokładowego.');
    const orbitContact=s.orbit?.available?s.orbit.predicted_contact:m.contact;text('missionContact',boolLabel(orbitContact,'DOSTĘPNY','POZA OKNEM'));text('contactFoot',s.orbit?.link_state==='simulated_blackout'?'pozycja przewidywana':m.blackout?'blackout wymuszony':'stan zsynchronizowany z OBC');
    text('mcuValue',fmt(s.temperatures.mcu.value,1));text('missionBattery',finite(m.battery_sim_mv)?`${m.battery_sim_mv} mV`:'—');text('uptimeValue',duration(s.heartbeat.uptime_s));text('heartbeatFoot',s.heartbeat.seq==null?'heartbeat':'SEQ '+s.heartbeat.seq);
    let current='Oczekiwanie na dane',next='—',nextTime='',reason='Stan wynika wyłącznie z danych OBC i konfiguracji firmware.';
    const camActive=Number(s.camera?.stage_code)>0&&![13,14].includes(Number(s.camera?.stage_code));
    if(camActive){current='Sekwencja wykonywania zdjęcia';next='Zapis i transmisja JPEG';reason='OBC zgłosił aktywny etap kamery przez ramkę diagnostyczną 0x133.';}
    else if(mode===1){current='Oczekiwanie na polecenie operatora';next='Operacja ręczna';reason='BENCH utrzymuje stały kontakt i nie uruchamia harmonogramu orbitalnego.';}
    else if(mode===2){if(orbitContact){current='Okno komunikacyjne — downlink';next='Zamknięcie okna';nextTime=countdown(s.orbit?.contact_remaining_ms);}else{current='Blackout — pozycja przewidywana';next='Następne okno łączności';nextTime=countdown(s.orbit?.next_contact_ms);}reason=s.orbit?.predicted?'Zegar lokalny kontynuuje symulację od ostatniego potwierdzonego czasu OBC. Operacje wymagają osobnego potwierdzenia OBC.':'Stan zsynchronizowany ramką czasu misji OBC.';}
    else if(mode===3){current='Ochrona podsystemów';next='Diagnostyka i decyzja operatora';reason=m.safe_reason||'Firmware nie przekazuje trwałej przyczyny SAFE w statusie.';}
    text('currentOperation',current);text('nextOperation',next);text('nextOperationTime',nextTime);text('operationReason',reason);
    const connected=s.link.connected,hb=fresh(s.heartbeat.time),imu=fresh(s.imu_status.time,9)&&Number(s.imu_status.state)===1;
    const states=[['healthObc',connected&&hb,'AKTYWNY'],['healthCan',connected&&s.counters.hello>0,'AKTYWNY'],['healthImu',imu,'GOTOWY'],['healthSd',m.sd_ready===true,'GOTOWA'],['healthEeprom',m.eeprom_ready===true,'GOTOWA'],['healthCamera',m.camera_state===0,'GOTOWA']];
    let good=0;states.forEach(([id,ok,label])=>{if(ok)good++;setTag(id,!connected?'OFFLINE':ok?label:(id==='healthSd'&&m.sd_ready===false?'NIEDOSTĘPNA':'UWAGA'),ok?'good':connected?'warn':'');});text('systemScore',connected?`${good}/6 OK`:'—');
    renderAlerts(s);renderEvents(s);
  }
  function renderAlerts(s){const m=s.mission||{},items=[];if(!s.link.connected)items.push(['warn','USB rozłączone','Połącz ESP32, aby obserwować system.']);else{if(s.orbit?.link_state==='can_failure')items.push(['danger','Awaria CAN','Gateway USB działa, ale magistrala CAN nie jest w stanie RUNNING.']);else if(s.orbit?.link_state==='stale_telemetry')items.push(['warn','Brak aktualnej telemetrii','USB działa, ale nie odebrano aktualnych danych OBC.']);else if(s.orbit?.link_state==='simulated_blackout')items.push(['warn','Symulowany brak łączności','Pozycja i liczniki są przewidywane lokalnie.']);if(Number(m.mode)===3)items.push(['danger','Tryb SAFE',m.safe_reason||'Przyczyna nieznana po ponownym połączeniu.']);if(m.sd_ready===false)items.push(['warn','microSD niedostępna','Zdjęcia i log CSV OBC są zablokowane.']);if(m.eeprom_ready===false)items.push(['danger','EEPROM niedostępny','Dziennik zdarzeń OBC nie działa.']);if(finite(m.battery_sim_mv)&&m.battery_sim_mv<3300)items.push(['danger','Niska wartość symulowana',`${m.battery_sim_mv} mV · próg SAFE 3300 mV`]);if(s.photo?.error)items.push(['danger','Błąd transferu JPEG',s.photo.error]);if(s.camera?.error)items.push(['danger','Błąd kamery',s.camera.error]);if(!items.length)items.push(['good','System bez aktywnych alertów','Wszystkie obserwowane stany są prawidłowe.']);}const box=$('alertsList');box.replaceChildren();items.slice(0,4).forEach(([type,title,desc])=>{const el=document.createElement('div');el.className='alert-row '+type;el.innerHTML='<i></i><div><strong></strong><span></span></div><time>TERAZ</time>';el.querySelector('strong').textContent=title;el.querySelector('span').textContent=desc;box.append(el);});const danger=items.find(x=>x[0]==='danger');$('globalAlert').hidden=!danger;if(danger){text('globalAlertTitle',danger[1]);text('globalAlertText',danger[2]);}}
  function renderEvents(s){const box=$('missionEvents');box.replaceChildren();const events=(s.events||[]).slice(-5).reverse();if(!events.length){box.innerHTML='<div class="empty-state">Brak odebranych zdarzeń OBC.</div>';return;}events.forEach(e=>{const el=document.createElement('div');el.className='event-row';const t=(e.time||'').slice(11,19)||'--:--:--';el.innerHTML='<time></time><span></span><b></b>';el.querySelector('time').textContent=t;el.querySelector('span').textContent=(e.name||`EVENT ${e.code}`).replaceAll('_',' ');el.querySelector('b').textContent=e.value??'—';box.append(el);});}

  function renderOrbit(s){const o=s.orbit||{},c=s.firmware_config||{},m=s.mission||{};text('orbitDuration',c.orbit_ms?`${c.orbit_ms/1000} s`:'—');text('configSource',c.source_live?'obc_config.h (odczytany)':'wartości awaryjne');text('configTiming',c.orbit_ms?`${c.contact_window_ms/1000} s / ${c.orbit_ms/1000} s`:'—');text('configPhoto',c.photo_at_ms!=null?`45. sekunda każdej orbity`:'—');
    const available=!!o.available,state=o.link_state||'usb_disconnected',tag={live:['ZSYNCHRONIZOWANA','good'],simulated_blackout:['PRZEWIDYWANA','warn'],can_failure:['AWARIA CAN','danger'],stale_telemetry:['TELEMETRIA NIEAKTUALNA','warn'],usb_disconnected:['USB ROZŁĄCZONE','danger']}[state]||['BRAK DANYCH','warn'];setTag('orbitLiveTag',tag[0],tag[1]);const notice=$('orbitLinkNotice');notice.textContent=o.message||'Oczekiwanie na synchronizację czasu misji z OBC';notice.className='orbit-link-notice '+state;text('orbitNumber',available?`#${o.orbit_number}`:'—');text('orbitElapsed',available?`${o.orbit_second} / ${c.orbit_ms/1000} s`:'—');text('orbitPercent',available?`${Math.round(o.progress*100)}%`:'—');
    const sat=$('satellite');if(available){const a=o.progress*Math.PI*2-Math.PI/2-.2;const x=50+33*Math.cos(a),y=50+26*Math.sin(a);sat.style.left=x+'%';sat.style.top=y+'%';sat.style.opacity='1';}else sat.style.opacity='.25';
    const inContact=o.predicted_contact===true;if(Number(m.mode)!==2){text('contactCountdownTitle','Orbita nie steruje trybem '+({1:'BENCH',3:'SAFE'}[Number(m.mode)]||'—'));text('contactCountdown','—');$('contactProgress').style.width='0';}
    else if(!available){text('contactCountdownTitle',inContact?'Okno komunikacyjne aktywne':'Poza oknem komunikacyjnym');text('contactCountdown','—');$('contactProgress').style.width='0';}
    else if(inContact){text('contactCountdownTitle','Do końca okna');text('contactCountdown',countdown(o.contact_remaining_ms));$('contactProgress').style.width=Math.max(0,Number(o.contact_remaining_ms)/c.contact_window_ms*100)+'%';}
    else{text('contactCountdownTitle','Do następnego kontaktu');text('contactCountdown',countdown(o.next_contact_ms));$('contactProgress').style.width=Math.max(0,100-Number(o.next_contact_ms)/(c.orbit_ms-c.contact_window_ms)*100)+'%';}
    const auto=m.auto_photo_enabled;if(Number(m.mode)!==2){text('photoCountdownTitle','Autozdjęcia działają tylko w AUTONOMOUS');text('photoCountdown','—');}
    else if(auto===true){text('photoCountdownTitle','Do kolejnego autozdjęcia');text('photoCountdown',countdown(o.next_photo_ms));}
    else if(auto===false){text('photoCountdownTitle','Autozdjęcia wyłączone');text('photoCountdown','OFF');}
    else{text('photoCountdownTitle','Stan automatyki nieznany');text('photoCountdown',o.next_photo_ms!=null?countdown(o.next_photo_ms):'—');}
    $('photoCountdownProgress').style.width=o.next_photo_ms!=null&&c.orbit_ms?Math.max(0,100-o.next_photo_ms/c.orbit_ms*100)+'%':'0';text('photoCountdownHelp',auto===true?'AUTONOMOUS aktywuje zdjęcie automatycznie; nie wymaga osobnej komendy.':'Oczekiwanie na potwierdzenie automatyki OBC.');
    let title='Oczekiwanie na tryb AUTONOMOUS',reason='W BENCH orbita nie steruje działaniem systemu.';if(Number(m.mode)===2){if(!available){title='Brak synchronizacji czasu misji';reason='Po odzyskaniu okna OBC wyśle numer orbity i jej bieżącą sekundę.';}else if(inContact){title='Trwa okno komunikacyjne';reason='Pozycja została zsynchronizowana ramką czasu misji OBC.';}else{title='OBC pracuje poza kontaktem';reason='Pozycja jest przewidywana lokalnie. Zdjęcie nie zostanie uznane za wykonane bez potwierdzenia OBC.';}}else if(Number(m.mode)===3){title='Tryb SAFE ma priorytet';reason=m.safe_reason||'OBC wstrzymuje kamerę i IMU.';}text('orbitReasonTitle',title);text('orbitReason',reason);renderSchedule(s);
  }
  function renderSchedule(s){const c=s.firmware_config||{},o=s.orbit||{},box=$('scheduleTimeline'),orbit=Number(o.orbit_number),op=(s.operations||[]).find(x=>Number(x.orbit_number)===orbit),names={scheduled:'zaplanowana',in_progress:'w trakcie',pending_transmission:'oczekująca na transmisję',completed:'wykonana i dostarczona',error:'zakończona błędem'},status=op?names[op.status]||op.status:(o.orbit_second>=45?'zaplanowana · oczekuje na potwierdzenie OBC':'zaplanowana');box.replaceChildren();const rail=document.createElement('div');rail.className='timeline-rail';rail.innerHTML='<i class="contact-window"></i><i class="blackout-window"></i><i class="timeline-now"></i>';rail.querySelector('.timeline-now').style.left=((o.progress||0)*100)+'%';box.append(rail);[[0,'Kontakt','okno otwarte','contact'],[20,'Blackout','telemetria wyciszona','blackout'],[45,'Zdjęcie',status,op?.status||'scheduled'],[90,'Nowa orbita','wysyłka kolejki','contact']].forEach(([sec,title,desc,kind])=>{const el=document.createElement('div');el.className='timeline-event '+kind+(sec===0?' edge-start':sec===90?' edge-end':'');el.style.left=(sec/90*100)+'%';el.innerHTML='<b></b><time></time><strong></strong><span></span>';el.querySelector('time').textContent=sec+' s';el.querySelector('strong').textContent=title;el.querySelector('span').textContent=desc;box.append(el);});}

  const cameraStageMap={0:['Kamera bezczynna','OFF',-1],1:['Żądanie zdjęcia','START',0],2:['Włączenie zasilania','ZASILANIE',0],3:['Potwierdzenie przekaźnika','ZASILANIE',0],4:['Rozruch ESP32-S3','ROZRUCH',1],5:['Test łącza UART','ROZRUCH',1],6:['Kamera gotowa','ROZRUCH',1],7:['Fotografowanie','ZDJĘCIE',2],8:['Odebrano nagłówek JPEG','ZDJĘCIE',2],9:['Otwarto plik microSD','ZAPIS',3],10:['Zapis danych JPEG','ZAPIS',3],11:['Synchronizacja microSD','ZAPIS',3],12:['Wyłączanie kamery','ZAPIS',3],13:['Zdjęcie zapisane','GOTOWE',5],14:['Błąd sekwencji kamery','BŁĄD',-2]};
  function renderCamera(s){const cam=s.camera||{},p=s.photo||{},code=Number(cam.stage_code||0),map=cameraStageMap[code]||['Nieznany etap','—',-1];text('cameraStageTitle',map[0]);setTag('cameraStageTag',map[1],code===14?'danger':code===13?'good':code?'info':'');const steps=[...document.querySelectorAll('#captureSteps [data-step]')];steps.forEach((el,i)=>{el.classList.toggle('complete',map[2]>=0&&i<map[2]);el.classList.toggle('active',i===map[2]);});
    if(p.active){steps.forEach((el,i)=>{if(i<4)el.classList.add('complete');if(i===4)el.classList.add('active');});}
    if(p.last_file&&code===13&&!p.active){steps.forEach(el=>el.classList.add('complete'));}
    const pct=p.active&&p.size?Math.min(100,Math.floor(p.received/p.size*100)):p.last_file?100:0;text('photoPercent',pct+'%');$('photoProgressBar').style.width=pct+'%';text('photoProgress',p.active?`JPEG #${p.photo_id} · ${bytes(p.received)} / ${bytes(p.size)}`:p.error?p.error:p.last_file?'Transfer zakończony poprawnie':'Brak aktywnego transferu');
    if(code===14){text('captureNotice',`Błąd: ${cam.reason||'nieznany'} (kod ${cam.reason_code??'—'})`);captureWorkflow=null;}if(code===13){text('captureNotice','Zdjęcie zapisane na microSD. OBC automatycznie kolejkuje transfer CAN.');}
    if(p.last_file){const url='/api/photos/'+encodeURIComponent(p.last_file);$('photoImage').hidden=false;$('photoEmpty').hidden=true;if($('photoImage').dataset.file!==p.last_file){$('photoImage').src=url+'?t='+(p.last_complete||'');$('photoImage').dataset.file=p.last_file;loadGallery();}$('photoDownload').hidden=false;$('photoDownload').href=url;$('photoDownload').download=p.last_file;}else{$('photoImage').hidden=true;$('photoEmpty').hidden=false;$('photoDownload').hidden=true;}
    const stats=p.last_stats||{};text('photoSize',bytes(stats.size||(p.active?p.size:null)));text('photoCaptureTime',finite(cam.elapsed_s)?`≈ ${fmt(cam.elapsed_s,1)} s`:'—');text('photoTransferTime',finite(stats.transfer_s)?`${fmt(stats.transfer_s,1)} s`:'—');text('photoRate',finite(stats.rate_bps)?`${fmt(stats.rate_bps/1024,1)} kB/s`:'—');text('captureAvailability',Number(s.mission?.mode)===3?'SAFE blokuje nowe zdjęcia.':s.mission?.sd_ready===false?'microSD nie jest gotowa — zdjęcie jest zablokowane.':'System automatycznie uzbroi bezpieczny przekaźnik, jeżeli będzie to konieczne.');
    if(!captureWorkflow&&code===0&&!p.active){text('captureNotice',!s.link.connected?'Połącz stację, aby rozpocząć.':Number(s.mission?.mode)===3?'Nowe zdjęcia są niedostępne w SAFE.':s.mission?.sd_ready!==true?'Wymagana jest gotowa karta microSD.':'Kamera gotowa do rozpoczęcia operacji.');}
    if(p.last_file&&lastGalleryFile!==p.last_file){lastGalleryFile=p.last_file;if(captureWorkflow){captureWorkflow=null;text('captureNotice','Zdjęcie odebrane i zapisane w galerii lokalnej.');}}
  }
  async function loadGallery(){try{const d=await request('/photos');const box=$('gallery');box.replaceChildren();if(!d.photos.length){box.innerHTML='<div class="empty-state">Brak zapisanych plików JPEG.</div>';return;}d.photos.forEach(p=>{const el=document.createElement('article');el.className='gallery-card';const img=document.createElement('img');img.src=p.url;img.alt=`Zdjęcie #${p.photo_id}`;img.loading='lazy';const meta=document.createElement('div'),strong=document.createElement('strong'),span=document.createElement('span'),perf=document.createElement('span'),a=document.createElement('a');strong.textContent=`JPEG #${p.photo_id}`;span.textContent=`${bytes(p.size)} · ${new Date(p.created_at).toLocaleString('pl-PL')}`;perf.textContent=finite(p.transfer_s)&&finite(p.rate_bps)?`${fmt(p.transfer_s,2)} s · ${fmt(p.rate_bps/1024,2)} KiB/s`:'brak metryki transferu';perf.className='gallery-performance';a.href=p.url;a.download=p.filename;a.textContent='Pobierz plik';meta.append(strong,span,perf,a);el.append(img,meta);box.append(el);});}catch(e){toast('Galeria: '+e.message,true);}}
  $('refreshGallery').addEventListener('click',loadGallery);

  function renderTelemetry(s){const m=s.mission||{},counts=s.packet_counts||{};text('teleMcu',fmt(s.temperatures.mcu.value,1));text('teleSd',fmt(s.temperatures.sd.value,1));text('teleBattery',finite(m.battery_sim_mv)?m.battery_sim_mv:'—');text('mcuAdc',s.temperatures.mcu.adc!=null?'ADC '+s.temperatures.mcu.adc:'ADC —');text('sdAdc',s.temperatures.sd.adc!=null?'ADC '+s.temperatures.sd.adc:'ADC —');text('packetCount',Object.values(counts).reduce((a,b)=>a+Number(b||0),0));text('packetKinds',Object.keys(counts).length+' typów');renderAxes('acc',s.imu.acc,2);renderAxes('gyro',s.imu.gyro,250);setTag('imuStateTag',Number(s.imu_status.state)===1?'WHO_AM_I OK':'STATUS '+(s.imu_status.state??'—'),Number(s.imu_status.state)===1?'good':'warn');text('teleSdState',boolLabel(m.sd_ready,'GOTOWA','NIEDOSTĘPNA'));text('teleEepromState',boolLabel(m.eeprom_ready,'GOTOWY','BŁĄD'));text('teleCanCounts',`${s.counters.hello} / ${s.counters.ack}`);const cd=s.can_diag||{};text('teleCanErrors',finite(cd.bus_errors)?`${cd.bus_errors} bus · ${cd.tx_failed||0} TX`:'Brak danych w protokole');text('teleProtocol',s.protocol||'—');text('sessionName',s.session||'—');text('teleUptime',duration(s.heartbeat.uptime_s));text('hbSeq',s.heartbeat.seq??'—');plottedHistory=s.history||{mcu:[],sd:[]};$('chartEmpty').hidden=!!((plottedHistory.mcu||[]).length||(plottedHistory.sd||[]).length);drawChart();}
  function renderAxes(prefix,d,range){['x','y','z'].forEach(axis=>{const v=d?.[axis];text(prefix+axis.toUpperCase(),finite(v)?`${Number(v)>=0?'+':''}${fmt(v,prefix==='acc'?4:3)}`:'—');const bar=$(prefix+axis.toUpperCase()+'Bar'),f=finite(v)?Math.max(-1,Math.min(1,Number(v)/range)):0;bar.style.width=Math.abs(f*50)+'%';bar.style.left=(f<0?50+f*50:50)+'%';});if(['x','y','z'].every(a=>finite(d?.[a]))){const mag=Math.hypot(d.x,d.y,d.z);text(prefix+'Magnitude',prefix==='acc'?`|a| ${fmt(mag,3)} g`:`|ω| ${fmt(mag,3)} °/s`);}}
  function drawChart(){const canvas=$('tempChart');if(!canvas)return;const rect=canvas.getBoundingClientRect();if(!rect.width||!rect.height)return;const dpr=Math.min(2,devicePixelRatio||1);canvas.width=Math.round(rect.width*dpr);canvas.height=Math.round(rect.height*dpr);const c=canvas.getContext('2d');c.scale(dpr,dpr);const w=rect.width,h=rect.height,p={l:42,r:12,t:13,b:25};c.clearRect(0,0,w,h);const all=[...(plottedHistory.mcu||[]),...(plottedHistory.sd||[])];if(!all.length)return;const now=Date.now(),minT=now-480000;let vals=all.map(x=>x.v).filter(Number.isFinite),minV=Math.floor(Math.min(...vals)-1),maxV=Math.ceil(Math.max(...vals)+1);if(maxV-minV<4){minV-=2;maxV+=2;}c.font='9px system-ui';c.fillStyle='#5e7484';c.strokeStyle='#1d3242';c.lineWidth=1;for(let i=0;i<5;i++){const y=p.t+(h-p.t-p.b)*i/4,val=maxV-(maxV-minV)*i/4;c.beginPath();c.moveTo(p.l,y);c.lineTo(w-p.r,y);c.stroke();c.fillText(fmt(val,0)+'°',5,y+3);}for(let i=0;i<5;i++){const x=p.l+(w-p.l-p.r)*i/4;c.fillText(`-${8-i*2}m`,x-7,h-6);}const draw=(arr,color)=>{c.strokeStyle=color;c.lineWidth=2;c.beginPath();let started=false;arr.filter(q=>q.t>=minT).forEach(q=>{const x=p.l+(q.t-minT)/480000*(w-p.l-p.r),y=p.t+(maxV-q.v)/(maxV-minV)*(h-p.t-p.b);started?c.lineTo(x,y):c.moveTo(x,y);started=true;});if(started)c.stroke();};draw(plottedHistory.mcu||[],'#2fd6c9');draw(plottedHistory.sd||[],'#9b8cff');}

  function renderDiagnostics(s){const logs=(s.logs||[]).filter(x=>(x.id||0)>showLogsAfter).filter(x=>activeFilter==='all'||x.kind===activeFilter);text('eventCount',logs.length+' wpisów');const box=$('consoleOutput'),near=box.scrollTop+box.clientHeight>=box.scrollHeight-40,frag=document.createDocumentFragment();logs.slice(-180).forEach(x=>{const row=document.createElement('div');row.className='console-line';row.dataset.kind=x.kind;const t=document.createElement('time'),v=document.createElement('span');t.textContent=x.time;v.textContent=x.text;row.append(t,v);frag.append(row);});box.replaceChildren(frag);if(near)box.scrollTop=box.scrollHeight;
    const frames=s.raw_frames||[];if(frames.length){setTag('rawCanTag','DOSTĘPNE','good');const out=$('rawCanOutput');out.className='raw-frame-list';out.replaceChildren();frames.slice(-50).reverse().forEach(f=>{const el=document.createElement('div');el.innerHTML='<span></span><b></b><code></code>';el.querySelector('span').textContent=f.direction||'RX';el.querySelector('b').textContent=finite(f.id)?'0x'+Number(f.id).toString(16).toUpperCase():'—';el.querySelector('code').textContent=f.data_hex||'—';out.append(el);});}else setTag('rawCanTag','NIEDOSTĘPNE','warn');
    const errors=(s.logs||[]).filter(x=>x.kind==='error').slice(-8).reverse();const eb=$('detailedErrors');eb.replaceChildren();if(!errors.length)eb.innerHTML='<div class="empty-state">Brak zgłoszonych błędów.</div>';errors.forEach(e=>{const el=document.createElement('div');el.className='error-item';el.innerHTML='<strong></strong><span></span>';el.querySelector('strong').textContent=e.text;el.querySelector('span').textContent=e.time;eb.append(el);});
    const gaps=$('protocolGaps');if(!gaps.childElementCount)(s.protocol_gaps||[]).forEach(g=>{const el=document.createElement('div');el.className='protocol-gap';el.innerHTML='<strong></strong><p></p>';el.querySelector('strong').textContent=g.label;el.querySelector('p').textContent=g.required;gaps.append(el);});text('eepromCount',(s.eeprom||[]).length+' rekordów');const r=(s.responses||[]).at(-1);text('lastCommandResponse',r?`Ostatnia odpowiedź: ${r.op||r.id} · ${r.status} · ${r.message||'—'}`:'Ostatnia odpowiedź: —');if(r&&pendingCommandId&&r.id===pendingCommandId){text('commandNotice',`${r.status==='ok'?'Potwierdzono':'Odrzucono'} ${r.id}: ${r.message||r.status}`);pendingCommandId=null;}handleWorkflow(s.responses||[]);
  }

  function render(s){if(!s||s.type!=='snapshot')return;latest=s;linkRender(s);renderMission(s);renderOrbit(s);renderCamera(s);renderTelemetry(s);renderDiagnostics(s);}
  function connectWs(){clearTimeout(reconnectTimer);const protocol=location.protocol==='https:'?'wss:':'ws:';ws=new WebSocket(`${protocol}//${location.host}/ws`);ws.onmessage=e=>{try{render(JSON.parse(e.data));}catch(err){console.error(err);}};ws.onclose=()=>{reconnectTimer=setTimeout(connectWs,1800);};ws.onerror=()=>ws.close();}
  $('logFilter').addEventListener('change',e=>{activeFilter=e.target.value;if(latest)renderDiagnostics(latest);});$('clearConsole').addEventListener('click',()=>{showLogsAfter=Math.max(0,...(latest?.logs||[]).map(x=>x.id||0));if(latest)renderDiagnostics(latest);});
  window.addEventListener('resize',()=>{clearTimeout(window._chartResize);window._chartResize=setTimeout(drawChart,120);});
  setInterval(()=>text('systemClock',new Intl.DateTimeFormat('pl-PL',{hour:'2-digit',minute:'2-digit',second:'2-digit'}).format(new Date())),1000);
  navigate(location.hash.slice(1)||'mission');loadPorts();loadGallery();connectWs();
})();
