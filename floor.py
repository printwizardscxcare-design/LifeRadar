import base64,json,time,math

def init(db):
    db.execute("CREATE TABLE IF NOT EXISTS floors(name TEXT PRIMARY KEY, revision INTEGER, data TEXT)")
    db.commit()

def save(db,item):
    if not isinstance(item,dict): raise ValueError('Invalid floor')
    name=item['name']
    if not isinstance(name,str) or not 1<=len(name.strip())<=48: raise ValueError('Name this floor')
    img=item['image']
    if not img.startswith('data:image/jpeg;base64,') or not base64.b64decode(img.split(',')[1],validate=True).startswith(b'\xff\xd8'):
        raise ValueError('Invalid plan')
    if len(item['marks'])>500: raise ValueError('Too many markers')
    for m in item['marks']:
        if m['kind'] not in ('Room','TX','RX','Note') or not all(0<=m[c]<=1 for c in ('x','y')):
            raise ValueError('Invalid position')
        if not all(isinstance(m[c],str) and len(m[c])<=80 for c in ('label','sender')):
            raise ValueError('Invalid label')
    db.execute('BEGIN IMMEDIATE')
    row=db.execute('SELECT revision FROM floors WHERE name=?',(name,)).fetchone()
    rev=row[0] if row else 0
    if rev!=item['revision']: raise ValueError('Floor changed elsewhere. Reload first.')
    item['revision']=rev+1
    db.execute('INSERT OR REPLACE INTO floors VALUES(?,?,?)',(name,rev+1,json.dumps(item)))

def load(db,source):
    sensors=[]
    for zone,sender,last,n in db.execute("""SELECT zone,sender,max(stamp),
      sum(case when event=1 and stamp>=? then 1 else 0 end)
      FROM windows WHERE source=? GROUP BY zone,sender""",(time.time()-86400,source)):
        sensors.append(dict(zone=zone,sender=sender,last=last,count=n))
    return dict(floors=[json.loads(r[0]) for r in db.execute('SELECT data FROM floors ORDER BY name')],sensors=sensors)

