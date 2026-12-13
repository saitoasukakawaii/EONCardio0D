"""Extract axis marks and colored traces from the identified Springer raster."""
from source import get, fitz, FIG, pixels
import hashlib
import numpy as np
from collections import Counter


def image():
    path=get(FIG.format("lw685"),"fig13-lw685.png")
    if hashlib.sha256(path.read_bytes()).hexdigest()!="9c33216e00d4ade42fa35cfa5a5676dc9245ac4939268f38e388fcd222e44705":
        raise ValueError("Different edition or raster. Recalibrate before reading.")
    rgb=pixels(fitz.Pixmap(str(path))).astype(int)
    if rgb.shape!=(444,685,3):
        raise ValueError(rgb.shape)
    return rgb


def diagnose(rgb):
    r,g,b=rgb.transpose(2,0,1)
    for panel,x,top,bottom in (("a",46,39,220),("b",389,39,220),("c",46,231,414),("d",389,231,414)):
        # Tick marks are on the short outboard strip before the vertical axis.
        print("TICKS",panel,[(j,int(r[j,x-4:x].mean())) for j in range(top,bottom)
              if r[j,x-4:x].mean()<235])
        print("LABEL",panel,np.where((r[top:bottom,x-24:x-6]<150).sum(1)>1)[0]+top)
        for lab,mask in (("red",r-b>36),("blue",b-r>36)):
            seg=mask[top:bottom,x+1:x+285]
            yy,xx=np.where(seg)
            if len(xx):
                print("BOUNDS",panel,lab,xx.min()+x+1,xx.max()+x+1,yy.min()+top,yy.max()+top)
                print("CENTERS",panel,lab,Counter(map(tuple,rgb[top:bottom,x+1:x+285][seg].tolist())).most_common(4))
                for j in range(2,144,4):
                    rows=np.flatnonzero(seg[:,j])+top
                    if len(rows):
                        print("LINE",panel,lab,j+1+x,rows[0],rows[-1])
    print("XMARKS",np.where((r[415:419,:].mean(0)<214))[0])


if __name__=="__main__":
    diagnose(image())
