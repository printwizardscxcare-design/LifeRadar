import time
from html import escape

def summary(db,zone,source,now):
    last=db.execute("""SELECT stamp,sender,threshold,score,frames,prediction FROM windows
        WHERE zone=? AND source=? ORDER BY stamp DESC LIMIT 1""",(zone,source)).fetchone()
    if not last:
        return ('Waiting for data',None,0,0)
    stamp,sender,limit,score,frames,guess=last
    n,events=db.execute("""SELECT count(*),coalesce(sum(event),0) FROM windows WHERE zone=?
        AND source=? AND sender=? AND stamp>=? AND threshold IS NOT NULL""",(zone,source,sender,now-86400)).fetchone()
    state=('No recent signal' if now-stamp>4 else 'Calibrating' if limit is None else
           'Motion' if score>limit else 'Quiet')
    return state,last,n,events

def render(desk):
    out='<h1>House monitor</h1><p>Two boards per floor · One transmitter and one receiver per pair · Refreshes every 3 seconds</p><section class="cards">'
    for zone,ch in [('Main-Floor',6),('Basement',11)]:
        state,last,n,events=summary(desk.db,zone,desk.source,time.time())
        out+=f'<article><small>{zone.replace("-"," ")} / TX + RX</small><h2>{state}</h2>'
        if last:
            stamp,sender,limit,score,frames,guess=last
            out+=f'<p>{escape(sender)} · {frames} frames in last window</p>'
            out+=f'<b>{events} triggers in 24h</b><p>{n//3600}h {n%3600//60}m {n%60}s calibrated coverage</p>'
            if state in ("Motion","Quiet"):
                out+=f'<p>Motion {score:.2f} / limit {limit:.2f}<br>Model · {escape(guess)}</p>'
            out+=f'<p>Last reading · {time.strftime("%b %d %H:%M:%S",time.localtime(stamp))}</p>'
            out+='<nav>'+''.join(f'<a href="{desk.link(page=page,zone=zone,sender=sender,all=1)}">{title}</a>' for page,title in [('history','History'),('review','Review')])+'</nav>'
        else:
            out+=f'<p>Expected receiver channel {ch}. Check power, USB and firmware if the pair is connected.</p>'
        out+='</article>'
    return out+'</section><p>Motion can cross floors. Test each pair on its own before interpreting a trigger as activity on that floor.</p><script>setTimeout(()=>location.reload(),3000)</script>'

