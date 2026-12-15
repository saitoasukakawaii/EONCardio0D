// Read-only EONOpt result import. No fetch, command execution or model edits.
const LIMIT = 16 * 1024 * 1024;
const finite = Number.isFinite;
const check = (condition, message) => { if (!condition) throw new Error(message); };
const vector = (v, n) => Array.isArray(v) && v.length === n && v.every(finite);
const metricNames = ['data_objective_initial', 'data_objective_final', 'holdout_initial', 'holdout_final', 'actual_solver_calls'];

export function parseInverseReport(text) {
  check(typeof text === 'string' && text.length <= LIMIT, '报告超过大小限制');
  const r = JSON.parse(text);
  check(r && r.schema === 1 && Array.isArray(r.names), '不支持的报告版本');
  const n = r.names.length;
  check(n > 0 && n <= 32 && new Set(r.names).size === n && r.names.every(s => typeof s === 'string' && s.length > 0 && s.length <= 256), '参数名称无效');
  const c = r.calibration, p = r.posterior;
  check(c && p && vector(r.initial,n) && vector(c.parameters,n) && vector(p.standard_deviation,n), '参数或后验维度错误');
  check(p.standard_deviation.every(x => x > 0) && Array.isArray(p.covariance) && p.covariance.length === n && p.covariance.every(v => vector(v,n)), '后验协方差无效');
  for (let i=0;i<n;i++) {
    check(p.covariance[i][i] > 0 && Math.abs(Math.sqrt(p.covariance[i][i])-p.standard_deviation[i]) <= 1e-8*p.standard_deviation[i], '后验标准差与协方差不符');
    for (let j=0;j<i;j++) {
      const a=p.covariance[i][j], b=p.covariance[j][i], scale=Math.max(Math.abs(a),Math.abs(b),p.standard_deviation[i]*p.standard_deviation[j],1e-300);
      check(finite(scale) && Math.abs(a/scale-b/scale) <= 1e-7, '后验协方差不对称');
    }
  }
  check(metricNames.every(k => finite(r[k]) && r[k] >= 0) && Number.isSafeInteger(r.actual_solver_calls), '目标函数或计算次数无效');
  check(['converged','evaluation_limit','iteration_limit','stalled'].includes(c.reason), '未知终止状态');
  check(Array.isArray(c.trace) && c.trace.length <= 1000 && c.trace.every(t => t && Number.isSafeInteger(t.iteration) && t.iteration > 0 && finite(t.objective) && t.objective >= 0), '迭代记录无效');
  return {names:r.names, initial:r.initial, recovered:c.parameters, sd:p.standard_deviation, covariance:p.covariance, reason:c.reason,
    metrics:metricNames.map(k => r[k]), trace:c.trace.map(t => [t.iteration,t.objective])};
}

function table(document, headers, rows) {
  const t=document.createElement('table'), head=t.createTHead().insertRow(), body=t.createTBody();
  for(const value of headers){const cell=document.createElement('th');cell.textContent=value;head.append(cell);}
  for(const row of rows){const tr=body.insertRow();for(const value of row)tr.insertCell().textContent=typeof value==='number'?value.toPrecision(8):value;}
  return t;
}
export function mountInverseReport(document) {
  const input=document.getElementById('report-file'), status=document.getElementById('report-status'), output=document.getElementById('report-content');
  let generation=0;
  input.addEventListener('change',async()=>{
    const token=++generation, file=input.files[0];output.replaceChildren();
    if(!file){status.textContent='请选择报告';return;}
    try{
      check(file.size<=LIMIT,'报告超过 16 MiB');
      const report=parseInverseReport(await file.text());if(token!==generation)return;
      status.textContent='已读取；终止状态：'+report.reason+'（不等同于验收通过）';
      const section=(title,headers,rows)=>{const h=document.createElement('h2');h.textContent=title;output.append(h,table(document,headers,rows));};
      section('反演参数',['参数','初始值','估计值','局部标准差'],report.names.map((n,i)=>[n,report.initial[i],report.recovered[i],report.sd[i]]));
      section('训练与留出验证',['指标','数值'],metricNames.map((n,i)=>[n,report.metrics[i]]));
      section('局部高斯协方差',['参数',...report.names],report.covariance.map((v,i)=>[report.names[i],...v]));
      section('接受迭代',['迭代','目标函数'],report.trace);
      if(report.trace.length && typeof window!=="undefined"){
        const button=document.createElement("button");button.textContent="科研绘图与导出";
        button.onclick=async()=>{const {openFigure}=await import("./research_plot.js");
          if(token===generation)openFigure({localOnly:true,title:"EONOpt · 接受迭代",xlabel:"迭代",ylabel:"目标函数",
            series:[{name:"目标函数",p:report.trace}]});};
        output.append(button);
      }
    }catch(error){if(token===generation)status.textContent='读取失败：'+error.message;}
  });
}
if(typeof document!=='undefined')mountInverseReport(document);
