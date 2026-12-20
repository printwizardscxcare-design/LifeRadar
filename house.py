"""One local recorder per floor, sharing the same SQLite database."""
import argparse, os, subprocess, sys, threading, time, webbrowser
from pathlib import Path
import lab

ZONES=('Main-Floor','Basement')

def commands(root,practice,ports,seconds=None):
    if not practice:
        if not all(ports) or len({os.path.normcase(os.path.realpath(x)) for x in ports})!=2:
            raise ValueError('Choose two different receiver ports.')
    result=[]
    for zone,port,channel in zip(ZONES,ports,(6,11)):
        if not practice and port.startswith('ssh:'):
            import remote_rx
            remote_rx.command(port,921600)
        cmd=[sys.executable,str(Path(__file__).with_name('mouseradar.py')),
             '--plain','--zone',zone,'--data',str(root)]
        cmd+=['--demo'] if practice else ['--port',port,'--channel',str(channel)]
        if seconds: cmd+=['--seconds',str(seconds)]
        result.append(cmd)
    return result

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--practice',action='store_true')
    ap.add_argument('--main')
    ap.add_argument('--basement')
    ap.add_argument('--data',type=Path,default=Path.home()/'MouseRadarData')
    ap.add_argument('--no-browser',action='store_true')
    ap.add_argument('--port',type=int,default=8768)
    a=ap.parse_args()
    if os.name!='nt': os.umask(0o077)
    if not a.practice:
        try: from serial.tools.list_ports import comports
        except ImportError: ap.error('Install pyserial first. See README.md.')
        ports=comports()
        print('Available receiver ports')
        for port in ports: print(port.device,port.description)
        if not a.main: a.main=input('Main floor RX port: ').strip()
        if not a.basement: a.basement=input('Basement RX port: ').strip()
    root=a.data/'house-practice' if a.practice else a.data
    try: cmds=commands(root,a.practice,(a.main,a.basement))
    except ValueError as exc: ap.error(str(exc))
    workers=[]
    with lab.server(root,a.practice,a.port) as server:
        url=f'http://127.0.0.1:{server.server_port}/?page=house'
        print(url,' | Ctrl+C stops both recorders',flush=True)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        try:
            for cmd in cmds:
                workers.append(subprocess.Popen(cmd))
                time.sleep(.35)
            if not a.no_browser: webbrowser.open(url)
            while True:
                for zone,worker in zip(ZONES,workers):
                    if worker.poll() is not None:
                        raise SystemExit(zone+' recorder exited. Check the log above.')
                time.sleep(1)
        except KeyboardInterrupt: pass
        finally:
            server.shutdown()
            for worker in workers:
                if worker.poll() is None: worker.terminate()
                worker.wait()
if __name__=='__main__': main()

