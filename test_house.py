import unittest,tempfile,subprocess,sqlite3,shlex,sys
from pathlib import Path
import house,house_view,mouseradar,remote_rx,profiles
class Floors(unittest.TestCase):
    def test_channel(self):
        line='CSI_DATA,7,1a:00:00:00:00:00,-44,'+'0,'*12+'6,0,0,0'
        self.assertTrue(mouseradar.on_channel(line,6))
        self.assertFalse(mouseradar.on_channel(line,11))
    def test_ports(self):
        with self.assertRaises(ValueError):house.commands('.',False,('COM5','COM5'))
        a,b=house.commands('.',False,('COM5','COM7'))
        self.assertEqual((a[-1],b[-1]),('6','11'))
    def test_remote(self):
        cmd=remote_rx.command('ssh:pi@skippy-helper:/dev/ttyUSB0',921600)
        self.assertEqual(cmd[-2],'pi@skippy-helper')
        compile(shlex.split(cmd[-1])[-1],'remote','exec')
        for bad in ['ssh:-foo:/dev/ttyUSB0','ssh:pi@host:/dev/ttyUSB0;echo','ssh:host:/etc/passwd']:
            with self.assertRaises(ValueError):remote_rx.command(bad,921600)
    def test_simultaneous(self):
        with tempfile.TemporaryDirectory() as root:
            db=mouseradar.db_open(Path(root))
            children=[subprocess.Popen(c,stdout=subprocess.DEVNULL) for c in house.commands(root,True,(None,None),11)]
            for child in children:self.assertEqual(child.wait(timeout=30),0)
            for z in house.ZONES:
                state,last,n,events=house_view.summary(db,z,'demo',__import__('time').time())
                self.assertEqual((n,events),(6,1))
                self.assertEqual(house_view.summary(db,z,'demo',last[0]+10)[0],'No recent signal')
                self.assertEqual(house_view.summary(db,z,'live',last[0])[0],'Waiting for data')
            db.close()

