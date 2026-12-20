from html import escape
import time

def schedule(d,f):
    zone,sender=f['zone'],f['sender']
    if (zone,sender,d.source) not in d.scopes: raise ValueError('Wait for this link to connect.')
    if f['name'] not in d.names:raise ValueError('Unknown profile')
    seconds=int(f['seconds'])
    if seconds not in (0,10,45,90):raise ValueError('Invalid duration')
    now=time.time()
    d.db.execute('INSERT OR REPLACE INTO timed_label VALUES(?,?,?,?,?,?)',
                 (zone,sender,d.source,f['name'],now,now+seconds))

def render(d,options):
    out='<h1>Wireless links</h1><p>One access point link per board. Peer links require a shared channel. Counts cover the last 24 hours.</p>'
    if not d.db.execute("SELECT 1 FROM sqlite_master WHERE name='radio_status'").fetchone():
        return out+'<p>Start wireless.py to connect the boards.</p>'
    now=time.time()
    rows=d.db.execute('SELECT zone,stamp,sender,frames,channel_state FROM radio_status WHERE source=? ORDER BY length(zone),zone',(d.source,)).fetchall()
    for title,pair in [('Router to board',False),('Board to board',True)]:
        group=[r for r in rows if ('-to-' in r[0])==pair]
        if not group:continue
        out+=f'<h2>{title}</h2><div class="radio">'
        for z,t,s,n,state in group:
            scope=(z,s,d.source)
            if now-t>4:state='Collector stopped'
            out+=f'<article><small>{escape(z)}</small><b>{escape(state)}</b><p>{n} frames/s · {escape(s or "Waiting")}</p>'
            if s and scope in d.scopes:
                events=d.db.execute('SELECT count(*) FROM windows WHERE zone=? AND sender=? AND source=? AND stamp>? AND event=1',(*scope,now-86400)).fetchone()[0]
                row=d.db.execute('SELECT prediction,score FROM windows WHERE zone=? AND sender=? AND source=? ORDER BY stamp DESC LIMIT 1',scope).fetchone()
                out+=f'<p>{events} triggers · Last fit {escape(row[0])} · Motion {row[1]:.2f}</p>'
                out+='<nav>'+''.join(f'<a href="{d.link(page=page,zone=z,sender=s)}">{text}</a>' for page,text in [('history','History'),('review','Review'),('models','Models')])+'</nav>'
                active=d.db.execute('SELECT name,ends FROM timed_label WHERE zone=? AND sender=? AND source=? AND ends>?',(*scope,now)).fetchone()
                hidden=f'<input type="hidden" name="zone" value="{escape(z)}"><input type="hidden" name="sender" value="{escape(s)}">'
                if active:
                    out+=d.form('tag',hidden+f'<input type="hidden" name="name" value="{escape(active[0])}"><button name="seconds" value="0">Stop {escape(active[0])} · {int(active[1]-now)}s</button>')
                elif state in ('Quiet','Motion'):
                    out+=d.form('tag',hidden+f'<select name="name" aria-label="Label">{options(d.names,"quiet")}</select><select name="seconds" aria-label="Duration"><option value="10">10s</option><option value="45">45s</option><option value="90">90s</option></select><button>Tag</button>')
            out+='</article>'
        out+='</div>'
    return out+'<p>Only tag activity you can verify. Updates every 4 seconds unless a form has focus.</p><script>setInterval(()=>{if(document.activeElement===document.body)location.reload()},4000)</script>'
