"""Rebuild the figure using just archived clinical-paper readings and EON solver output."""
import csv
from pathlib import Path
import numpy as np
import matplotlib as mpl
mpl.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.lines import Line2D
from matplotlib.ticker import MultipleLocator

HERE = Path(__file__).resolve().parent
def rows(file):
    with (HERE/file).open(encoding="utf-8") as f:
        return list(csv.DictReader(f))

def main(exploratory=False):
    fonts = {f.name for f in font_manager.fontManager.ttflist}
    font = next((f for f in ["Noto Sans CJK JP","Noto Sans CJK SC","Microsoft YaHei","PingFang SC","SimHei"] if f in fonts), None)
    if not font:
        raise RuntimeError("Install Noto Sans CJK or Microsoft YaHei to render Chinese labels")
    ink,sub,grid = "#122d44","#52697c","#dfe7ef"
    colors={"original":"#475fba","volume":"#00816b"}
    orange="#bf5721"
    mpl.rcParams.update({"font.family":[font,"DejaVu Sans"],"axes.unicode_minus":False,
                         "font.size":11,"svg.hashsalt":"sharma-sinus","svg.fonttype":"none",
                         "path.simplify":False,"text.color":ink,"axes.labelcolor":sub,
                         "xtick.color":sub,"ytick.color":sub})
    x=np.genfromtxt(HERE/"waves.csv",delimiter=",",names=True,dtype=None,encoding="utf8")
    case = "volume"
    if exploratory:
        case = "selected"
        colors[case]=colors.pop("volume")
        extra=np.genfromtxt(HERE/"selected.csv",delimiter=",",names=True,dtype=None,encoding="utf8")
        x=np.concatenate([x,extra])
    ref=rows("fig2a.csv")
    t=np.array([(float(r["x"])-116.67)/494.26*1000 for r in ref])
    p=np.array([(580.48-float(r["y"]))/3.2358 for r in ref])
    good=np.array([r["region"]!="overlap" for r in ref])
    close=np.array([r["region"] in ("crest","trough") for r in ref])
    metrics={r["case"]: r for r in rows("cross.csv")}
    if exploratory:
        r=next(v for v in rows("refine.csv") if v["steps"]=="40000")
        metrics[case]={"closed_ms":r["EON_ms"]}
    fig=plt.figure(figsize=(13.6,8.5),facecolor="white")
    fig.text(.063,.941,"Sharma 2026   /   主动脉窦压力波形",fontsize=22,weight="bold")
    fig.text(.064,.894,"第 30 拍     ·     原始相位     ·     未平移、未平滑",color=sub,fontsize=12)
    handles=[Line2D([],[],color=colors["original"],lw=2.3,label="原始参数"),
             Line2D([],[],color=colors[case],lw=2.5,label="波形拟合" if exploratory else "校准对照"),
             Line2D([],[],ls="",marker="o",markersize=6,color=orange,mfc="white",mew=1.6,label="图 2a 估读")]
    fig.legend(handles=handles,loc="center right",bbox_to_anchor=(.974,.914),
               ncol=3,frameon=False,handlelength=2,columnspacing=1.7,fontsize=11.5)
    fig.add_artist(Line2D([.064,.963],[.865,.865],transform=fig.transFigure,color=grid))
    def axes(rect,title,xlim,ylim,sx,sy,unit):
        a=fig.add_axes(rect)
        a.set_title(title,loc="left",fontweight="bold",fontsize=13,pad=14)
        a.set(xlim=xlim,ylim=ylim,ylabel=unit)
        a.xaxis.set_major_locator(MultipleLocator(sx))
        a.yaxis.set_major_locator(MultipleLocator(sy))
        a.tick_params(length=0,pad=7,labelsize=10)
        a.grid(axis="y",color=grid,linewidth=.85)
        a.spines[["top","right","left"]].set_visible(False)
        a.spines["bottom"].set_color(grid)
        a.set_xlabel("拍内时间  (ms)",loc="right",labelpad=5,fontsize=10)
        return a
    entire=axes([.075,.538,.501,.247],"A    全拍窦压", (0,1000),(70,121),200,10,"压力  (mmHg)")
    flow=axes([.671,.538,.285,.247],"B    主动脉瓣反流与关闭", (300,355),(-200,45),10,50,"流量  (mL/s)")
    detail=axes([.075,.145,.881,.265],"C    关瓣后五组谷峰", (325,425),(102,116),10,2,"压力  (mmHg)")
    entire.axvspan(325,425,color="#e4f1f2",zorder=-1)
    flow.axhline(0,lw=1,color="#9dadbd")
    for key,color in colors.items():
        y=x[x["case"]==key]
        ms=y["phase_s"]*1000
        entire.plot(ms,y["P_AO"],color=color,lw=1.9)
        for ax,signal,lo,hi in [(flow,"Q_AV",299,356),(detail,"P_AO",324,426)]:
            ix=(ms>=lo)&(ms<=hi)
            ax.plot(ms[ix],y[signal][ix],color=color,lw=2.15)
        tc=float(metrics[key]["closed_ms"])
        flow.plot(tc,0,"o",ms=5.8,mec="white",mew=.8,color=color,zorder=5)
        detail.axvline(tc,ls=(0,(3,4)),lw=1.1,alpha=.75,color=color)
    entire.scatter(t[good],p[good],s=16,fc="white",ec=orange,lw=1,zorder=5)
    detail.errorbar(t[close],p[close],xerr=2,yerr=1,ls="none",ecolor="#dfae89",capsize=2,
                    elinewidth=.9,marker="o",ms=5.8,mec=orange,mfc="white",mew=1.4,zorder=4)
    detail.text(.009,.06,"关瓣时刻",transform=detail.transAxes,color=sub,fontsize=10)
    for key,y0 in [("original",.68),(case,.55)]:
        flow.text(.965,y0,f'{float(metrics[key]["closed_ms"]):.1f} ms',
                  transform=flow.transAxes,ha="right",color=colors[key],fontsize=10)
    note=("拟合例根据窦压误差从九组试验中选出，不用于独立验证。" if exploratory else
          "校准只用了左室峰压与主动脉瓣反流峰值。")
    fig.text(.075,.037,"空心圆为主动脉窦压估读值。图 C 误差棒示意 ±2 ms 和 ±1 mmHg 的读图尺度。"+note,color=sub,fontsize=10.5)
    stem="fitted" if exploratory else "pressure"
    fig.savefig(HERE/(stem+".svg"),metadata={"Date":None})
    fig.savefig(HERE/(stem+".png"),dpi=145)
    plt.close(fig)

if __name__=="__main__":
    main()
    main(True)
