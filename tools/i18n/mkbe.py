import json,sys,re
import os; HERE=os.path.dirname(os.path.abspath(__file__))
def lines(p):
    t=open(p,encoding='utf-8').read()
    if t.endswith('\n'): t=t[:-1]
    return t.split('\n')
L=json.load(open(HERE+'/sg_strings.json'))
T=[]
for i in range(6): T+=lines(HERE+f'/be/b{i}.txt')
assert len(T)==len(L),(len(T),len(L))
CY=re.compile('[А-Яа-яЁё]')
def ncy(s): return len(CY.findall(s))
D={};P=set()
for s,t in zip(L,T):
    k=s.strip(); t=t.strip().replace('\\n','\n')
    if t=='-' or not k or k==t: continue
    D[k]=t
    frag = s!=s.strip() or k[-1] in ':(«—·' or k[0] in '»)·.;'
    if frag and ncy(k)>=3: P.add(k)
S=json.load(open(HERE+'/sg_srv.json')); ST=lines(HERE+'/be/srv.txt')
assert len(S)==len(ST)
PH=re.compile(r'%s|%d|\{\}')
bad=0
for s,t in zip(S,ST):
    a=PH.split(s); b=PH.split(t)
    if len(a)!=len(b): print('MISMATCH',s,'|',t); bad+=1; continue
    for x,y in zip(a,b):
        x=x.strip(); y=y.strip()
        if ncy(x)>=3 and x!=y:
            D.setdefault(x,y)
            if len(a)>1 or True: P.add(x)
S2=json.load(open(HERE+'/srv2.json')); T2=lines(HERE+'/be/srv2.txt'); assert len(S2)==len(T2)
for (f,s),t in zip(S2,T2):
    t=t.strip()
    if t=='-': continue
    a=PH.split(s); b=PH.split(t.replace('\\n','\n'))
    if len(a)!=len(b): print('MISMATCH2',s,'|',t); continue
    for x,y in zip(a,b):
        x=x.strip(); y=y.strip()
        if ncy(x)>=2 and x!=y:
            D.setdefault(x,y)
            if len(a)>1 or x[-1] in ':(«—·,': P.add(x)
for l in lines(HERE+'/be/extra.tsv'):
    if not l.strip(): continue
    x,y=l.split('\t'); ph=y.startswith('~'); y=y.lstrip('~')
    if x!=y: D[x.strip()]=y.strip()
    if ph: P.add(x.strip())
# фразы: только из двух слов и больше или с двоеточием — одиночные слова внутри чужого текста дают смесь языков
P|={k for k in D if len(k.split())>=3 and '\n' not in k}
P={k for k in P if len(k.split())>=2 or k[-1] in ':,«(—' or k in set(l.split('\t')[0] for l in lines(HERE+'/be/extra.tsv') if '\t~' in l)}
for k in ['прим.','уд.','неуд.','зач.','незач.','осв.','н/а','н/и','н','выб']: D.pop(k,None)
open(sys.argv[1],'w',encoding='utf-8').write('/* Беларускі слоўнік інтэрфейсу SchoolGrade (згенераваны tools/i18n) */\nwindow.SG_BE='+json.dumps(D,ensure_ascii=False,indent=0)+';\nwindow.SG_BE_P='+json.dumps(sorted(P),ensure_ascii=False)+';\n')
print(len(D),len(P),bad)
