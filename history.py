"""Summaries of valid post-calibration receiver windows in local time."""
from collections import Counter,defaultdict
import datetime as dt
import statistics as st
import math

def date(t):
    return dt.datetime.fromtimestamp(t)

def bounds(days,now=None):
    today=(now or dt.datetime.now()).date()
    midnight=dt.datetime.combine(today,dt.time())
    return ((midnight-dt.timedelta(days=days-1)).timestamp() if days else 0,
            (midnight+dt.timedelta(days=1)).timestamp())

def summarize(db,scope,name,days,now=None):
    start,end=bounds(days,now)
    daily=defaultdict(Counter)
    hours=defaultdict(Counter)
    total=Counter()
    events=[]
    scores=[]
    spans=[]
    runs=set()
    first=last=prev_run=None
    for t,run,event,label,pred,decision,score in db.execute("""SELECT stamp,run,event,effective,prediction,decision,score
        FROM labeled WHERE zone=? AND sender=? AND source=? AND stamp>=? AND stamp<?
        AND threshold IS NOT NULL ORDER BY stamp""",(*scope,start,end)):
        local=date(t)
        day=daily[local.date().isoformat()]
        hour=hours[local.hour]
        confirmed=label==name
        candidate=event and pred==name and decision is None and label=='unknown'
        for bucket in (total,day,hour):
            bucket['coverage']+=1
            bucket['seconds']+=int(confirmed)
            bucket['events']+=int(confirmed and event)
            bucket['pending']+=int(candidate)
            bucket['reviewed']+=int(event and decision==name)
            bucket['predicted']+=int(event and pred==name)
            if event and pred==name and decision not in (None,'ignore','unknown'):
                bucket['checked']+=1
                bucket['correct']+=int(decision==name)
        if confirmed:
            if first is None:
                first=t
            if last is None or t-last>1.6 or run!=prev_run:
                spans.append(0)
            spans[-1]+=1
            last,prev_run=t,run
            scores.append(score)
            runs.add(run)
            if event:
                events.append(t)
    total['days']=sum(d['seconds']>0 for d in daily.values())
    total['runs']=len(runs)
    total['bouts']=len(spans)
    total['longest']=max(spans,default=0)
    if days:
        for i in range(days):
            daily[(date(start).date()+dt.timedelta(days=i)).isoformat()]
    gaps=[b-a for a,b in zip(events,events[1:])]
    return dict(total=total,daily=dict(sorted(daily.items())),hours=hours,
                first=first,last=last,first_event=events[0] if events else None,
                last_event=events[-1] if events else None,
                gap=st.median(gaps) if gaps else None,
                typical=st.median(spans) if spans else None,
                signal=st.median(scores) if scores else None,peak=max(scores,default=None))

def rate(c):
    return round(3600*c['events']/c['coverage'],2) if c['coverage'] else None

def table_rows(stats):
    yield ['period','valid_seconds','labeled_seconds','labeled_triggers','reviewed_triggers',
            'pending_guesses','all_predicted_triggers','checked_guesses','correct_guesses','triggers_per_valid_hour']
    for key,c in list(stats['daily'].items())+[(f'{i:02}:00',stats['hours'][i]) for i in range(24)]:
        yield [key]+[c[k] for k in ('coverage','seconds','events','reviewed','pending','predicted','checked','correct')]+[rate(c)]

