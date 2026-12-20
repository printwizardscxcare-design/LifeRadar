"""LifeRadar local review desk. Uses only the Python standard library."""
import argparse,csv,io,json,os,secrets,sqlite3,webbrowser
from html import escape
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlencode,urlsplit,parse_qsl
import profiles as p, history as h
from mouseradar import db_open

def e(value):
    return escape(str(value),quote=True)
def stamp(t):
    return h.date(t).strftime('%b %d %Y, %H:%M:%S') if t is not None else '—'
def dur(n):
    if n is None: return '—'
    if n<60: return f'{n:g}s'
    if n<3600: return f'{int(n//60)}m {int(n%60)}s'
    return f'{int(n//3600)}h {int(n%3600//60)}m'
def options(items,current=''):
    return ''.join(f'<option {"selected" if x==current else ""}>{e(x)}</option>' for x in items)
def cards(items):
    return '<section class="cards">'+''.join(f'<article><small>{e(k)}</small><b>{e(v)}</b></article>' for k,v in items)+'</section>'

class Desk:
    def __init__(self,db,root,demo,q,token):
        self.db,self.root,self.token=db,root,token
        self.source='demo' if demo else 'live'
        self.scopes=db.execute("SELECT DISTINCT zone,sender,source FROM windows WHERE source=? ORDER BY zone,sender",(self.source,)).fetchall()
        self.scope=next((s for s in self.scopes if s[:2]==(q.get('zone'),q.get('sender'))),self.scopes[0] if self.scopes else None)
        self.names=dict((n,(k,t)) for n,k,t in db.execute('SELECT * FROM profiles ORDER BY name'))
        self.name=q.get('name') if q.get('name') in self.names else ('Hamster A' if demo else 'hamster')
        self.days=int(q.get('days','7'))
        if self.days not in (1,7,30,90,0): raise ValueError('Invalid range')
        self.page=q.get('page','history')
        self.offset=max(0,int(q.get('offset',0)))
        self.all=q.get('all')=='1'

    def link(self,**kw):
        scope=self.scope or ('','','')
        q=dict(page=self.page,name=self.name,days=self.days,zone=scope[0],sender=scope[1])
        q.update(kw)
        return '?'+e(urlencode(q))

    def form(self,action,body):
        return f'<form method="post"><input type="hidden" name="token" value="{self.token}"><input type="hidden" name="action" value="{action}">'+body+'</form>'

    def change(self,f):
        if not secrets.compare_digest(f.get('token',''),self.token):
            raise ValueError('Reload the page.')
        action=f['action']
        if action=='tag':
            import radio_view
            radio_view.schedule(self,f)
        elif action=='create':
            self.name=p.create(self.db,f['name'],f['kind'],f.get('notes',''))
        elif self.scope:
            if action=='review':
                p.review(self.db,self.scope,float(f['stamp']),f['choice'])
            elif action=='train':
                p.train(self.db,self.scope)
            elif action=='select':
                p.select(self.db,self.scope,int(f['version']))
            else: raise ValueError('Unknown action')
        else: raise ValueError('Select a sensor first.')

    def history(self):
        s=h.summarize(self.db,self.scope,self.name,self.days)
        c=s['total']
        kind,note=self.names[self.name]
        out=f'<h1>{e(self.name)}</h1><p>{e(kind)} · {e(note or "No notes yet")}</p>'
        out+='<nav>'+''.join(f'<a class="{"on" if n==self.days else ""}" href="{self.link(days=n)}">{v}</a>' for n,v in [(1,'Today'),(7,'7 days'),(30,'30 days'),(90,'90 days'),(0,'All')])+f'<a href="{self.link(page="csv")}">Export CSV ↓</a></nav>'
        out+=cards([('Labeled triggers',c['events']),('Pending guesses',c['pending']),
                    ('Labeled time',dur(c['seconds'])),('Valid coverage',dur(c['coverage']))])
        if not c['coverage']:
            return out+'<p>No valid post-calibration recording in this range. Try All or start a session.</p>'
        out+='<h2>Daily activity</h2><p>Teal shows labeled triggers. Gold shows pending guesses. Gray marks days without coverage.</p>'
        out+='<div class="scroll"><table><tr><th>Local date</th><th>Triggers</th><th>Labels / pending</th><th>Labeled time</th><th>Coverage</th><th>Per hour</th></tr>'
        peak=max(1,max(x['events']+x['pending'] for x in s['daily'].values()))
        for day,b in reversed(s['daily'].items()):
            bar=''.join(f'<i class="{key}" style="width:{100*b[key]/peak}%"></i>' for key in ('events','pending'))
            out+=f'<tr><td>{day}</td><td><div class="bar">{bar}</div></td>'
            if b['coverage']:
                out+=f'<td>{b["events"]} / {b["pending"]}</td><td>{dur(b["seconds"])}</td><td>{dur(b["coverage"])}</td><td>{h.rate(b)}</td></tr>'
            else: out+='<td colspan="4">No coverage</td></tr>'
        out+='</table></div><h2>Time of day</h2><p>Labeled triggers by local hour. Select a bar for the count and coverage.</p><div class="hours">'
        top=max(1,max(x['events'] for x in s['hours'].values()))
        for i in range(24):
            b=s['hours'][i]
            out+=f'<button class="hour" title="{b["events"]} triggers · {dur(b["coverage"])} recorded"><i style="height:{2+75*b["events"]/top}px;background:{"#43ddbd" if b["coverage"] else "#566574"}"></i>{i:02}</button>'
        out+='</div>'
        checked=f'{c["correct"]} / {c["checked"]}' if c['checked'] else '—'
        out+='<h2>Observation details</h2>'+cards([
            ('First labeled window',stamp(s['first'])),('Last labeled window',stamp(s['last'])),
            ('First labeled trigger',stamp(s['first_event'])),('Last labeled trigger',stamp(s['last_event'])),
            ('Days with labels',c['days']),('Sessions with labels',c['runs']),
            ('Labeled stretches',c['bouts']),('Longest stretch',dur(c['longest'])),
            ('Median stretch',dur(s['typical'])),('Median trigger gap',dur(s['gap'])),
            ('Median motion score',round(s['signal'],2) if s['signal'] is not None else '—'),
            ('Peak motion score',round(s['peak'],2) if s['peak'] is not None else '—'),
            ('Reviewed as this profile',c['reviewed']),('Correct / checked guesses',checked),
            ('Triggers per valid hour',h.rate(c)),('Model suggestions',c['predicted'])])
        return out+'<p>One label covers one valid second. A trigger marks the start of a disturbance. A stretch joins consecutive labels in one session. Gaps include offline time. Neither duration nor count establishes how many animals visited. Guesses never add to labeled time.</p>'

    def review(self):
        out='<h1>Review events</h1><nav>'+f'<a href="{self.link(all=0)}">Pending</a><a href="{self.link(all=1)}">All events</a><a href="{self.link(page="profiles")}">New profile</a></nav>'
        where='' if self.all else 'AND decision IS NULL'
        rows=self.db.execute(f"""SELECT w.stamp,prediction,score,effective,decision,version,match FROM labeled w
          LEFT JOIN guesses g ON w.stamp=g.stamp WHERE zone=? AND sender=? AND source=? AND event=1 {where}
          ORDER BY w.stamp DESC LIMIT 13 OFFSET ?""",(*self.scope,self.offset)).fetchall()
        for t,pred,score,label,decision,v,match in rows[:12]:
            img=self.root/'snapshots'/f'{t:.3f}.jpg'
            out+=f'<article><small>{stamp(t)} · Motion {score:.2f}</small>'
            if img.is_file():
                out+=f'<img loading="lazy" src="/image/{t:.3f}.jpg" alt="Event snapshot">'
            out+=f'<h2>{e(pred if pred in self.names else "Unknown")} {f"· {match:g}/100 fit" if match else ""}</h2>'
            out+=f'<p>Model {v or "—"} · Label {e(label)} · {"Reviewed" if decision else "Pending"}</p>'
            hidden=f'<input name="stamp" type="hidden" value="{t}">'
            if pred in self.names:
                out+=self.form('review',hidden+f'<button name="choice" value="!confirm">Confirm {e(pred)}</button>')
            out+=self.form('review',hidden+f'<select aria-label="Correct label" required name="choice"><option value="">Choose label</option>{options(self.names)}</select><button>Save label</button>')
            out+=self.form('review',hidden+'<button name="choice" value="unknown">Unknown</button><button name="choice" value="ignore">Ignore</button>')+'</article>'
        if not rows: out+='<p>No events on this page.</p>'
        if self.offset: out+=f'<a href="{self.link(offset=max(0,self.offset-12),all=int(self.all))}">Newer</a>'
        if len(rows)>12: out+=f'<a href="{self.link(offset=self.offset+12,all=int(self.all))}">Older</a>'
        return out

    def models(self):
        out='<h1>Recognition</h1><p>Train on labels for this sensor across all dates. Each included profile needs 30 seconds. Quiet and one additional profile are required. Changes apply on the next valid window.</p>'
        out+=self.form('train','<button>Train and activate</button>')+self.form('select','<button name="version" value="0">Pause recognition</button>')
        for v,t,raw,val,on in self.db.execute('SELECT id,created,payload,validation,active FROM models WHERE zone=? AND sender=? AND source=? ORDER BY id DESC',self.scope):
            out+=f'<article><h2>Version {v} {"· Active" if on else ""}</h2><p>{stamp(t)} · {e(", ".join(json.loads(raw)))}</p>'
            out+='<small>Newest session holdout · correct / total</small>'
            stats=json.loads(val)
            if not stats: out+='<p>Insufficient independent sessions</p>'
            for n,(right,total,unknown) in stats.items():
                out+=f'<p>{e(n)} · {right}/{total} · {unknown} unknown</p>'
            if not on: out+=self.form('select',f'<button name="version" value="{v}">Activate v{v}</button>')
            out+='</article>'
        return out

    def render(self):
        out='<header>◉ &nbsp; LIFE RADAR &nbsp; / &nbsp; '+('PRACTICE · SYNTHETIC DATA' if self.source=='demo' else 'LOCAL · LIVE RECORDS')+'</header>'
        out+='<nav>'+''.join(f'<a class="{"on" if self.page==page else ""}" href="{self.link(page=page)}">{txt}</a>' for page,txt in [('radio','Wireless'),('house','USB house'),('history','History'),('profiles','Profiles'),('review','Review'),('models','Models'),('map','Floor plan')])+'</nav>'
        if self.scope and self.page not in ('map','house','radio'):
            out+='<nav>'+''.join(f'<a class="{"on" if self.scope==s else ""}" href="{self.link(zone=s[0],sender=s[1])}">{e(s[0])} · {e(s[1])}</a>' for s in self.scopes)+'</nav>'
        if self.page=='radio':
            import radio_view
            out+=radio_view.render(self,options)
        elif self.page=='house':
            import house_view
            out+=house_view.render(self)
        elif self.page=='map':
            out+=Path(__file__).with_name('map.html').read_text(encoding='utf-8-sig').replace('TOKEN_HERE',self.token)
        elif self.page=='profiles':
            out+='<h1>Profiles</h1>'+self.form('create','<input required maxlength="24" name="name" placeholder="Profile name"><select name="kind">'+options(p.KINDS)+'</select><input maxlength="160" name="notes" placeholder="Description"><button>Create profile</button>')
            counts=dict(self.db.execute('SELECT effective,count(*) FROM labeled WHERE zone=? AND sender=? AND source=? AND threshold IS NOT NULL GROUP BY effective',self.scope)) if self.scope else {}
            for n,(kind,notes) in self.names.items():
                out+=f'<article><small>{kind} · {dur(counts.get(n,0))} labeled</small><h2><a href="{self.link(page="history",name=n)}">{e(n)}</a></h2><p>{e(notes)}</p></article>'
        elif not self.scope:
            out+='<h1>Waiting for recordings</h1><p>Start mouseradar.py with --port in a second terminal. Refresh after the first valid window. You can set up profiles and floor plans now.</p>'
        elif self.page=='review': out+=self.review()
        elif self.page=='models': out+=self.models()
        else:
            out+=f'<form><input type="hidden" name="zone" value="{e(self.scope[0])}"><input type="hidden" name="sender" value="{e(self.scope[1])}"><input type="hidden" name="days" value="{self.days}"><select name="name">{options(self.names,self.name)}</select><button>View profile</button></form>'
            out+=self.history()
        return '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>LifeRadar</title><style>'+Path(__file__).with_name('desk.css').read_text()+'</style><body><main>'+out+'</main></body></html>'

def server(root,demo,port):
    import floor
    db=db_open(root)
    p.init(db)
    floor.init(db)
    if demo: p.seed(db)
    db.close()
    token=secrets.token_hex(24)
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args): pass
        def send(self,data,kind='text/html; charset=utf-8',code=200):
            if isinstance(data,str): data=data.encode()
            self.send_response(code)
            self.send_header('Content-Type',kind)
            self.send_header('Cache-Control','no-store')
            self.send_header('X-Content-Type-Options','nosniff')
            self.send_header('X-Frame-Options','DENY')
            self.send_header('Content-Length',str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def handle_request(self,post=False):
            if self.headers.get('Host')!=f'127.0.0.1:{self.server.server_port}':
                return self.send_error(403)
            uri=urlsplit(self.path)
            db=sqlite3.connect(root/'motion.sqlite')
            try:
                with db:
                    desk=Desk(db,root,demo,dict(parse_qsl(uri.query)),token)
                    if post:
                        size=int(self.headers.get('Content-Length','0'))
                        if size>12582912 or size<0: return self.send_error(413)
                        data=self.rfile.read(size).decode()
                        if uri.path=='/map':
                            if self.headers.get('X-Token')!=token: return self.send_error(403)
                            floor.save(db,json.loads(data))
                            db.commit()
                            return self.send('OK','text/plain')
                        f=dict(parse_qsl(data))
                        desk.change(f)
                        db.commit()
                        self.send_response(303)
                        self.send_header('Location','/'+desk.link(all=int(desk.all)).replace('&amp;','&'))
                        self.end_headers()
                    elif uri.path=='/map':
                        return self.send(json.dumps(floor.load(db,desk.source)),'application/json')
                    elif uri.path.startswith('/image/'):
                        if not p.re.fullmatch(r'/image/[0-9]+[.][0-9]{3}[.]jpg',uri.path):
                            return self.send_error(404)
                        img=root/'snapshots'/uri.path.split('/')[-1]
                        if not img.is_file(): return self.send_error(404)
                        self.send(img.read_bytes(),'image/jpeg')
                    elif desk.page=='csv' and desk.scope:
                        buf=io.StringIO()
                        csv.writer(buf).writerows(h.table_rows(h.summarize(db,desk.scope,desk.name,desk.days)))
                        self.send(buf.getvalue(),'text/csv; charset=utf-8')
                    else: self.send(desk.render())
            except (ValueError,KeyError,TypeError,sqlite3.Error) as err:
                self.send('<p>'+e(err)+'</p><a href="/">Return to LifeRadar</a>',code=400)
            finally: db.close()

        def do_GET(self): self.handle_request()
        def do_POST(self): self.handle_request(True)
    return ThreadingHTTPServer(('127.0.0.1',port),Handler)

if __name__=='__main__':
    args=argparse.ArgumentParser()
    args.add_argument('--data',type=Path,default=Path.home()/'MouseRadarData')
    args.add_argument('--practice',action='store_true')
    args.add_argument('--port',type=int,default=8765)
    args.add_argument('--no-browser',action='store_true')
    a=args.parse_args()
    if os.name!='nt': os.umask(0o077)
    root=a.data/'practice' if a.practice else a.data
    with server(root,a.practice,a.port) as app:
        url=f'http://127.0.0.1:{app.server_port}/'
        print(url,' | Ctrl+C to stop',flush=True)
        if not a.no_browser: webbrowser.open(url)
        try: app.serve_forever()
        except KeyboardInterrupt: pass
