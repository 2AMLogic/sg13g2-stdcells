"""WIP probe for issue #570 (not evidence): cross-row offset sheets of the five add8 masters.

Run from the repository root; writes rows_new.gds (config-*.json here) and rows_old.gds
(the committed drawings) to the current directory, then run `klt drc` on each.
"""
import json,sys,glob
sys.path.insert(0,'layout'); sys.path.insert(0,'layout/pilot')
import gen_layouts as gl, abut_sheets as s
G=420; H=3360; TX,TY=24360,16800
new={}
for k in 'abcd':
    c=json.load(open(f'layout/row-setback/config-{k}.json'))
    for cell in c['cells']:
        S,W,_=gl.layout_cell(cell,c['process'],c['layout']); new[cell['name'][7:]]=(S,W)
old={c[7:]:(v[0],v[1]) for c,v in s.drawings('side').items()}
layers={k:tuple(v) for k,v in c['layout']['layers'].items()}
NAMES=['inv_1','nand2_1','nor2_1','a21oi_1','o21ai_1']
for tag,cells in (('new',new),('old',old)):
    out=gl.Shapes(); tiles=0
    for a in NAMES:
      for b in NAMES:
        wa,wb=cells[a][1],cells[b][1]
        # upper-cell offsets: every touching or overlapping one and 5 sites of disjoint ones each side
        for off in range(-wb-5*G, wa+5*G+1, G):
          for rail in ('vdd','vss'):
            for mirror in (0,1):
              ox,oy=(tiles%60)*TX,(tiles//60)*TY; tiles+=1
              for name,dx,fx,fy in ((a,0,0,0),(b,off,mirror,1)):
                S,W=cells[name]
                for layer,x0,y0,x1,y1 in S.boxes:
                    if fx: x0,x1=W-x1,W-x0
                    if fy: y0,y1=(2*H-y1,2*H-y0) if rail=='vdd' else (-y1,-y0)
                    out.box(layer,x0+dx+ox,y0+oy,x1+dx+ox,y1+oy)
    open(f'rows_{tag}.gds','wb').write(gl.gds_bytes('sheet',out,layers)); print(tag,tiles)
