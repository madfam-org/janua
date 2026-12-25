# python3 montage.py <downloaded evidence> <output>; one sheet per page: before | after, light and dark computer, each button choice
import sys,glob,os
from PIL import Image,ImageDraw,ImageFont
src,out=sys.argv[1:3]; os.makedirs(out,exist_ok=True)
F=lambda n:ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial.ttf',n)
def pic(n,w):
    f=glob.glob(f'{src}/**/{n}.png',recursive=True)
    if not f: raise SystemExit('missing '+n)
    i=Image.open(f[0]).convert('RGB'); return i.resize((w,round(i.height*w/i.width)),Image.LANCZOS)
def sheet(name,cols,rows,cell,w,gap=14,left=130,top=58):
    P=[[pic(cell(c,r),w) for c in cols] for r in rows]; hs=[max(i.height for i in row) for row in P]
    im=Image.new('RGB',(left+len(cols)*(w+gap),top+sum(h+gap for h in hs)),'#d4d4d8'); d=ImageDraw.Draw(im)
    for i,c in enumerate(cols): d.text((left+i*(w+gap)+w/2,top/2),c[0],font=F(20),fill='#111',anchor='mm')
    y=top
    for r,row,h in zip(rows,P,hs):
        d.multiline_text((left/2,y+h/2),r[0],font=F(20),fill='#111',anchor='mm',align='center')
        for i,p in enumerate(row): im.paste(p,(left+i*(w+gap),y))
        y+=h+gap
    im.save(f'{out}/{name}.png',optimize=True); print(name,im.size)
C=[(f'{w.upper()}: {s} computer',w,s) for w in('before','after') for s in('light','dark')]
R=[('Button:\nLight','light'),('Button:\nDark','dark')]
for p in('home','about','contact','pricing','careers','solutions-ecommerce','demo'):
    sheet('theme-'+p,C,R,lambda c,r:f'{c[1]}-{p}-system_{c[2]}-button_{r[1]}',420)
sheet('theme-mobile',C,R,lambda c,r:f'{c[1]}-careers-system_{c[2]}-button_{r[1]}-mobile',240)
sheet('footer-light',[('BEFORE','before'),('AFTER','after')],[('Light\nmode','light'),('Dark\nmode','dark')],lambda c,r:f'{c[1]}-careers-system_{r[1]}-button_system-footer',820)
C2=[(f'{s} computer, {b}',s,b.lower()) for s in('light','dark') for b in('Light','Dark')]
for a in('admin','dashboard'): sheet('console-'+a,C2,[('Before','before'),('After','after')],lambda c,r:f'{a}-{r[1]}-system_{c[1]}-button_{c[2]}',420)
