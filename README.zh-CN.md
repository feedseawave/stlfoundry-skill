# stlfoundry-skill

[English](README.md) | 简体中文

一个轻量、跨平台的 **Agent Skill**，让 AI Agent 在**纯 CPU、零 GPU、免装 Blender 与 Python** 的环境下，从自然语言、**2D 线稿草图** 或 **3D 扫描件** 直接生成、校验并修复严格水密、可 3D 打印的 **STL** 模型（同时输出四视图 PNG 预览、SVG 工程图，按需支持 `.3mf` / `.glb` / `.step` / `.obj`）。

底层基于纯 Rust WebAssembly 引擎 [`sculta-3d`](https://github.com/wrong-nebula/sculta)（`v0.4.7`，原 `forma-3d`）及零依赖 Node.js 几何工具，针对 **Windows / macOS / Linux** 及轻量快速模型（Flash / 小参数 LLM）做了深度工程加固。

---

## 核心特性

- **STL 优先的确定性建模闭环（`SKILL.md`）**：覆盖「确定性文本几何校验（`WT=ok NM=0 B=0`、`section()`、`clearance()`、`features`、`--critique`、3D 打印悬空检测）+ 四视图 PNG 视觉复核（纯文本环境优雅降级）」两级闭环与工业造型防呆指南。
- **跨平台加固建模 CLI（`bin/sculta-cli.mjs`）**：
  - 升级至 `sculta-3d@0.4.7`（WASM SIMD128、解析 B-Rep `.step`、列表并集 `union([... for ...])`、修复 ISO 镜像与 mm 接触容差、支持 `features` 特征查询）；
  - **新增确定性 3D 打印体检门禁（`PRINT_WARN`）**：直接分析导出 STL 三角面与场景包围盒，在无视觉情况下也能精准报出 **90° 水平悬空（`HORIZONTAL_OVERHANG` 精确 x/y/z 坐标）**、**底面触地不足（`BED_CONTACT`）**、**未加 `_` 前缀的重叠多部件导出（`OVERLAPPING_PARTS`）** 与 **未合并碎件过多（`FRAGMENTED_PARTS`）**；
  - 自动把脚本里 `load("xxx.stl")` 引用的本地文件注入 WASM，报错自动附带 `HINT:` 修法，剥离 Windows PowerShell UTF-8 BOM、自动创建输出父目录并规避 Windows Node v24 退出崩溃。
- **零网络依赖 3D 扫描件修复工具（`bin/mesh-repair.mjs`）**：
  - 纯 Node.js 离线运行，无需 Python、Open3D 或联网；
  - 支持二进制/ASCII `.stl` 与 `.obj`：空间哈希顶点焊接、退化/重面清理、连通分量去浮渣孤岛（`--keep-largest`）、非流形边清理与统一外法向、1-ring 邻域去毛刺尖刺（`--despike`）、保体积 Taubin 平滑（`--smooth`）、3D 最小面积动态规划补洞 + 曲面光顺（`--fill-holes`），并支持可选四视图渲染对比（`--render`）。
- **零外部依赖 2D 线稿转 STL 工具（`bin/sketch2sculta.mjs`）**：
  - 支持 `.png` / `.jpg` / `.bmp` / `.svg` 2D 线稿自动转为 `extrude2d(..., holes=[...])` 或旋转体 `--revolve` 代码，自动区分空心线稿与实心剪影、修补 1~2 px 手绘断线并提取多层内孔。

---

## 环境要求

- **Node.js >= 18**（Windows / macOS / Linux）
- 无需 GPU、无需 Python、无需安装 Blender（仅导出 `.blend` 时才需要本机 Blender）

---

## 安装

```bash
git clone https://github.com/feedseawave/stlfoundry-skill.git stlfoundry
cd stlfoundry
npm install
```

---

## 快速使用

### 1. 参数化脚本生成 STL + 四视图 PNG（含悬空打印体检）

```bash
node bin/sculta-cli.mjs spec
node bin/sculta-cli.mjs eval --strict --critique --scene --unit mm \
  --out output/part.stl \
  --render output/part.png \
  --draw output/part.svg \
  part.sculta
```

### 2. 3D 扫描件一键体检与修复（补洞、去毛刺、清浮渣、保体积平滑）

```bash
# 先体检缺陷（孤岛数、破洞数及口径、非流形边、毛刺尖刺数）
node bin/mesh-repair.mjs inspect scan.stl --render before.png

# 一键修复为水密可打印 STL 并出对比预览
node bin/mesh-repair.mjs repair scan.stl --out repaired.stl \
  --keep-largest --despike 1.6 --smooth 4 --fill-holes --align-z0 --render after.png
```

### 3. 2D 线稿（PNG / JPG / BMP / SVG）一键转 STL

```bash
# 平面轮廓线稿（含内孔）-> .sculta
node bin/sketch2sculta.mjs sketch.png --width 80 --thickness 6 --bevel 0.4 --out sketch.sculta

# 对称旋转体线稿（花瓶、杯身、瓶子等）-> revolve .sculta（空心容器可加 --open-top 在口沿处平切开口）
node bin/sketch2sculta.mjs vase.png --revolve --open-top --height 120 --out vase.sculta

# 编译校验并导出水密 STL + 四视图预览
node bin/sculta-cli.mjs eval --strict --critique --scene --unit mm \
  --out sketch.stl --render sketch.png sketch.sculta
```

---

## 基准测试与消融实验

我们围绕 **DeepSeek 1214 Flash** 完成了 **4 组对照消融实验**（对比使用本 skill 与仅用 Python 通用科学库手写实现，环境中无 `trimesh` / `open3d` / `pymeshlab`），并在实验 2 中补充了强模型参考组（**Gemini 4 Neon**）。实验 2–4 均采用**严格先 B 后 A 盲测**（对照组全部落盘后才首次读取或调用 skill），每个实验目录均完整保留英文报告、渲染图、脚本、STL 产物与如实的瑕疵复盘。

> 注：各历史基准目录原样保留了实验执行当时的 `forma-3d-skill` / `forma-cli.mjs` / `sketch2forma.mjs` / `.forma` 文件名与原始产物。

| 编号 | 实验任务 | 顺序 / 模型 | 使用本 Skill | 纯手写 Python 基线 | 核心结论 |
|---|---|---|---|---|---|
| **1** | [企业号航母 CVN-65](benchmarks/ablation-carrier/REPORT.md) | 先 A 后 B · DeepSeek 1214 Flash（v1.0） | **2 轮** · 1 个单体 STL（`1,532` 面）· `4.2 KB` | 4 轮 · 14 个分件 STL（`364` 面）· `9.5 KB` | `--critique` 自动修复 27 项问题；事后目检直接促成了 `PRINT_WARN [HORIZONTAL_OVERHANG]`。 |
| **2** | [俄亥俄级核潜艇（300 mm）](benchmarks/ablation-submarine/REPORT.md) | **先 B 后 A** · DeepSeek + Gemini 4 Neon 参考（v1.1） | DeepSeek：**7 轮**，1 个 STL（`1,148` 三角面）· Gemini 4 Neon：**2 轮**，1 个 STL（`5,896` 三角面） | 3 轮 · 8 个分件 STL（`908` 三角面）· `10.0 KB` | B 组自检报 `ALL OK` 但**尾舵/水平舵实际悬空**（`3.7–9.5 mm`）；skill 检出 `FLOATING_SHELL × 4` 与悬垂；强模型产出 24 枚导弹盖、围壳舵与双窄托架。 |
| **3** | [2D 线稿转 STL](benchmarks/sketch-to-stl/REPORT.md) | **先 B 后 A** · DeepSeek 1214 Flash（v1.1） | **3 轮**（约 `2 min`）· `2.0 KB` · `17.7` / `192 KB` STL | 6 轮（约 `8 min`）· `41.0 KB` · `81.1 KB` / `1.20 MB` STL | 快约 4 倍且通用可复用；如实记录短板：支架宽偏差 `−0.68%`（`79.46 mm`）、13 边形孔、花瓶口偏小（`PRINT_WARN` 准确报出 `771.3 mm²` 内顶悬空）。 |
| **4** | [扫描件修复与二次布尔改装](benchmarks/stl-repair-and-edit/REPORT.md) | **先 B 后 A** · DeepSeek 1214 Flash（v1.1） | **1 + 4 轮**（约 `1.5 min`；修复 `442.5 ms`）· `554 B` `.sculta` | 6 + 2 轮（约 `7.8 min`）· `28.9 KB` Python | 全程快约 5 倍，一条命令完成离线修复并使用通用 3D CSG（B 组为 `z = 4` 单平面 Delaunay 特例方案）；默认 `--despike 2.5` 仍残留 3–4 处轻微凸点。 |

---

## 目录结构

```text
stlfoundry-skill/
├── SKILL.md                      # 全英文 Agent Skill 规范与工作流
├── README.md                     # 英文说明文档
├── README.zh-CN.md               # 简体中文说明文档
├── LICENSE                       # GPL-3.0-or-later 许可证
├── package.json                  # 声明 `sculta-3d` 依赖
├── bin/
│   ├── sculta-cli.mjs             # 基于 `sculta-3d` 的加固 CLI + 3D 打印悬空体检
│   ├── mesh-repair.mjs           # 零依赖离线 3D 扫描件修复 CLI（STL/OBJ）
│   └── sketch2sculta.mjs          # 零依赖 2D 线稿/剪影 -> Sculta-Pipe 转换器
└── benchmarks/
    ├── ablation-carrier/         # 实验 1：企业号航母 CVN-65（文生 3D，v1.0）
    ├── ablation-submarine/       # 实验 2：俄亥俄级核潜艇（先 B 后 A + Gemini 4 Neon 参考，v1.1）
    ├── sketch-to-stl/            # 实验 3：2D 线稿支架与花瓶转 STL（先 B 后 A）
    └── stl-repair-and-edit/      # 实验 4：破损 3D 扫描件修复 + 底座布尔融合（先 B 后 A）
```

---

## 上游致谢与开源协议

- 本项目采用 **GPL-3.0-or-later** 开源协议（详见 [LICENSE](LICENSE)）。
- 底层纯 Rust WebAssembly 建模引擎来自上游 [`wrong-nebula/sculta`](https://github.com/wrong-nebula/sculta)（npm 包 [`sculta-3d`](https://www.npmjs.com/package/sculta-3d)，原 `forma-3d`，GPL-3.0-or-later），通过 `npm install` 安装。
- 由 [@feedseawave](https://github.com/feedseawave) 创建与维护。
