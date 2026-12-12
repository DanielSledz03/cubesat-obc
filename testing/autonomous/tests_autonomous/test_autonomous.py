"""SYNTHETIC UNIT TESTS ONLY. All generated data live in temporary directories."""
import binascii, csv, io, json, struct, tempfile, unittest
from pathlib import Path
from PIL import Image
from autonomous_model import Ledger, Replay, atomic_json, rows, parse_record, T_FIELDS, RECORD_SIZE
from run_autonomous_test import BootTracker, PhotoTransport, duration_ms
from analyze_autonomous_test import analyze

class TestAudit(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='SYNTHETIC_TEST_ONLY_');self.path=Path(self.tmp.name)
        self.p=dict(duration_ms=2000,orbit_ms=2000,window_ms=1000,period_ms=1000,image_every_cycles=1,max_retries=1,drain_cycles=1)
        atomic_json(self.path/'manifest.json',dict(run_id='SYNTHETIC_TEST_ONLY',token=123,host_start='2026-01-01T00:00:00+00:00',profile=self.p,start_requested=True))
        self.ledger=Ledger(self.path);self.seq=0;self.epoch=100;self.boot=7
    def tearDown(self):self.tmp.cleanup()
    def rec(self,typ,up,orbit,vals,phase=1):
        data=','.join(map(str,[typ,self.seq,self.boot,up,orbit,phase]+vals)).encode();self.seq+=1;return data
    def add(self,*a,**kw):self.ledger.append(self.rec(*a,**kw))
    def begin(self):
        self.add('R',100,1,[123,2000,2000,1000,1000,1,1,1,1<<27,10000]);self.add('B',100,1,[0]*9);self.add('E',100,1,[21,1,2,1])
    def sample(self,slot):
        v={k:0 for k in T_FIELDS};v.update(telemetry_seq=slot,mode=2,contact=int(slot==0),ntc_mcu_raw=2048,ntc_sd_raw=2048,imu_valid=1,simulated_battery_mv=3700,sd_ready=1)
        self.add('T',100+slot*1000,1,[v[k] for k in T_FIELDS])
    def jpeg(self):
        buf=io.BytesIO();Image.new('RGB',(16,12),(21,42,63)).save(buf,format='JPEG');return buf.getvalue()
    def test_parser_replay_crc_and_sequence(self):
        data=self.rec('R',100,1,[123,2000,2000,1000,1000,1,1,1,0,10000]);r=Replay();head=struct.pack('<IHH',0,len(data),binascii.crc_hqx(data,0xffff));self.assertIsNone(r.feed(0x137,head,0))
        for i in range((len(data)+5)//6):result=r.feed(0x138,struct.pack('<H',i)+data[i*6:i*6+6].ljust(6,b'\0'),0)
        self.assertEqual(result,data)
        r.feed(0x137,head,0)
        self.assertIsNone(r.feed(0x138,struct.pack('<H',1)+b'abcdef',0))
        self.assertIsNone(r.feed(0x138,struct.pack('<H',2)+b'abcdef',0))
        # A fresh META cleanly resumes after the missing fragment.
        r.feed(0x137,head,0)
        self.assertIsNone(r.feed(0x138,struct.pack('<H',0)+data[:6],0))
        self.assertIsNone(r.feed(0x138,struct.pack('<H',0)+data[:6],0))
        r.feed(0x137,struct.pack('<IHH',0,len(data),0),0)
        with self.assertRaises(ValueError):
            for i in range((len(data)+5)//6):r.feed(0x138,struct.pack('<H',i)+data[i*6:i*6+6].ljust(6,b'\0'),0)
        with self.assertRaises(ValueError):parse_record(b'T,1,2')
    def test_resume_and_missing_slots(self):
        self.begin();self.sample(0);self.assertEqual(self.ledger.next_index,4)
        self.ledger=Ledger(self.path);self.assertEqual(len(rows(self.path/'telemetry.csv')),1);self.assertEqual(self.ledger.summary()['telemetry_missing'],1)
        self.sample(1);self.ledger=Ledger(self.path);self.assertEqual(len(rows(self.path/'telemetry.csv')),2);self.assertEqual(self.ledger.summary()['result'],'PARTIAL')
        with (self.path/'journal.csv').open('ab') as f:f.write(b'6,partial')
        self.ledger=Ledger(self.path);self.assertEqual(self.ledger.next_index,5)
    def test_extra_boundary_sample_fails(self):
        self.begin();self.sample(0);self.sample(1);self.sample(2)
        self.add('Z',2100,0,[0]*9,phase=3);self.add('F',2100,0,[0,2000,2000,0,1],phase=3)
        s=self.ledger.checkpoint();self.assertEqual(s['telemetry_extra'],1);self.assertEqual(s['result'],'FAIL')
    def test_boot_detection_and_persistence(self):
        self.begin();b=BootTracker(self.ledger);b.observe(7,500);b.persist();self.ledger=Ledger(self.path);b=BootTracker(self.ledger);self.assertTrue(b.observe(9,100));self.assertEqual(self.ledger.summary()['restarts'],2);self.assertEqual(self.ledger.summary()['result'],'FAIL')
    def test_success_and_analysis(self):
        self.begin();self.sample(0);self.sample(1);data=self.jpeg();crc=binascii.crc32(data)&0xffffffff
        self.add('E',1100,1,[5,1,2,0]);self.add('C',1100,1,[1,1,1,0]);self.add('C',1110,1,[1,8,len(data),0]);self.add('C',1110,1,[1,15,crc,(16<<16)|12]);self.add('C',1111,1,[1,9,1,0]);self.add('C',1120,1,[1,18,crc,2]);self.add('C',1130,1,[1,12,1,0]);self.add('E',2100,1,[22,1,2,0]);self.add('X',2110,2,[1,1,1,len(data)],2);self.add('X',2120,2,[1,4,1,(len(data)+5)//6],2);self.add('Z',2130,0,[0]*9,3);self.add('F',2130,0,[0,2000,2030,0,1],3)
        (self.path/'photos').mkdir();photo=self.path/'photos/P000001.jpg';photo.write_bytes(data);self.ledger.record_receipt(1,photo);s=self.ledger.checkpoint();self.assertEqual(s['result'],'PASS',s);self.assertEqual(s['images_valid'],1)
        out,s=analyze(self.ledger);self.assertTrue((out/'01_temperatures.svg').exists());self.assertEqual(rows(out/'missing_tasks.csv'),[])
        photo.write_bytes(b'changed');self.ledger=Ledger(self.path);self.assertEqual(self.ledger.summary()['result'],'FAIL')
    def test_photo_resume_and_end_ack(self):
        data=self.jpeg();crc=binascii.crc32(data)&0xffffffff;acks=[];send=lambda *a:acks.append(a)
        def meta(t):t.feed(0x44c,struct.pack('<BBHI',1,1,1,crc));t.feed(0x448,struct.pack('<BBHI',1,1,1,len(data)))
        t=PhotoTransport(self.ledger,send);meta(t)
        for i in range(2):t.feed(0x449,struct.pack('<H',i)+data[i*6:i*6+6])
        t=PhotoTransport(self.ledger,send);meta(t);self.assertEqual(acks[-1],(0,2,1))
        for i in range(2,(len(data)+5)//6):t.feed(0x449,struct.pack('<H',i)+data[i*6:i*6+6].ljust(6,b'\0'))
        t.feed(0x44b,struct.pack('<BBHI',1,1,1,len(data)));self.assertEqual(acks[-1],(3,(len(data)+5)//6,1));self.assertEqual((self.path/'photos/P000001.jpg').read_bytes(),data)
    def test_bad_crc_no_end_ack(self):
        data=self.jpeg();acks=[];t=PhotoTransport(self.ledger,lambda *a:acks.append(a));t.feed(0x44c,struct.pack('<BBHI',1,1,2,0));t.feed(0x448,struct.pack('<BBHI',1,1,2,len(data)))
        for i in range((len(data)+5)//6):t.feed(0x449,struct.pack('<H',i)+data[i*6:i*6+6].ljust(6,b'\0'))
        t.feed(0x44b,struct.pack('<BBHI',1,1,2,len(data)));self.assertFalse(any(x[0]==3 for x in acks));self.assertEqual(self.ledger.summary()['result'],'FAIL')
    def test_receipt_not_assigned_to_failed_reused_photo_id(self):
        data=self.jpeg();crc=binascii.crc32(data)&0xffffffff
        self.ledger.images[1].update(photo_id=1,jpeg_bytes=len(data),crc32_obc=f'{crc:08x}',width=16,height=12,status='FAILED',error='UART failed')
        (self.path/'photos').mkdir();photo=self.path/'photos/P000001.jpg';photo.write_bytes(data);self.ledger.record_receipt(1,photo)
        row=self.ledger.image_rows()[0]
        self.assertEqual(row['status'],'FAILED');self.assertNotIn('host_received_at',row)
    def test_sd_recovery_dedup_and_crc(self):
        rec=self.rec('R',100,1,[123,2000,2000,1000,1000,1,1,1,0,10000]);self.ledger.append(rec);rec2=self.rec('B',100,1,[0]*9)
        def block(data):
            p=data.ljust(RECORD_SIZE-4,b'\0');return p+struct.pack('<I',binascii.crc32(p)&0xffffffff)
        sd=self.path/'0000007B.JRN';sd.write_bytes(block(rec)+block(rec2));self.ledger.import_sd(sd);self.assertEqual(self.ledger.next_index,2);self.ledger.import_sd(sd);self.assertEqual(self.ledger.next_index,2)
        sd.write_bytes(block(rec)+block(rec2)[:-1]+b'\xff');self.ledger.import_sd(sd);self.assertEqual(self.ledger.summary()['result'],'FAIL')
    def test_duration_parser(self):self.assertEqual(duration_ms('6h'),21600000);self.assertEqual(duration_ms('0.5s'),500)
if __name__=='__main__':unittest.main()
