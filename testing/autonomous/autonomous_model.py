"""Durable audit parser and CSV projections. No simulated measurements in production."""
from __future__ import annotations
import binascii, csv, hashlib, json, math, os, statistics
from collections import Counter
from datetime import datetime, timezone, timedelta
from pathlib import Path

VERSION='autonomous-audit-1.0'
RECORD_SIZE=256
T_FIELDS='telemetry_seq mode contact ntc_mcu_raw ntc_sd_raw ntc_mcu_status ntc_sd_status acc_x_raw acc_y_raw acc_z_raw gyro_x_raw gyro_y_raw gyro_z_raw imu_valid simulated_battery_mv camera_state sd_ready can_rx_errors uart_errors sd_errors eeprom_errors can_tx_queued can_rx_frames image_retries uart_rx_bytes uart_tx_bytes station_ready can_error_flags transfer_errors journal_lost can_tx_errors imu_errors can_esr'.split()
BASE='run_id host_timestamp boot_id obc_uptime_ms orbit_cycle phase'.split()
TELEMETRY=BASE+T_FIELDS+['window_number','ntc_mcu_c','ntc_sd_c','camera_power_commanded','acc_x_g','acc_y_g','acc_z_g','gyro_x_dps','gyro_y_dps','gyro_z_dps']
COMM=BASE+'telemetry_seq can_tx_queued can_rx_frames can_rx_errors can_error_flags uart_rx_bytes uart_tx_bytes uart_errors image_retries transfer_errors station_ready missing_telemetry_since_previous journal_lost can_tx_errors imu_errors can_esr image_ack_timeouts camera_timeouts'.split()
EVENTS=BASE+'record_seq level event_code description value detail task_cycle photo_id'.split()
IMAGES='run_id image_id orbit_cycle planned_elapsed_ms planned_uptime_ms request_ms relay_request_ms power_on_ack_ms camera_ready_ms capture_start_ms capture_end_observed_ms uart_start_ms uart_end_ms sd_saved_ms power_off_request_ms power_off_ack_ms can_start_ms can_end_ms photo_id filename jpeg_bytes crc32_obc crc32_host sha256 uart_fragments can_fragments retransmissions jpeg_decoded width height host_received_at host_filename camera_capture_reported_us camera_uart_reported_us status error'.split()
JOURNAL=['index','host_timestamp','type','record_seq','boot_id','obc_uptime_ms','orbit_cycle','phase']+[f'v{i:02}' for i in range(1,34)]
HOST_EVENTS=['host_timestamp','boot_id','obc_uptime_ms','event_code','level','description','count']
RECEIPTS='photo_id host_received_at filename jpeg_bytes crc32_host sha256 jpeg_decoded width height'.split()
NAMES={1:'BOOT',2:'MODE',3:'CONTACT_OPEN',4:'CONTACT_CLOSE',5:'PHOTO_DUE',6:'PHOTO_ERROR',7:'PHOTO_SAVED',8:'OVERHEAT',9:'SD_ERROR',10:'EEPROM_ERROR',11:'BLACKOUT',12:'LOW_BATTERY',13:'PHOTO_TX_DONE',14:'PHOTO_TX_ERROR',20:'RUN_START',21:'CYCLE_START',22:'CYCLE_END',23:'MEASURE_END',24:'RUN_END',25:'CAMERA_POWERDOWN_UNCONFIRMED'}
CAM={1:'CAM_REQUEST',2:'RELAY_ON_REQUEST',3:'RELAY_ACK',4:'BOOT_WAIT',5:'PING',6:'PONG_READY',7:'SNAP',8:'PHOTO_HEADER',9:'SD_FILE_OPEN',11:'SD_SYNC_BEGIN',12:'RELAY_OFF_REQUEST_SAVED',13:'CAM_COMPLETE',14:'CAM_ERROR',15:'JPEG_HEADER_CRC_DIM',16:'UART_START',17:'CAM_PERF',18:'UART_CRC_OK',19:'RELAY_OFF_REQUEST_ERROR'}
TX={1:'CAN_TX_START',2:'CAN_TX_PAUSE',3:'CAN_TX_RESUME',4:'CAN_TX_END',5:'CAN_TX_ERROR',6:'CAN_ACK_TIMEOUT',7:'CAN_RETRY'}

def now(): return datetime.now(timezone.utc).isoformat(timespec='milliseconds')
def atomic_csv(path, fields, rows):
    tmp=path.with_suffix(path.suffix+'.tmp')
    with tmp.open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore'); w.writeheader(); w.writerows(rows); f.flush(); os.fsync(f.fileno())
    os.replace(tmp,path)
def append_csv(path, fields, row):
    with path.open('a',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore')
        if f.tell()==0:w.writeheader()
        w.writerow(row);f.flush();os.fsync(f.fileno())
def rows(path):
    if not path.exists():return []
    with path.open(newline='',encoding='utf-8') as f:return list(csv.DictReader(f))
def atomic_json(path, data):
    tmp=path.with_suffix('.tmp')
    with tmp.open('w',encoding='utf-8') as f:json.dump(data,f,indent=2);f.flush();os.fsync(f.fileno())
    os.replace(tmp,path)
def reset_reason(flags):
    if flags is None:return ''
    return '|'.join(name for bit,name in enumerate(('FIREWALL','OPTION_BYTE','PIN','BOR_POWER','SOFTWARE','IWDG','WWDG','LOW_POWER'),24) if flags&(1<<bit)) or 'no reset flags'
def ntc(raw,status):
    if status or not 0<raw<4095:return ''
    return round(1/(1/298.15+math.log(raw/(4095-raw))/3950)-273.15,3)
def parse_record(data):
    p=data.decode('ascii').split(','); count={'R':10,'B':9,'Z':9,'T':33,'E':4,'C':4,'X':4,'F':5}
    if len(p)<6 or p[0] not in count or len(p)!=6+count[p[0]]:raise ValueError('record shape')
    values=list(map(int,p[1:])); seq,boot,up,orbit,phase=values[:5]
    if min(seq,boot,up,orbit)<0 or phase not in (1,2,3):raise ValueError('record identity')
    return p[0],seq,boot,up,orbit,phase,values[5:]
class Replay:
    def __init__(self):self.reset()
    def reset(self):self.index=None;self.buf=bytearray();self.length=0;self.crc=0
    def feed(self,can_id,data,expected):
        if len(data)!=8:raise ValueError('frame size')
        if can_id==0x137:
            self.reset();idx=int.from_bytes(data[:4],'little');length=int.from_bytes(data[4:6],'little')
            if idx!=expected or not 0<length<RECORD_SIZE-4:return None
            self.index=idx;self.length=length;self.crc=int.from_bytes(data[6:],'little');return None
        if can_id!=0x138 or self.index is None:return None
        seq=int.from_bytes(data[:2],'little')
        expected_seq=(len(self.buf)+5)//6
        if seq<expected_seq:
            # A fragment can still be queued in the gateway when the host
            # retries a record.  Duplicates are harmless.
            return None
        if seq>expected_seq:
            # A fragment was lost.  Abandon this transaction and wait for the
            # next META instead of turning its queued suffix into an error
            # storm that prevents recovery forever.
            self.reset();return None
        self.buf.extend(data[2:2+min(6,self.length-len(self.buf))])
        if len(self.buf)==self.length:
            result=bytes(self.buf);crc=self.crc;self.reset()
            if binascii.crc_hqx(result,0xffff)!=crc:raise ValueError('audit CRC16')
            parse_record(result);return result
        return None

class Ledger:
    def __init__(self,directory):
        self.path=Path(directory); self.meta=json.loads((self.path/'manifest.json').read_text()); self.run=self.meta['run_id'];self.p=self.meta['profile'];self.epoch=None;self.boot=None;self.final=None;self.tele=[];self.events=[];self.images={};self.photo_map={};self.pending_tx=[];self.started=set();self.completed=set();self.seq_seen=set();self.journal_gaps=0;self.last_record_seq=None;self.next_index=0;self.last_slot=None;self.sd_imported=False;self.invalid_receipts=set();self.baseline=None;self.final_counters=None;self.prior_counters=None
        self.host_events=rows(self.path/'host_events.csv');self.receipts={int(x['photo_id']):x for x in rows(self.path/'received.csv')}
        # Rebuild projections from the durable source; a process crash between
        # CSV writes cannot introduce duplicates or silently lose a projection.
        self._plan()
        journal_path=self.path/'journal.csv'
        if journal_path.exists():
            with journal_path.open('r+b') as f:
                content=f.read()
                if content and not content.endswith(b'\n'):
                    f.seek(content.rfind(b'\n')+1);f.truncate();f.flush();os.fsync(f.fileno())
        for row in rows(journal_path):
            index=int(row['index']);data=','.join([row['type']]+[row[k] for k in JOURNAL[3:8]]+[row[k] for k in JOURNAL[8:] if row.get(k,'')!='']).encode()
            if index!=self.next_index:raise ValueError('journal index gap/duplicate')
            if index==0 and row['type']!='R':raise ValueError('missing profile in journal')
            self._apply(parse_record(data),row['host_timestamp']);self.next_index+=1
        self.rebuild()
        for photo,receipt in self.receipts.items():
            path=self.path/receipt['filename'];description=f'Photo {photo}: missing or modified host file'
            if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=receipt['sha256']:
                self.invalid_receipts.add(photo)
                if not any(e['event_code']=='HOST_FILE_CHANGED' and e['description']==description for e in self.host_events):self.host_event('HOST_FILE_CHANGED','CRITICAL',description)
        self.checkpoint()
    def _plan(self):
        p=self.p
        for i in range(0,(p['duration_ms']+p['orbit_ms']-1)//p['orbit_ms'],p['image_every_cycles']):
            due=i*p['orbit_ms']+p['orbit_ms']//2
            if due>=p['duration_ms']:continue
            im=self.images.setdefault(i+1,{'run_id':self.run,'image_id':f'{self.run}:{i+1}','orbit_cycle':i+1,'planned_elapsed_ms':due,'retransmissions':0,'status':'PLANNED'})
            if self.epoch is not None:im['planned_uptime_ms']=self.epoch+due
    def _base(self,stamp,boot,up,orbit,phase):return dict(zip(BASE,[self.run,stamp,boot,up,orbit,phase]))
    def _event(self,base,seq,level,code,description,value='',detail='',task='',photo=''):
        self.events.append(dict(base,record_seq=seq,level=level,event_code=code,description=description,value=value,detail=detail,task_cycle=task,photo_id=photo))
    def _apply(self,record,stamp):
        typ,seq,boot,up,orbit,phase,v=record;base=self._base(stamp,boot,up,orbit,phase)
        if self.last_record_seq is not None and seq!=self.last_record_seq+1:self.journal_gaps+=max(1,seq-self.last_record_seq-1)
        if self.last_record_seq is None and seq!=0:self.journal_gaps+=seq
        self.last_record_seq=seq
        if self.boot is None:self.boot=boot
        if self.boot!=boot:self._event(base,seq,'CRITICAL','JOURNAL_BOOT_CHANGE','Unexpected boot ID in run journal')
        if typ=='R':
            token,duration,orb,window,period,every,retries,drain,reset,fw=v
            if token!=self.meta['token'] or [duration,orb,window,period,every,retries,drain]!=[self.p[k] for k in ('duration_ms','orbit_ms','window_ms','period_ms','image_every_cycles','max_retries','drain_cycles')]:raise ValueError('journal profile mismatch')
            self.epoch=up;self.reset_flags=reset;self.firmware_obc=f'{fw//10000}.{fw//100%100}.{fw%100}';self._plan();self._event(base,seq,'INFO','PROFILE','OBC accepted test profile',token,reset)
        elif typ in ('B','Z'):
            vals=dict(zip(('can_rx_errors','can_tx_errors','uart_errors','sd_errors','eeprom_errors','transfer_errors','imu_errors','can_error_flags','can_esr'),v))
            if typ=='B':self.baseline=vals;self.prior_counters=vals
            else:self.final_counters=vals
        elif typ=='T':
            d=dict(base,**dict(zip(T_FIELDS,v)));s=d['telemetry_seq']
            if s in self.seq_seen:self._event(base,seq,'CRITICAL','DUPLICATE_TELEMETRY','Duplicate sample slot',s);return
            self.seq_seen.add(s);d['window_number']=orbit;d['ntc_mcu_c']=ntc(d['ntc_mcu_raw'],d['ntc_mcu_status']);d['ntc_sd_c']=ntc(d['ntc_sd_raw'],d['ntc_sd_status'])
            # State is not a voltage measurement. 1 only when relay ON ACK
            # is known and before OFF request (camera state 2..5).
            d['camera_power_commanded']=1 if 2<=d['camera_state']<=5 else (0 if d['camera_state']==0 else '')
            for axis in 'xyz':
                d[f'acc_{axis}_g']=round(d[f'acc_{axis}_raw']*.000061,6) if d['imu_valid'] else ''
                d[f'gyro_{axis}_dps']=round(d[f'gyro_{axis}_raw']*.00875,6) if d['imu_valid'] else ''
            d['image_ack_timeouts']=sum(e['event_code']=='CAN_ACK_TIMEOUT' for e in self.events);d['camera_timeouts']=sum(e['event_code']=='CAM_ERROR' and int(e['value'])&255 in (2,6,20) for e in self.events);d['missing_telemetry_since_previous']=max(0,s-(self.last_slot if self.last_slot is not None else -1)-1);self.last_slot=s;self.tele.append(d)
            if d['missing_telemetry_since_previous']:self._event(base,seq,'ERROR','TELEMETRY_SLOT_GAP','Missing scheduled samples',d['missing_telemetry_since_previous'])
            if not d['imu_valid'] or d['ntc_mcu_status'] or d['ntc_sd_status'] or not d['sd_ready']:self._event(base,seq,'ERROR','INVALID_SENSOR_OR_STORAGE','Sample status indicates invalid data or SD unavailable')
            keys=('can_rx_errors','can_tx_errors','uart_errors','sd_errors','eeprom_errors','transfer_errors','imu_errors','can_error_flags','can_esr')
            if self.prior_counters:
                for key in keys[:-2]:
                    if d[key]>self.prior_counters[key]:self._event(base,seq,'ERROR','COUNTER_'+key.upper(),'Hardware/protocol counter increased',d[key]-self.prior_counters[key])
            self.prior_counters={k:d[k] for k in keys}
        elif typ=='E':
            code,value,mode,contact=v;name=NAMES.get(code,f'EVENT_{code}');level='CRITICAL' if code in (8,9,10,12,25) else 'ERROR' if code in (6,14) else 'INFO'
            self._event(base,seq,level,name,name.replace('_',' '),value,f'mode={mode};contact={contact}')
            if code==21:self.started.add(value)
            if code==22:self.completed.add(value)
            if code==5 and orbit in self.images:self.images[orbit]['status']='REQUESTED'
            if code==6 and orbit in self.images and value in (3,4,5):self.images[orbit].update(status='FAILED',error=f'OBC request rejected: {value}')
        elif typ=='C':
            task,stage,a,b=v;im=self.images.get(task);name=CAM.get(stage,f'CAM_{stage}')
            level='ERROR' if stage==14 or (stage==3 and b) else 'INFO';self._event(base,seq,level,name,name.replace('_',' '),a,b,task)
            if im is None:return
            keys={1:'request_ms',2:'relay_request_ms',6:'camera_ready_ms',7:'capture_start_ms',8:'capture_end_observed_ms',16:'uart_start_ms',18:'uart_end_ms',12:'sd_saved_ms',19:'power_off_request_ms'}
            if stage in keys:im.setdefault(keys[stage],up)
            if stage==3 and b==0:
                if a>>8:im.setdefault('power_on_ack_ms',up)
                else:im.setdefault('power_off_ack_ms',up)
            if stage==8:im['jpeg_bytes']=a
            if stage==9:im['photo_id']=a;self.photo_map[a]=task
            if stage==15:im.update(crc32_obc=f'{a:08x}',width=b>>16,height=b&0xffff)
            if stage==17:im.update(camera_capture_reported_us=a,camera_uart_reported_us=b)
            if stage==18:im.update(crc32_obc=f'{a:08x}',uart_fragments=b)
            if stage==12:im.update(photo_id=a,filename=f'P{a:06d}.JPG',status='SAVED',power_off_request_ms=up);self.photo_map[a]=task
            if stage==14:im.update(status='CORRUPT' if a&255 in (14,17) else 'FAILED',error=f'camera_error={a:#x},detail={b}')
        elif typ=='X':
            photo,stage,a,b=v;name=TX.get(stage,f'TX_{stage}');self._event(base,seq,'ERROR' if stage in (5,6) else 'WARNING' if stage==7 else 'INFO',name,name.replace('_',' '),a,b,photo=photo)
            im=self.images.get(self.photo_map.get(photo))
            if im is None:return
            if stage==1:im.setdefault('can_start_ms',up)
            if stage==4:
                im.update(can_end_ms=up,can_fragments=b)
                if im['status'] not in ('FAILED','CORRUPT'):im['status']='TRANSMITTED'
            if stage==7:im['retransmissions']+=1
            if stage in (5,6):im.update(status='FAILED',error=name)
        elif typ=='F':
            self.final=dict(reason=v[0],measurement_ms=v[1],wall_ms=v[2],journal_lost=v[3],cycles_started=v[4],uptime_ms=up,host_timestamp=stamp)
            self._event(base,seq,'INFO' if not v[0] else 'ERROR','FINAL','OBC final counters',v[0],v[3])
    def append(self,data,stamp=None):
        record=parse_record(data);stamp=stamp or now();typ,seq,boot,up,orbit,phase,v=record
        # validate before durable append; profile mismatch never becomes data
        if self.next_index==0 and typ!='R':raise ValueError('missing profile in first journal record')
        if typ=='R' and (v[0]!=self.meta['token'] or v[1:8]!=[self.p[k] for k in ('duration_ms','orbit_ms','window_ms','period_ms','image_every_cycles','max_retries','drain_cycles')]):raise ValueError('journal profile mismatch')
        row=dict(zip(JOURNAL,[self.next_index,stamp,typ,seq,boot,up,orbit,phase]+v));append_csv(self.path/'journal.csv',JOURNAL,row)
        n_t,n_e=len(self.tele),len(self.events);self._apply(record,stamp);self.next_index+=1
        for d in self.tele[n_t:]:append_csv(self.path/'telemetry.csv',TELEMETRY,d);append_csv(self.path/'communication.csv',COMM,d)
        for d in self.events[n_e:]:append_csv(self.path/'events.csv',EVENTS,d)
    def host_event(self,code,level,description,boot='',up='',count=''):
        row=dict(zip(HOST_EVENTS,[now(),boot,up,code,level,description,count]));append_csv(self.path/'host_events.csv',HOST_EVENTS,row);self.host_events.append(row);append_csv(self.path/'events.csv',EVENTS,self._host_projection(row))
    def _host_projection(self,x):return dict(run_id=self.run,value=x.get('count',''),**x)
    def rebuild(self):
        atomic_csv(self.path/'telemetry.csv',TELEMETRY,self.tele);atomic_csv(self.path/'communication.csv',COMM,self.tele);atomic_csv(self.path/'events.csv',EVENTS,self.events+[self._host_projection(x) for x in self.host_events]);self.checkpoint()
    def record_receipt(self,photo_id,path):
        from PIL import Image
        data=path.read_bytes();decoded=0;width=height=''
        try:
            with Image.open(path) as im:
                if im.format!='JPEG':raise ValueError('not JPEG')
                im.verify()
            with Image.open(path) as im:im.load();width,height=im.size
            if not data.startswith(b'\xff\xd8') or not data.endswith(b'\xff\xd9'):raise ValueError('JPEG markers')
            decoded=1
        except (OSError,ValueError,SyntaxError):pass
        d=dict(photo_id=photo_id,host_received_at=now(),filename=str(path.relative_to(self.path)),jpeg_bytes=len(data),crc32_host=f'{binascii.crc32(data)&0xffffffff:08x}',sha256=hashlib.sha256(data).hexdigest(),jpeg_decoded=decoded,width=width,height=height)
        old=self.receipts.get(photo_id)
        if old and old['sha256']==d['sha256']:d['host_received_at']=old['host_received_at']
        self.invalid_receipts.discard(photo_id);self.receipts[photo_id]=d;atomic_csv(self.path/'received.csv',RECEIPTS,self.receipts.values());return d
    def image_rows(self):
        result=[]
        for im in self.images.values():
            d=im.copy()
            # A photo_id may be reused after a failed UART attempt.  A host
            # receipt belongs only to the task that actually completed CAN
            # delivery, not to every earlier task carrying the same id.
            rc=self.receipts.get(d.get('photo_id')) if d.get('can_end_ms') is not None else None
            if rc:
                d.update({k:rc[k] for k in ('host_received_at','crc32_host','sha256','jpeg_decoded')});d['host_filename']=rc['filename']
                ok=str(rc['jpeg_decoded'])=='1' and d.get('crc32_obc')==rc['crc32_host'] and str(d.get('jpeg_bytes'))==str(rc['jpeg_bytes']) and str(d.get('width'))==str(rc['width']) and str(d.get('height'))==str(rc['height'])
                if d.get('photo_id') in self.invalid_receipts:d.update(status='CORRUPT',error='Missing or modified host file')
                elif not ok and d.get('crc32_obc'):d.update(status='CORRUPT',error='JPEG/size/CRC32/dimensions mismatch')
                elif ok and d.get('can_end_ms') is not None and d['status'] not in ('FAILED','CORRUPT'):d['status']='OK'
            if self.final and d['status']!='OK' and d['status']!='CORRUPT' and not d.get('error'):d['error']='Missing or incomplete planned task'
            result.append(d)
        return result
    def summary(self):
        p=self.p;duration=p['duration_ms'];orbit=p['orbit_ms'];expected=(duration+p['period_ms']-1)//p['period_ms'];expected_cycles=(duration+orbit-1)//orbit;full_cycles=duration//orbit
        images=self.image_rows();expected_images=sum(1 for i in range(0,expected_cycles,p['image_every_cycles']) if i*orbit+orbit//2<duration)
        complete=sum(x['status']=='OK' for x in images);saved=sum('sd_saved_ms' in x for x in images);sent=sum('can_end_ms' in x for x in images);captured=sum('capture_end_observed_ms' in x for x in images);corrupt=sum(x['status']=='CORRUPT' for x in images);decoded=sum(str(x.get('jpeg_decoded'))=='1' for x in images)
        restarts=sum(int(x.get('count') or 1) for x in self.host_events if x['event_code']=='RESTART')
        errors=Counter(x['event_code'] for x in self.events+self.host_events if x['level'] in ('ERROR','CRITICAL'))
        critical=sum(x['level']=='CRITICAL' for x in self.events+self.host_events)
        invalid=sum(not t['imu_valid'] or t['ntc_mcu_status'] or t['ntc_sd_status'] or not t['sd_ready'] for t in self.tele)
        counter_keys=('can_rx_errors','can_tx_errors','uart_errors','sd_errors','eeprom_errors','transfer_errors','imu_errors')
        counters={k:max([int(t[k]) for t in self.tele]+([self.final_counters[k]] if self.final_counters else [])+[self.baseline[k] if self.baseline else 0])-(self.baseline[k] if self.baseline else min((int(t[k]) for t in self.tele),default=0)) for k in counter_keys}
        # ESR bits 0..2 are warning/passive/bus-off. LEC bits are retained raw;
        # treat any reported warning/passive/bus-off in the run as an error.
        bus_fault=any(t['can_esr']&7 for t in self.tele) or bool(self.final_counters and self.final_counters['can_esr']&7)
        hal_fault=any(t['can_error_flags']&~(self.baseline['can_error_flags'] if self.baseline else 0) for t in self.tele) or bool(self.final_counters and self.final_counters['can_error_flags']&~(self.baseline['can_error_flags'] if self.baseline else 0))
        gateway=rows(self.path/'gateway_can.csv');gateway=[x for x in gateway if x.get('phase') in ('1','2')]
        gw_deltas={k:max([int(x.get(k) or 0) for x in gateway],default=0)-min([int(x.get(k) or 0) for x in gateway],default=0) for k in ('rx_missed','rx_overrun','bus_errors','tx_failed')}
        gw_bus_off=any(x.get('state') not in ('1','') for x in gateway)
        # Missing slots are counted against the planned interval; trailing
        # unavailable records remain missing, never filled with synthetic data.
        valid_slots={s for s in self.seq_seen if 0<=s<expected};missing=max(0,expected-len(valid_slots));extra=len(self.seq_seen-valid_slots);slots=sorted(valid_slots);gaps=[b-a-1 for a,b in zip([-1]+slots,slots+[expected]) if b-a>1];times=[b['obc_uptime_ms']-a['obc_uptime_ms'] for a,b in zip(self.tele,self.tele[1:]) if b['boot_id']==a['boot_id']];img_times=[x['sd_saved_ms']-x['request_ms'] for x in images if 'sd_saved_ms' in x and 'request_ms' in x]
        lost=max(self.journal_gaps,self.final['journal_lost'] if self.final else 0,max((t['journal_lost'] for t in self.tele),default=0));mode_ms=Counter()
        if self.epoch is not None and self.final:
            end=self.epoch+self.final['measurement_ms'];changes=[(self.epoch,2)]
            for e in self.events:
                if e['event_code']=='MODE' and self.epoch<=e['obc_uptime_ms']<=end:changes.append((e['obc_uptime_ms'],int(e['value'])))
            changes.sort()
            for (a,m),(b,_) in zip(changes,changes[1:]+[(end,0)]):mode_ms[m]+=max(0,b-a)
        bad=bool(restarts or critical or corrupt or invalid or lost or extra or any(counters.values()) or bus_fault or hal_fault or any(gw_deltas.values()) or gw_bus_off or self.final and self.final['reason']==2)
        ok=bool(self.final and self.final['reason']==0 and self.epoch is not None and self.baseline is not None and self.final_counters is not None and not bad and not errors and missing==0 and len(self.started)==expected_cycles and len(self.completed)==full_cycles and complete==expected_images and self.final['measurement_ms']>=duration)
        result='PASS' if ok else 'FAIL' if bad else 'PARTIAL'
        return dict(run_id=self.run,host_start=self.meta['host_start'],host_end_observed=self.final['host_timestamp'] if self.final else '',host_end_estimated=(datetime.fromisoformat(self.meta['host_start'])+timedelta(milliseconds=self.final['wall_ms'])).isoformat() if self.final else '',duration_requested_ms=duration,duration_actual_ms=self.final['measurement_ms'] if self.final else '',wall_duration_ms=self.final['wall_ms'] if self.final else '',orbit_ms=orbit,window_ms=p['window_ms'],sensor_period_ms=p['period_ms'],image_every_cycles=p['image_every_cycles'],max_retries=p['max_retries'],drain_cycles=p['drain_cycles'],boot_id=self.boot,reset_flags=getattr(self,'reset_flags',''),reset_reason=reset_reason(getattr(self,'reset_flags',None)),firmware_obc=getattr(self,'firmware_obc','unknown'),firmware_gateway=self.meta.get('gateway_firmware','unknown'),firmware_camera='unknown (unchanged)',cycles_expected=expected_cycles,cycles_started=len(self.started),cycles_full_expected=full_cycles,cycles_completed=len(self.completed),images_planned=expected_images,images_captured=captured,images_camera_reported=captured,images_uart_started=sum('uart_start_ms' in x for x in images),images_uart_crc_verified=sum('uart_end_ms' in x for x in images),images_saved=saved,images_transmitted=sent,images_valid=complete,images_corrupt=corrupt,jpeg_decoded=decoded,imaging_success_pct=round(100*saved/expected_images,3) if expected_images else '',transmission_success_pct=round(100*complete/saved,3) if saved else '',end_to_end_success_pct=round(100*complete/expected_images,3) if expected_images else '',imaging_min_ms=min(img_times,default=''),imaging_mean_ms=round(statistics.mean(img_times),3) if img_times else '',imaging_max_ms=max(img_times,default=''),restarts=restarts,critical_errors=critical,errors_total=sum(errors.values()),telemetry_expected=expected,telemetry_received=len(self.seq_seen),telemetry_missing=missing,telemetry_extra=extra,telemetry_gap_count=len(gaps),telemetry_max_missing_ms=max(gaps,default=0)*p['period_ms'],telemetry_max_interval_ms=max(times,default=''),telemetry_invalid=invalid,journal_records=self.next_index,journal_lost=lost,sd_completeness_pct=round(100*(expected-missing)/expected,3) if expected else '',sd_completeness_verified=int(bool(self.final and not lost and self.baseline and self.final_counters)),mode_bench_ms=mode_ms[1],mode_autonomous_ms=mode_ms[2],mode_safe_ms=mode_ms[3],final_reason=self.final['reason'] if self.final else '',can_bus_fault=int(bus_fault),can_hal_fault=int(hal_fault),gateway_bus_fault=int(gw_bus_off),result=result,**{f'delta_{k}':v for k,v in counters.items()},**{f'gateway_delta_{k}':v for k,v in gw_deltas.items()})
    def checkpoint(self):
        im=self.image_rows();atomic_csv(self.path/'images.csv',IMAGES,im);s=self.summary();atomic_csv(self.path/'run_summary.csv',list(s),[s]);return s
    def import_sd(self,path):
        with Path(path).open('rb') as f:
            i=0
            existing=rows(self.path/'journal.csv')
            while block:=f.read(RECORD_SIZE):
                if len(block)!=RECORD_SIZE:self.host_event('SD_TRUNCATED','CRITICAL','Incomplete final SD record');break
                if binascii.crc32(block[:-4])&0xffffffff!=int.from_bytes(block[-4:],'little'):
                    self.host_event('SD_CRC_ERROR','CRITICAL',f'SD record {i} CRC mismatch');break
                data=block[:-4].split(b'\0',1)[0]
                if i>=self.next_index:self.append(data)
                else:
                    row=existing[i];previous=','.join([row['type']]+[row[k] for k in JOURNAL[3:8]]+[row[k] for k in JOURNAL[8:] if row.get(k,'')!='']).encode()
                    if previous!=data:self.host_event('SD_DIVERGENCE','CRITICAL',f'SD record {i} differs from host copy');break
                i+=1
        if i<self.next_index:self.host_event('SD_SHORT','CRITICAL','SD journal shorter than recovered journal')
        return self.checkpoint()
