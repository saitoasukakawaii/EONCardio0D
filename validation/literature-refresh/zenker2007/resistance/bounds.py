"""Check scalar inequalities for the steady 25/30 impossibility argument."""
import math

from trial import require

RADIUS = 5.67
NEAR = (5816.,1e-8,1.)
TARGETS = {40:(.1,.3,1.,2.),50:(.4,.6,1.,2.),60:(.3,.55,1.,2.),70:(.9,1.,1.5,2.)}


def verify():
    p0,k = 2.0324752955106176,.0656531511587801
    # Use rounded-out intermediate constants throughout. See limits.md.
    require(5+math.sqrt(2)*RADIUS<13.019,"Pressure increment")
    require(1/(1+math.exp((30+RADIUS-70)*4.595119850/25))>.9981,"Drive")
    require((1500-4*13.019-400*.0019)/111.11>13.024,"Venous increment")
    require(.25+.75*.9981>.9985 and (40+140*.9981)/180>.9985,"Effector ratios")
    require(1/.9985**2<1.004,"Stroke ratio")
    require(math.exp(-k*(p0+13.024)*(1/3-4/15)/.0025)<4e-12,"Filling decay")
    require(4e-12*35.67*(p0+35.67)/p0<3e-9,"End-diastolic pressure")
    require(13.024-3e-9>13.019,"Load reduction")
    require(math.log1p(30.67/p0)/k<42.4,"First filled volume")
    require(math.log1p(13/(p0+30.67))/k>5.,"Filled increment")
    require(1+5/42.4>1.11,"Filling ratio")
    require(1.004/1.11<.9985,"Contradiction with work ratio")
