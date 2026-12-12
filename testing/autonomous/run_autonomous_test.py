#!/usr/bin/env python3
"""Start/attach to a hardware OBC test; no demo or fake data mode."""
from __future__ import annotations
import argparse, binascii, json, os, re, secrets, struct, time, uuid
from datetime import datetime, timedelta
from pathlib import Path
from autonomous_model import Ledger, Replay, atomic_json, now, VERSION, reset_reason


def duration_ms(s):
    m=re.fullmatch(r'(\d+(?:\.\d+)?)(ms|s|m|h)',s)
    if not m:raise argparse.ArgumentTypeError('use e.g. 6h, 90s, 1000ms')
    value=float(m[1])*{'ms':1,'s':1000,'m':60000,'h':3600000}[m[2]]
    if not value.is_integer():raise argparse.ArgumentTypeError('integer milliseconds required')
    return int(value)

def profile(args):
    p=dict(duration_ms=args.duration,orbit_ms=args.orbit,window_ms=args.window,period_ms=args.period,image_every_cycles=args.image_every_cycles,max_retries=args.max_retries,drain_cycles=args.drain_cycles)
    if not (1000<=args.duration<=604800000 and 2000<=args.orbit<=255000 and args.orbit%1000==0 and 1000<=args.window<args.orbit and args.window%1000==0 and 250<=args.period<=min(60000,args.duration) and 1<=args.image_every_cycles<=65535 and 0<=args.max_retries<=30 and 0<=args.drain_cycles<=20):raise ValueError('invalid test profile; see AUTONOMOUS_TEST.md')
    return p

class BootTracker:
    def __init__(self,ledger):
        self.ledger=ledger;self.last_boot=ledger.meta.get('last_boot_id',ledger.boot);self.last_up=ledger.meta.get('last_uptime_ms');self.last_persist=0
    def observe(self,boot,up):
        changed=self.last_boot is not None and (boot!=self.last_boot or self.last_up is not None and up<self.last_up)
        changed=bool(changed and self.ledger.meta.get('start_requested') and not self.ledger.final)
        if changed:
            count=max(1,boot-self.last_boot) if boot!=self.last_boot else 1
            self.ledger.host_event('RESTART','CRITICAL',f'boot/uptime {self.last_boot}/{self.last_up} -> {boot}/{up}',boot,up,count)
        self.last_boot,self.last_up=boot,up
        if changed or time.monotonic()-self.last_persist>=5:
            self.persist()
        return changed
    def persist(self):
        if self.last_boot is not None:
            self.ledger.meta.update(last_boot_id=self.last_boot,last_uptime_ms=self.last_up);atomic_json(self.ledger.path/'manifest.json',self.ledger.meta);self.last_persist=time.monotonic()

class PhotoTransport:
    """Host-driven ACK in test mode. ACK END only after decode and durable write.
    Partial bytes survive process restart; CRC from the OBC journal is checked
    in the final ledger as well as on END if the journal has already arrived.
    """
    def __init__(self,ledger,send_ack):
        self.ledger=ledger;self.ack=send_ack;self.photo=None;self.size=0;self.offset=0;self.part=None;self.final=None;self.crc_photo=None;self.expected_crc=None
        (ledger.path/'photos').mkdir(exist_ok=True)
    def feed(self,can_id,d):
        if len(d)!=8:return
        if can_id==0x44c:
            ver,kind,photo,crc=struct.unpack('<BBHI',d)
            if ver!=1 or kind!=1 or not photo:return
            self.crc_photo=photo;self.expected_crc=crc;self.ack(4,0,photo);return
        if can_id==0x448:
            ver,kind,photo,size=struct.unpack('<BBHI',d)
            if ver!=1 or kind!=1 or not photo or not 4<=size<=262144 or photo!=self.crc_photo:return
            self.photo,self.size=photo,size;self.part=self.ledger.path/'photos'/f'P{photo:06d}.part';self.final=self.part.with_suffix('.jpg')
            if self.final.exists():
                if self.final.stat().st_size!=size:raise ValueError('received image ID collision')
                rc=self.ledger.record_receipt(photo,self.final)
                if not rc['jpeg_decoded'] or int(rc['crc32_host'],16)!=self.expected_crc:raise ValueError('existing JPEG is corrupt or CRC differs')
                self.offset=size
            else:
                self.part.touch(exist_ok=True);length=self.part.stat().st_size
                # If incomplete, keep only whole fragments. Never ACK bytes
                # that aren't present on disk after reconnect.
                self.offset=length if length==size else min(length,size)//6*6
                with self.part.open('r+b') as f:f.truncate(self.offset)
            self.ack(0,(self.offset+5)//6,photo)
        elif can_id==0x449 and self.photo is not None:
            seq=int.from_bytes(d[:2],'little');off=seq*6
            if off>=self.size:return
            data=d[2:2+min(6,self.size-off)]
            if off<self.offset:
                path=self.final if self.final.exists() else self.part
                with path.open('rb') as f:f.seek(off);old=f.read(len(data))
                if old==data:self.ack(1,seq,self.photo)
                else:raise ValueError('different duplicate photo fragment')
            elif off==self.offset:
                with self.part.open('ab') as f:f.write(data);f.flush()
                self.offset+=len(data);self.ack(1,seq,self.photo)
            else:raise ValueError('missing photo fragment')
        elif can_id==0x44b:
            ver,kind,photo,size=struct.unpack('<BBHI',d)
            if ver!=1 or kind!=1 or photo!=self.photo or size!=self.size or self.offset!=size:return
            if not self.final.exists():
                with self.part.open('r+b') as f:f.flush();os.fsync(f.fileno())
                os.replace(self.part,self.final)
                # Persist the directory entry before acknowledging final delivery.
                fd=os.open(self.final.parent,os.O_RDONLY)
                try:os.fsync(fd)
                finally:os.close(fd)
            rc=self.ledger.record_receipt(photo,self.final)
            im=self.ledger.images.get(self.ledger.photo_map.get(photo),{})
            if not rc['jpeg_decoded'] or self.crc_photo!=photo or self.expected_crc!=int(rc['crc32_host'],16) or im.get('crc32_obc') and im['crc32_obc']!=rc['crc32_host']:
                self.ledger.host_event('JPEG_CORRUPT','CRITICAL',f'Photo {photo}: decoding or CRC failed')
                bad=self.final.with_suffix(f'.bad-{uuid.uuid4().hex[:8]}');os.replace(self.final,bad);self.offset=0;self.photo=None
                return
            self.ack(3,(size+5)//6,photo)

class Runner:
    def __init__(self,args,ledger):
        self.args=args;self.ledger=ledger;self.token=ledger.meta['token'];self.serial=None;self.boot=BootTracker(ledger);self.replay=Replay();self.phase=None;self.remote_token=None;self.contact=False;self.last_beacon=0;self.last_request=0;self.last_frame=0;self.last_heartbeat=0;self.last_checkpoint=0;self.response={};self.selected=False;self.photo=PhotoTransport(ledger,self.photo_ack);self.stop_sent=False;self.restart_seen=False;self.final_since=None;self.last_record_time=time.monotonic();self.gateway_version=None;self.linebuf=bytearray();self.active_seen=False;self.committed=None;self.committed_token=None;self.attached=False;self.reset_boot_seen=None;self.obc_status={};self.mission_time={};self.photo_status={};self.camera_diag={};self.temperatures={}
    def send(self,data):
        self.serial.write((json.dumps(data,separators=(',',':'))+'\n').encode())
    def ctl(self,op,value):self.send(dict(type='test_ctl',op=op,value=value))
    def photo_ack(self,kind,seq,photo):self.send(dict(type='test_ack',op=kind,value=seq,photo=photo))
    def connect(self):
        import serial
        dev=serial.Serial(port=None,baudrate=self.args.baud,timeout=.05,write_timeout=2,exclusive=True)
        # On the AZ-Delivery auto-reset circuit both asserted control lines are
        # the stable, non-reset state.  Opening with both deasserted resets the
        # gateway; its active-low OBC relay then power-cycles STM32 on every
        # recorder resume.
        dev.dtr=True;dev.rts=True;dev.port=self.args.port;dev.open();self.serial=dev;self.linebuf.clear();self.replay.reset();self.photo=PhotoTransport(self.ledger,self.photo_ack);self.selected=False;self.remote_token=None;self.phase=None;self.contact=False;self.last_beacon=0;self.last_request=0;self.committed=None;self.committed_token=None;self.attached=False
        self.ledger.host_event('HOST_CONNECT','INFO',self.args.port)
    def read(self):
        chunk=self.serial.read(self.serial.in_waiting or 1)
        if not chunk:return
        self.linebuf.extend(chunk)
        if len(self.linebuf)>262144 and b'\n' not in self.linebuf:self.linebuf.clear();self.ledger.host_event('SERIAL_LINE_OVERFLOW','WARNING','Oversized incomplete serial line');return
        while b'\n' in self.linebuf:
            line,_,tail=self.linebuf.partition(b'\n');self.linebuf=bytearray(tail)
            try:p=json.loads(line)
            except (ValueError,UnicodeDecodeError):continue # ESP boot banner is not a measurement
            if isinstance(p,dict):self.handle(p)
    def handle(self,p):
        kind=p.get('type')
        if kind=='capabilities':
            self.gateway_version=p.get('firmware','unknown')
            if self.ledger.meta.get('gateway_firmware')!=self.gateway_version:self.ledger.meta['gateway_firmware']=self.gateway_version;atomic_json(self.ledger.path/'manifest.json',self.ledger.meta)
        elif kind=='response':self.response[p.get('id')]=p
        elif kind=='test_frame':
            try:d=bytes.fromhex(p['hex']);cid=int(p['can_id']);assert len(d)==8
            except (KeyError,ValueError,TypeError,AssertionError):self.ledger.host_event('INVALID_FRAME','WARNING','Invalid gateway test frame');return
            if cid==0x135:
                boot,up=struct.unpack('<II',d)
                # Before a start is confirmed, boot identity is merely baseline.
                if self.boot.observe(boot,up):
                    self.restart_seen=True;self.selected=False
                    print(f'CRITICAL: OBC restart detected: boot_id={boot}, uptime_ms={up}',flush=True)
            elif cid==0x136:
                self.remote_token=int.from_bytes(d[:4],'little');self.phase=d[4];self.contact=bool(d[7]);self.last_beacon=time.monotonic()
                if self.remote_token==self.token and self.phase in (1,2,3):self.active_seen=True;self.selected=True
            elif cid==0x13a:
                boot,flags=struct.unpack('<II',d)
                if boot!=self.reset_boot_seen:
                    self.reset_boot_seen=boot
                    self.ledger.host_event('RESET_FLAGS','INFO',f'RCC_CSR={flags:#010x}: {reset_reason(flags)}',boot,self.boot.last_up)
            elif cid==0x139:
                self.committed_token,self.committed=struct.unpack('<II',d)
            elif cid in (0x137,0x138) and self.selected and self.committed_token==self.token:
                self.last_frame=time.monotonic()
                try:
                    result=self.replay.feed(cid,d,self.ledger.next_index)
                    if result is not None:self.ledger.append(result);self.last_request=0;self.last_record_time=time.monotonic()
                except ValueError as exc:
                    self.ledger.host_event('AUDIT_REPLAY_ERROR','WARNING',str(exc));self.replay.reset();self.last_request=0
                    print(f'WARNING: SD journal record rejected: {exc}',flush=True)
            elif cid in (0x448,0x449,0x44b,0x44c) and self.remote_token==self.token and self.phase in (1,2):
                try:self.photo.feed(cid,d)
                except ValueError as exc:self.ledger.host_event('PHOTO_TRANSPORT_ERROR','ERROR',str(exc))
        elif kind=='can_diag':
            # Native gateway counters are separately retained in simple columns.
            from autonomous_model import append_csv
            fields=['run_id','host_timestamp','phase','boot_id','obc_uptime_ms','state','rx_missed','rx_overrun','bus_errors','tx_failed','tx_error_counter','rx_error_counter']
            append_csv(self.ledger.path/'gateway_can.csv',fields,dict(p,run_id=self.ledger.run,host_timestamp=now(),phase=self.phase,boot_id=self.boot.last_boot,obc_uptime_ms=self.boot.last_up))
        elif kind=='obc_status':self.obc_status=p
        elif kind=='mission_time':self.mission_time=p
        elif kind=='photo_status':self.photo_status=p
        elif kind=='camera_diag':self.camera_diag=p
        elif kind=='ntc':self.temperatures[p.get('sensor','?')]=p.get('value')
        elif kind=='obc_reset_relay_off':self.ledger.host_event('GATEWAY_RELAY_OFF_ON_RESET','WARNING','Gateway commanded camera OFF on detected STM32 reset')
        elif kind=='error':
            message=f"{p.get('source','')}: {p.get('message','')}";self.ledger.host_event('GATEWAY_ERROR','WARNING',message);print(f'WARNING: gateway {message}',flush=True)

    def progress(self):
        s=self.ledger.checkpoint();p=self.ledger.p
        phase={None:'UNKNOWN',0:'IDLE',1:'MEASURING',2:'DRAINING',3:'FINISHED/RECOVERY'}[self.phase]
        mode=int(self.obc_status.get('mode',0) or 0);mode_name={1:'BENCH',2:'AUTONOMOUS',3:'SAFE'}.get(mode,'UNKNOWN')
        elapsed=max(0,(self.boot.last_up or 0)-(self.ledger.epoch or self.boot.last_up or 0))
        end='unknown'
        stamp=self.ledger.meta.get('start_ack_timestamp')
        if stamp:end=(datetime.fromisoformat(stamp)+timedelta(milliseconds=p['duration_ms'])).isoformat(timespec='seconds')
        cycle=max(int(self.mission_time.get('orbit_number',0) or 0),max(self.ledger.started,default=0))
        if self.phase in (1,2) and self.ledger.epoch is not None:
            window='OPEN' if elapsed%p['orbit_ms']<p['window_ms'] else 'CLOSED'
        else:window='OPEN' if self.contact else 'CLOSED'
        temps=f"MCU={self.temperatures.get('mcu','?')}C SD={self.temperatures.get('sd','?')}C"
        storage=f"SD={self.obc_status.get('sd_ready','?')} EEPROM={self.obc_status.get('eeprom_ready','?')}"
        camera=f"state={self.obc_status.get('camera_state','?')} stage={self.camera_diag.get('stage','-')} photo={self.photo_status.get('status','?')}"
        transfer=f"{self.photo.offset}/{self.photo.size} B" if self.photo.size else 'idle'
        committed='?' if self.committed_token!=self.token or self.committed is None else self.committed
        print(f"elapsed={elapsed/1000:.1f}s end={end} cycle={cycle}/{s['cycles_expected']} phase={phase} mode={mode_name} window={window} | {temps} | {storage} | camera {camera} | JPEG {s['images_valid']}/{s['images_planned']} transfer={transfer} | SD replay={self.ledger.next_index}/{committed} telemetry={s['telemetry_received']}/{s['telemetry_expected']}",flush=True)
        return s
    def heartbeat(self):
        t=time.monotonic()
        if t-self.last_heartbeat>=1:
            self.send(dict(type='host_heartbeat'))
            if self.remote_token==self.token and self.phase in (1,2):
                self.ctl(0x2b if self.attached else 0x2c,self.token);self.attached=True
            self.last_heartbeat=t
    def command(self,name,value,timeout=8):
        ident=uuid.uuid4().hex;self.send(dict(type='command',id=ident,name=name,value=value));end=time.monotonic()+timeout
        while time.monotonic()<end:
            self.heartbeat();self.read()
            if ident in self.response:
                result=self.response.pop(ident)
                if result.get('status')!='ok':raise RuntimeError(f'{name}: {result}')
                return result
        raise TimeoutError(f'{name}: no response; operation may have been executed')
    def start(self):
        # Observe gateway and OBC before configuring. Never start automatically
        # after a connection loss or a restart; the token is created once.
        deadline=time.monotonic()+12
        while time.monotonic()<deadline and (self.gateway_version is None or self.remote_token is None):self.heartbeat();self.read()
        if not self.gateway_version or 'autonomous-audit' not in self.gateway_version or self.remote_token is None:raise RuntimeError('updated gateway/OBC not detected; flash both first')
        if self.phase!=0 or self.remote_token!=0:raise RuntimeError('OBC already has a test; resume or release it first')
        p=self.ledger.p
        for name,value in [('test_duration',p['duration_ms']),('test_orbit',p['orbit_ms']),('test_window',p['window_ms']),('test_period',p['period_ms']),('test_cadence',p['image_every_cycles']|(p['max_retries']<<16)),('test_drain',p['drain_cycles'])]:self.command(name,value)
        self.ledger.meta['host_start']=now();self.ledger.meta['start_requested']=True;self.boot.persist();atomic_json(self.ledger.path/'manifest.json',self.ledger.meta)
        self.command('test_start',self.token);self.ledger.host_event('START_ACK','INFO','OBC confirmed test_start');self.ledger.meta['start_ack']=True;self.ledger.meta['start_ack_timestamp']=now();atomic_json(self.ledger.path/'manifest.json',self.ledger.meta)

        # Wait for the OBC state beacon
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline and not (
            self.remote_token == self.token
            and self.phase in (1, 2, 3)
        ):
            self.heartbeat()
            self.read()

        if not (
            self.remote_token == self.token
            and self.phase in (1, 2, 3)
        ):
            raise TimeoutError(
                "Start ACK received, but run beacon "
                "not confirmed. Use --resume."
            )

        print(
            f"OBC confirmed active run: phase={self.phase}",
            flush=True
        )

    def loop(self):
        import serial
        while True:
            try:
                if self.serial is None:self.connect()
                self.heartbeat();self.read();t=time.monotonic()
                if self.args.stop and not self.stop_sent and self.remote_token==self.token and self.phase in (1,2):
                    try:self.command('test_stop',self.token);self.stop_sent=True;self.ledger.host_event('STOP_ACK','INFO','OBC confirmed early stop')
                    except (TimeoutError,RuntimeError) as exc:self.ledger.host_event('STOP_UNCONFIRMED','WARNING',str(exc));self.stop_sent=False
                if self.remote_token not in (None,0,self.token):raise RuntimeError('Another run is active; refusing to attach')
                if self.remote_token==0 and self.phase==0 and not self.selected and (self.ledger.meta.get('start_requested') or self.ledger.next_index):
                    if self.ledger.meta.get('start_ack') or self.ledger.next_index or self.restart_seen:
                        if not self.restart_seen and self.ledger.meta.get('start_ack') and not self.ledger.final:self.ledger.host_event('RUN_LOST','CRITICAL','OBC no longer reports the requested run')
                        try:self.command('test_select',self.token);self.selected=True
                        except (TimeoutError,RuntimeError) as exc:self.ledger.host_event('JOURNAL_UNAVAILABLE','ERROR',str(exc));return
                        self.final_since=t
                    else:raise RuntimeError('Start was not confirmed; verify OBC before issuing any new test')
                if self.selected and self.committed_token==self.token and self.committed is not None and self.ledger.next_index<self.committed and self.contact and t-self.last_beacon<2.0 and (not self.last_request or t-max(self.last_request,self.last_frame)>.35):
                    self.replay.reset();self.ctl(0x28,self.ledger.next_index);self.last_request=t
                if self.phase==3 and self.final_since is None:self.final_since=t
                if self.ledger.final and self.committed_token==self.token and self.committed==self.ledger.next_index and t-self.last_record_time>1.5:return
                if self.final_since is not None and t-max(self.final_since,self.last_record_time)>30:
                    if self.committed_token==self.token and self.committed is not None and self.committed>self.ledger.next_index:
                        reason=f'Cannot replay committed record {self.ledger.next_index}/{self.committed}';self.ledger.host_event('JOURNAL_READ_ERROR','CRITICAL',reason);print(f'CRITICAL: {reason}',flush=True)
                    if not self.ledger.final:
                        reason='No RUN_END/final record; retrieve the SD journal offline if possible';self.ledger.host_event('FINAL_UNAVAILABLE','ERROR',reason);print(f'ERROR: {reason}',flush=True)
                    return
                if t-self.last_checkpoint>=15:
                    self.progress();self.last_checkpoint=t
            except (serial.SerialException,OSError) as exc:
                if self.serial is not None:
                    try:self.serial.close()
                    except OSError:pass
                self.serial=None;self.ledger.host_event('HOST_DISCONNECT','WARNING',str(exc));self.boot.persist();self.ledger.checkpoint();time.sleep(2)
    def close(self):
        self.boot.persist();self.ledger.checkpoint()
        if self.serial is not None:self.serial.close()

def main():
    ap=argparse.ArgumentParser(description=__doc__);mode=ap.add_mutually_exclusive_group();mode.add_argument('--resume',metavar='RUN_ID');mode.add_argument('--stop',metavar='RUN_ID');mode.add_argument('--release',metavar='RUN_ID');ap.add_argument('--duration',type=duration_ms,default=21600000);ap.add_argument('--orbit',type=duration_ms,default=90000);ap.add_argument('--window',type=duration_ms,default=20000);ap.add_argument('--period',type=duration_ms,default=1000);ap.add_argument('--image-every-cycles',type=int,default=1);ap.add_argument('--max-retries',type=int,default=8);ap.add_argument('--drain-cycles',type=int,default=2);ap.add_argument('--output',type=Path,default=Path('results'));ap.add_argument('--port',default='/dev/cu.usbserial-0001');ap.add_argument('--baud',type=int,default=921600);ap.add_argument('--force-release',action='store_true',help='Release a failed/reset test after saving the available journal');a=ap.parse_args()
    if a.force_release and not a.release:ap.error('--force-release requires --release')
    run=a.resume or a.stop or a.release
    if run:
        if str(uuid.UUID(run))!=run:ap.error('invalid run_id')
        directory=a.output/run
    else:
        try:p=profile(a)
        except ValueError as exc:ap.error(str(exc))
        run=str(uuid.uuid4());directory=a.output/run;directory.mkdir(parents=True,exist_ok=False)
        atomic_json(directory/'manifest.json',dict(run_id=run,token=secrets.randbelow(0xfffffffe)+1,host_start=now(),profile=p,recorder_version=VERSION,start_requested=False,start_ack=False))
    # Prevent two recorders or the analysis writer from writing the same run.
    import fcntl
    with (directory/'.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        ledger=Ledger(directory);runner=Runner(a,ledger);print(f'run_id={run}\nDirectory: {directory}',flush=True)
        try:
            if a.release:
                runner.connect();deadline=time.monotonic()+6
                while runner.remote_token is None and time.monotonic()<deadline:runner.heartbeat();runner.read()
                if runner.remote_token!=ledger.meta['token'] or runner.phase!=3:raise RuntimeError('Release requires the matching finished run')
                if not ledger.final and not a.force_release:raise RuntimeError('Recover final journal before release, or explicitly use --force-release after saving the available SD journal')
                if a.force_release:ledger.host_event('FORCE_RELEASE','WARNING','Operator explicitly released a failed or incomplete test')
                runner.command('test_release',ledger.meta['token']);return
            if not (a.resume or a.stop):runner.connect();runner.start()
            runner.loop()
        except KeyboardInterrupt:
            print('Recorder disconnected. OBC continues unless already stopped. Use --resume or --stop with this run_id.',flush=True)
        except Exception as exc:
            ledger.host_event('RECORDER_ERROR','ERROR',str(exc));raise
        finally:
            runner.close();summary=ledger.summary();print(f"Result (provisional until final journal): {summary['result']}",flush=True)
            if summary['result']!='PASS':
                reasons=[]
                if not ledger.final:reasons.append('missing RUN_END/final journal record')
                if summary['restarts']:reasons.append(f"unexpected OBC restarts={summary['restarts']}")
                if summary['telemetry_missing']:reasons.append(f"missing telemetry={summary['telemetry_missing']}")
                if summary['images_valid']!=summary['images_planned']:reasons.append(f"verified JPEG={summary['images_valid']}/{summary['images_planned']}")
                if summary['journal_lost']:reasons.append(f"lost journal records={summary['journal_lost']}")
                if summary['critical_errors']:reasons.append(f"critical errors={summary['critical_errors']}")
                print('Reasons: '+('; '.join(reasons) if reasons else 'see events.csv and run_summary.csv'),flush=True)
if __name__=='__main__':main()
