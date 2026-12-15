"""Bounded numeric path transport for the local Matplot++ renderer."""
import json
import math
import os
from pathlib import Path
import subprocess
from threading import BoundedSemaphore

_slots = BoundedSemaphore(2)


def executable(root):
    name = "eon-plot.exe" if os.name == "nt" else "eon-plot"
    configured = os.environ.get("EON_PLOT_EXE")
    if configured:
        path = Path(configured)
        return path if path.is_absolute() and path.is_file() else None
    return next((root / part / name for part in ("bin", "", "build-plot", "build-plot/Release")
                 if (root / part / name).is_file()), None)


def render(root, body):
    def number(value):
        if type(value) not in (int, float) or not math.isfinite(value) or abs(value) > 1e100:
            raise ValueError("坐标须为有限数值，绝对值不超过 1e100")
        return float(value)

    if set(body) != {"limits", "series"} or not isinstance(body["limits"], list) or len(body["limits"]) != 4:
        raise ValueError("需要四个坐标边界和绘图序列")
    bounds = list(map(number, body["limits"]))
    x0, x1, y0, y1 = bounds
    series = body["series"]
    if not (x0 < x1 and y0 < y1 and isinstance(series, list) and 1 <= len(series) <= 32):
        raise ValueError("坐标范围无效或曲线超过 32 条")
    parts = [*map(str, bounds), str(len(series))]
    remaining = 40000
    for points in series:
        if not isinstance(points, list) or not 1 <= len(points) <= remaining:
            raise ValueError("请缩小图表范围，每图限 40000 个数据点")
        remaining -= len(points)
        parts.append(str(len(points)))
        for pair in points:
            if not isinstance(pair, list) or len(pair) != 2:
                raise ValueError("数据应为二维坐标对")
            x, y = map(number, pair)
            if not (x0 <= x <= x1 and y0 <= y <= y1):
                raise ValueError("数据超出坐标轴范围")
            parts.extend((str(x), str(y)))
    binary = executable(root)
    if not binary:
        raise ValueError("未配置 Matplot++，请安装绘图组件或使用浏览器绘图")
    if not _slots.acquire(blocking=False):
        raise ValueError("绘图服务忙，请稍后再试")
    try:
        proc = subprocess.run([str(binary)], input=" ".join(parts).encode("ascii"), cwd=binary.parent,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=12,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if proc.returncode or len(proc.stdout) > 2_000_000:
            raise ValueError("Matplot++ 未生成有效图形")
        paths = json.loads(proc.stdout)
        if not isinstance(paths, list) or len(paths) != len(series):
            raise ValueError("绘图序列数量不一致")
        for path, source in zip(paths, series):
            if not isinstance(path, list) or len(path) != len(source) or any(
                    not isinstance(p, list) or len(p) != 2 or not 0 <= number(p[0]) <= 800
                    or not 0 <= number(p[1]) <= 400 for p in path):
                raise ValueError("绘图坐标无效")
        return {"engine": "Matplot++", "paths": paths}
    except subprocess.TimeoutExpired as error:
        raise ValueError("绘图超过 12 秒，请缩小范围") from error
    finally:
        _slots.release()
