"""Read JSONL through Python and check Card initializers against the real C headers."""
import json, os, subprocess, tempfile
from pathlib import Path

root=Path(__file__).resolve().parent
src=Path.home()/'ai'/'src'
def c_value(v):
    if isinstance(v,dict):
        return '{'+','.join('.'+k+'='+(str(x) if k in ('kind','source') else c_value(x))
                           for k,x in v.items())+'}'
    return json.dumps(v,ensure_ascii=False)

def check():
    lines=['#include "memory.h"','#include <stdio.h>',
           'int main(void){ static Memory m; unsigned n=0;']
    rows=[]
    for split in ('train','val'):
        for line in (root/(split+'.jsonl')).read_text(encoding='utf8').splitlines():
            r=json.loads(line)
            rows.append(r)
            lines.append('memory_clear(&m);')
            for i,c in enumerate(r['cards'],1):
                lines.append('if(memory_add(&m,(Card)'+c_value(c)+')!='+str(i)+')return 2;')
                lines.append('n++;')
    assert len(rows)==len({r['id'] for r in rows})==200
    lines.append('printf("%u cards verified\\n",n); return n!=243;}')
    with tempfile.TemporaryDirectory(dir=root) as d:
        binary=Path(d)/'check'
        subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror','-I',str(src),
                        '-x','c','-',str(src/'memory.c'),'-o',str(binary)],
                       input='\n'.join(lines),text=True,check=True,env=dict(os.environ,TMPDIR=d))
        subprocess.run([binary],check=True)
if __name__=='__main__':
    check()
