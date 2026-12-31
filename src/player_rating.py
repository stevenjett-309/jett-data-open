"""Versioned JETT box-score rating; cumulative match performance, not an ability model."""
from math import isfinite

FIELDS = ('得分','篮板','前板','后板','助攻','抢断','盖帽','失误','犯规',
          '2分命中','2分出手','3分命中','3分出手','罚球命中','罚球出手')
AXES = ('efficiency','finishing','creation','defensive_events','security')
LABELS = ('效率','终结','组织','防守事件','球权保护')

def clamp(x, lo, hi): return max(lo, min(hi, x))

def calculate(row, mode='run'):
    values = {}
    for field in FIELDS:
        value = row.get(field)
        if value is None or value == '' or isinstance(value, bool):
            return {'rating':None,'status':'insufficient_data','missing':field}
        try: value = float(value)
        except (TypeError,ValueError):return {'rating':None,'status':'insufficient_data','missing':field}
        if not isfinite(value) or value < 0:
            return {'rating':None,'status':'invalid_data','field':field}
        values[field] = value
    v=values
    fgm=v['2分命中']+v['3分命中'];fga=v['2分出手']+v['3分出手']
    fta=v['罚球出手'];ftm=v['罚球命中'];ast=v['助攻'];tov=v['失误']
    if any(v[m]>v[a] for m,a in [('2分命中','2分出手'),('3分命中','3分出手'),('罚球命中','罚球出手')]):
        return {'rating':None,'status':'invalid_data'}
    activity=fga+fta+v['篮板']+ast+v['抢断']+v['盖帽']+tov+v['犯规']
    if not activity:return {'rating':None,'status':'no_observations'}
    # Existing weighted player contribution, with no team-win/plus-minus bonus.
    contribution=(v['得分']+.4*fgm-.7*fga-.4*(fta-ftm)+.7*v['前板']+
                  .3*v['后板']+v['抢断']+.7*ast+.7*v['盖帽']-.4*v['犯规']-tov)
    eff=v['得分']+v['篮板']+ast+v['抢断']+v['盖帽']-(fga-fgm)-(fta-ftm)-tov
    efg=(fgm+.5*v['3分命中'])/fga if fga else None
    opportunities=fga+.44*fta+tov
    # Shrink small shooting samples toward eFG=50% over five prior attempts.
    finish=(fgm+.5*v['3分命中']+2.5)/(fga+5) if fga else None
    # Finite, volume-sensitive assist/turnover balance; not official AST%.
    creation=ast/(ast+tov+2)
    # Proxy for recorded defensive actions, not an overall defensive rating.
    defense=v['抢断']+v['盖帽']+.25*v['后板']
    # Prior of one turnover in six opportunities keeps one clean attempt from a perfect index.
    security=1-(tov+1)/(opportunities+6)
    pm=row.get('正负值')
    if mode in ('run','pickup','multi_team') or pm is None or pm=='':pm=None
    else:
        try:
            pm=float(pm)
            if not isfinite(pm):pm=None
        except (TypeError,ValueError):pm=None
    return {'status':'ok','version':'JETT-v1','rating':round(clamp(5+contribution/5,0,10),1),
            'contribution':round(contribution,3),'eff':eff,'efg':efg,
            'turnover_ratio':tov/opportunities if opportunities else None,
            'plus_minus':pm,'small_sample':activity<5,
            'axes_raw':dict(zip(AXES,(eff,finish,creation,defense,security)))}

def radar_for(row, cohort, mode='run'):
    target=calculate(row,mode)
    if target.get('status')!='ok':return []
    peers=[calculate(p,mode) for p in cohort]
    peers=[p for p in peers if p.get('status')=='ok']
    result=[]
    for key,label in zip(AXES,LABELS):
        x=target['axes_raw'][key]
        samples=[p['axes_raw'][key] for p in peers if p['axes_raw'][key] is not None]
        # No made-up comparison when there are too few active players.
        if x is None or len(samples)<6:index=None
        else:
            lower=sum(y<x-1e-9 for y in samples)
            ties=sum(abs(y-x)<=1e-9 for y in samples)
            index=round(100*(lower+.5*ties)/len(samples))
        result.append({'key':key,'label':label,'index':index,'peer_count':len(samples)})
    return result
