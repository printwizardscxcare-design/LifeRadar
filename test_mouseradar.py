import tempfile,unittest,sys,types,gzip,time,io,contextlib
from unittest.mock import patch
from pathlib import Path
import mouseradar as m

def line(amp=1):
    data=[amp,amp]*64
    return 'CSI_DATA,7,1a:00:00:00:00:00,-44,'+'0,'*18+'128,1,"'+str(data)+'"\n'

class TestRadar(unittest.TestCase):
    def test_gain(self):
        self.assertEqual(m.parse(line(3)),m.parse(line(8)))
        self.assertEqual(len(m.parse(line())[2]),62)
    def test_bad(self):
        for row in ('',line(0),line()[:-10],line().replace('128,','64,'),'CSI_DATA,0','boot'):
            self.assertIsNone(m.parse(row))
    def test_sparse(self):
        self.assertIsNone(m.features([m.parse(line())]*9))
    def test_events(self):
        d=m.Detector(5)
        hits=[i for i in range(32) if d.step(m.features(list(m.simulate(i)))[0][0],i)]
        self.assertEqual(hits,[8,24])
    def test_serial_and_loss(self):
        class Fake:
            def __init__(self,*a,**kw):
                self.start=time.monotonic()
            def __enter__(self): return self
            def __exit__(self,*a): pass
            def read_until(self,*a):
                time.sleep(.02)
                return line().encode() if time.monotonic()-self.start<.85 else b''
        with tempfile.TemporaryDirectory() as tmp,patch.dict(sys.modules,serial=types.SimpleNamespace(Serial=Fake,SerialException=OSError)):
            args=['app','--port','TEST','--data',tmp,'--seconds','4','--raw','--plain']
            with patch.object(sys,'argv',args),contextlib.redirect_stdout(io.StringIO()):
                m.main()
            db=m.db_open(Path(tmp))
            self.assertEqual(db.execute("select count(*),sum(event) from windows where source='live'").fetchone(),(1,0))
            db.close()
            with gzip.open(next(Path(tmp).glob('*.gz'))) as f:
                self.assertIn(b'CSI_DATA,',f.readline())
    def test_camera(self):
        import queue,threading
        stop=threading.Event()
        class Cam:
            def isOpened(self):return True
            def read(self):
                stop.set()
                return True,None
            def release(self):pass
        api=types.SimpleNamespace(setLogLevel=lambda n:None,VideoCapture=lambda *a:Cam(),
            CAP_FFMPEG=0,CAP_PROP_OPEN_TIMEOUT_MSEC=0,CAP_PROP_READ_TIMEOUT_MSEC=0,
            imencode=lambda *a:(True,types.SimpleNamespace(tobytes=lambda:b'image')),IMWRITE_JPEG_QUALITY=1)
        with tempfile.TemporaryDirectory() as tmp,patch.dict(sys.modules,cv2=api):
            q=queue.Queue()
            t=time.time()
            q.put(t)
            m.camera_worker('mock',Path(tmp),q,stop,{'missed':0})
            self.assertEqual((Path(tmp)/f'{t:.3f}.jpg').read_bytes(),b'image')
if __name__=='__main__':
    unittest.main()
