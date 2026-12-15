import {createWorkbenchOnboarding} from "./workbench_onboarding.js";

const $=id=>document.getElementById(id);
const page=document.querySelector("script[data-guide]").dataset.guide;
const tracks={
    index:[
        ["examples","选择循环模型","用内置模型开始练习，或打开自己的 YAML、JSON 或 .eon 工程。切换前先保存当前修改。"],
        ["palette","认识模块与端口","从模块库添加元件，在画布按入口和出口连接。实线连接血流，机械耦合需核对心腔配对。"],
        ["params","读公式，核对参数","单击画布上的元件。按右侧公式核对阻力、顺应性和初值。0D 常用 mmHg、mL 和 s。"],
        ["settings","设置周期精度","在求解设置中核对心率、每拍步数和连续达标拍数。每拍时长 T = 60 / HR 秒。"],
        ["run","运行并检查收敛","确认求解器可用，手动点击运行仿真。先看警告和周期误差，再查看末拍波形或压力容积环。"],
        ["more","分别保存工程与结果","从保存菜单保留布局和 .eon 工程。结果区可导出 CSV，通过科研绘图与导出生成图片。"]
    ],
    transient:[
        ["backend","选择瞬态后端","按网络、反馈和事件选择后端。瞬态从初值按绝对时间推进，保留过渡过程。"],
        ["duration","确定时间窗口","时长用秒，输出间隔 Δt = 1 / 输出频率。积分步长和控制器采样间隔分别设置。"],
        ["network","准备模型","使用从 0D 画布转入的网络或载入示例。先保留已有配置。"],
        ["run","运行瞬态计算","检查求解器状态和参数范围，再手动运行。若失败，先查看下方消息。"],
        ["signal","截取并查看波形","计算成功后选择信号和时间范围，移动游标查看采样值。对照事件表确认变化时刻。","message"],
        ["export","保存本次试验","导出瞬态配置 JSON。另存波形、事件与摘要，在曲线旁选择科研绘图与导出。"]
    ],
    "phase-inverse-job":[
        ["example","准备反演任务","先载入示例或打开任务 JSON。已有修改请先导出。"],
        ["backend","选择优化后端","根据下方说明核对后端支持的变量、梯度和限制。"],
        ["model","检查分相模型","核对支路名称、各相持续时间、步数和开放支路，编辑后应用模型。"],
        ["add-variable","限定拟合变量","指定对象、作用相位和上下界。阻力与顺应性按乘法变化，参考容积按加法变化。"],
        ["add-observation","划分观测","逐项核对相位、时间、通道和权重。训练数据用于拟合，留出数据用于独立比较。"],
        ["check","校验并导出","检查任务和计算预算。通过后导出 JSON，交给本地原生反演任务服务显式提交。"]
    ],
    "phase-inverse-run":[
        ["status","确认本地服务","核对当前工作区和服务状态。首次连接失败可重连。"],
        ["job","选择任务","使用编辑器检查并导出的任务 JSON，保留原文件供结果核对。"],
        ["submit","显式提交一次","确认变量范围及计算预算后点提交。提交后先记录作业 ID，避免重复求解。"],
        ["refresh","跟踪作业","刷新列表核对作业 ID 与运行状态。断开连接后先重连核对。"],
        ["jobs","检查终止状态","仅对运行中的作业按需取消。失败或取消后请保留诊断。","current"],
        ["jobs","保存已发布文件","下载原任务与报告，在原生结果诊断页配对检查参数和留出观测。","refresh"]
    ],
    "phase-inverse-result":[
        ["job","载入原任务","选择实际提交的任务，保持模型和观测定义不变。"],
        ["report","配对输出报告","选择同一作业产生的原生报告。EONOpt 独立报告使用另一查看器。"],
        ["inspect","检查一致性","手动核对任务和报告。若提示不匹配，请重新选择原始文件。"],
        ["variables","检查参数约束","检查拟合坐标、梯度、边界和秩。留意可能无法独立辨识的参数。","status"],
        ["group","比较离散观测","按角色和通道筛选。比较实际观测与预测点，避免把稀疏采样当作连续信号。","status"],
        ["export","保存诊断","导出诊断表。图旁可另存散点图，复现时仍需任务和原始报告。","status"]
    ],
    "inverse-report":[
        ["report-file","打开本地报告","选择 EONOpt 的 inverse_report.json。报告仅在当前浏览器解析。"],
        ["report-status","查看终止原因","检查是否收敛、达到预算或停滞，结合实际求解次数判断。"],
        ["#report-content h2:nth-of-type(1)","检查参数变化","逐行对照初值与估计值。单位沿用原问题，结合局部标准差理解不确定性。","report-status"],
        ["#report-content h2:nth-of-type(2)","对比留出指标","分别对比训练与留出目标函数的前后变化，检查泛化表现。","report-status"],
        ["#report-content h2:nth-of-type(3)","阅读协方差","对角线给出局部方差，非对角线反映参数联动。局部近似无法证明全局唯一性。","report-status"],
        ["#report-content h2:nth-of-type(4)","复核目标函数","检查接受迭代的趋势。存在迭代记录时可在本地导出曲线，保留原报告。","report-status"]
    ],
    suite:[
        ["plan-file","配对 EONOpt 输入","选择计划和对应的 problem 文件，先验证两者的摘要。"],
        ["inverse-task-select","选择受管反演任务","选择本机已登记的任务，刷新状态，确认工作目录和历史输出。"],
        ["inverse-native-prepare","准备并运行","先准备，再按需点击运行。已有作业可先检查恢复信息和审核记录。"],
        ["inverse-native-verify","核对原生输出","验证后查看结果并下载证据。检查收敛和留出表现。"],
        ["med-mesh-select","从影像交接至网格","选择登记的影像任务。核对来源后再生成网格，完成后复查输出。"],
        ["med-network-files","转入血管网络","按页面要求选择网络文件，核对尺度和边界，生成预览并检查编译结果后再转入联合工作台。"]
    ],
    evidence:[
        ["evidence-zip","选择原生证据","可直接打开 native_evidence.zip。也可按下一步选择分散文件。"],
        ["evidence-report","确定计算报告","分散复核时选择原始报告，保留当前工程和计算标识。"],
        ["evidence-files","补齐清单","选择报告清单要求的全部原始文件，保留原名与内容。"],
        ["evidence-verify","执行本地核对","检查长度、哈希和完成信息。缺失时请重新定位原始文件。"],
        ["evidence-status","阅读复核结论","完整性通过仅说明文件符合清单，数值收敛和模型适用性需要另行判断。"],
        ["evidence-export","留存复核结果","导出复核记录，与原始证据及模型一同保存。"]
    ]
};
const launcher=document.createElement("button");
launcher.id="onboarding-open";launcher.type="button";launcher.textContent="新手引导";
if(page==="index")$("help").before(launcher);
else document.querySelector("header,body>nav").append(launcher);
const steps=tracks[page].map(([target,title,description,fallback])=>({target,title,description,fallback,
    state:"引导只标出操作位置。读取文件、修改模型和运行任务均由你决定。"}));
const guide=createWorkbenchOnboarding({steps,key:"eon-guide-"+page+"-v1",getState(i){
    if(page==="transient"&&i===2){
        const backend=$("backend").value;
        if(backend==="cvsim21_events")return {target:"control",title:"配置 CVSim-21",description:"核对反馈采样、体位角度和起始时刻。计算时长应覆盖要观察的倾斜过程。"};
        if(backend.includes("feedback"))return {target:"bound-dt",title:"配置命名反馈",description:"核对压力传感节点、执行器和控制间隔。使用节点原名，注意增益单位及延迟。"};
    }
    const control=$(steps[i].target);
    if(control?.disabled)return {state:"此操作当前不可用。请先核对运行时、输入文件或前一步的结果。",tone:"attention"};
    return {};
}});
$("backend")?.addEventListener("change",guide.refresh);
