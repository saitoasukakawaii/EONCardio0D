"""Render synchronized native and digitized curves using only the archived CSVs."""
import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.ticker import MultipleLocator
from compare import HERE, ROOT, load, readings

matplotlib.rcParams.update({"font.family":"sans-serif",
    "font.sans-serif":["Noto Sans CJK JP","Microsoft YaHei","PingFang SC","DejaVu Sans"],
    "svg.fonttype":"none","svg.hashsalt":"varanis13",
    "axes.unicode_minus":False,"font.size":11})
ink="#142f49"
grey="#54697b"
colors={"table":"#c36218","history":"#007a82"}
source=readings()
samples=load(HERE/"samples.csv")
results={(r["quantity"],r["source"]):r for r in load(HERE/"wave.csv")}
fig,axes=plt.subplots(2,2,figsize=(13,8.4))
fig.subplots_adjust(left=.083, right=.966, bottom=.136, top=.78,wspace=.19,hspace=.55)
fig.text(.053,.923,"Varanis 2026   /   图 13 的两拍波形对照",fontsize=21,weight="bold",color=ink)
fig.text(.053,.876,"肺循环刚度系数  0.040 (1/mmHg)      ·      同一相位采样      ·      无压力平移",color=grey,fontsize=12)
legend=[Line2D([],[],marker="o",markerfacecolor="white",markeredgecolor=ink,lw=0,markersize=5,label="论文曲线估读"),
        Line2D([],[],color=colors["table"],ls="--",lw=2,label="EON   表 2 阻力"),
        Line2D([],[],color=colors["history"],lw=2.5,label="EON   历史阻力")]
fig.legend(handles=legend,frameon=False,loc="upper right",bbox_to_anchor=(.972,.93),ncol=3,
           labelcolor=ink,fontsize=10,handlelength=2.1,columnspacing=1.1)
for ax,(p,q,title,unit,lim,interval) in zip(axes.flat,[
    ("a","Ppul","肺毛细血管压","mmHg",(10,41),10),
    ("b","Pao","主动脉压","mmHg",(60,122),20),
    ("c","Qpa","肺动脉流量","mL/s",(-45,680),200),
    ("d","Qsa","体动脉流量","mL/s",(-45,540),150)]):
    d=source[p,40]
    t,y=zip(*(d[x] for x in sorted(d)))
    for case in colors:
        v=[float(r["value"]) for r in samples if r["source"]==case and r["panel"]==p]
        ax.plot(t,v,color=colors[case],lw=2.1,ls="--" if case=="table" else "-")
    ax.plot(t[::4],y[::4],"o",mfc="white",mec=ink,ms=3.5,mew=1,zorder=5)
    ax.axvline(.8,color="#b7c4d4",ls=":",lw=1.2)
    ax.set_xlim(0,1.6)
    ax.set_ylim(*lim)
    ax.set_xticks([0,.4,.8,1.2,1.6])
    ax.yaxis.set_major_locator(MultipleLocator(interval))
    ax.set_axisbelow(True)
    ax.grid(axis="y",color="#dce4ec",lw=.7)
    for name,s in ax.spines.items():
        s.set_visible(name=="bottom")
        s.set_color("#bed0dc")
    ax.tick_params(length=0,pad=7,labelsize=10,colors=grey)
    ax.set_title(f"{p.upper()}    {title}  ({unit})",loc="left",pad=12,color=ink,weight="bold",fontsize=13)
    rmse=[float(results[q,case]["rmse"]) for case in colors]
    ax.set_title(f"RMSE   {rmse[0]:.2f}  /  {rmse[1]:.2f}",loc="right",pad=12,color=grey,fontsize=10)
    if p in "cd":
        ax.set_xlabel("时间 (s)",labelpad=6,color=grey)
fig.text(.053,.022,"每个面板按 282 个图像列计算误差，圆点每 4 列显示一次。RMSE 依次对应表 2 和历史阻力，单位同纵轴。",color=grey,fontsize=10)
dest=ROOT/"results/varanis-figure"
dest.mkdir(parents=True,exist_ok=True)
fig.savefig(dest/"waveforms.png",dpi=155)
fig.savefig(dest/"waveforms.svg",metadata={"Date":None})
