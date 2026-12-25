import json,glob,sys,collections
S=sys.argv[1]
D={w:{(r['page'],r['mobile'],r['sys'],r['pick']):r for r in json.load(open(glob.glob(f'{S}/**/{w}.json',recursive=True)[0]))} for w in('before','after')}
def diff(a,b):
    x,y=a['style'],b['style']
    if len(x)!=len(y): return f'count {len(x)}/{len(y)}'
    return sum(i!=j for i,j in zip(x,y))
pages=sorted({(k[0],k[1]) for k in D['after']})
print('errors/status:',[(w,k,r['errors'][:1],r['status']) for w in D for k,r in D[w].items() if r['errors'] or r['status']!=200][:5])
print('sideways:',[(w,k) for w in D for k,r in D[w].items() if r['sideways']][:5])
print('\nelements that differ between a light and a dark computer, same button choice')
print(f"{'page':28}{'n':>6}  before L / D      after L / D")
for p in pages:
    print(f"{p[0]+(' (mobile)' if p[1] else ''):28}{len(D['after'][p+('light','light')]['style']):>6}  "+'   '.join(' / '.join(str(diff(D[w][p+('light',c)],D[w][p+('dark',c)])) for c in('light','dark')) for w in('before','after')))
print('\ncontrol: Light vs Dark must differ (after):',{p[0]+('*' if p[1] else ''):diff(D['after'][p+('light','light')],D['after'][p+('light','dark')]) for p in pages})
print('\nmatched settings, before vs after (what visitors on System see change)')
for p in pages:
    if p[1]: continue
    for s in('light','dark'):
        a,b=D['before'][p+(s,'system')],D['after'][p+(s,'system')]
        if len(a['style'])!=len(b['style']): print(p[0],s,diff(a,b)); continue
        ch=[(i.split('|')[0]) for i,j in zip(a['style'],b['style']) if i!=j]; print(f'{p[0]:22}{s:6}',dict(collections.Counter(ch)))
print('\nlow-contrast texts (before -> after)')
for p in pages:
    print(f"{p[0]+('*' if p[1] else ''):22}",'  '.join(f"{s[0].upper()}/{c}: {len(D['before'][p+(s,c)]['low'])}->{len(D['after'][p+(s,c)]['low'])}" for s in('light','dark') for c in('system','light','dark') if p+(s,c) in D['after']))
print('\nfooter low contrast'); 
for w in D: print(w,sorted({(k[2],k[3],l['ratio'],l['text'][:30]) for k,r in D[w].items() if k[0]=='careers' and not k[1] for l in r['low'] if l['foot']}))
print('\nDocumentation button + reload');
for w in D:
    for k,r in D[w].items():
        if k[0]=='careers' and not k[1]: print(w,k[2],k[3],r['docs'],'html','dark' if r['htmlDark'] else 'light','reload',r['afterReload'],'|',r['button'][:22])
