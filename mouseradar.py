"""LifeRadar | motion logger for a dedicated ESP-CSI pair."""
import profiles
import argparse, collections, contextlib, csv, datetime, getpass, ipaddress, json
import math, os, pathlib, queue, random, sqlite3, statistics as stats
import sys, threading, time, urllib.parse

Path = pathlib.Path
LABELS = ['unknown','quiet','hamster','wheel','human','fan','mouse','other','resting','digging']
MIN_FRAMES = 10

def parse(line):
    """Classic ESP32 I/Q CSV. Skip potentially invalid initial four bytes."""
    try:
        row=next(csv.reader([line.strip()]))
        if len(row)<8 or row[0]!='CSI_DATA':
            return
        data=json.loads(row[-1])
        if not isinstance(data,list) or len(data)!=int(row[-3]) or len(data)<32 or len(data)%2:
            return
        if any(type(v) is not int or abs(v)>32768 for v in data):
            return
        amp=[math.hypot(a,b) for a,b in zip(data[4:128:2],data[5:128:2])]
        scale=math.fsum(amp)/len(amp)
        if len(row[2])!=17 or any(c not in '0123456789abcdefABCDEF:' for c in row[2]):
            return
        if scale>0 and -128<=int(row[3])<=0:
            return row[2],int(row[3]),[x/scale for x in amp]
    except (ValueError,TypeError,IndexError,csv.Error,RecursionError):
        return

def features(frames):
    if len(frames)<MIN_FRAMES:
        return
    rss=[r for _,r,_ in frames]
    bins=list(zip(*(a for _,_,a in frames)))
    sd=[stats.pstdev(col)*100 for col in bins]
    delta=[sum(abs(a-b) for a,b in zip(col,col[1:]))*100/(len(col)-1) for col in bins]
    return [stats.median(sd),stats.mean(sd),max(sd),stats.median(delta),
            stats.pstdev(rss),stats.mean(rss)],sd

class Detector:
    def __init__(self,seconds,sensitivity=6):
        self.seconds,self.k=seconds,sensitivity
        self.base=[]
        self.last=-100
        self.active=False

    def threshold(self):
        if len(self.base)<self.seconds:
            return None
        med=stats.median(self.base)
        mad=stats.median(abs(x-med) for x in self.base)
        return med+self.k*max(.05,1.4826*mad)

    def step(self,value,now):
        limit=self.threshold()
        if limit is None:
            self.base.append(value)
            return False
        self.active=value>limit
        event=self.active and now-self.last>4
        if self.active:
            self.last=now
        return event

def simulate(i):
    rng=random.Random(i)
    moving=i%16 in (8,9,10)
    for j in range(40):
        wave=math.sin(j*.3)
        yield 'simulation',-42+rng.randint(-1,1),[
            1+rng.gauss(0,.012)+(.19*wave*math.cos(k*.4) if moving else 0)
            for k in range(62)]

def on_channel(line,channel):
    if channel is None: return True
    fields=line.split(',',17)
    return len(fields)>17 and fields[16]==str(channel)

def reader(port,baud,out,stop,status,rawfile,channel):
    import serial
    while not stop.is_set():
        try:
            from remote_rx import Stream
            with (Stream(port,baud) if port.startswith('ssh:') else serial.Serial(port,baud,timeout=.3)) as dev:
                status['link']='Waiting for CSI'
                while not stop.is_set():
                    raw=dev.read_until(b'\n',8192)
                    if not raw:
                        continue
                    line=raw.decode('ascii','ignore')
                    frame=parse(line)
                    if frame and not on_channel(line,channel):
                        status['link']='Wrong channel. Expected '+str(channel)
                        status['drops']+=1
                        continue
                    if not frame:
                        status['bad']+=1
                        continue
                    try:
                        if rawfile:
                            rawfile.write(str(time.time()).encode()+b','+raw)
                        out.put_nowait((time.monotonic(),frame))
                    except queue.Full:
                        status['drops']+=1
        except (OSError,serial.SerialException,ValueError) as exc:
            status['link']='Retrying: '+str(exc)[:40]
            stop.wait(3)

def camera_worker(url,directory,triggers,stop,status):
    import cv2
    cv2.setLogLevel(0)
    ring=collections.deque(maxlen=16)
    while not stop.is_set():
        cam=cv2.VideoCapture(url,cv2.CAP_FFMPEG,
            [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC,5000,cv2.CAP_PROP_READ_TIMEOUT_MSEC,4000])
        try:
            last=0
            while cam.isOpened() and not stop.is_set():
                ok,frame=cam.read()
                if not ok:
                    break
                now=time.time()
                if now-last<.24:
                    continue
                last=now
                ok,img=cv2.imencode('.jpg',frame,[cv2.IMWRITE_JPEG_QUALITY,78])
                if not ok:
                    continue
                ring.append((now,img))
                status['camera']='live'
                while not triggers.empty():
                    t=triggers.get()
                    stamp,best=min(ring,key=lambda e:abs(e[0]-t))
                    if abs(stamp-t)<2:
                        (directory/f'{t:.3f}.jpg').write_bytes(best.tobytes())
                    else:
                        status['missed']+=1
        finally:
            cam.release()
        status['camera']='retry'
        ring.clear()
        stop.wait(3)

def db_open(root):
    root.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(root/'motion.sqlite')
    db.execute('''CREATE TABLE IF NOT EXISTS windows(
        stamp REAL PRIMARY KEY, run TEXT, zone TEXT, source TEXT, frames INTEGER,
        score REAL, threshold REAL, event INTEGER, label TEXT, features TEXT,
        prediction TEXT, sender TEXT)''')
    db.execute('CREATE INDEX IF NOT EXISTS by_floor ON windows(zone,source,stamp)')
    profiles.init(db)
    return db

def utc(t):
    return datetime.datetime.fromtimestamp(t,datetime.timezone.utc).isoformat(timespec='milliseconds')

def export(db,path):
    cur=db.execute('SELECT l.*,g.version,g.match FROM labeled l LEFT JOIN guesses g ON l.stamp=g.stamp ORDER BY l.stamp')
    with open(path,'x',newline='',encoding='utf8') as f:
        w=csv.writer(f)
        w.writerow(['utc']+[c[0] for c in cur.description])
        for row in cur:
            w.writerow([utc(row[0]),*row])
    print('Saved',path)

@contextlib.contextmanager
def keyboard(enabled):
    if not enabled:
        yield lambda:''
    elif os.name=='nt':
        import msvcrt,ctypes
        kernel=ctypes.windll.kernel32
        h=kernel.GetStdHandle(-11)
        mode=ctypes.c_ulong()
        kernel.GetConsoleMode(h,ctypes.byref(mode))
        kernel.SetConsoleMode(h,mode.value|4)
        try:
            yield lambda:msvcrt.getwch().lower() if msvcrt.kbhit() else ''
        finally:
            kernel.SetConsoleMode(h,mode.value)
    else:
        import tty,termios,select
        old=termios.tcgetattr(sys.stdin)
        tty.setcbreak(sys.stdin.fileno())
        try:
            yield lambda:sys.stdin.read(1).lower() if select.select([sys.stdin],[],[],0)[0] else ''
        finally:
            termios.tcsetattr(sys.stdin,termios.TCSADRAIN,old)


def bars(vals,scale):
    return ''.join(' .:-=+*#%@'[min(9,int(v/max(.01,scale)*6))] for v in vals)

def render(a,d,status,history,spectrum,events,label,count,n,score,pred,view):
    import shutil
    width=min(70,shutil.get_terminal_size().columns-1)
    t=d.threshold()
    state='NO SIGNAL' if not n else (f'CALIBRATE {len(d.base)}/{d.seconds}' if t is None
          else 'MOTION' if d.active else 'QUIET')
    color= '33' if state!='QUIET' else '32'
    head=('LIVE' if a.port else 'DEMO')+'  '+time.strftime('%H:%M:%S')
    lines=['LIFE RADAR   /   '+head,'-'*width,state+'   '+a.zone,
           f'{n} frames/s   Events {count}   k={d.k}',
           'Score %.2f   Limit %s'%(score, '...' if t is None else f'{t:.2f}')]
    if view=='h':
        lines+=['Recent triggers / local time']+list(events)[-4:]
    elif view=='s':
        lines+=['Subcarrier variation']+[bars(spectrum[i:i+width],t or 5) for i in range(0,len(spectrum),width)]
    elif view=='l':
        lines+=['0 Clear   1 Quiet   2 Hamster','3 Wheel   4 Human   5 Fan','6 Mouse   7 Other   8 Resting','9 Digging']
    else:
        lines+=['Motion history / 1s per mark',bars(list(history)[-width:],t or 5),
                'Model guess: '+pred, status['link']]
    lines += ['Label: '+label+'   Camera: '+status['camera'],
              f"Bad {status['bad']}  Drop {status['drops']}  Miss {status['missed']}",
              'M Monitor  S Spectrum  H History','L Labels P Tag C Reset +/- Level Q Quit']
    print('\033[H\033[J'+'\n'.join('\033['+(color if i==2 else '36' if i==0 else '0')+'m'+s[:width]+'\033[0m'
        for i,s in enumerate(lines)),end='',flush=True)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    mode=p.add_mutually_exclusive_group()
    mode.add_argument('--port',help='Receiver, e.g. /dev/ttyUSB0 or COM5')
    mode.add_argument('--demo',action='store_true',help='Simulate data (default)')
    p.add_argument('--channel',type=int,choices=range(1,12),help='Filter classic ESP32 receiver by primary channel')
    p.add_argument('--baud',type=int,default=921600)
    p.add_argument('--zone',default='bench')
    p.add_argument('--data',type=Path,default=Path.home()/'MouseRadarData')
    p.add_argument('--calibrate',type=int,help='Valid quiet seconds, default 60 live or 5 demo')
    p.add_argument('--level',type=int,choices=range(2,21),default=6)
    p.add_argument('--seconds',type=int,help='Stop after this many seconds')
    p.add_argument('--export',type=Path,help='Write log to new CSV and exit')
    p.add_argument('--camera',help='Local Tapo IPv4 address, prompts for camera account')
    p.add_argument('--learn',action='store_true',help='Enable active profile model (default on live)')
    p.add_argument('--no-model',action='store_true')
    p.add_argument('--profile',help='Name assigned to P key')
    p.add_argument('--raw',action='store_true',help='Save received CSI lines in a gzip file')
    p.add_argument('--bell',action='store_true')
    p.add_argument('--plain',action='store_true',help='Noninteractive output')
    a=p.parse_args()
    if (a.camera or a.learn or a.profile) and not a.port:
        p.error('Camera and learning require --port')
    if a.calibrate is not None and a.calibrate<3:
        p.error('Use at least 3 quiet seconds')
    if not a.zone.replace('-','').replace('_','').isalnum() or a.zone[0] in '-':
        p.error('Start zone with a letter or number. Use letters, digits, - or _')
    if os.name!='nt':
        os.umask(0o077)
    db=db_open(a.data)
    if a.export:
        export(db,a.export)
        db.close()
        return
    a.learn=bool(a.port and not a.no_model)
    source='live' if a.port else 'demo'
    status=dict(camera='off',link='Synthetic signal' if not a.port else 'Connecting',bad=0,drops=0,missed=0)
    stop=threading.Event()
    packets=queue.Queue(600)
    triggers=queue.Queue(6)
    if a.profile and not db.execute('SELECT 1 FROM profiles WHERE name=? COLLATE BINARY',(a.profile,)).fetchone():
        p.error('Create the exact profile in lab.py first')
    if a.camera:
        import cv2
        ip=ipaddress.IPv4Address(a.camera)
        if not any(ip in ipaddress.ip_network(net) for net in ['10.0.0.0/8','172.16.0.0/12','192.168.0.0/16']):
            p.error('Use a private LAN camera address')
        quote=lambda x: urllib.parse.quote(x,safe='')
        user=quote(input('Local camera username: '))
        passwd=quote(getpass.getpass('Local camera password: '))
        folder=a.data/'snapshots'
        folder.mkdir(exist_ok=True)
        url=f'rtsp://{user}:{passwd}@{ip}:554/stream2'
        status['camera']='opening'
        os.environ['OPENCV_FFMPEG_LOGLEVEL']='-8'
        def watch():
            try:
                camera_worker(url,folder,triggers,stop,status)
            except Exception:
                status['camera']='failed'
        threading.Thread(target=watch,daemon=True).start()
    rawfile=None
    if a.port:
        import serial,gzip
        if a.raw:
            rawfile=gzip.open(a.data/f'csi-{time.time_ns()}.csv.gz','xb',compresslevel=1)
        rx=threading.Thread(target=reader,args=(a.port,a.baud,packets,stop,status,rawfile,a.channel),daemon=True)
        rx.start()
    d=Detector(a.calibrate or (60 if a.port else 5),a.level)
    history=collections.deque(maxlen=70)
    events=collections.deque(maxlen=5)
    for ts,val in db.execute('SELECT stamp,score FROM windows WHERE source=? AND zone=? AND event=1 ORDER BY stamp DESC LIMIT 5',(source,a.zone)):
        events.appendleft(time.strftime('%m/%d %H:%M:%S',time.localtime(ts))+f'  {val:.2f}')
    label,view='unknown','m'
    run=utc(time.time())
    interactive=sys.stdin.isatty() and sys.stdout.isatty() and not a.plain
    count=tick=gap=0
    identity=model=None
    frames=[]
    dirty=False
    end=time.monotonic()+1
    try:
        with keyboard(interactive) as key:
            if interactive:
                print('\033[2J\033[HMouseRadar | starting...',flush=True)
            while a.seconds is None or tick<a.seconds:
                k=key()
                if k=='q':
                    break
                if k in ('h','m','s','l'):
                    view=k
                if k and k in '0123456789':
                    label=LABELS[int(k)]
                    dirty=True
                if k=='p' and a.profile:
                    label=a.profile
                    dirty=True
                if k=='c':
                    d=Detector(d.seconds,d.k)
                    label='unknown'
                    history.clear()
                    frames.clear()
                if k in ('+','=','-'):
                    d.k=min(20,max(2,d.k+(-1 if k=='-' else 1)))
                remaining=end-time.monotonic()
                if remaining>0:
                    if a.port:
                        try:
                            arrived,frame=packets.get(timeout=min(.05,remaining))
                            if arrived>=end-1:
                                ident=(frame[0],len(frame[2]))
                                if identity is None:
                                    identity=ident

                                if ident==identity:
                                    frames.append(frame)
                                else:
                                    status['drops']+=1
                        except queue.Empty:
                            pass
                    else:
                        time.sleep(min(.05,remaining))
                    continue
                stamp=time.time()
                if not a.port:
                    frames=list(simulate(tick+(4 if a.zone=='Basement' else 0)))
                tick+=1
                end=time.monotonic()+1
                result=features(frames)
                score,n,pred,spectrum=0,0,'off' if not a.learn else 'need labels',[]
                if result:
                    gap=0
                    f,spectrum=result
                    n=len(frames)
                    if a.port:
                        status['link']='TX '+frames[0][0]+f'  {f[-1]:.0f} dBm'
                    score=f[0]
                    limit=d.threshold()
                    event=d.step(score,time.monotonic())
                    version,match=None,0
                    if a.learn and limit is not None:
                        version,model=profiles.active(db,(a.zone,frames[0][0],source))
                        pred,match=profiles.predict(model,f)
                    tag='unknown' if dirty or limit is None else label
                    db.execute('BEGIN IMMEDIATE')
                    while db.execute('SELECT 1 FROM windows WHERE stamp=?',(stamp,)).fetchone():
                        stamp+=.001
                    db.execute('INSERT INTO windows VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                        (stamp,run,a.zone,source,n,score,limit,int(event),tag,json.dumps(f),pred,frames[0][0]))
                    if version:
                        db.execute('INSERT INTO guesses VALUES(?,?,?)',(stamp,version,match))
                    db.commit()
                    if event:
                        count+=1
                        events.append(time.strftime('%m/%d %H:%M:%S')+f'  {score:.2f}')
                        if a.bell:
                            print('\a',end='',flush=True)
                        if a.camera:
                            if status['camera']=='live' and not triggers.full():
                                triggers.put(stamp)
                            else:
                                status['missed']+=1
                else:
                    gap+=1
                    if status['link'].startswith('TX '):
                        status['link']='Waiting for valid frames'
                    if gap==3:
                        identity=model=None
                        d=Detector(d.seconds,d.k)
                        label='unknown'
                        history.clear()
                history.append(score)
                if interactive:
                    render(a,d,status,history,spectrum,events,label,count,n,score,pred+(f' {match}/100' if n and match else ''),view)
                else:
                    print(utc(stamp),source,n,round(score,3),pred,'events',count,status,flush=True)
                frames=[]
                dirty=False
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        if a.port:
            rx.join(timeout=2)
            if rawfile and not rx.is_alive():
                rawfile.close()
        db.close()
        print('\nLog:',a.data/'motion.sqlite')

if __name__=='__main__':
    try:
        main()
    except ImportError as e:
        sys.exit(f'{e}. See README.md for optional packages.')


