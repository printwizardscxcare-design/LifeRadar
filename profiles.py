"""SQLite extension for MouseRadar. Original observations remain immutable."""
import json, math, statistics, time, re
from collections import defaultdict
KINDS=('Species','Individual','Environment','Activity')
DEFAULTS={'quiet':'Environment','hamster':'Species','wheel':'Activity','human':'Species',
          'fan':'Environment','mouse':'Species','resting':'Activity','digging':'Activity',
          'rat':'Species','cat':'Species','dog':'Species','HVAC':'Environment'}
FLOOR=(.10,.10,.25,.10,.20,1.)

def init(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS profiles(name TEXT PRIMARY KEY COLLATE NOCASE,kind TEXT,notes TEXT);
    CREATE TABLE IF NOT EXISTS reviews(id INTEGER PRIMARY KEY, stamp REAL, decision TEXT, reviewed REAL);
    CREATE INDEX IF NOT EXISTS by_stamp ON reviews(stamp,id);
    CREATE INDEX IF NOT EXISTS by_zone ON windows(zone,sender,source,stamp);
    CREATE TABLE IF NOT EXISTS models(id INTEGER PRIMARY KEY, zone TEXT,sender TEXT,source TEXT,
        created REAL,payload TEXT,validation TEXT,active INTEGER);
    CREATE TABLE IF NOT EXISTS guesses(stamp REAL PRIMARY KEY,version INTEGER,match REAL);
    CREATE VIEW IF NOT EXISTS labeled AS
        SELECT w.*,r.decision,coalesce(r.decision,w.label) AS effective
        FROM windows w LEFT JOIN reviews r ON r.id=(SELECT max(id) FROM reviews WHERE stamp=w.stamp);
    """)
    db.executemany("INSERT OR IGNORE INTO profiles VALUES(?,?,'')",DEFAULTS.items())
    db.commit()

def create(db,name,kind,notes=''):
    name=name.strip()
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9 ._-]{0,23}',name) or name.lower() in (
            'unknown','ignore','other','off','need labels','pending','untrained'):
        raise ValueError('Use a unique name of 1 to 24 letters, numbers, spaces, dots, dashes or underscores.')
    if kind not in KINDS or len(notes)>160:
        raise ValueError('Choose a profile type and a short note.')
    if db.execute('SELECT 1 FROM profiles WHERE name=?',(name,)).fetchone():
        raise ValueError('That name already exists.')
    db.execute('INSERT INTO profiles VALUES(?,?,?)',(name,kind,notes))
    return name

def review(db,scope,stamp,choice):
    row=db.execute('SELECT prediction FROM windows WHERE zone=? AND sender=? AND source=? AND stamp=? AND event=1',
                   (*scope,stamp)).fetchone()
    if not row:
        raise ValueError('Event unavailable for this sensor.')
    if choice=='!confirm':
        choice=row[0]
    if choice not in ('ignore','unknown') and not db.execute(
            'SELECT 1 FROM profiles WHERE name=? COLLATE BINARY',(choice,)).fetchone():
        raise ValueError('Choose a known profile.')
    db.execute('INSERT INTO reviews(stamp,decision,reviewed) VALUES(?,?,?)',(stamp,choice,time.time()))

def fit(groups):
    model={}
    for name,samples in groups.items():
        cols=list(zip(*samples))
        center=list(map(statistics.median,cols))
        scale=[max(floor,1.4826*statistics.median(abs(x-m) for x in col))
               for col,m,floor in zip(cols,center,FLOOR)]
        model[name]=(center,scale)
    return model

def predict(model,x):
    if not model or len(model)<2 or len(x)!=6 or not all(map(math.isfinite,x)):
        return 'unknown',0
    ranked=sorted((math.sqrt(sum(((v-m)/s)**2 for v,m,s in zip(x,mu,scale))/6),name)
                  for name,(mu,scale) in model.items())
    (best,name),(second,_)=ranked[:2]
    margin=1-best/max(.000001,second)
    if best>3 or margin<.25 or second<.001:
        return 'unknown',0
    return name,round(100*margin/(1+best/3))

def active(db,scope):
    row=db.execute('SELECT id,payload FROM models WHERE zone=? AND sender=? AND source=? AND active=1',scope).fetchone()
    return (row[0],json.loads(row[1])) if row else (None,{})

def select(db,scope,version):
    if version and not db.execute('SELECT 1 FROM models WHERE zone=? AND sender=? AND source=? AND id=?',
                                  (*scope,version)).fetchone():
        raise ValueError('Wrong model for this sensor.')
    db.execute('UPDATE models SET active=(id=?) WHERE zone=? AND sender=? AND source=?',(version,*scope))

def train(db,scope):
    # Reserve the newest whole session. Exclude all unlabeled, ignored and calibration rows.
    groups=defaultdict(list)
    sessions=defaultdict(list)
    rows=db.execute("""SELECT run,effective,features FROM labeled JOIN profiles ON profiles.name=effective
        WHERE zone=? AND sender=? AND source=? AND threshold IS NOT NULL ORDER BY stamp""",scope)
    for run,name,raw in rows:
        x=json.loads(raw)
        if len(x)==6 and all(map(math.isfinite,x)):
            groups[name].append(x)
            sessions[run].append((name,x))
    keep={n:g for n,g in groups.items() if len(g)>=30}
    if 'quiet' not in keep or len(keep)<2:
        raise ValueError('Record 30 quiet seconds and 30 seconds of at least one other profile.')
    metrics={}
    if len(sessions)>1:
        split=list(sessions.values())
        prior=defaultdict(list)
        for session in split[:-1]:
            for name,x in session:
                if name in keep:
                    prior[name].append(x)
        if all(len(prior[k])>=30 for k in keep):
            check=fit(prior)
            for name,x in split[-1]:
                if name in keep:
                    result,_=predict(check,x)
                    v=metrics.setdefault(name,[0,0,0])
                    v[0]+=int(name==result)
                    v[1]+=1
                    v[2]+=int(result=='unknown')
    cur=db.execute('INSERT INTO models(zone,sender,source,created,payload,validation,active) VALUES(?,?,?,?,?,?,0)',
                   (*scope,time.time(),json.dumps(fit(keep)),json.dumps(metrics)))
    select(db,scope,cur.lastrowid)
    return cur.lastrowid

def seed(db):
    """An isolated walkthrough with invented feature vectors, never live measurements."""
    import random
    rng=random.Random(77)
    scope=('Practice','simulation','demo')
    if db.execute('SELECT 1 FROM windows WHERE zone=? AND sender=? AND source=?',scope).fetchone():
        return
    create(db,'Hamster A','Individual','Invented example. Replace with your own observations in live mode.')
    start=time.time()-300
    for session in range(2):
        for j in range(120):
            i=j//40
            signal=[(1,1,2,1,.5,-46),(6,7,11,4,2,-44),(3,3,6,2,1,-45)][i]
            x=[v+rng.gauss(0,s*.8) for v,s in zip(signal,FLOOR)]
            label=['quiet','Hamster A','fan'][i]
            db.execute('INSERT INTO windows VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                (start+session*125+j,str(session),scope[0],scope[2],40,x[0],2,0,label,json.dumps(x),'off',scope[1]))
    version=train(db,scope)
    for i,x in enumerate(([6,7,11,4,2,-44],[3,3,6,2,1,-45],[12,12,20,12,6,-42])):
        stamp=start+260+i*10
        guess,score=predict(active(db,scope)[1],x)
        db.execute('INSERT INTO windows VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
            (stamp,'trial',scope[0],scope[2],40,x[0],2,1,'unknown',json.dumps(x),guess,scope[1]))
        db.execute('INSERT INTO guesses VALUES(?,?,?)',(stamp,version,score))
    db.commit()

