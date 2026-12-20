"""Run the four-node collector and local dashboard."""
import argparse,json,os,random,secrets,socket,struct,threading,time,webbrowser
from collections import defaultdict
from pathlib import Path
import mouseradar as m, profiles, lab, wire

def init(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS radio_status(zone TEXT,source TEXT,stamp REAL,sender TEXT,frames INTEGER,
            channel_state TEXT,PRIMARY KEY(zone,source));
        CREATE TABLE IF NOT EXISTS timed_label(zone TEXT,sender TEXT,source TEXT,name TEXT,starts REAL,ends REAL,
            PRIMARY KEY(zone,sender,source));
    """)

class Collector:
    def __init__(self,db,cfg,practice=False,seconds=60):
        init(db)
        self.db=db
        self.rx=wire.Receiver(cfg)
        self.source='demo' if practice else 'live'
        self.seconds=seconds
        self.buf=defaultdict(list)
        self.links={}
        self.run=m.utc(time.time())
        self.zones=list(wire.NAMES)
        if cfg['peers']:
            self.zones+=[a+'-to-'+b for i,a in enumerate(wire.NAMES) for b in wire.NAMES[i+1:]]
        db.execute('DELETE FROM radio_status WHERE source=?',(self.source,))
        db.execute('DELETE FROM timed_label WHERE source=?',(self.source,))
        db.commit()

    def receive(self,data):
        reply,record=self.rx.accept(data)
        if record:
            zone,frame=record
            if len(self.buf[zone])<100:self.buf[zone].append(frame)
        return reply

    def tick(self,now):
        db=self.db
        db.execute('BEGIN IMMEDIATE')
        for i,zone in enumerate(self.zones):
            frames=self.buf.pop(zone,[])
            sender,det,last=self.links.get(zone,('',None,0))
            if frames:
                newest=frames[-1][0]
                frames=[f for f in frames if f[0]==newest]
                if newest!=sender or now-last>3:
                    det=m.Detector(self.seconds)
                    sender=newest
            result=m.features(frames)
            state='No signal' if not frames else 'Too few frames'
            if result:
                self.links[zone]=(sender,det,now)
                f,_=result
                limit=det.threshold()
                event=det.step(f[0],now)
                scope=(zone,sender,self.source)
                state=(f'Calibrating {len(det.base)}/{det.seconds}' if limit is None
                       else 'Motion' if det.active else 'Quiet')
                version,model=profiles.active(db,scope)
                guess,match=profiles.predict(model,f) if limit is not None else ('unknown',0)
                label=db.execute('SELECT name FROM timed_label WHERE zone=? AND sender=? AND source=? AND starts<=? AND ends>=?',
                                 (*scope,now-1,now)).fetchone()
                tag=label[0] if label and limit is not None else 'unknown'
                stamp=now+i*.001
                while db.execute('SELECT 1 FROM windows WHERE stamp=?',(stamp,)).fetchone():stamp+=.001
                db.execute('INSERT INTO windows VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                    (stamp,self.run,zone,self.source,len(frames),f[0],limit,int(event),tag,json.dumps(f),guess,sender))
                if version:db.execute('INSERT INTO guesses VALUES(?,?,?)',(stamp,version,match))
            db.execute('INSERT OR REPLACE INTO radio_status VALUES(?,?,?,?,?,?)',
                       (zone,self.source,now,sender,len(frames),state))
        db.commit()

def run(sock,collector,stop,seconds=None):
    end=time.monotonic()+1
    count=0
    while not stop.is_set():
        wait=end-time.monotonic()
        if wait<=0:
            collector.tick(time.time())
            count+=1
            if seconds and count>=seconds:return
            end+=1
            if end<time.monotonic():end=time.monotonic()+1
            continue
        sock.settimeout(min(wait,.25))
        try:
            raw,addr=sock.recvfrom(256)
            reply=collector.receive(raw)
            if reply:sock.sendto(reply,addr)
        except (TimeoutError,ConnectionResetError,ConnectionRefusedError):pass

def simulation(address,cfg,stop):
    with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sock:
        sock.settimeout(.5)
        keys=list(map(bytes.fromhex,cfg['keys']))
        boots=[secrets.token_bytes(8) for _ in keys]
        tokens=[wire.ZERO]*4
        rng=random.Random(31)
        t=0
        while not stop.is_set():
            for node,key in enumerate(keys):
                if t<2 or t%60==0:
                    sock.sendto(wire.packet(key,node,boots[node],tokens[node],t*8),address)
                    try:
                        ack=sock.recv(128)
                        if len(ack)==52 and ack[4:12]==boots[node] and wire.sign(ack[:20],key)==ack:
                            tokens[node]=ack[12:20]
                    except TimeoutError:pass
                for stream in range(node+1 if cfg['peers'] else 1):
                    mac=bytes.fromhex(cfg['prefix'])+bytes([stream]) if stream else bytes.fromhex('02aa00000001')
                    moving=t>120 and 8<((t//20+node*3+stream*4)%24)<11
                    iq=bytes(rng.randint(4,49) if moving else rng.randint(23,25) for _ in range(128))
                    sock.sendto(wire.packet(key,node,boots[node],tokens[node],t*8+stream+1,
                                            stream,6,-42,mac,iq),address)
            t+=1
            stop.wait(.048)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    mode=p.add_mutually_exclusive_group(required=True)
    mode.add_argument('--practice',action='store_true')
    mode.add_argument('--config',type=Path)
    p.add_argument('--data',type=Path,default=Path.home()/'MouseRadarData')
    p.add_argument('--port',type=int,default=8770)
    p.add_argument('--seconds',type=int)
    p.add_argument('--no-browser',action='store_true')
    a=p.parse_args()
    if os.name!='nt':os.umask(0o077)
    root=a.data/'wireless-practice' if a.practice else a.data
    cfg=wire.make_config('192.168.1.2',True) if a.practice else wire.read_config(a.config)
    stop=threading.Event()
    with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sock,lab.server(root,a.practice,a.port) as web:
        sock.bind(('127.0.0.1',0) if a.practice else (cfg['server'],48740))
        db=m.db_open(root)
        collector=Collector(db,cfg,a.practice,5 if a.practice else 60)
        if a.practice:
            threading.Thread(target=simulation,args=(sock.getsockname(),cfg,stop),daemon=True).start()
        threading.Thread(target=web.serve_forever,daemon=True).start()
        url=f'http://127.0.0.1:{web.server_port}/?page=radio'
        print(url,' | Ctrl+C to stop',flush=True)
        try:
            if not a.no_browser:webbrowser.open(url)
            run(sock,collector,stop,a.seconds)
        except KeyboardInterrupt:pass
        finally:
            stop.set()
            web.shutdown()
            db.close()
if __name__=='__main__':main()


