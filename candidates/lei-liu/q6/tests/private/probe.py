from inspectpix import *
import itertools,math
# y ranges inclusive for band and flanks
panels={
'W':('316433-1',[119,146,248,273],6,(446,459),[(438,442),(465,469)]),
'K':('1083676-3',[356,382,405],6,(662,670),[(657,660),(672,675)]),
'J':('jin7',(205,218,232),3,(113,121),[(109,111),(122,123)]),
'IP':('1083676-2',[69,82,94,106,118,130,142,154],4,(288,293),[(285,287),(294,295)]),
'GST':('1083676-2',[69,82,94,106,118,130,142,154],4,(304,309),[(301,303),(310,311)])}
imgs={x:load(x).mean(axis=2)for x in {p[0]for p in panels.values()}}
def measure(p,dx=0,wshift=0,dy=0):
 im,xx,w,bd,bg=panels[p]
 out=[]
 for x in xx:
  a=imgs[im][:,x+dx-w-wshift:x+dx+w+wshift+1]
  fst,lst=bd
  band=a[fst+dy:lst+dy+1].mean()
  flank=np.concatenate([a[b:c+1]for b,c in bg]).mean()
  out.append((round(float(flank),3),round(float(band),3),round(float(flank-band),3)))
 return out

# Rows are inclusive. Input strips contain prey even for no-bait controls.
human_x=[62,75,87,100,113,138,151,164,177]
panels.update({
 'IN':('1083676-2',panels['IP'][1],4,(270,273),[(266,268),(275,276)]),
 'HI':('1083676-2',human_x,3,(372,376),[(368,370),(378,378)]),
 'HP':('1083676-2',human_x,3,(390,395),[(388,388),(397,398)]),
 'HG':('1083676-2',human_x,3,(407,416),[(404,405),(418,419)])})
# Keep fixed flank strips disjoint from all shifted band windows.
for k,flanks in {'J':[(109,111),(123,123)],'IP':[(285,286),(295,295)],'GST':[(301,302),(311,311)]}.items():
    panels[k]=(*panels[k][:-1],flanks)
