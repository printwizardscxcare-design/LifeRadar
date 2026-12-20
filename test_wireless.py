import sqlite3,tempfile,unittest,socket,threading,time
from pathlib import Path
import wire,wireless,provision,lab,radio_view,mouseradar

class WirelessTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.cfg=wire.make_config('192.168.0.12',True)
        self.db=mouseradar.db_open(self.root)
        self.addCleanup(self.db.close)
        self.c=wireless.Collector(self.db,self.cfg,True,3)
        self.key=bytes.fromhex(self.cfg['keys'][0])
        self.boot=b'boot0001'
        self.cookie=self.connect(self.boot)

    def connect(self,boot):
        reply=self.c.receive(wire.packet(self.key,0,boot,wire.ZERO,1))
        nonce=reply[12:20]
        self.c.receive(wire.packet(self.key,0,boot,nonce,2))
        return nonce

    def sample(self,i):
        return wire.packet(self.key,0,self.boot,self.cookie,i,0,6,-50,b'abcdef',bytes([2]*128))

    def test_auth(self):
        raw=self.sample(4)
        for bad in (raw[:-1],raw+b'X',raw[:80]+bytes([raw[80]^1])+raw[81:]):
            self.c.receive(bad)
        self.assertFalse(self.c.buf)
        self.c.receive(raw)
        self.c.receive(raw)
        self.c.receive(self.sample(3))
        self.assertEqual(len(self.c.buf['Main-A']),1)

    def test_reboot(self):
        old=self.sample(200)
        self.boot=b'boot0002'
        self.cookie=self.connect(self.boot)
        self.c.receive(old)
        self.assertFalse(self.c.buf)
        self.c.receive(self.sample(3))
        self.assertEqual(len(self.c.buf['Main-A']),1)

    def test_labels(self):
        now=time.time()
        for i in range(4):
            for n in range(15):self.c.receive(self.sample(10+i*15+n))
            self.c.tick(now-3+i)
        desk=lab.Desk(self.db,self.root,True,{'page':'radio'},'test')
        self.assertIn('Main-A',desk.render())
        radio_view.schedule(desk,dict(zone='Main-A',sender='61:62:63:64:65:66-ch6',seconds='10',name='quiet'))
        self.db.commit()
        for n in range(15):self.c.receive(self.sample(101+n))
        self.c.tick(now+2)
        self.assertEqual(self.db.execute("SELECT count(*) FROM windows WHERE label='quiet'").fetchone()[0],1)

    def test_ten_streams(self):
        with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as s:
            s.bind(('127.0.0.1',0))
            stop=threading.Event()
            t=threading.Thread(target=wireless.simulation,args=(s.getsockname(),self.cfg,stop),daemon=True)
            t.start()
            try:wireless.run(s,self.c,stop,2)
            finally:stop.set();t.join(2)
        self.assertEqual(self.db.execute('SELECT count(distinct zone) FROM windows').fetchone()[0],10)
        self.assertEqual(self.db.execute("SELECT count(*) FROM windows WHERE source='live'").fetchone()[0],0)

    def test_no_peers(self):
        cfg=dict(self.cfg,peers=False)
        self.assertEqual(len(wireless.Collector(self.db,cfg).zones),4)

    def test_templates(self):
        for i in range(4):
            dest=provision.generate(self.cfg,self.root,i,b'TestNetwork',b'test-only-pass')
            header=(dest/'main/secrets.h').read_text()
            self.assertIn('#define NODE_ID '+str(i),header)
            self.assertTrue((dest/'main/node.c').is_file())
        with self.assertRaises(ValueError):wire.make_config('8.8.8.8')

