"""Make the joint comparison after joint.py and verify.py."""
import numpy as np
import matplotlib as mpl
mpl.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.lines import Line2D
from matplotlib import font_manager
from joint import OUT, HERE, OBS, calibrate
from diagnose import time, ripples, pressure


def main():
    fonts={f.name for f in font_manager.fontManager.ttflist}
    font=next(f for f in ["Noto Sans CJK SC","Noto Sans CJK JP","Microsoft YaHei","PingFang SC"] if f in fonts)
    ink,sub,muted,old,new,ref="#152e46","#486378","#8795a6","#4459bf","#007964","#bc501d"
    mpl.rcParams.update({"font.family":[font,"DejaVu Sans"],"font.size":11,"axes.unicode_minus":False,
                         "svg.hashsalt":"sharma-joint","svg.fonttype":"none","text.color":ink,
                         "axes.labelcolor":sub,"xtick.color":sub,"ytick.color":sub})
    fig,axes=plt.subplots(2,2,figsize=(13.3,8.5))
    fig.subplots_adjust(top=.79,left=.082,bottom=.136,right=.968,hspace=.52,wspace=.235)
    fig.text(.055,.934,"Sharma 2026   /   左心压力、充盈与容积联合对照",fontsize=21,weight="bold")
    fig.text(.056,.88,"第 30 拍    ·    原始相位    ·    未平移或平滑波形",color=sub,fontsize=11)
    a,b,c,d=axes.flat
    markers=dict(marker="o",s=23,facecolor="white",edgecolor=ref,lw=1.35,zorder=5)
    handles=[]
    for f,col,lw,sty,name in [("original",muted,1.5,"--","原始参数"),("selected",old,1.85,"-","仅拟合窦压"),
                               ("joint_fit",new,2.3,"-","联合拟合")]:
        y=np.genfromtxt(OUT/(f+".csv"),names=True,delimiter=",",usecols=("phase_s","P_AO","Q_MV","V_LV","P_LV"))
        t=y["phase_s"]*1000
        line=dict(color=col,lw=lw,ls=sty)
        handles.append(Line2D([],[],**line,label=name))
        z=(t>=328)&(t<=420)
        a.plot(t[z],y["P_AO"][z],**line)
        z=t>=850
        b.plot(t[z],y["Q_MV"][z],**line)
        c.plot(t,y["V_LV"],**line)
        d.plot(y["V_LV"],y["P_LV"],**line)
    a.scatter(1000*time[ripples],pressure[ripples],**markers)
    tq,q=calibrate(dict(axis=OBS["Q_AV"]["axis"],xy=np.loadtxt(HERE/"qmi.csv",delimiter=",",skiprows=1)))
    b.scatter(tq[tq>=.85]*1000,q[tq>=.85],**markers)
    b.axhline(0,lw=.8,color=sub,alpha=.6,zorder=0)
    u,v=calibrate(OBS["V_LV"])
    x,p=calibrate(OBS["P_LV"])
    c.scatter(1000*u,v,**markers)
    keep=(x>=u[0])&(x<=u[-1])
    d.scatter(np.interp(x[keep],u,v),p[keep],**markers)
    handles.append(Line2D([],[],label="图 2 估读",marker="o",ls="none",mfc="white",mec=ref,mew=1.5))
    fig.legend(handles=handles,frameon=False,ncol=4,loc="upper right",bbox_to_anchor=(.979,.923),
               columnspacing=1.3,handlelength=2.1,fontsize=11)
    for ax,title,xlabel,ylabel,xlim in [
            (a,"A    关瓣后的主动脉窦压","拍内时间 (ms)","压力 (mmHg)",(328,420)),
            (b,"B    舒张晚期二尖瓣流量","拍内时间 (ms)","流量 (mL/s)",(850,1000)),
            (c,"C    左室容积","拍内时间 (ms)","容积 (mL)",(0,1000)),
            (d,"D    左室压容环","容积 (mL)","压力 (mmHg)",(38,149))]:
        ax.set_title(title,loc="left",fontsize=14,pad=12,weight="bold")
        ax.set_xlabel(xlabel,loc="right")
        ax.set_ylabel(ylabel)
        ax.set_xlim(*xlim)
        ax.set_axisbelow(True)
        ax.grid(axis="y",color="#d9e3ed",lw=.85)
        for s in ax.spines.values():
            s.set_visible(False)
        ax.tick_params(length=0,pad=5)
    fig.text(.056,.035,"图 D 的空心圆由图 2a 和 2c 在共同相位配对得到。联合拟合使用了图中数据，不能视为原表参数验证。",fontsize=10.5,color=sub)
    fig.savefig(HERE/"comparison.svg",metadata={"Date":None})
    fig.savefig(HERE/"comparison.png",dpi=130)


if __name__=="__main__":
    main()
