import re,json,sys
import os; HERE=os.path.dirname(os.path.abspath(__file__))
files=sys.argv[2:]
out=set()
for f in files:
    s=open(f,encoding='utf-8').read()
    for m in re.finditer(r'"((?:[^"\\\n]|\\.)*)"|\'((?:[^\'\\\n]|\\.)*)\'', s):
        t=m.group(1) if m.group(1) is not None else m.group(2)
        if re.search('[А-Яа-яЁё]',t):
            t=t.replace('\\n','\n').replace('\\"','"')
            out.add(t)
    if f.endswith('.html'):
        for m in re.finditer(r'>([^<>]*[А-Яа-яЁё][^<>]*)<',s): out.add(m.group(1))
known=set(json.load(open(sys.argv[1])))
new=sorted(x for x in out if x not in known)
print(len(out),len(new))
json.dump(new,open(HERE+'/new_strings.json','w'),ensure_ascii=False,indent=0)
