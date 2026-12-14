// Strict reader for the exact uncompressed ZIP emitted by Jobs.evidence_zip.
// No general-purpose extraction, decompression, filesystem writes, or network.
import {checkEvidenceReport} from "./native_evidence_verifier.js";
const require=(ok,msg)=>{if(!ok)throw Error(msg);};
const REPORT="native-computation-report.json";
const ALLOWED=new Set([REPORT,"graph.json","manifest.json","complete.json","interfaces.csv","fields.csv","lumped.csv","ledger.csv","exchanges.csv","periodic.json","periodic_last.csv","periodic_previous.csv","periodic_channels.csv","periodic_labels.csv","periodic_history.csv"]);
export const MAX_EVIDENCE_ZIP_BYTES=80*1024*1024+65536;
const CRC_TABLE=Uint32Array.from({length:256},(_,n)=>{let c=n;for(let k=0;k<8;k++)c=c&1?0xedb88320^(c>>>1):c>>>1;return c>>>0;});
export function crc32(bytes){
    let c=0xffffffff;
    for(let i=0;i<bytes.length;i++)c=CRC_TABLE[(c^bytes[i])&255]^(c>>>8);
    return (c^0xffffffff)>>>0;
}
export function readNativeEvidenceZip(raw){
    require(raw instanceof ArrayBuffer&&raw.byteLength>=22&&raw.byteLength<=MAX_EVIDENCE_ZIP_BYTES,"证据 ZIP 大小无效或超过限额");
    const bytes=new Uint8Array(raw),v=new DataView(raw),u16=p=>v.getUint16(p,true),u32=p=>v.getUint32(p,true);
    const e=raw.byteLength-22;
    // The server emits a single-volume ZIP32 archive without comments,
    // extra fields, data descriptors, encryption, or compression.
    require(u32(e)===0x06054b50&&u16(e+4)===0&&u16(e+6)===0&&u16(e+20)===0,"仅支持 EON 原生无压缩 ZIP32 证据包");
    const count=u16(e+10),cdSize=u32(e+12),cdStart=u32(e+16);
    require(count>=2&&count<=ALLOWED.size&&u16(e+8)===count&&cdStart+cdSize===e,"无效 ZIP 中央目录");
    const entries=new Map(),regions=[];
    let p=cdStart;
    const readName=(start,length)=>{
        require(length>=1&&length<=64&&start+length<=e,"无效 ZIP 文件名长度");
        const name=String.fromCharCode(...bytes.subarray(start,start+length));
        require(ALLOWED.has(name),"不支持的证据 ZIP 成员："+name);
        return name;
    };
    for(let i=0;i<count;i++){
        require(p+46<=e&&u32(p)===0x02014b50,"中央目录条目损坏");
        const flag=u16(p+8),method=u16(p+10),crc=u32(p+16),packed=u32(p+20),size=u32(p+24),n=u16(p+28),extra=u16(p+30),comment=u16(p+32),offset=u32(p+42);
        require((flag===0||flag===0x800)&&method===0&&packed===size&&extra===0&&comment===0&&u16(p+34)===0,"不支持压缩、加密、扩展字段或多卷 ZIP");
        require(p+46+n<=e,"中央目录文件名越界");
        const name=readName(p+46,n);
        require(!entries.has(name),"重复 ZIP 文件名："+name);
        // No overlap or out-of-bounds reads, including forged ZIP64 offsets.
        require(offset+30<=cdStart&&u32(offset)===0x04034b50,"无效 ZIP 本地文件头");
        require(u16(offset+6)===flag&&u16(offset+8)===method&&u32(offset+14)===crc&&u32(offset+18)===packed&&u32(offset+22)===size&&u16(offset+26)===n&&u16(offset+28)===0,"本地头与中央目录不一致："+name);
        const start=offset+30+n,end=start+size;
        require(start<=cdStart&&end<=cdStart&&readName(offset+30,n)===name,"ZIP 成员边界或文件名不一致："+name);
        require(name===REPORT?size<=16*1024*1024:size<=64*1024*1024,"ZIP 成员超过大小限制："+name);
        entries.set(name,{name,size,start,end,crc});
        regions.push({offset,end});
        p+=46+n;
    }
    require(p===e&&entries.has(REPORT),"ZIP 目录不完整或缺少原生计算报告");
    regions.sort((a,b)=>a.offset-b.offset);
    let cursor=0;
    for(const r of regions){require(r.offset===cursor,"ZIP 成员重叠或存在未登记字节");cursor=r.end;}
    require(cursor===cdStart,"ZIP 数据区与目录不一致");
    const reportEntry=entries.get(REPORT);
    require(crc32(bytes.subarray(reportEntry.start,reportEntry.end))===reportEntry.crc,"ZIP 报告 CRC32 不匹配");
    const report=JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(bytes.subarray(reportEntry.start,reportEntry.end)));
    const inventory=checkEvidenceReport(report),expected=Object.keys(inventory);
    require(entries.size===expected.length+1&&expected.every(name=>entries.has(name)),"ZIP 原始文件与报告清单不一致");
    let total=0;
    const files=expected.map(name=>{
        const entry=entries.get(name);total+=entry.size;
        require(entry.size===inventory[name].bytes,"ZIP 文件长度与报告不一致："+name);
        // Verify the ZIP container on read, then the independent SHA-256
        // and metadata checks are performed by verifyEvidence().
        return {name,size:entry.size,arrayBuffer:async()=>{
            require(crc32(bytes.subarray(entry.start,entry.end))===entry.crc,"ZIP CRC32 不匹配："+name);
            return raw.slice(entry.start,entry.end);
        }};
    });
    require(total<=64*1024*1024,"ZIP 原始证据超过64 MiB");
    return {report,inventory,files};
}
