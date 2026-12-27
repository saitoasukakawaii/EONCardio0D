"""Read only the pinned public tables and simulation summaries.

The ZIP is never extracted. No Julia execution, JLD loading or distribution
of the archive in this repository. See protocol.md for source URLs.
"""
import argparse
from collections import Counter
from hashlib import sha256
from io import BytesIO
import json
import math
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZipFile

from spec import (GAIN,JULIA_SHA,LABELS,LOSSES,NAMES,PAPER_SHA,PRINTED,ROUND,
                  TARGET,ZIP_SHA,loss,require,within_printed)


def checked(path,n,digest):
    require(path.stat().st_size==n,"unexpected size of "+path.name)
    data = path.read_bytes()
    require(sha256(data).hexdigest()==digest,"unexpected SHA-256 of "+path.name)
    return data


def paper(path):
    doc = ElementTree.fromstring(checked(path,333001,PAPER_SHA))
    tables = doc.findall(".//table-wrap")

    def rows(i,start):
        return [[float("".join(x.itertext()).strip().replace("−","-")) for x in list(row)[1:]]
                for row in list(tables[i-1].iter("tr"))[start:]]

    table4 = rows(4,2)
    require(tuple(table4[0])==LOSSES and tuple(zip(*table4[1:]))==GAIN,"Table 4")
    table5 = rows(5,2)
    require(tuple(table5[0])==TARGET and tuple(map(tuple,table5[1::2]))==PRINTED,"Table 5")
    return [list(map(float,err)) for err in table5[2::2]]


def source(path):
    raw = checked(path,77729,ZIP_SHA)
    counts = Counter()
    outputs = []
    with ZipFile(BytesIO(raw)) as data:
        def get(name):
            path = "Codes_and_data/personalisation/"+name
            return data.read(path)

        require(sha256(get("iter.jl")).hexdigest()==JULIA_SHA,"Julia check")
        for i in range(1,101):
            records = get(f"files/int_35k_120_r{i}.csv").decode("ascii").splitlines()
            require(len(records)==7,"unexpected optimization log")
            gains = tuple(map(float,records[0].split(",")))
            require(gains in GAIN[1:],"different coefficients")
            counts[(GAIN.index(gains),float(records[1]))] += 1
        require(len(counts)==2,"optimization records")
        for label in LABELS:
            group = []
            for key in NAMES:
                values = list(map(float,get(f"files/averaged_{key}_{label}.csv").splitlines()))
                require(len(values)==15 and all(map(math.isfinite,values)),"summary series")
                group.append(values)
            outputs.append(group)
        timing = tuple(float(get(f"files/averaged_t{name}_base.csv"))
                       for name in ("HR","SV"))
    return outputs,counts,timing


def extrema(series):
    return [max(series[0]),min(series[1]),min(series[2])]


def indices(series):
    return [channel.index(peak) for channel,peak in zip(series,extrema(series))]


def summarize(outputs,counts,timing,errors):
    summary = []
    targets = (*TARGET[:3],505,505)
    for i,group in enumerate(outputs):
        published = PRINTED[i]
        values = extrema(group)
        slots = indices(group)
        # Nominal centers are a diagnostic. The source script uses the
        # actual time mean of the beat markers in each 30-second window.
        centers = (235+30*slots[0],235+30*slots[2])
        report = dict(amplitude=values,index=slots,center_s=centers,
                      csv_magnitude_loss=loss(values),
                      printed_loss=loss(published),
                      minimum_rounded_loss=within_printed(published[:3]),
                      center_loss=loss((*values,*centers),targets),
                      table_time_loss=loss((*values,*published[3:])),
                      relative_errors=errors[i])
        require(max(abs(x-y) for x,y in zip(published,values))<=ROUND,"amplitude rounding")
        if i==0:
            require(tuple(centers)==timing,"baseline times")
            report["file_times"] = timing
        else:
            (objective,count), = [(obj,n) for (j,obj),n in counts.items() if j==i]
            report.update(count=count,objective=objective)
            require(count==(69 if i==1 else 31) and abs(objective-LOSSES[i])<=5e-9,
                    "inconsistent Table 4 group")
        summary.append(report)
    return dict(zip_sha=ZIP_SHA,paper_sha=PAPER_SHA,julia_sha=JULIA_SHA,groups=summary)


def extract(archive,xml,output):
    series,counts,timing = source(archive)
    report = summarize(series,counts,timing,paper(xml))
    with output.open("x",encoding="utf8") as f:
        json.dump(report,f,allow_nan=False,indent=2)
        f.write("\n")
    return series


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive",type=Path)
    p.add_argument("xml",type=Path)
    p.add_argument("output",type=Path)
    args = p.parse_args()
    extract(args.archive,args.xml,args.output)
