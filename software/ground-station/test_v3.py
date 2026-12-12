"""Run with: python -m unittest test_v3.py (no ESP32 required)."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import server


class FakeSerial:
    def __init__(self):
        self.writes = []

    def write(self, data: bytes):
        self.writes.append(json.loads(data.decode('utf-8').strip()))


class GroundStationTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(server.app)
        server.controller.disconnect()
        self.session_files_before = set(server.SESSIONS.glob('session_*.csv'))
        server.state.start_session("unit")

    def tearDown(self):
        server.controller.disconnect()
        with server.state.lock:
            f = server.state.session_file
            server.state.session_file = None
        if f and f.is_file():
            f.unlink()
        for path in set(server.SESSIONS.glob('session_*.csv')) - self.session_files_before:
            if path.name.startswith(('session_unit_', 'session_demo_')):
                path.unlink(missing_ok=True)

    def test_page_and_api(self):
        self.assertEqual(self.client.get('/').status_code, 200)
        page = self.client.get('/').text
        self.assertIn('Centrum misji', page)
        self.assertIn('Symulacja orbity', page)
        self.assertIn('Kamera i zdjęcia', page)
        self.assertIn('Diagnostyka', page)
        self.assertEqual(self.client.get('/api/snapshot').json()['type'], 'snapshot')
        self.assertEqual(self.client.get('/assets/style.css').status_code, 200)
        self.assertEqual(self.client.get('/assets/app.js').status_code, 200)
        self.assertEqual(self.client.get('/api/photos/../../etc/passwd').status_code, 404)
        self.assertEqual(self.client.get('/api/photos').status_code, 200)

    def test_telemetry_json(self):
        packets = [
            {'type': 'capabilities', 'protocol': 'SilesiaSat1-Mission-v1', 'commands': list(server.COMMAND_NAMES)},
            {'type': 'heartbeat', 'version':1, 'mode':2, 'uptime_s':123, 'flags':0, 'seq':55},
            {'type': 'ntc', 'sensor':'mcu', 'value': 21.02, 'adc':2231, 'seq':7},
            {'type': 'ntc', 'sensor':'sd', 'value': 22.3, 'adc':2177, 'seq':7},
            {'type': 'imu', 'sensor':'acc', 'x':0.01, 'y':0.0, 'z':0.99, 'seq':3},
            {'type': 'imu', 'sensor':'gyro', 'x':0.1, 'y':0.2, 'z':0.3, 'seq':3},
            {'type': 'obc_status', 'mode':2, 'mode_name':'AUTONOMOUS', 'contact':False,
             'sd_ready':False, 'eeprom_ready':True, 'camera_state':0, 'imu_state':1, 'battery_sim_mv':3800},
            {'type': 'mission_event', 'code':3, 'name':'CONTACT_OPEN', 'mode':2, 'value':1},
            {'type': 'relay', 'name':'camera','on':False,'armed':False, 'source':'gpio_commanded'},
            {'type': 'can_diag', 'state':2, 'rx_missed':0, 'rx_overrun':0,'bus_errors':0,'tx_failed':0},
            {'type': 'eeprom_record', 'slot':9, 'valid':True,'event':2, 'seq':10,
             'boot_count':1, 'uptime_ms':2000, 'payload_hex':'0000000000000000'},
        ]
        for packet in packets:
            server.state.ingest_line(json.dumps(packet))
        s = self.client.get('/api/snapshot').json()
        self.assertEqual(s['mission']['mode_name'], 'AUTONOMOUS')
        self.assertFalse(s['mission']['contact'])
        self.assertEqual(s['temperatures']['mcu']['value'],21.02)
        self.assertEqual(s['imu']['acc']['z'],0.99)
        self.assertEqual(s['eeprom'][0]['slot'],9)
        self.assertEqual(s['protocol'],'SilesiaSat1-Mission-v1')
        self.assertEqual(self.client.get('/api/eeprom.csv').status_code, 200)
        self.assertEqual(self.client.get('/api/export.csv').status_code, 200)

    def test_command_serial_and_response(self):
        fake = FakeSerial()
        server.controller.mode = 'serial'
        server.controller.device = fake
        server.state.capabilities = set(server.COMMAND_NAMES)
        server.state.set_link('serial', True, '/dev/cu.test')
        result = self.client.post('/api/command',json={'name':'set_mode','mode':'AUTONOMOUS'})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()['status'],'sent_not_confirmed')
        cmd = fake.writes[-1]
        self.assertEqual(cmd['name'],'set_mode')
        self.assertEqual(cmd['mode'],'AUTONOMOUS')
        self.assertRegex(cmd['id'],r'^gs-[a-f0-9]{12}$')
        server.state.ingest_line(json.dumps({'type':'response','id':cmd['id'],'op':'set_mode',
                                            'status':'ok','message':'ok'}))
        self.assertEqual(server.state.responses[-1]['id'],cmd['id'])
        self.assertEqual(self.client.post('/api/command',json={'name':'set_battery_mv','value':100}).status_code,409)
        self.assertEqual(self.client.post('/api/command',json={'name':'get_photo','value':65536}).status_code,409)
        self.assertEqual(self.client.post('/api/command',json={'name':'set_blackout','value':2}).status_code,409)

    def test_photo_assembly(self):
        jpeg = bytes.fromhex('FFD8AABBCCDDEEFF0011FFD9')
        with tempfile.TemporaryDirectory() as t, patch.object(server, 'PHOTOS', Path(t)):
            server.state.photo = server.PhotoReceiver()
            pid = 42
            server.state.ingest({'type':'photo_meta','photo_id':pid,'size':len(jpeg),'next_seq':0})
            for i in range(0,len(jpeg),6):
                server.state.ingest({'type':'photo_chunk','photo_id':pid,'seq':i//6,'offset':i,
                                     'hex':jpeg[i:i+6].hex().upper()})
            self.assertEqual(server.state.photo.progress()['received'],len(jpeg))
            server.state.ingest({'type':'photo_end','photo_id':pid,'size':len(jpeg),'chunks':2})
            filename = server.state.photo.last_file
            self.assertIsNotNone(filename)
            self.assertEqual((Path(t)/filename).read_bytes(),jpeg)
            self.assertEqual(self.client.get('/api/photos/'+filename).content,jpeg)
            self.assertFalse(server.state.photo.progress()['active'])
            server.state.ingest({'type':'photo_meta','photo_id':pid,'size':len(jpeg),'next_seq':0})
            for i in range(0,len(jpeg),6):
                server.state.ingest({'type':'photo_chunk','photo_id':pid,'seq':i//6,'offset':i,
                                     'hex':jpeg[i:i+6].hex().upper()})
            server.state.ingest({'type':'photo_end','photo_id':pid,'size':len(jpeg),'chunks':2})
            self.assertEqual(len(list(Path(t).glob(f'photo_{pid}_*.jpg'))), 1)
            self.assertTrue(server.state.photo.last_stats['duplicate_delivery'])
            server.state.photo = server.PhotoReceiver()
            server.state.ingest({'type':'photo_meta','photo_id':43,'size':len(jpeg),'next_seq':3})
            self.assertFalse(server.state.photo.progress()['active'])
            self.assertIsNotNone(server.state.photo.error)

    def test_firmware_orbit_and_camera_diagnostics(self):
        server.state.set_link('serial', True, '/dev/cu.test')
        with patch.object(server.time, 'time', return_value=1000.0):
            server.state.ingest({'type':'heartbeat', 'version':1, 'mode':2, 'uptime_s':100,
                                 'flags':0, 'seq':1})
            server.state.ingest({'type':'mission_time', 'orbit_number':1, 'orbit_second':0,
                                 'contact':True, 'auto_photo_enabled':True,
                                 'forced_blackout':False, 'pending_photos':0})
            server.state.ingest({'type':'camera_diag', 'stage_code':4, 'stage':'BOOT_WAIT',
                                 'result':0, 'reason_code':0, 'reason':'NONE', 'detail':2000})
        with patch.object(server.time, 'time', return_value=1005.0):
            snap = server.state.snapshot()
        self.assertEqual(snap['firmware_config']['orbit_ms'], 90000)
        self.assertEqual(snap['firmware_config']['photo_at_ms'], 45000)
        self.assertTrue(snap['orbit']['available'])
        self.assertEqual(snap['orbit']['elapsed_ms'], 5000)
        self.assertEqual(snap['orbit']['contact_remaining_ms'], 15000)
        self.assertEqual(snap['camera']['stage_code'], 4)
        self.assertEqual(snap['camera_history'][-1]['stage'], 'BOOT_WAIT')
        self.assertTrue(any(g['key'] == 'raw_can' for g in snap['protocol_gaps']))

    def test_three_orbits_continue_through_blackout_and_resync(self):
        server.state.set_link('serial', True, '/dev/cu.test')
        with patch.object(server.time, 'time', return_value=2000.0):
            server.state.ingest({'type':'heartbeat', 'version':1, 'mode':2, 'uptime_s':500,
                                 'flags':0, 'seq':1})
            server.state.ingest({'type':'mission_time', 'orbit_number':1, 'orbit_second':0,
                                 'contact':True, 'auto_photo_enabled':True,
                                 'forced_blackout':False, 'pending_photos':0})
        checkpoints = [(0, 1, 0, 'live'), (20, 1, 20, 'simulated_blackout'),
                       (45, 1, 45, 'simulated_blackout'), (90, 2, 0, 'stale_telemetry'),
                       (135, 2, 45, 'simulated_blackout'), (180, 3, 0, 'stale_telemetry'),
                       (225, 3, 45, 'simulated_blackout'), (269, 3, 89, 'simulated_blackout')]
        for delta, orbit, second, link_state in checkpoints:
            with patch.object(server.time, 'time', return_value=2000.0 + delta):
                snap = server.state.snapshot()
            self.assertEqual((snap['orbit']['orbit_number'], snap['orbit']['orbit_second']), (orbit, second))
            self.assertEqual(snap['orbit']['link_state'], link_state)
        with patch.object(server.time, 'time', return_value=2090.0):
            server.state.ingest({'type':'mission_time', 'orbit_number':2, 'orbit_second':1,
                                 'contact':True, 'auto_photo_enabled':True,
                                 'forced_blackout':False, 'pending_photos':1})
            server.state.ingest({'type':'photo_status', 'status':3, 'orbit_number':1, 'photo_id':17})
            synced = server.state.snapshot()
        self.assertEqual(synced['orbit']['orbit_second'], 1)
        self.assertEqual(synced['orbit']['source'], 'obc_mission_time')
        self.assertEqual(synced['operations'][-1]['status'], 'pending_transmission')
        self.assertTrue(synced['operations'][-1]['confirmed_by_obc'])

    def test_demo_and_websocket(self):
        self.assertEqual(self.client.post('/api/connect',json={'mode':'demo'}).status_code,200)
        self.assertTrue(server.state.link['connected'])
        self.assertEqual(self.client.post('/api/command',json={'name':'set_mode','mode':'SAFE'}).status_code,200)
        self.assertEqual(server.state.mission['mode_name'],'SAFE')
        with self.client.websocket_connect('/ws') as socket:
            msg = socket.receive_json()
            self.assertEqual(msg['type'],'snapshot')
        self.assertEqual(self.client.post('/api/disconnect').status_code,200)
        self.assertFalse(server.state.link['connected'])


if __name__ == '__main__':
    unittest.main()
