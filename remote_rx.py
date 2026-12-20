"""Optional receiver over an existing trusted SSH connection to a Linux Pi."""
import shlex,re,subprocess

def command(address,baud):
    host,sep,device=address.removeprefix('ssh:').partition(':')
    if not sep or not re.fullmatch(r'(?:[a-zA-Z0-9_][\w.-]*@)?[a-zA-Z0-9][\w.-]*',host):
        raise ValueError('Expected ssh:user@host:/dev/ttyUSB0')
    if not re.fullmatch(r'/dev/tty(?:USB|ACM)[0-9]+',device):
        raise ValueError('Choose a USB serial port such as /dev/ttyUSB0')
    code=f"""import serial,sys
with serial.Serial({device!r},{int(baud)},timeout=1) as rx:
 while True:
  line=rx.read_until(b'\\n',8192)
  if line:
   sys.stdout.buffer.write(line)
   sys.stdout.buffer.flush()
"""
    return ['ssh','-T','-o','BatchMode=yes','-o','ConnectTimeout=6','-o','ServerAliveInterval=5',
            '-o','ServerAliveCountMax=2',host,
            "python3 -u -c "+shlex.quote(code)]

class Stream:
    def __init__(self,port,baud):
        self.cmd=command(port,baud)
    def __enter__(self):
        self.proc=subprocess.Popen(self.cmd,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE)
        return self
    def read_until(self,sep,size):
        line=self.proc.stdout.readline(size)
        if not line: raise OSError('SSH receiver disconnected')
        return line
    def __exit__(self,*args):
        self.proc.terminate()
        self.proc.stdout.close()
        self.proc.wait()

