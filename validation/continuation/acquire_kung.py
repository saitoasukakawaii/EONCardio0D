"""Acquire official Kung 2014 v1 dataset without executing unreviewed code.

Only allow the official Mendeley dataset and download URLs provided by its
metadata. Emit acquisition/manifest/source-text receipt; no external secrets.
"""
import argparse
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
import zipfile
from urllib.parse import urlparse
import requests

DOI="10.17632/r654xpb8n2.1"
URL="https://data.mendeley.com/public-api/datasets/r654xpb8n2/files?folder_id=root&version=1"
MAX_BYTES=150*1024*1024
ALLOWED={"data.mendeley.com","api.mendeley.com","api.data.mendeley.com","s3.amazonaws.com","mendeley-data.s3.amazonaws.com","s3-eu-west-1.amazonaws.com","s3.eu-west-1.amazonaws.com","prod-dcd-datasets-public-files-eu-west-1.s3.eu-west-1.amazonaws.com"}
def safe_url(url):
    p=urlparse(url)
    return p.scheme=="https" and (p.hostname in ALLOWED or
            (p.hostname is not None and re.fullmatch(r"[a-z0-9-]+\.s3(?:[.-][a-z0-9-]+)?\.amazonaws\.com",p.hostname)))
def get(url):
    for _ in range(5):
        if not safe_url(url):raise ValueError("Non-approved download host")
        res=requests.get(url,headers={"Accept":"application/json, */*","User-Agent":"EONCardio0D research reproducibility"},timeout=(15,60),stream=True,allow_redirects=False)
        if res.is_redirect:
            from urllib.parse import urljoin
            url=urljoin(url,res.headers["Location"]);res.close();continue
        res.raise_for_status()
        data=bytearray()
        for block in res.iter_content(65536):
            data.extend(block)
            if len(data)>MAX_BYTES:raise ValueError("Dataset exceeds size bound")
        res.close();return bytes(data)
    raise ValueError("Too many redirects")
def descend(value):
    if isinstance(value,list):
        for x in value:yield from descend(x)
    elif isinstance(value,dict):
        if "content_details" in value or "download_url" in value:
            yield value
        for k in ("files","items","data","children"):
            if k in value:yield from descend(value[k])
def inspect_zip(data,report):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        members=[];size=0
        for f in z.infolist():
            path=PurePosixPath(f.filename.replace("\\","/"))
            if path.is_absolute() or ".." in path.parts or len(path.parts)>25:
                raise ValueError("Unsafe archive member")
            size+=f.file_size
            if size>MAX_BYTES*3:raise ValueError("Expanded archive too large")
            members.append(dict(path=f.filename,bytes=f.file_size,crc32=f"{f.CRC:08x}"))
        report["members"]=members
        # Source preview only, never execute or extract archive paths.
        snippets=[]
        for f in z.infolist():
            ext=PurePosixPath(f.filename).suffix.lower()
            if not f.is_dir() and ext in (".m",".f",".f90",".for",".txt",".md",".mexw64",".c",".cpp") and f.file_size<250000:
                raw=z.read(f);snippet=raw.decode("utf-8",errors="replace")
                snippets.append(dict(path=f.filename,sha256=hashlib.sha256(raw).hexdigest(),
                    size_bytes=f.file_size,preview=snippet[:12000] if ext not in (".mexw64",) else "binary"))
                if len(snippets)>=30:break
        report["source_previews"]=snippets
def main(out):
    out.mkdir(parents=True,exist_ok=False)
    receipt=dict(doi=DOI,metadata_url=URL,source_execution=False,
                 license="CC BY 4.0 per public dataset landing page",status="ACQUISITION_BLOCKED",files=[])
    try:
        meta=get(URL);(out/"metadata.json").write_bytes(meta)
        records=list(descend(json.loads(meta)))
        if not records:raise ValueError("No downloadable file records in official metadata")
        for idx,x in enumerate(records):
            details=x.get("content_details",{})
            url=details.get("download_url") or x.get("download_url")
            if not isinstance(url,str):continue
            raw=get(url)
            name=str(x.get("filename",x.get("name","download")))
            row=dict(source_name=name,bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest(),download_host=urlparse(url).hostname)
            if isinstance(details.get("sha256_hash"),str):
                row["publisher_sha256"]=details["sha256_hash"]
                if row["publisher_sha256"].lower()!=row["sha256"]:raise ValueError("Publisher SHA mismatch")
            local=f"download_{idx:02d}.bin";(out/local).write_bytes(raw);row["local_name"]=local
            if zipfile.is_zipfile(io.BytesIO(raw)):inspect_zip(raw,row)
            receipt["files"].append(row)
        if not receipt["files"]:raise ValueError("No archive downloaded")
        receipt["status"]="ACQUIRED_NOT_EXECUTED"
    except (requests.RequestException,ValueError,OSError,zipfile.BadZipFile) as e:
        receipt["reason"]=str(e)
    data=json.dumps(receipt,indent=2,ensure_ascii=True)+"\n";(out/"receipt.json").write_text(data)
    # Emit manifest and bounded text preview for review before any execution.
    print(data[:90000])
    if receipt["status"]!="ACQUIRED_NOT_EXECUTED":raise SystemExit("Official dataset acquisition blocked")
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--out",type=Path,required=True);a=p.parse_args();main(a.out)
