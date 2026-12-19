# Windows x64 编译与 GUI

## 直接运行便携包

在 [Windows x64 构建记录](https://github.com/saitoasukakawaii/EONCardio0D/actions/workflows/windows.yml) 打开最近一次成功的运行，下载 Artifacts 下的 `EONCardio0D-windows-x64`。GitHub 下载可能要求登录。若解压后还有一层同名 ZIP，继续解压，直到看到 `EONCardio0D` 文件夹。

双击文件夹中的 **EONCardio0D-GUI.exe**。浏览器会打开拖拽建模页面。运行期间保留控制台窗口，结束时按 Ctrl+C。若浏览器没有自动打开，复制控制台里的本机网址。默认端口为 8765，遇到占用时自动选择空闲端口。换端口后浏览器的自动暂存工程相互独立，可用 .eon 在两者之间转移。

便携版在本机运行 C++ 求解器和浏览器界面。请保留整个目录，尤其是 `runtime`、`gui`、`examples` 和求解器。已内置独立的 CPython 和 PyYAML，无需另外安装 Python 或 Node.js。支持中文和带空格的文件名。[模型搭建和连线说明](../gui/README.md)

在解压后的目录中也可通过 PowerShell 运行。

```powershell
.\EONCardio0D-GUI.exe --no-browser --port 8766
```

单独执行求解器并查看收敛状态。

```powershell
.\eon-cardio0d.exe .\examples\mixed.yaml --out ".\输出结果"
Get-Content -Raw -Encoding UTF8 ".\输出结果\mixed.json" | ConvertFrom-Json
```

退出码 0 表示达到周期收敛条件，1 表示程序或输入错误，2 表示到达周期上限仍未收敛。退出码 2 会保留最后一拍的结果。

## 从源代码编译

准备 64 位 Windows、Git、Visual Studio 2022 或对应的 Build Tools。勾选“使用 C++ 的桌面开发”，包括 MSVC x64、Windows SDK 和 C++ CMake 工具。脚本使用 CMake 3.21 或以上版本。建议在短路径下构建，便于第三方依赖展开源码。首次编译需要联网。

```powershell
git clone https://github.com/saitoasukakawaii/EONCardio0D.git
cd EONCardio0D
.\Build-Windows.cmd
.\Start-GUI.cmd
```

已克隆的仓库可直接在根目录执行最后两条命令。双击 `Start-GUI.cmd` 也可以在首次运行时自动编译。更新源码后再次执行 `Build-Windows.cmd`，以刷新二进制文件和前端资源。编译前应先退出正在使用此构建目录的 GUI。

| 文件 | 用途 |
| --- | --- |
| `build-windows\portable\Release\EONCardio0D\EONCardio0D-GUI.exe` | 启动本地建模和结果页面 |
| `build-windows\portable\Release\EONCardio0D\eon-cardio0d.exe` | 独立命令行程序 |
| `build-windows\portable\Release\EONCardio0D-windows-x64.zip` | 可复制到其他 x64 机器的完整包 |
| `build-windows\Release\eoncardio0d.lib` | C++ 静态库，库用户建议通过 CMake 的 `EON::Cardio0D` 目标链接依赖 |

同样的流程可直接使用 CMake。Visual Studio 是多配置生成器，编译和测试时需明确配置名。

```powershell
cmake -S . -B build-windows -G "Visual Studio 17 2022" -A x64 -DEON_FETCH_DEPS=ON -DEON_WINDOWS_APP=ON
cmake --build build-windows --config Release --parallel 4
ctest --test-dir build-windows -C Release --output-on-failure
cmake --build build-windows --config Release --target windows-package
cmake --build build-windows --config Release --target gui
```

仅需 C++ 库与命令行程序时，使用单独的构建目录并保持 `EON_WINDOWS_APP=OFF`。Windows 默认 `EON_FETCH_DEPS=ON`，从固定提交编译 yaml-cpp 0.8.0 与 JsonCpp 1.9.6。MSVC 在此模式下静态链接运行库。若已有系统包或 vcpkg，可用 `-DEON_FETCH_DEPS=OFF` 配合自己的工具链文件，运行时自行提供所需 DLL。

## 可重复构建与检查

- 便携包面向 x64。`cmake/StageWindows.cmake` 固定 CPython 3.13.12 嵌入式发行包和 PyYAML 6.0.3 Windows wheel 的地址与 SHA-256。缓存位于构建目录的 `redist`。可将两个原始文件按 `python.zip` 和 `yaml.whl` 命名，使用 `-DEON_WINDOWS_CACHE=缓存绝对路径` 指定。校验失败时不会解包。
- 离线构建还需将 `cmake/Dependencies.cmake` 指定的两个提交展开为完整源码树。传入 `-DFETCHCONTENT_SOURCE_DIR_EON_YAML=绝对路径` 和 `-DFETCHCONTENT_SOURCE_DIR_EON_JSON=绝对路径`。这些参数也可直接追加到 `Build-Windows.cmd`。
- `-DEON_GUI_TESTS=ON` 额外启用服务测试、中文路径和便携包测试，测试机需要另装 Python 及 PyYAML。便携包测试将整个目录复制到含空格与中文的临时路径，移除系统 Python 搜索路径，通过 HTTP 求解 mixed 模型，比较原生 CLI 与 GUI 的摘要及 CSV 原始字节。
- [Windows 工作流](../.github/workflows/windows.yml) 使用 MSVC 编译，并通过 Chromium 测试拖拽、接线、保存和运行。工作流还会重新解压成品，检查程序是否可独立启动。

## 跨平台浮点回归

KS 简化例还存在收敛判定差异。使用 MSVC 19.35 严格浮点构建，以每拍 10000 步延长至 60 拍，旧版与重构版的 `Q_AV` 终拍相对峰值误差均为 0.02533，高于 0.001 的阈值。GCC 13.3 的同一算例在第 21 拍达标。完整数值验收请连同编译器与退出码一起记录，见[架构审查](architecture.md)。

MSVC 19.44 在默认与严格浮点模式下，对 KS 简化例第 11 拍均得到 56.45311423 mL 的主动脉瓣净流出量。Linux GCC 得到 56.45289680 mL。两者相差约 0.00021743 mL。这个算例采用平方根孔口律，跨瓣压差接近零时对微小扰动敏感。以下试验用于评估差异量级，无法唯一确定误差来自哪一条浮点指令。

对原始 `examples/ks_simple.json` 每次只改一个数值，分别用 `math.nextafter(value, math.inf)` 和 `math.nextafter(value, -math.inf)` 移动到相邻的双精度数。测试字段为 LV.Ea、LV.Vinit、RA.Vinit、LA.Vinit、RV.Ea、AV.CQ、TV.CQ、AO.C、AO.R、SA.C、PA.R、PAT.R、SV.C 和 PV.R。Linux 28 个扰动输出的净流出量范围为 56.452897 至 56.453215 mL，其中 9 个超出原 ±0.0001 mL 回归窗口。仅将 RV.Ea 增大一个浮点刻度，净流出量就变化了约 0.000319 mL。

因此仅把 `ks_simple.json` 净流出量的跨平台绝对回归容差设为 0.0005 mL。保留原参考值 56.452897 mL，主动脉平均压力仍以 0.0001 mmHg 检查，其他模型的容差、守恒与周期收敛检查保持原样。这个调整没有修改模型方程、输入、[文献验收标准](../validation/val/criteria.yaml) 或 KS 两个示例在第 11 拍尚未收敛的结论。


## 瞬态求解工作台

新 Windows 构建将 eon-transient.exe、瞬态桥接模块和完整 CVSim-21 参数模板一起写入 ZIP。点击原编辑器的“瞬态计算”，可将当前网络交给 Hybrid BE/BDF2 后端，或选用 CVSim-21 连续起搏模型。原周期求解独立保留。

```powershell
.\eon-transient.exe .\examples\transient\rc.yaml --out .\rc-result
.\eon-transient.exe .\examples\cvsim21-transient.json --out .\tilt-result
```

输出目录必须不存在。瞬态成功退出码 0 表示指定时段计算完成，而非周期收敛。新便携测试从实际解压目录测试中文路径和隔离 Python 下的两类后端，不重新运行完整文献算例。
