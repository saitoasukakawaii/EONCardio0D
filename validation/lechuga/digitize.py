"""Read reviewed Fig. 4 pixel selections and trace Fig. 6 of Lechuga et al.
DOI 10.1002/cph4.70102, CC BY 4.0. See accompanying notes for the source.
"""
import argparse
import csv
from pathlib import Path

import numpy as np
from PIL import Image


# Pixel coordinates use the center of the top left pixel as (0,0).
# x at t=0, px/s, last visible waveform x, y at minimum, y at maximum,
# P axis lower and upper bounds (mmHg), Q axis maximum (mL/s).
AXES = {
    4:  (378.25, 452.7, 840.0, 564.4, 183.6, 20, 70, 400),
    11: (1127.6, 447.5, 1589.0, 546.0, 165.6, 20, 45, 500),
    20: (378.25, 577.7, 834.5, 1128.7, 748.3, 20, 50, 300),
    23: (1127.6, 577.7, 1539.5, 1128.7, 748.3, 10, 25, 400),
}

# Clinical PAP (x,y) guides. Sample columns in the indicated intervals,
# choosing the nearest blue band center. Omit red occlusions.
PAP = {
    4: [
        "381,517 390,514 400,502 414,473 424,445 435,410 438,401",
        "450,359 454,345 464,315 474,284 486,258 490,253",
        "508,242 514,243 524,251 534,265 544,286 554,315 564,343 574,370 "
        "584,386 594,399 604,410 614,421 624,428 644,440 664,453 684,461 "
        "714,474 744,486 764,492 794,499 814,507 838,518",
    ],
    11: [
        "1131,472 1139,467 1153,440 1163,412 1171,382",
        "1183,347 1193,310 1203,282 1213,255 1223,235 1227,229",
        "1239,216 1252,208 1263,206 1273,209 1293,220 1303,230 1313,242 "
        "1333,270 1353,294 1373,307 1393,321 1413,344 1433,373 1453,405 "
        "1473,430 1483,439 1503,452 1533,464 1563,473 1587,479",
    ],
    20: [
        "381,1108 388,1101 394,1084 404,1049 414,1005 424,956 434,908 444,865",
        "464,800 474,781 478,777",
        "491,766 500,766 514,774 524,785 534,799 544,816 554,837 564,864 "
        "574,890 584,917 594,939 604,954 614,968 634,991 654,1010 "
        "684,1037 714,1059 744,1078 774,1091 804,1100 832,1110",
    ],
    23: [
        "1130,1066 1135,1054 1143,1026 1153,976 1160,936",
        "1180,838 1190,809 1203,792 1213,784 1223,775 1229,770",
        "1240,768 1253,777 1263,794 1273,808 1283,828 1293,851 1303,876 "
        "1313,902 1323,926 1333,946 1343,960 1363,979 1383,996 "
        "1403,1013 1433,1036 1463,1057 1483,1068 1493,1071 1513,1071 1537,1075",
    ],
}

# Manually selected solid-flow stroke centers (x,y), using rows on steep
# edges and columns at peaks and baselines. Stationary baselines are
# recorded within the width of the colored line, without extrapolation.
FLOW = {
    4: """381,564 390,564 400,564 410,564 420,564 426,564
     429.5,549 433.5,513 436.5,477 439.5,441 442,405 445,369 448.5,333
     450.5,315 451.5,303 453,283 455.5,271 457.5,251 460,235 462,219
     464,207 466.5,195 469,190 472,186.5 475,187 478,191
     481,199 484,211 487.5,223 491,235 494,247 497.5,259 500.5,271 504,283
     508.5,295 513,307 518,319 525.5,331 532,345 539,357 544.5,369
     550.5,381 555.5,393 560.5,405 564.5,417 568.5,429 571.5,441
     574.5,453 577.5,465 580.5,477 583.5,489 585.5,501 588,513 590.5,525
     593,537 595.5,549 599,559 605,564 615,564 625,564 635,564 645,564
     655,564 665,564 675,564 685,564 695,564 705,564 715,564 725,564
     735,564 745,564 755,564 765,564 775,564 785,564 795,564 805,564
     815,564 825,564 835,564""",
    11: """1130,545 1140,545 1149,545 1154,531 1156.5,519 1158.5,507
     1160,495 1161.5,483 1164.5,459 1167.5,435 1170.5,411 1173.5,387
     1176.5,363 1180,339 1182.5,327 1185,315 1188,303 1191.5,291
     1195,279 1199,267 1203.5,255 1208,243 1214,231 1218,225 1222,219
     1225,216 1228,215 1231,216 1235,220 1239,225 1242,233 1246.5,244
     1252,255 1256.5,267 1261.5,279 1265.5,291 1270.5,303 1274.5,315
     1278.5,327 1282.5,339 1287.5,351 1290.5,363 1294.5,375 1298.5,387
     1302,399 1305,411 1308.5,423 1311,435 1314.5,447 1317,459
     1320.5,471 1323.5,483 1327.5,495 1332.5,507 1337.5,519 1342.5,531
     1347,540 1353,545 1363,545 1373,545 1383,545 1393,545 1403,545
     1413,545 1423,545 1433,545 1443,545 1453,545 1463,545 1473,545 1483,545
     1493,545 1503,545 1513,545 1523,545 1533,545 1543,545 1553,545 1563,545
     1573,545 1583,545""",
    20: """381,1127.5 391,1127.5 401,1127.5 411,1127.5 418,1127.5
     421.5,1114 423.5,1102 426,1090 427.5,1078 431.5,1054 433.5,1030
     436.5,1006 440,970 444,934 445.5,922 448,898 450.5,874 453.5,850
     455.5,838 457,820 459,804 460.5,792 463,784 465,776 466.5,768
     470,762 473,759.5 476,762 480,768 484.5,780 489,792 493.5,804
     497.5,816 501.5,828 505.5,840 511,852 515.5,864 521.5,876 529,888
     537,900 546,912 554.5,924 563,936 570.5,948 577,960 583.5,972
     590,984 595,996 599,1008 603.5,1020 607.5,1032 611,1042 615,1054
     618.5,1066 622,1078 625.5,1090 629.5,1102 634.5,1114 640,1122
     650,1127 660,1127.5 670,1127.5 680,1127.5 690,1127.5 700,1127.5
     710,1127.5 720,1127.5 730,1127.5 740,1127.5 750,1127.5 760,1127.5
     770,1127.5 780,1127.5 790,1127.5 800,1127.5 810,1127.5 820,1127.5 830,1127.5""",
    23: """1130,1126.5 1137,1126.5 1143,1126.5 1144.5,1114 1146.5,1090
     1149,1066 1151.5,1042 1154,1018 1156.5,994 1159,970 1162,946
     1164.5,922 1167.5,898 1170,874 1173.5,850 1175.5,838 1179,822
     1182.5,806 1187,790 1192.5,778 1196,773 1200,768 1205,764
     1210,762 1215,759.5 1220,758.5 1225,760 1230,763 1236,771
     1241.5,782 1245.5,794 1249.5,806 1252.5,818 1255.5,830 1258.5,842
     1261,854 1263.5,866 1266.5,878 1269.5,890 1272.5,902 1275,914
     1278.5,926 1281,938 1284,950 1287,962 1289.5,974 1292,986 1294,998
     1296.5,1010 1299,1022 1301.5,1034 1304.5,1046 1307.5,1058
     1310.5,1070 1314.5,1082 1317.5,1094 1321,1106 1325,1118
     1331,1125 1340,1126.5 1350,1126.5 1360,1126.5 1370,1126.5 1380,1126.5
     1390,1126.5 1400,1126.5 1410,1126.5 1420,1126.5 1430,1126.5 1440,1126.5
     1450,1126.5 1460,1126.5 1470,1126.5 1480,1126.5 1490,1126.5 1500,1126.5
     1510,1126.5 1520,1126.5 1530,1126.5 1538,1126.5""",
}

# Reviewed visible dashes only. Two points on most isolated long dashes,
# one on short fragments. Time is not sampled uniformly.
DASH_P = {
    4: """382,506 390,509 418,516.5 426,519 441,464.5 442.2,455 445.5,427.5
     446.6,417.1 450.8,390.1 452.8,379.1 457.5,352 460,345 465,328
     482,257 486,250 497.3,241.5 525,254 528,259 539,280 543,291
     556,327 561,341 571,374 575,384 592,401 598,405 625.5,419.8
     635,424.8 660.5,437.2 670,441.5 695.5,452.8 705,456.8 724,465
     751,475.2 761.5,479.5 787.9,488.6 798,492.2 824.1,500.4 832.9,503.6""",
    11: """1131,463 1142,466 1170.1,475.4 1179,478 1194.4,465.9 1196.4,454.9
     1200.6,428.1 1202.5,417.5 1206.6,390.1 1208.6,379.1 1213.5,351.5
     1215.5,341 1220.5,314.5 1222.5,306 1228.5,279.5 1231.4,268.9
     1239.5,242 1252,214 1259,204 1282,203 1291,211 1306,238 1310,246
     1320.2,269 1326,279 1342.3,301 1349.5,309.5 1360,321.5 1381,341
     1389,348 1411,365.5 1420.1,372.4 1445,389 1453,395 1473.1,407.4
     1498,421 1508,426 1533.1,438.4 1543,442.8 1568,453 1578,457.2""",
    20: """382,1095 392,1098 417.1,1106.4 429,1110 436.7,1084.5 438.2,1073.9
     440,1061 444.5,1030.5 445.8,1020.1 449.8,993.1 451.5,982 455.6,954.1
     457.5,943 461.6,916.1 463.5,905 465.8,892.1 471.5,862 473.5,851.5
     480,824 482.6,813.1 492,785.5 504,764 510,761 517,762 533,784 537,794
     548,823 552,834 563,863 571,892 576,909 586,935 592,944 609,965
     638,990 649,998 670,1012.5 678.5,1018 702.5,1033 711.5,1038.5
     723.9,1045.3 749.5,1058.5 759,1063.2 772.1,1069.9 798,1080.5
     808.1,1084.2 832,1093""",
    23: """1133,1065 1143,1068 1169.5,1066 1170.5,1057 1173.6,1031.1
     1175.4,1019.9 1179.5,992.5 1180.8,982.1 1184.8,955.1 1186.5,944
     1191,916.5 1192.6,906.1 1195,892 1200.5,862 1202.5,851.5 1209,824
     1211.8,813 1221,785 1226,777 1245,768 1251,774 1264,796 1269,806
     1278,830 1282,842 1290.8,867 1294.4,877.1 1304.5,905 1318,933
     1325,943 1340,964 1349,973 1368,988 1378,995 1404,1010 1415,1016
     1438.1,1025.7 1448,1029.8 1474.1,1040.4 1501,1050.2 1511,1053.8 1537,1063""",
}
DASH_Q = {
    4: """430,537 431,514 432,498 433,463 434,454 435.5,426 436.5,415
     438.5,390 439.5,378 442.5,351 444,328 448.5,296 450,286 454,258
     455.5,247 461,219 480,186.5 485,190 494.2,209.2 500.4,233.1
     503,243.5 509.5,271 511.6,280.9 518,309 521,319 527,341 530,347
     535.6,369.9 538.6,380.9 543.2,409.1 544.5,419 548.5,446.5 550.4,457.1
     555.4,484.1 557,495 559.5,510 564.3,540.5 565.8,550.9 584,564.4 594,564.4""",
    11: """1170,546 1181,546 1190,526 1190.4,515 1191,486.5 1191.4,475
     1191.5,447 1192,436.5 1192.5,405 1193.5,370 1194,359 1195.5,329
     1197,310 1199,279 1202,268 1208,239 1211,229 1228,222 1236,232
     1242,253 1249.3,274.5 1252.2,285.1 1259.4,313.1 1262.2,325.1
     1269,353 1271.5,363.5 1278,390.5 1280.5,401 1287.4,428.1 1290.3,438.5
     1295.6,464.9 1297.6,475.9 1300.8,491.9 1306.8,521.9 1309.2,533.1
     1327,546 1337.5,546""",
    20: """431,1125 432,1095 433,1063 433.5,1055 434,1030 434.5,1019
     435,993 436,982 437,955 438,943 441,916 442,905 444,891 449,860 450,850
     455,820 457,811 465,780 468,773 485,765 492,776 501,805 505,817 512,845
     515,856 519,882 521,892 523.8,905.9 529.6,935.9 532.2,947.1 538.6,973.9
     540.8,983.9 546.4,1011.1 548.4,1022.1 553.6,1048.9 555.8,1059.9
     558.8,1074.9 564.6,1104.9 566.8,1114.9 584.5,1128.7 595,1128.7
     623,1128.7 634,1128.7""",
    23: """1165,1118 1165.5,1080 1166,1061 1166.5,1024 1167,991 1167.4,979.9
     1168,952 1168.5,942 1169,914 1170,889 1174,851 1176,817 1178,810
     1184,785 1187,773 1201,757 1208,762 1212,768 1219.3,792.5
     1221.5,802.5 1228.5,830 1230.6,839.9 1236.5,867 1238.4,877.1
     1243.8,905.9 1249.6,935.9 1251.6,946.9 1256.5,974 1258.7,984.5
     1265.4,1012.1 1267.6,1021.9 1274.5,1049 1277.5,1060 1281.4,1075.1
     1287.2,1105.1 1288.8,1114.9 1305,1128.7 1316,1128.7 1349,1128.7
     1388,1128.7 1427,1128.7 1466,1128.7 1510,1128.7""",
}


def parse(text):
    return np.array([tuple(map(float, pair.split(","))) for pair in text.split()])


def clinical_p(guides, blue):
    for guide in guides:
        gx, gy = parse(guide).T
        for x in np.arange(int(gx[0]), int(gx[-1])+1, 5):
            expected = np.interp(x, gx, gy)
            edges = np.flatnonzero(np.diff(np.r_[False, blue[:, x] > 0.25, False]))
            centers = [(i + j - 1) / 2 for i, j in edges.reshape(-1, 2) if j - i >= 3]
            if centers:
                y = min(centers, key=lambda c: abs(c-expected))
                if abs(y - expected) <= 6:
                    yield x, y


def waveforms(image):
    red = image[:, :, 0].astype(float) - image[:, :, 2]
    for s, axis in AXES.items():
        x0, rate, end, lo, hi, low, high, qmax = axis
        traces = {
            "clinical_pap": np.array(list(clinical_p(PAP[s], -red / 255))),
            "clinical_q": parse(FLOW[s]),
            "model_pap": parse(DASH_P[s]),
            "model_q": parse(DASH_Q[s]),
        }
        for label, points in traces.items():
            pressure = label.endswith("pap")
            assert np.all(np.diff(points[:, 0]) > 0)
            for x, y in points:
                signal = (-1 if pressure else 1) * red[round(y), round(x)]
                if signal < 40:
                    raise ValueError(f"Off-color selection {s}/{label} at {x},{y}")
                frac = (lo-y) / (lo-hi)
                value = low + frac * (high-low) if pressure else frac * qmax
                yield s, label, (x-x0) / rate, (x-x0) / (end-x0), value


def save_waves(image, out):
    with (out / 'figure4.csv').open('w', newline='') as f:
        writer = csv.writer(f, lineterminator='\n')
        writer.writerow(['subject','trace','time_s','phase','value'])
        for s, name, t, phase, value in waveforms(image):
            writer.writerow([s, name, f'{t:.7f}', f'{phase:.7f}', f'{value:.4f}'])


def loops(image, threshold=100):
    """Find left/right stroke centers by row. Interpolate across crossings."""
    red, green, blue = image.astype(float).transpose(2, 0, 1)
    masks = {
        4: red - np.maximum(green, blue) > threshold,
        11: blue - np.maximum(red, green) > threshold,
        20: np.maximum.reduce([red, green, blue]) < threshold,
        23: green - np.maximum(red, blue) > threshold,
    }
    for s, mask in masks.items():
        valid = []
        for y in range(40, 680 if s == 20 else 700):
            start, stop = (425, 625) if s == 20 else (190,820)
            row = mask[y, start:stop]
            indices = np.flatnonzero(np.diff(np.r_[False, row, False])) + start
            if len(indices) < 4:
                continue
            x1, x2 = [(a+b-1)/2 for a,b in [indices[:2], indices[-2:]]]
            if x2-x1 > 10:
                valid.append((y,x1,x2))
        yield s, np.array(valid).T


def save_loops(image, out):
    with (out / "figure6.csv").open("w", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["subject", "edv_ml", "esv_ml", "sv_ml", "sw_j"])
        x_rate = (930.9-132.4) / 200
        y_rate = (696.9-23.1) / 70
        for s, (y, a, b) in loops(image):
            edv = 50 + (max(b)-132.4) / x_rate
            esv = 50 + (min(a)-132.4) / x_rate
            width = b - a
            area_px = np.sum(np.diff(y) * (width[:-1] + width[1:]) / 2)
            sw = area_px * 133.3224e-6 / (x_rate * y_rate)
            writer.writerow([s, f"{edv:.2f}", f"{esv:.2f}", f"{edv-esv:.2f}", f"{sw:.4f}"])


def overlay(image4, image6, out):
    import matplotlib.pyplot as plt

    waves = list(waveforms(image4))
    fig, axs = plt.subplots(2, 2, figsize=(13, 11))
    for s, ax in zip(AXES, axs.flat):
        x0, rate, end, lo, hi, low, high, qmax = AXES[s]
        ax.imshow(image4)
        for label in ("clinical_pap", "clinical_q", "model_pap", "model_q"):
            t, v = np.array([(t, v) for i, n, t, _, v in waves if i == s and n == label]).T
            y = lo-(lo-hi)*((v-low)/(high-low) if label.endswith("pap") else v/qmax)
            color = "lime" if label.startswith("clinical") else "gold"
            ax.scatter(t*rate+x0, y, s=11, c=color, edgecolors="black", lw=0.4)
        ax.set_xlim(x0-18, end+15)
        ax.set_ylim(lo+12, hi-12)
        ax.set_title(f"Subject #{s}")
        ax.axis("off")
    fig.suptitle("Green marks clinical readings, gold marks model readings")
    fig.text(0.5, 0.01, "Digitized from Lechuga et al. (2026), Fig. 4, DOI 10.1002/cph4.70102, CC BY 4.0", ha="center")
    fig.tight_layout(rect=(0, 0.025, 1, 1))
    fig.savefig(out / "figure4_review.png", dpi=135)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(12, 8))
    ax.imshow(image6)
    for _, (y, a, b) in loops(image6):
        for x in (a, b):
            ax.scatter(x[::6], y[::6], s=10, c="gold", edgecolors="black", lw=0.4)
    ax.axis("off")
    ax.set_title("Every sixth selected row of each pressure–volume loop")
    fig.text(0.5, 0.02, "Digitized from Lechuga et al. (2026), Fig. 6, DOI 10.1002/cph4.70102, CC BY 4.0", ha="center")
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    fig.savefig(out / "figure6_review.png", dpi=120)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fig4", type=Path, help="PDF page 8 first lossless RGB raster")
    parser.add_argument("fig6", type=Path, help="PDF page 9 second lossless RGB raster")
    parser.add_argument("--output", default=Path.cwd(), type=Path)
    parser.add_argument("--review", action="store_true", help="produce PNG overlays")
    args = parser.parse_args()
    image4 = np.array(Image.open(args.fig4).convert("RGB"))
    image6 = np.array(Image.open(args.fig6).convert("RGB"))
    if image4.shape != (1243, 2067, 3) or image6.shape != (843, 1382, 3):
        parser.error("Unexpected image dimensions. Use pdfimages on PMC12835583 version 1.")
    args.output.mkdir(exist_ok=True, parents=True)
    save_waves(image4, args.output)
    save_loops(image6, args.output)
    if args.review:
        overlay(image4, image6, args.output)


if __name__ == "__main__":
    main()
