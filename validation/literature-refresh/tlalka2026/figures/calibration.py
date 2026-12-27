"""Physical units and zero-based pixel centers from the unscaled PLOS TIFFs."""
from dataclasses import dataclass
from math import fsum

PLATES = {
    3:(2249,2480,1560968,"9de2c3550ca86114b180bc4f12e609a4602ef846912aef82886e3b0f8806b983"),
    6:(2169,1274,327148,"e6040f4dd1204817f51f80a369d1199b781aff00158b311a8a6ad643a4b86ba7"),
    7:(2161,1271,355196,"f66206e3d8e282bd8e3c0eff97e9b4df57b6d66bcf3ecbb7ee5a1b30656bc85d")
}
NAMES = ("HR","MAP","SV")


@dataclass(frozen=True)
class Axis:
    pixels: tuple
    labels: tuple

    def __post_init__(self):
        if len(self.pixels)!=len(self.labels) or len(self.labels)<2:
            raise ValueError("tick count mismatch")
        x,y = self.labels,self.pixels
        mx,my = (fsum(v)/len(v) for v in (x,y))
        slope = fsum((a-mx)*(b-my) for a,b in zip(x,y))/fsum((a-mx)**2 for a in x)
        object.__setattr__(self,"scale",slope)
        object.__setattr__(self,"offset",my-slope*mx)
        if any(abs(self.pixel(a)-b)>.6 for a,b in zip(x,y)):
            raise ValueError("tick discrepancy over 0.6 pixel")

    def pixel(self,value):
        return self.scale*value+self.offset

    def value(self,position):
        return (position-self.offset)/self.scale


# Each tuple is left edge, top edge, bottom edge, right edge.
BOXES = {
    3:tuple((1278,a,b,2241) for a,b in ((47,698),(885,1535),(1722,2372))),
    6:tuple((146,a,b,2161) for a,b in ((43,358),(450,764),(858,1170))),
    7:tuple((130,a,b,2152) for a,b in ((44,358),(449,762),(856,1167)))
}
PV_BOX = (125,1722,2372,1087)
VOL = Axis((184.5,365.5,545.5,726.5,907.5),(40,60,80,100,120))
PRESS = Axis((1767.5,1889.5,2011.5,2133.5,2256),(100,80,60,40,20))
X = {
    3:(Axis((1457.5,1665.5,1873.5,2081.5),(300,400,500,600)),
       Axis((1456.5,1664.5,1873,2081.5),(300,400,500,600))),
    6:(Axis((239.5,675,1110.5,1545.5,1981.5),(0,100,200,300,400)),
       Axis((239,674.5,1109.5,1545.5,1980.5),(0,100,200,300,400))),
    7:(Axis((529.5,967.5,1404.5,1842.5),(100,200,300,400)),
       Axis((529.5,967,1404.5,1842.5),(100,200,300,400)))
}
Y = {
    3:(Axis((146.5,271.5,396.5,521.5,646),(1.20,1.15,1.10,1.05,1.00)),
       Axis((984.5,1177.5,1370.5),(1.,.975,.95)),
       Axis((1783.5,1930.5,2076.5,2223.5,2370.5),(1.,.9,.8,.7,.6))),
    6:(Axis((98.5,159.5,221.5,282.5,344.5),(1.20,1.15,1.10,1.05,1.00)),
       Axis((450.5,522.5,593.5,664.5,736),(1.025,1.,.975,.95,.925)),
       Axis((873.5,948.5,1022.5,1096.5),(1.,.9,.8,.7))),
    7:(Axis((57.5,125.5,194.5,262.5,331.5),(1.10,1.05,1.,.95,.90)),
       Axis((495.5,593,690.5),(1.05,1.,.95)),
       Axis((942.5,1045.5,1149.5),(1.25,1.,.75)))
}


def axes(number,index):
    return X[number][int(index==1)],Y[number][index]


def abscissa(number,window):
    return (235 if number==3 else 0)+30*window


def indices(number):
    return range(1 if number==7 else 0,15)
