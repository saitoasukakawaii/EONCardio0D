const units=Object.freeze({
  "pressure_pa": {
    "label": "mmHg",
    "scale": 0.007500615758456563,
    "alternate": "pressure_mmhg"
  },
  "volume_m3": {
    "label": "mL",
    "scale": 1000000,
    "alternate": "volume_ml"
  },
  "flow_m3_s": {
    "label": "mL/s",
    "scale": 1000000,
    "alternate": "flow_ml_s"
  },
  "area_m2": {
    "label": "mm²",
    "scale": 1000000,
    "alternate": "area_mm2"
  },
  "interface_pressure_pa": {
    "label": "mmHg",
    "scale": 0.007500615758456563,
    "alternate": "interface_pressure_mmhg"
  },
  "interface_inward_flow_m3_s": {
    "label": "mL/s",
    "scale": 1000000,
    "alternate": "interface_inward_flow_ml_s"
  }
});
export const referenceUnits=units;
const numeric=value => {
    const s=typeof value==="string"?value.trim():value;
    if(typeof s!=="number"&&(typeof s!=="string"||!/^[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?$/.test(s)))throw Error("非数值或空值");
    const n=Number(s);if(!Number.isFinite(n))throw Error("非有限数值");return n;
};
function checkedSeries(points){
    if(!Array.isArray(points)||points.length<2||points.length>100000)throw Error("波形需包含 2–100000 个采样点");
    return points.map((p,i)=>{
        if(!Array.isArray(p)||p.length!==2)throw Error("无效采样点");
        const t=numeric(p[0]),v=numeric(p[1]);
        if(i&&t<=numeric(points[i-1][0]))throw Error("相位必须严格递增，不允许重复或乱序");
        return [t,v];
    });
}
export function parseReference(text,kind){
    if(typeof text!=="string"||text.length>4*1024*1024)throw Error("参考 CSV 超过 4 MiB");
    const u=Object.hasOwn(units,kind)?units[kind]:null;if(!u)throw Error("不支持该物理量");
    const lines=text.replace(/^\uFEFF/,"").trim().split(/\r?\n/);
    const header=lines.shift().split(",").map(s=>s.trim());
    if(header.length!==2||header[0]!=="phase_s"||![kind,u.alternate].includes(header[1]))throw Error("CSV 表头须为 phase_s,"+kind+" 或 phase_s,"+u.alternate);
    const scale=header[1]===kind?u.scale:1;
    if(lines.length>100000)throw Error("参考采样点超限");
    const points=checkedSeries(lines.map(line=>{
        const cells=line.split(",");if(cells.length!==2)throw Error("每行须恰好两列");
        return [numeric(cells[0]),numeric(cells[1])*scale];
    }));
    return {column:header[1],unit:u.label,points};
}

export function nativeSeries(rows,channel,kind){
    if(!Object.hasOwn(units,kind))throw Error("不支持该原生物理量");
    return checkedSeries(rows.map(r=>[numeric(r.phase_s),numeric(r[channel])*units[kind].scale]));
}

export function compareWaveforms(native,reference,offset=0){
    const sim=checkedSeries(native),ref=checkedSeries(reference),shift=numeric(offset);
    const pairs=[];let j=0,maxNativeGap=0;
    for(const [phase,value] of ref){
        const t=phase+shift;if(!Number.isFinite(t))throw Error("相位偏移溢出");
        if(t<sim[0][0]||t>sim.at(-1)[0])continue;
        while(j<sim.length-2&&sim[j+1][0]<t)j++;
        const [a,x]=sim[j],[b,y]=sim[j+1];
        const width=b-a;if(!Number.isFinite(width)||width<=0)throw Error("原生相位跨度无效");
        if(t!==a&&t!==b)maxNativeGap=Math.max(maxNativeGap,width);
        const w=(t-a)/width,pred=x*(1-w)+y*w,err=pred-value;
        if(![pred,err].every(Number.isFinite))throw Error("插值数值溢出");
        pairs.push({phase_s:t,reference_phase_s:phase,reference:value,simulation:pred,error:err});
    }
    if(pairs.length<2)throw Error("重叠范围不足两个参考采样点");
    const n=pairs.length,maxAbs=pairs.reduce((m,p)=>Math.max(m,Math.abs(p.error)),0);
    let scaledSq=0,scaledAbs=0,scaledBias=0;
    if(maxAbs>0)for(const p of pairs){const e=p.error/maxAbs;scaledSq+=e*e;scaledAbs+=Math.abs(e);scaledBias+=e;}
    const duration=ref.at(-1)[0]-ref[0][0],matchedDuration=pairs.at(-1).phase_s-pairs[0].phase_s;
    if(!Number.isFinite(duration)||!Number.isFinite(matchedDuration)||duration<=0||matchedDuration<=0)throw Error("相位跨度无效");
    return {method:"linear_native_at_reference_samples_no_extrapolation",offset_s:shift,reference_samples:ref.length,matched_samples:n,
        sample_coverage:n/ref.length,reference_span_s:duration,matched_span_s:matchedDuration,max_native_interpolation_gap_s:maxNativeGap,
        rmse:maxAbs*Math.sqrt(scaledSq/n),mae:maxAbs*(scaledAbs/n),bias:maxAbs*(scaledBias/n),max_abs_error:maxAbs,pairs};
}
