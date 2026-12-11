"""The session's own probes of the stalls in topics/review-0.17.2.md section 2, on the dispatcher alone.
Run: python stalls.py <repository>/python"""
import sys; sys.path.insert(0,sys.argv[1])
from warden.dispatch import *
def mk():
    w=Warden(Settings()); w.declare('system-load',99); w.load=('system-load',18); return w
def gos(ms): return [m[:4] for m in ms if m[0]=='go']
w=mk(); w.declare('afd')
t=0.
for j in 'HAB': w.hello(j,t)
# B runs a timing unit first so its turn is later
w.offer('B',t,1,timing=True); print('B warm',gos(w.dispatch(t)))
w.done('B',1,1.) if hasattr(w,'done') else None
w.offer('H',2.,1,needs=(('afd','place'),)); print('H',gos(w.dispatch(2.)))
w.offer('A',3.,1,timing=True,needs=(('afd','place'),)); print('A',gos(w.dispatch(3.)))
for t in range(4,20): w.dispatch(float(t))
w.offer('B',20.,2,timing=True)
for t in (20,60,600): print(t,'B2',gos(w.dispatch(float(t))),'free',w.free)
w=mk(); w.hello('blk',0.,block=10); w.hello('n',0.); w.s.budget=8
w.offer('n',1.,1)
for t in (1,60,3600): print(t,'block case',gos(w.dispatch(float(t))),'free',w.free)
gos=lambda ms:[m[:3] for m in ms if m[0]=='go']
# TE1: load against timing, the holder of the first timing unit gone
w=Warden(Settings()); w.declare('system-load',99); w.load=('system-load',18); w.declare('r')
for j in 'AB': w.hello(j,0.)
w.offer('B',0.,1,timing=True); print('t1',gos(w.dispatch(0.)))
w.offer('A',1.,1,needs=(('r','place'),('system-load','shared')))
for t in range(1,15): w.dispatch(float(t))
w.offer('B',15.,2,timing=True); print('t2',gos(w.dispatch(15.)))
w.done('B',1,16.)
for t in (16,60,3600): print('TE1',t,gos(w.dispatch(float(t))),'used',w.used)
# TE2: a granted block and another job's stop
w=Warden(Settings()); w.declare('afd'); w.declare('db')
w.hello('blk',0.,block=12); w.hello('o',0.5)
w.offer('blk',0.,1,needs=(('afd','place'),)); print('blk',gos(w.dispatch(0.)))
w.offer('o',1.,1,w=3,needs=(('afd','place'),('db','place')))
for t in range(1,15): w.dispatch(float(t))
w.offer('blk',15.,2,needs=(('afd','place'),)); w.dispatch(15.)
w.done('blk',1,16.)
for t in (16,60,3600): print('TE2',t,gos(w.dispatch(float(t))),'held',w.used,'at work',sum(j.lanes for j in w.jobs.values()))
gos=lambda ms:[m[:4] for m in ms if m[0]=='go']
w=Warden(Settings()); w.service('s',4,'wait'); w.hello('A',0.)
w.offer('A',0.,1,kind='tool',width=(1,12),uses=('s',))
got=[]
for t in range(0,7200,1): got+=gos(w.dispatch(float(t)))
print('DI-2',got,'free',w.free)
# DI-3: long units keep 8 lanes; a tool least 6; then B wide unit of 5
def three(tool):
    w=Warden(Settings()); n=0; ends=[]; seq=0; started=None; toolgo=None
    for j in 'LTB': w.hello(j,0.)
    import itertools,random; R=random.Random(1); k=0
    for t10 in range(0,24000):
        t=t10/10
        for e,kk in [x for x in ends if x[0]<=t]:
            w.done('L',kk,t); ends.remove((e,kk))
        while len(w.jobs['L'].offers)<6: k+=1; w.offer('L',t,k)
        if t10==100 and tool: w.offer('T',t,1,kind='tool',width=(12,12))
        if t10==600: w.offer('B',t,1,w=5)
        for m in w.dispatch(t):
            if m[0]=='go':
                if m[1]=='L': ends.append((t+R.uniform(5,60),m[2]))
                elif m[1]=='B': started=t
                else: toolgo=t
    return 'tool=%s B(5 lanes) offered 60 started %s; tool started %s'%(tool,started,toolgo)
print('DI-3',three(False)); print('DI-3',three(True))
# DI-4
w=Warden(Settings(timing=4)); w.hello('N',0.); w.hello('W',0.); k=0; ends=[]; st=None
w.declare('system-load',99); w.load=('system-load',18)
for t10 in range(0,30000):
    t=t10/10
    for x in [x for x in ends if x[0]<=t]: w.done('N',x[1],t); ends.remove(x)
    while len(w.jobs['N'].offers)<4: k+=1; w.offer('N',t,k,timing=True)
    if t10==50: w.offer('W',t,1,w=3,timing=True)
    for m in w.dispatch(t):
        if m[0]=='go':
            if m[1]=='N': ends.append((t+5+(m[2]*7%10)/3,m[2]))
            else: st=t
print('DI-4 wide timing unit started',st,'free',w.free)
