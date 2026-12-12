# Raypr3sso — CUDA 路径追踪渲染器 + 浏览器实时查看

**一句话**：从零实现的 CUDA 路径追踪渲染器（Disney BSDF / MIS / BVH / 波前管线 / 自研降噪与调色），
对标 NVIDIA 官方 Bistro 渲染图逐区域校准（2026-11 修复 FBX UV 镜像后完成曝光/曲线重标定与 foliage P0–P3；
2026-12 内外景各两轮官方图对齐：内景两张 Falcor 图 + 外景两张白天图，逐材质/逐分位/逐像素验收，§13.24/§13.25），
并通过内置的远程渲染服务在浏览器里
**实时渐进查看**——默认白天街面机位，第一人称操作（左键拖动视角、WASD 移动、
Q/E 升降、滚轮变焦，本地深度重投影跟手），停手后 960×540@128spp 自动精修；
首帧约几秒（8spp+OIDN），完整收敛约 1 分钟级（V100）。

<p>
<img src="gallery/delivery_20261127.jpg" width="49%" alt="白天外景交付帧 1920×1061（2010spp，2026-11-27）"/>
<img src="gallery/refine.gif" width="49%" alt="浏览器渐进精修演示（早期 2–30spp 中间帧；收敛帧见下文的实测截图）"/>
</p>

## 30 秒上手

```bash
./demo.sh        # 预检显存 →（按需）构建 → 起服务端+页面 → 打开浏览器
```

需要 NVIDIA GPU（CUDA 12.x）。模型资产（Amazon Lumberyard Bistro，~1.8GB）放在
`models/` 下，获取方式见[下方说明](#第二步设置渲染参数)。

## 特性 × 实测数字

| 特性 | 数字 |
|------|------|
| 浏览器实时查看（交互档 320×180@8spp + 深度重投影，WASD/QE/左键/滚轮） | 首帧约几秒（8spp+OIDN），交互源帧 300ms；JPEG 预览 50–190KB（960×540） |
| 渐进精修（960×540 @128spp，OIDN 中间/终帧；浏览器默认关自适应） | 约 1 分钟级完整收敛（V100；取决于 OIDN 与 GPU 占用），spp/ETA 实时可见 |
| FBX UV 修复（V 轴翻转） | 招牌/菜单文字方向正确（`gallery/uvfix_evidence.jpg`） |
| 官方白天外景对齐（逐区域+逐材质+逐像素验收，README §13.25） | 2026-12-09 双图交付帧（原生 1920×1061）：图 1 median 0.344 vs 官方 0.349、p75/p90 命中、blown 0.00% vs 0.02%、hf 0.071 vs 0.068（grain 匹配）、MAE 0.1143；掩蔽材质 facade 0.99 / Vespa 1.02 / 橱窗 1.19（三轮从 3.3 修下）；图 2 机位 PnP 0.54px，median 0.122 vs 0.123、R/B 1.094 vs 1.108、facadeRight 0.84 / bottle 0.82（三轮重分配间接光后） |
| 内景对齐（红墙/地板/中位亮度） | 旧 UV 基线：红墙 0.395 vs 官方 0.394，地板 -6%（rig 保留，UV 修复后待复核） |
| 合并内外景浏览（双 FBX 同一 BVH，窗内外互通） | 3.9M 面 / 618 纹理，加载 ~1 分钟 |
| 纹理 BC 压缩驻显存（内核软件解码） | 纹理显存 -80%（1.6GB），逐字节无损 |
| 降噪 | 自研 NL-means（行并行）+ Intel OIDN 双路，能量守恒增益 |

<p>
<img src="gallery/uvfix_evidence.jpg" width="100%" alt="UV 修复前后对比"/>
</p>

## 画廊

| | |
|---|---|
| <img src="gallery/delivery_exterior_p1_20261207.jpg" width="400"/> | <img src="gallery/delivery_exterior_p2_20261207.jpg" width="400"/> |
| 白天外景交付帧 1（官方图 1 机位，1920×1061，自适应 2048spp + OIDN + grain，2026-12-07，§13.25） | 白天外景交付帧 2（官方图 2 机位，同 rig、自有曲线/WB，2026-12-07） |

| | |
|---|---|
| <img src="gallery/delivery_20261127.jpg" width="400"/> | <img src="gallery/uvfix_evidence.jpg" width="400"/> |
| 上一轮白天外景交付帧（2026-11-27；foliage P0–P3 + 重标定 tone，已被 12-07 轮取代） | 同机位 UV 修复前/后（MENU 牌） |

交互 GIF（渐进收敛）：`gallery/refine.gif`（上图右）。
旧交付图（镜像贴图时代，以及 UV 修复初期的 480 验证帧 `uvfix_daylight.jpg`）归档在 `gallery/archive_pre_uvfix/`，不再代表当前效果。

## 深入阅读

- **本 README 其余部分**：完整实现报告——管线设计、材质系统、降噪器、与官方渲染的
  量化对齐过程、四轮全代码审计、GPU 性能实测、远程渲染架构（六阶段）与踩坑记录。
- [`ARCH.md`](ARCH.md) 架构文档 · [`REMOTE_RENDERING_DESIGN.md`](REMOTE_RENDERING_DESIGN.md) 远程渲染设计
- 验证脚本：`scripts/bench_refine.py`（延迟基准）、`scripts/e2e_bistro_combined.py`（无头浏览器
  端到端）、`scripts/run_server_chunk_ab.sh`（字节级一致性）、`scripts/test_midmove_ab.py`（并发竞争）
- `deploy/`：systemd / nginx / Dockerfile 部署件

## 致谢

- 场景资产：[Amazon Lumberyard Bistro](https://developer.nvidia.com/orca/amazon-lumberyard-bistro)（NVIDIA ORCA；官方对比基准 `reference/official_bistro_daylight.png` 即 ORCA 发布的 `Bistro_Exterior_1.png`，CC BY 4.0）
- 降噪：[Intel Open Image Denoise](https://www.openimagedenoise.org/)
- three.js / OrbitControls、stb、glm、CUB

---

**Raypr3sso** 是一款基于 CUDA 的离线路径追踪渲染器，支持 CPU + GPU (CUDA) 双后端，实现 Disney BSDF、BVH 加速、多重重要性采样（MIS）等核心渲染技术。目标场景为 [Amazon Lumberyard Bistro](https://developer.nvidia.com/orca/amazon-lumberyard-bistro) 开源场景。

## 目录结构

```
Raypr3sso/
├── CMakeLists.txt           # 构建文件（render_core 静态库 + Raypr3sso CLI + render_server）
├── demo.sh                  # 一键：预检显存 → 构建 → 起服务端+页面 → 开浏览器
├── external/                # 第三方库 (glm, stb；可选 OIDN 预编译包)
├── include/                 # 公共头文件 (types.h, math_utils.h)
├── src/                     # 源码
│   ├── console.cpp          # 交互式控制台（CLI 渲染入口）
│   ├── model.cpp / material.cpp      # FBX 加载 (assimp) + DDS/BC 纹理解码
│   ├── bvh.cpp / bvh_gpu.cu          # SAH BVH 构建 + GPU Linear BVH
│   ├── sampling.cpp                  # Disney BSDF + 重要性采样
│   ├── render.cpp                    # CPU 后端（参考验证用）
│   ├── cuda_tu.cu                    # 单 CUDA TU 包装（include bvh/render/wavefront）
│   ├── render_gpu.cu                 # GPU megakernel 路径追踪
│   ├── render_wavefront.cu           # GPU 波前管线（重排序/材质分批）
│   ├── render_config.h               # 各渲染阶段共享的参数结构
│   ├── image.cpp                     # 降噪 (NL-means/OIDN) + 后处理
│   ├── image_gpu.cu                  # GPU 后处理镜像（RENDER_POST_GPU=1）
│   ├── gpu_scene.cpp / gpu_utils.cpp # GPU 场景常驻资源 / 上传
│   ├── http_util.cpp                 # HTTP/JSON/WebSocket 无状态工具
│   └── render_server.cpp / render_job.cpp  # 远程渲染服务（HTTP+WS）
├── threejs/                 # 浏览器前端（three.js 远程客户端）
├── scripts/                 # 验证/标定/交付脚本（attic/ 为历史归档）
├── deploy/                  # systemd / nginx / Dockerfile 部署件
├── gallery/                 # 当前基准图（archive_pre_uvfix/ 为镜像 UV 时代的旧交付归档）
├── models/                  # Bistro 模型文件（需自行下载）
│   └── Bistro_v5_2/         # ~1.3M 面 (内景) / ~2.8M 面 (外景)
├── output/                  # 渲染输出
├── reference/               # CPU 参考实现 Raym0nade（本地副本，可选，不随仓库分发）
└── build/                   # 构建输出
```

## 环境依赖

| 依赖 | 版本要求 | Ubuntu 安装命令 |
|------|---------|----------------|
| CMake | ≥ 3.18 | `apt install cmake` |
| C++17 编译器 | GCC ≥ 9 | `apt install g++` |
| CUDA Toolkit | ≥ 12.x | 见 CUDA 安装文档 |
| assimp | ≥ 5.x | `apt install libassimp-dev` |
| glm | header-only | FetchContent 自动拉取 |
| stb | header-only | FetchContent 自动拉取 |
| OIDN（可选） | 2.2.0 预编译 | 手动安装见[「可选：OIDN 降噪器」](#可选oidn-降噪器)；不装自动回退自研 NL-means |

## 编译方式

```bash
# 克隆项目后
cd Raypr3sso
mkdir -p build && cd build

# 配置（默认 CUDA 架构 sm_70，适用于 Tesla V100）
cmake .. -DCMAKE_BUILD_TYPE=Release

# 可指定 CUDA 架构（如 RTX 3090 用 sm_86）
cmake .. -DCMAKE_BUILD_TYPE=Release -DCUDA_ARCH=86

# 编译
make -j$(nproc)

# 产物位于 build/Raypr3sso（CLI）与 build/render_server（远程渲染服务）
```

### CMake 选项

| 选项 | 默认值 | 说明 |
|------|--------|------|
| `-DCUDA_ARCH=70` | 70 | CUDA 计算能力 (70=V100, 86=RTX 3090, 90=H100) |
| `-DRENDERER_USE_TINYEXR=OFF` | OFF | 开启 EXR 输出支持 |
| `-DCMAKE_BUILD_TYPE=Release` | — | Release 模式开启 O2 优化 |

### 可选：OIDN 降噪器

自研 NL-means 开箱即用；安装 Intel [OIDN](https://www.openimagedenoise.org/)（机器学习
降噪，albedo+normal 引导）后可用 `RENDER_OIDN=1` 获得更好的精修终帧质量（自适应采样
也只在 OIDN 可用时启用）。OIDN 为**可选**依赖，不安装不影响编译与其余功能。

```bash
# 从官方 releases 页下载 Linux x64 预编译包：
# https://github.com/AcademySoftwareFoundation/OpenImageDenoise/releases/tag/v2.2.0
# （资产名 oidn-2.2.0.x86_64.linux.tar.gz，约 80MB）
mkdir -p external/oidn
tar xzf oidn-2.2.0.x86_64.linux.tar.gz -C external/oidn

# 重新 cmake 配置；探测成功会打印：
#   -- Found OIDN at .../external/oidn/oidn-2.2.0.x86_64.linux — RENDER_OIDN enabled
```

CMake 配置时自动探测 `external/oidn/oidn-*.x86_64.linux/`（解压出的目录名必须符合该
模式）并链接 + 设置 RPATH；目录缺失或不匹配时静默跳过，`RENDER_OIDN=1` 自动回退
自研 NL-means。该目录已被 `.gitignore` 排除，不随仓库分发。

## 使用方法

渲染器采用交互式控制台，支持管道输入。分为三个步骤：

### 第一步：加载模型

```bash
# 交互模式
./build/Raypr3sso
> create model bistro

# 或在启动时通过命令行指定参数（单行格式）
./build/Raypr3sso <<< 'create model bistro models/Bistro_v5_2 BistroInterior_Wine.fbx null'
```

模型参数说明：

| 参数 | 说明 | 示例 |
|------|------|------|
| `models/Bistro_v5_2` | 模型文件夹路径 | 相对路径或绝对路径 |
| `BistroInterior_Wine.fbx` | FBX 模型文件名 | 见下方可用模型表 |
| `null` | 天空盒文件，`null`=不使用 | 外景可用 `san_giuseppe_bridge_4k.hdr` |

可用模型：

| 模型文件 | 面数 | 说明 |
|---------|------|------|
| `BistroInterior_Wine.fbx` | ~1.32M | 内景（含酒瓶、吧台） |
| `BistroInterior.fbx` | ~1.3M | 内景（无酒瓶） |
| `BistroExterior.fbx` | ~2.8M | 外景（街景） |

### 第二步：设置渲染参数

```bash
# 使用预设（推荐）
> preset interior myargs

# 或手动创建
> create args custom
```

预设参数：

| 预设名 | 分辨率 | spp | 说明 |
|--------|--------|-----|------|
| `interior` | 1920×1061 | 4096 | Bistro 内景交付帧（官方图 1 广角吧台：PnP 机位 + emissive-only rig） |
| `interior_quick` | 1920×1061 | 320 | 内景交付效果的低 SPP 验证档 |
| `interior2` | 1920×1061 | 4096 | Bistro 内景交付帧 2（官方图 2 吧台特写，第二组 PnP 机位） |
| `interior2_quick` | 1920×1061 | 320 | 图 2 的低 SPP 验证档 |
| `daylight` | 1920×1061 | 2048（自适应预算） | 白天外景交付帧 1（官方外景图 1 街角：PnP 机位 + 逐材质校准 rig，§13.25） |
| `daylight2` | 1920×1061 | 2048（自适应预算） | 白天外景交付帧 2（官方外景图 2 侧街咖啡座：PnP 机位，共享 rig + 自有曲线，§13.25） |
| `exterior` | 1920×1080 | 320 | 黄昏外景交付（暖阳 + 串灯点亮） |
| `counter` | 640×480 | 256 | 吧台特写（试验性） |
| `wide` | 640×480 | 128 | 俯视全景（试验性） |
| `front` | 640×480 | 128 | 外景正面（试验性） |

**标定 rig 随预设自动生效**（2026-10-01 起）：`interior` / `daylight` / `exterior`
预设会把各自交付渲染所用的全部 `RENDER_*` 环境变量值（太阳方向/强度、天空缩放/染色/锥聚焦、
灯具发光模型与曝光解码、ACES、WB、饱和度、split-tone、曲线、OIDN、自适应采样等）安装为本进程默认值，
`preset` + `render` 两条命令即可复现交付效果，无需外部 env。优先级：
**启动前显式设置的 env > 预设 rig > 内置默认**（`setenv` 命令同样可覆盖）。
注意 sky/emission 类旋钮在模型加载时烘焙——先 `preset` 再 `create model`（顺序反了 preset 会提示重载）。
**LUT 已移除**（2026-11-25）：v11 的 9 段亮度增益 LUT 拟合自镜像 UV 的渲染，已从所有
preset/脚本中删除（`RENDER_GRADE_BANDS` 解析器保留）；曝光与 `RENDER_CURVE` 已在
官方 PnP 机位基线上重标定并写入 `daylight` 预设（§13.13 末注）。

### 白天外景基线一键复现

```bash
# 图 1（街角）与图 2（侧街咖啡座）两张交付帧 + 合成落盘，~2h：
sh output_ext/delivery/run_deliveries.sh
# 或交互式单帧：
./build/Raypr3sso << 'EOF'
preset daylight myargs
create model bext models/Bistro_v5_2 BistroExterior.fbx models/Bistro_v5_2/qwantani_azm55_4k.hdr
render bext myargs gpu
exit
EOF
```

`preset daylight` / `preset daylight2` 自带全部标定 rig（§13.25：逐材质
`RENDER_MAT_*`、天光/太阳、每图一条曲线、`RENDER_GRAIN`），`preset` +
`render` 两条命令即可复现交付效果；离线复评用
`scripts/exterior_report.py`（逐像素 MAE/PSNR + 分区 + 1:1 crop）。
旧 v11 交付（`output_gpu/archive_pre_uvfix/final_daylight_v11/`，
mean 0.98× 官方、facade 1.54×、R/B 1.053 vs 1.019）是**镜像 UV 时代**的结果，
仅作历史基线。

### 浏览器实时浏览（内外景合一）

`bistro` 场景把 `BistroInterior.fbx` + `BistroExterior.fbx` 合并进同一 BVH
（`Model::createCombined`，"窗户内外互通"）。**默认入口是白天街面机位**（与
`gallery/delivery_20261127.jpg` 同一套 daylight 构图）：WASD 走路、Q/E 升降
（1.7m 步行高度可直接从右门扇走进餐厅），进门后室内自动提亮档生效；S 或转身
往回走退回街面。白天外亮内暗时从街面看橱窗以玻璃反光为主，属物理正确行为。

```bash
# 1) 渲染服务端（无需任何 env——bistro preset 自带标定 rig；从仓库根启动）。
#    建议 RENDER_OIDN=1：拖动/中间/终帧预览都用 OIDN 强降噪（低 spp 可读性
#    最好）且自适应采样只在 OIDN 可用时启用；没有 OIDN 会退化为完整
#    NL-means（更软更慢）。
RENDER_TOKEN=devtoken RENDER_OIDN=1 ./build/render_server 127.0.0.1 9151 &
# 2) 静态页
python3 -m http.server 8080 &
# 3) 打开浏览器
xdg-open "http://127.0.0.1:8080/threejs/index.html?remote=http://127.0.0.1:9151&model=bistro&token=devtoken"
```

交互（第一人称，2026-12-05 起）：**左键拖动=视角**、**WASD=水平移动**
（Shift 加速）、**Q/E=降/升**、**滚轮=FOV 变焦**（20°–90°，只改镜头不移动相机）；
任何移动/视角/变焦都会走拖动档 320×180@8spp + 本地深度重投影，停手 =
精修档 960×540@128spp+降噪。
**步行入口**：门洞矩形（`bistro` preset 下发的 `entryMin/Max`，右门扇，
下沿延伸到门底 0.4m）是前墙上唯一可穿越的开口；1.7m 步行高度可以直接走进门，
其他位置的前墙按实心面处理——相机停在前墙外 0.35m 并沿墙滑动。
**进门自动下沉**：从门洞上方（>1.75m）进入室内 AABB 时，相机自动缓降到 1.7m
步行高度并把俯仰角抬平到约 -5°，下沉结束后自动补一次精修提交。
**室内自动提亮**：以室内 FBX 包围盒为界，显示曝光在墙面**两侧各 1.5m** 内从室外 0.675
smoothstep 升到室内 2.4（display-only，不重置累积），出门自动回落。服务端的光照 rig
在同一个 ±1.5m 带内做标量融合（灯 emission 0.008↔1、indirect 0.63↔1、太阳强度
15↔85）；**太阳方向**不做插值（否则阴影会扫过天空），仍在墙面处切换。`bistro` preset
携带该档参数，服务端经 session JSON 下发，客户端按相机位置逐帧混合。

**本地重投影（2026-12-03）**：移动/转视角时不再只显示糊 1.5–2px 的旧帧。服务端在每张预览旁下发
`depthUrl` + 源相机姿态（16-bit 线性深度，≤320×240，`GET /api/renders/{id}/depth`，
`application/octet-stream`）；浏览器把深度重建为世界空间网格，用当前第一人称
相机以 60fps 本地重投影，停手后第一个 ≥8spp 的精修帧到达再切回远端图。交互源帧默认
**300ms** 一帧（8spp 单 chunk，实际约 4–8spp）：连续 120ms 提交会把每块取消在 ~2spp，
重投影会变成星点拖影；本地重投影负责跟手，因此源帧可以降到 ~3Hz 换取可用的样本量。
**所有预览档都用 OIDN 强降噪**（2026-12-03 起，中间 chunk 不再用快速 1-pass 降噪），
渐进链首块从 **8spp** 起步（2spp 在暗室内是纯萤火虫），所以收敛过程中的每一帧都
可读；代价是编码变慢，960×540@128 完整链约 1 分钟级。`&warp=0` 可关闭重投影
（回退旧的模糊帧，同时省掉深度下载）；`&dragMs=` / `&idleMs=` 仍可覆盖两档节奏。
另：未指定 `?fov=` 时现在正确跟随 session preset（此前被 `Math.max(10, 0)` 钳成
10°，Bistro 画面被放大约 4 倍）。
**右上控制栈**：保存当前帧（无损 PNG）/ 回到标定机位（R）/ 实时统计面板（分辨率·有效
spp·chunk 间隔·曝光·**收敛 ETA**）/ **首帧-当前帧 A/B 对比**（可拖分割线，看降噪+收敛
前后差异）/ 全屏（F）/ 质量·曝光面板（精修分辨率四档即时切换 + 曝光滑条自动/手动）；
键盘 1-4 切画质、H 隐藏 UI；断线显示错误卡片（引用 `./demo.sh`）。场景加载（~60s）
有**真实分段进度**：引擎经 sceneProgress 钩子上报 parse/decode/geometry/materials/
upload/sky 阶段，服务端限流广播 `scene-progress` 事件，前端按阶段权重映射进度条。
所有设置同步进 URL（model/idleRes/exposure/fov），画面可直接分享。相机参数可经 URL 覆盖：
`&cam=x,y,z`（初始位置）、`&fov=`（初始视场角）。场景注册表（`render_server.cpp`
kModels）：`sphere-test` / `bistro-interior`（纯内景）/ `bistro`（内外合一 + qwantani
白天 HDRI），设置面板内可切换。端到端验证脚本：`scripts/test_midmove_ab.py`（渲染中
拖相机 A/B）、`scripts/e2e_bistro_combined.py`（外→内切换 + 自动提亮断言）、
`scripts/e2e_p0_ui.py` / `scripts/e2e_p1_ui.py` / `scripts/e2e_p2_ui.py`
（控制项交互验收；依赖同目录 `e2e_cdp_helper.py`）。

**静态交付帧的实时浏览（2026-12-10）**：四张交付帧（内景 1/2、外景 1/2）
各有独立场景与进程级 rig，浏览器预览与“交付帧”按钮按 plate 同步
preset 的 spp/画布/maxDepth/NEE/adaptive、原生比例与 PnP 相机基向量：
```bash
./scripts/delivery_browser.sh interior1    # 或 interior2 / exterior1 / exterior2
# 多 plate：./scripts/delivery_browser.sh interior1,exterior1（显存足够时）
```
细节与一致性边界见 §13.26。合并内外景漫游仍是默认入口，但它不是交付
plate，不能与静态 PNG 逐像素比较。

### 第三步：渲染

```bash
# CPU 后端
> render bistro myargs cpu

# GPU 后端（推荐）
> render bistro myargs gpu
```

### 完整渲染命令（管道模式）

```bash
./build/Raypr3sso << 'EOF'
create model bistro models/Bistro_v5_2 BistroInterior_Wine.fbx null
preset interior myargs
render bistro myargs gpu
exit
EOF
```

### 可用命令

```
create model <id> [folder model_name sky]  加载模型
create args <id>                            创建渲染参数
preset <name> <args_id>                     使用预设
render <model_id> <args_id> [cpu|gpu]       渲染场景
list models|args                            列出已创建对象
view model|args <id>                        查看详情
findgeom <model_id>                         探测场景几何体
help                                        帮助
exit                                        退出
```

## Bistro 内景场景详解

### 场景空间范围

正确加载 `BistroInterior_Wine.fbx`（使用 `aiProcess_PreTransformVertices` 后）：

```
场景包围盒:
  min = (-2.948,   0.298, -20.348)
  max = (19.880,  10.941,   8.014)
  center = (8.466, 5.620,  -6.167)
  尺寸: 22.8m × 10.6m × 28.4m
```

坐标轴含义：X 为场景纵深方向（入口→内景），Y 为垂直方向（地面→天花板），Z 为横向（左→右）。

### 相机坐标系

相机采用右手坐标系，由三个向量定义：

```
right = cross(direction, up)    # 自动计算（水平向右）
up    = 用户指定                 # 垂直向上
direction = 用户指定             # 视线方向
```

> **注意**：`up` 必须与 `direction` 近似垂直，否则 `cross(direction, up)` 可能为零向量。

视线方向计算（`camera.h` 中的 `generateRay`）：

1. 将像素坐标映射到 NDC：`ndcX = (2*px/W - 1) * aspect * tan(fov/2)`，`ndcY = (1 - 2*py/H) * tan(fov/2)`
2. 构建正交基：`w = normalize(direction)`，`u = normalize(cross(w, up))`，`v = cross(u, w)`
3. 最终方向：`dir = normalize(ndcX * u + ndcY * v + w)`

### `interior` 预设参数详解

```
相机位置   position  = (-1.196851,  3.076539, -1.721735)
视线方向   direction = ( 0.996093, -0.087114, -0.014512)
上向量     up        = ( 0.104761,  0.99449,  -0.00377383)
垂直 FOV   fov       = 37.8244°
```

#### 参数推导来源：官方交付图的离线 PnP 重定位（2026-12-05）

机位不再是 Raym0nade 的参考参数，而是直接从官方图反解：

1. 官方 `reference/official_bistro_interior1.png` 是 Falcor 对 `BistroInterior_Wine.fbx`
   的渲染，而 Wine 模型是 `BistroInterior.fbx` 的精确 1.461× 均匀缩放、且带有交付图里的
   酒瓶/餐具，因此直接在 Wine 网格上求解。
2. `scripts/pnp_camera.py` 用官方图与 Wine 模型的 2D-3D 对应点做 RANSAC PnP +
   Levenberg-Marquardt 精化：420/448 inlier，重投影中位误差 1.15 px，p90 1.79 px
   （1920×1061 像素域）。
3. 解出的相机轴/上向量/FOV 均以官方图的原生宽高比（1920×1061）为基准，因此交付分辨率
   改为 1920×1061——1080 高下同一 FOV 会裁掉官方画面的上下边缘。
4. `interior2`（吧台特写）是第二组 PnP：以图 1 为已知相机，把图 2 的特征与之匹配后
   反解（203/217 inlier，中位 0.90 px；与图 1 机位相差 9.12 m、5.45° 旋转、
   fov 37.78°），不需要 bootstrap 渲染。

#### 官方光照模型（emissive-only rig）

官方 pyscene（`models/Bistro_v5_2/BistroInterior_Wine.pyscene`）对内景只做了两件事：
所有材质 `emissiveFactor *= 1000`，不使用太阳/天空——画面里所有亮度都来自灯具自发光。
`kInteriorRig` 逐项复现：

| 变量 | 值 | 原因 |
|------|----|------|
| `RENDER_SUN_INT` | 0 | 官方无太阳；开窗太阳会在墙面/吧台打出官方没有的光斑 |
| `RENDER_FIXTURE_GAIN` | 1.0 | 旧 ×2 增益是为了抵消 pow5 发光贴图解码；按真实 sRGB 解码后不再需要 |
| `RENDER_EMI_LOBE/UNIFORM/AXIS` | 1 / 0 / 0 | Falcor Lambert 发光体：按三角形自身法线加权，无向上漏光 |
| `RENDER_FIXTURE_EMI_GAMMA` | 2.2 | 灯罩发光贴图按 sRGB 解码（FBX 存储域与 Falcor 一致） |
| `RENDER_WINE_FIDELITY` | 1 | pyscene 的玻璃/酒液光学参数：玻璃 ior 1.55、液体 1.33、冰 1.31，酒瓶/红酒/白酒/啤酒带 pyscene 原值 Beer 定律吸收系数；并按 pyscene 覆盖 roughness/metallic（玻璃 0/0、冰 0.1/0） |
| `RENDER_GLASS_THIN` | 1 | 官方图的薄玻璃是“几乎透明的直通 + 微弱白色反光”，不是反射暗房间的菲涅耳镜面。不透明度 <0.2 的玻璃走 α 混合直通路径，反光由下两行控制，见 §13.24 |
| `RENDER_GLASS_ENV` | 0.5 | 薄玻璃反光的等效环境亮度（官方玻璃上的白色高光来自明亮环境，而非房间几何反射） |
| `RENDER_GLASS_SHEEN_MODE` | 2 | Falcor 式不透明度混合：0 旧平铺 Sheen、1 菲涅耳白纱（640 实测在 ENV 0.5 下呈乳白雾状，否决）、2 相机可见命中处追踪镜面射线按不透明度叠加发光体命中（灯罩/窗格火花高光）与平方掠射白边，见 §13.24 |
| `RENDER_GLASS_TRANSMISSION` | 0.953 | 薄玻璃每穿越一次的透射系数：官方 α=0.0613 → 0.9387，我们的直通为 0.985，故 T=0.9387/0.985；同时校正罐内容物的双向穿越变暗 |
| `RENDER_JAR_ROUGH` | 1.0 | 饼干/太妃罐内容物粗糙度覆盖（原 0.737 光泽贴图在罐内读作油亮，官方为哑光烤色） |
| `RENDER_JAR_ALBEDO` | 0.85 | 罐内容物反照率缩放：同灯同玻璃下官方罐内为深烤棕、我们偏浅黄——罐区比值 1.35→1.20 |
| `RENDER_SPEC_IBL` | 0.35 | 金属统一环境辐射：封闭室内一次追踪到不了官方台面/龙头/青铜的亮度，按 `0.65+0.35×rough` 权重补环境项；只作用于金属与走菲涅耳薄片路径的玻璃，不作用于 eta-1 电介质（石膏/木），见 §13.24 |
| `RENDER_NORMAL_LOD_BIAS` | 2.5 | 法线贴图采样下移 2.5 个 mip：1:1 对比官方可见墙面灰泥/木纹微浮雕，基础 LOD 将其滤掉；分区中位无统计影响（640 探测确认） |
| `RENDER_WB_STRENGTH` | 0.25（interior2 用 1.0） | Von Kries 灰世界白平衡：plate1 R/B 1.410→1.365（官方 1.356）、sat 0.303→0.285（官方去噪 0.285 / 原图 0.291）；plate2 用 1.0，R/B 1.244→1.231、sat 0.240→0.233（官方 1.207/0.228），见 §13.24 |
| `RENDER_CURVE` | 16 点 S 曲线（每机位一条） | 对“去噪后的官方图”分位匹配（官方颗粒会夸大 p10/p90 差）；两条曲线均在交付 4096 spp 合成图上复拟合，见 §13.24 |
| `RENDER_TONEMAP` | aces | 与 Falcor 显示变换一致 |
| `RENDER_OIDN` | 1 | 与官方交付同级的降噪质量 |
| 曝光 | 0.85 | 按官方图全局 mean/median 标定（§13.24） |

#### 场景坐标与可见内容

从 `position = (-1.197, 3.077, -1.722)` 出发，以 `direction = (0.996, -0.087, -0.015)` 方向观察：

| 方向 | 场景范围 | 可见内容 |
|------|---------|---------|
| +X | -2.95 → 19.88 | 酒吧纵深方向，吧台、酒瓶架位于 x≈4-12 |
| +Y | 0.30 → 10.94 | 垂直方向，视线略向下倾斜（-5°） |
| ±Z | -20.35 → 8.01 | 横向，相机位于 z≈-1.7，视野约 72° 水平覆盖 |

相机位于场景入口附近（x≈-1.2），视线指向酒吧内部（+X方向），可看到吧台、高脚凳、酒瓶架、壁灯、吊扇、餐桌椅等核心内景陈设，与官方图 1 同机位。

### 其他预设

| 预设 | 位置 | 方向 | FOV | 说明 |
|------|------|------|-----|------|
| `counter` | (0, 1, -2) | (0.5, 0, 0.9) | 50° | 吧台特写（待调校） |
| `wide` | (0, 30, -30) | (0.5, -0.3, 0.8) | 90° | 全景俯视（待调校） |
| `front` | (-30, 1.5, -20) | (0.6, 0, 0.8) | 60° | 外景正面（待调校） |

> `counter` / `wide` / `front` 目前为试验性参数，尚未从参考项目精确推导。

## 渲染输出

渲染完成后输出到 `output/render.png`，包含以下后处理：

| 阶段 | 说明 |
|------|------|
| 降噪 (Denoise) | 边缘感知滤波，4 轮多尺度迭代 |
| Bloom | 亮部提取 + 高斯模糊叠加 |
| Tonemap | Reinhard 色调映射 + 伽马校正 |

后处理流水线：降噪 → Bloom → FXAA → 景深 → Tonemap → Gamma。

## 参考实现

`reference/` 目录为 [Raym0nade](https://github.com/lemonchu/Raym0nade)（MIT，© Meng Chu & Yuchen Yang）的本地副本，纯 CPU 参考路径追踪器。**该副本不随本仓库分发**（`.gitignore` 已排除）；如需复现对比，自行克隆原项目放到 `reference/` 即可。官方对比基准 `reference/official_bistro_daylight.png`（NVIDIA ORCA 发布的 `Bistro_Exterior_1.png`，1920×1061，CC BY 4.0）同样不入库——从 [ORCA Bistro 页面](https://developer.nvidia.com/orca/amazon-lumberyard-bistro)下载后按此文件名放入，对比脚本即可工作。

关键差异：

| 特性 | Raypr3sso | Raym0nade (参考) |
|------|-------------|------------------|
| 后端 | CPU + GPU (CUDA) | CPU 多线程 |
| BVH | Linear BVH (GPU) | 递归 BVH (CPU) |
| 纹理加载 | stb_image (CPU) → float4 array (GPU) | Python+imageio (DDS) |
| 色调映射 | Reinhard | 线性曝光 |
| 输出格式 | PNG (stb_image_write) | PNG (libpng) |

## 常见问题

### 渲染太慢

- 默认 `interior` 预设为 4096 spp × 1920×1080，GPU 渲染约 35 分钟（V100）
- 调试时可改为低 spp + 小分辨率：修改 `console.cpp` 中 `preset interior` 的 `spp`、`width`、`height`
- CPU 后端比 GPU 慢 10-50 倍

### 场景加载失败

确认 assimp 已安装：

```bash
dpkg -l | grep libassimp
apt install libassimp-dev   # 如未安装
```

### 图像过曝或过暗

曝光值在 `console.cpp` 的 `photo.exposure` 处设置。Bistro 内景建议 3.0（搭配 Reinhard 映射）：

```cpp
// 值越大越亮。场景含自发光材质 (emFac=500-1000)
photo.exposure = 3.0f;
```

### GPU 显存不足

Bistro 内景 ~1.32M 面，纹理 ~200 张，GPU 显存占用约 15GB（V100 32GB）。如显存不足，可尝试：
- 降低分辨率
- 减少 spp
- 使用 CPU 后端

---

# 技术报告：渲染管线实现详解

本报告记录 Raypr3sso 渲染管线的完整实现方法、设计思路与实现细节，包括在将 Bistro 内景渲染对齐 NVIDIA 官方效果图过程中做的全部工程决策、踩坑记录与量化验证结果。所有数字均为实测值。

---

## 1. 渲染管线总览

```
                        ┌─────────────────────────────────────────────┐
                        │              控制台 (console.cpp)            │
                        │  create model / create args / render        │
                        └───────┬─────────────────────────────────────┘
                                │
      ┌─────────────────────────┼──────────────────────────────────┐
      ▼                         ▼                                  ▼
┌───────────────┐   ┌──────────────────────┐   ┌──────────────────────────┐
│ 资产加载       │   │ GPU 上传 (gpu_utils) │   │ 渲染参数 (GPURenderArgs) │
│ model.cpp     │   │ 顶点/法线/UV/matIds  │   │ 相机/spp/天空CDF/太阳    │
│ FBX+assimp    │   │ LinearBVH / 材质SoA  │   │                          │
│ DDS 纹理解码  │   │ uchar4 纹理池        │   │                          │
│ 发光三角收集  │   │ 灯光三角形/两级分布  │   │                          │
└───────┬───────┘   └──────────┬───────────┘   └────────────┬─────────────┘
        └──────────────────────┼─────────────────────────────┘
                               ▼
                    ┌─────────────────────────┐
                    │  renderKernel (CUDA)    │
                    │  per-pixel 路径追踪:    │
                    │  相机射线 → BVH 命中 →  │
                    │  BSDF 采样 + NEE + MIS  │
                    │  (面积灯/天空/方向阳光) │
                    │  → 4 通道 AOV 分解      │
                    └───────────┬─────────────┘
                                │ float4 AOV (Dd/Ds/Id/Is + Em + G-buffer)
                                ▼
                    ┌─────────────────────────┐
                    │  后处理 (image.cpp)     │
                    │  降噪器(7遍多尺度)      │
                    │  → AOV 重组 → Reinhard  │
                    │  → bloom → gamma → PNG  │
                    └─────────────────────────┘
```

渲染以**每像素采样累积**为核心：每个像素独立 `spp` 条路径，各路径的全部贡献按 AOV 分解到 `radiance_Dd/Ds/Id/Is`（直接漫反射/直接镜面/间接漫反射/间接镜面）与 `emission` 五个通道，另外累计 `baseColor/normal/position/shapeNormal/roughness/metallic/specular/opacity` 作为 G-buffer 供降噪器使用。方差用 Welford 式 `E[X²]−E[X]²` 在线估计，逐像素输出供降噪器自适应。

---

## 2. 资产与纹理管线

### 2.1 场景加载（model.cpp）

Bistro 内景（`BistroInterior.fbx`）经 assimp 加载，后处理 flag：`aiProcess_Triangulate | PreTransformVertices | OptimizeMeshes | FixInfacingNormals`。加载后 **1,046,609 个三角形、313 万顶点、71 种材质**，场景包围盒在加载时打印（供相机布置参考）。

材质提取按 assimp 键值：`COLOR_DIFFUSE → baseColorFactor`、`COLOR_EMISSIVE → emissionFactor`、`METALLIC/ROUGHNESS_FACTOR`、`REFRACTI → ior`、`OPACITY → opacity`。纹理映射表覆盖 `DIFFUSE/BASE_COLOR/NORMALS/METALNESS/DIFFUSE_ROUGHNESS/EMISSIVE/OPACITY`，并有 **SPECULAR → roughnessMap 的关键映射**（见 §6.2）。纹理路径解析带 URL 解码、`\`→`/`、`.dds` 后缀替换与 `Textures/` 子目录回退。

### 2.2 DDS 纹理解码（material.cpp）

自实现 DXT1/DXT3/DXT5/BC4/BC5 解码（Bistro 贴图为 DXT1 彩色图 + DXT5 规格/法线图），不支持 DX10 扩展。每个 4×4 块解压为 RGBA8；主 mip 解压后生成 mip 链（2×2 盒式滤波）供 CPU 采样。

两个关键点：

1. **`bakeAverageTexel()`（发光贴图平均色烘焙）**：加载后即按 64×64 **二维网格**采样并烘焙 `emissionTexAvg`。两个历史 bug 的教训都源于此函数——
   - 早期版本用 1D 步长 `n/4096` 采样：在 2048 宽贴图上步长恰好等于半宽，采样点只能落在 x=0 与 x=1024 **两列**上（步长混叠），平均结果对亮区不在该两列的贴图恒为 0 → 两盏灯的 NEE 贡献被静默清零；
   - 平均域错误：对原始 sRGB 字节求平均而非线性域（pow 2.2）平均，使 NEE 光强虚高约 2.1×。
   正确实现 = 2D 网格 + **线性域平均**（见 §7.2 的通量补偿）。
2. **`emissionTexAvg` 的加载时烘焙**：渲染路径直接读取烘焙值而不重新扫描贴图字节（大块 host 内存在渲染路径中被观察到被清零），烘焙时机放在 `Model` 加载结束处统一拷贝到材质。

### 2.3 纹理上传（gpu_utils.cpp / bvh_gpu.cu）

所有贴图解码为 **uchar4（RGBA8）扁平大缓冲**上传（每纹素 4 字节）：

- 历史：旧实现同时维护 `cudaArray + cudaTextureObject` 与一份 `float4` 原始数据——Bistro 的 213 张 2048² 贴图需要 **~28GB 显存**（两份完整拷贝）。当显存被其他进程挤压时 `cudaMallocArray` 失败**被静默跳过**（该纹理被置零宽高），kernel 采样回退白色 (1,1,1,1) → 全场景白屏、灯变成 500 均匀发光，且无任何报错。
- 修复：kernel 只使用扁平 uchar4 缓冲手动双线性采样（`gpu_sampleTexture`），彻底删除 cudaTextureObject 路径，显存降至 **~3.6GB**；上传失败逐纹打印 `!! WARNING: only X/Y textures uploaded` 并在 console 端 `RENDER ABORTED`。
- 采样器：UV wrap → 双线性 4 纹素 uchar4 → /255 转浮点。基色/法线/发光贴图共用该路径。

### 2.4 显存占用（uchar4 修复后）

顶点 37.7MB + 法线 37.7MB + UV 25.1MB + matIds 4.2MB + BVH 46.3MB + 材质 SoA + 纹理 3.6GB + 灯光三角形 2.6MB ≈ **4GB**（之前 ~16GB）。GPU 可与其他 CUDA 进程共存；显存不足时渲染以明确错误中止而非产出垃圾。

---

## 3. 加速结构

- **BVH（bvh.cpp）**：SAH 构建，构建时**原地重排面片**（LightObject 的面指针必须在 BVH 构建后创建）。
- **GPU（bvh_gpu.cu）**：BVH 压平为 `LinearBVHNode`（32 字节/节点，722,983 节点），kernel 内迭代遍历，三角形求交用 Möller–Trumbore。
- 遍历返回 `HitRecord{t, u, v, faceIdx}`；`gpu_getHitInfo` 用重心坐标插值顶点法线/UV，并按面法线定向几何法线（`shapeNormal`）。


---

# 技术报告：渲染管线实现详解

> 本报告详细记录 Raypr3sso 的渲染管线实现方法、设计思路与关键实现细节，涵盖从资产加载到最终输出的全链路，以及调试方法论、与 NVIDIA 官方 Bistro 渲染图的量化对齐结果。

---

## 一、系统架构与数据流

### 1.1 整体架构

```
┌─────────────────────────────────────────────────────────────────┐
│  console.cpp — 交互式控制台（命令解释器）                          │
│    create model/args · preset · render · view · exit             │
├─────────────────────────────────────────────────────────────────┤
│  model.cpp — 场景加载（assimp FBX + DDS 解码 + 材质/灯光提取）      │
│      │                                                          │
│      ├──▶ render.cpp / sampling.cpp — CPU 后端（参考验证用）       │
│      └──▶ render_gpu.cu — GPU 后端（CUDA 路径追踪 kernel）         │
│              ▲                                                  │
│  console.cpp 打包几何/材质/灯光 → gpu_utils.cpp uploadModelToGPU  │
├─────────────────────────────────────────────────────────────────┤
│  image.cpp — 后处理（相对钳制 → 归一化 → 降噪 → 重组 → 色调映射）    │
└─────────────────────────────────────────────────────────────────┘
```

### 1.2 GPU 渲染数据流

1. `create model` 阶段：assimp 加载 FBX（1,046,609 三角形、71 材质、~200 张纹理），构建 BVH，收集 4 个发光材质共 44,024 个发光三角形；
2. `render` 阶段：console 把三角形打包为 SoA 数组（verts/norms/uvs/matIds），`uploadModelToGPU` 上传几何、材质、光源与纹理；
3. kernel 每个线程负责一个像素，SPP 次采样累积 4 个 AOV（Dd/Ds/Id/Is）+ emission + G-buffer + 方差；
4. 读回 PerPixelData → `Photo::postProcess` 完成降噪与色调映射 → PNG 落盘（文件名带时间戳 `render_YYYYMMDD_HHMMSS.png`）。

---

## 二、资产与纹理管线

### 2.1 FBX 加载（model.cpp）

- assimp 后处理标志：`Triangulate | PreTransformVertices | OptimizeMeshes | FixInfacingNormals`（预变换顶点使网格拥有独立世界坐标顶点，法线统一朝外）。
- 纹理路径解析：URL 解码 + 反斜杠归一化 + `.dds` 扩展名回退 + 模型目录/Textures 回退。

### 2.2 DDS 解码（material.cpp）

- 支持 DXT1/DXT3/DXT5/BC4/BC5 块压缩解码，只解 mip 0（2048×2048、12 级 mip）。
- 解码结果统一为 RGBA8。

### 2.3 发光贴图平均值烘焙（bakeAverageTexel）

- **用途**：NEE 的平面光亮度 `lt.emission = emissionFactor × texAvg` 需要与逐像素隐式发光处于**同一辐射亮度域**。
- **实现**：64×64 二维网格采样，每样本 `pow(texel/255, 5.0)` —— 指数 5 是"发光对比度 γ"（见第七章），使 NEE 与隐式路径一致。
- **教训①（步长混叠）**：早期版本用一维步长 `n/4096` 采样，在 2048 宽的贴图上恰好只落在 x=0 与 x=1024 两列——两列恰为黑色的贴图被烘焙成 0，该光源的 NEE 贡献被完全清零。修复为二维网格。
- **教训②（色彩域）**：早期版本对原始 sRGB 字节求平均，`Paris_Wall_Light_Interior` 得 0.475，而真实线性平均仅 0.222——NEE 被系统性高估 2.1 倍，全场景被虚光照亮。修复为线性域平均。

### 2.4 GPU 纹理上传（bvh_gpu.cu uploadTexturesToGPU）

- **当前实现**：所有纹理拼成**单个 uchar4 平铺缓冲**（每纹素 4 字节 RGBA），kernel 手工双线性采样（`gpu_sampleTexture`），偏移量由 `texDataWidths/Heights` 前缀累加得到。
- **内存**：~3.6GB（旧实现同时保留 cudaArray+float4 两份拷贝共 ~28GB）。
- **教训（静默 OOM 白屏）**：旧实现在 `cudaMallocArray` 失败时**静默跳过**该纹理（`h_texObjs[i]=0` 后继续），任何上层无感知——当 GPU 被其他进程占用导致 OOM 时，kernel 采样回退纯白 (1,1,1,1)，整个渲染变成白屏（albedo 全白、灯变成 500 平面发光），且没有任何报错。修复：上传失败打印 `!! WARNING: only X/Y textures uploaded` 并在全部失败时 `RENDER ABORTED`，console 直接终止渲染。
- **诊断特征**：正常 Bistro 内景 480×270@320 的 VARDIAG `radMean=0.117`；纹理丢失时 ≈1.085。

---

## 三、加速结构

- **构建（bvh.cpp）**：对模型三角形建立 BVH，构建过程会**原地重排** faces（光照收集必须在 BVH 构建之后进行，保证面指针有效）。
- **GPU 遍历（bvh_gpu.cu）**：构建后展平为无指针的 `LinearBVHNode`（AABB + 子节点偏移/三角形范围），kernel 用显式栈迭代遍历，避免递归。

---

## 四、光传输核心（render_gpu.cu tracePath）

### 4.1 迭代式路径追踪循环

每个像素每样本执行一次 `tracePath`，`depth = 0 .. maxDepth` 迭代：

1. 遍历 BVH 求交；
2. 命中发光面 → 隐式连接（见 4.2）后 `break`；
3. 俄罗斯轮盘赌（见 4.3）；
4. NEE（自发光网格 + 天空 + 方向太阳，见第五章）；
5. BSDF 采样下一弹射方向，更新 throughput；
6. 未命中 → 天空辐射（深度 0 计入 emission，否则经 sky MIS 权重计入 Id/Is）。

### 4.2 隐式发光连接与 MIS 互补

- 命中发光面时按材质级 MIS 权重缩放：NEE 在上一顶点记录 `misSampledMat[]/misSampledW[]`（被 NEE 覆盖的发光材质与其权重 `w_nee`），隐式命中同一材质时 `misW = 1 − avg(w_nee)`——两套估计器互补、无双重计数。
- 钳制：发光贡献亮度钳 1000；depth>0 的隐式连接最终贡献钳 200（firefly 源头）；相机直视（depth 0）不钳——保留 HDR 灯芯。
- 对电介质表面 NEE 不执行、`misSampledCnt` 每顶点重置，保证透过玻璃的弹射不被陈旧权重抑制。

### 4.3 俄罗斯轮盘赌

- 生存概率 `P_RR = 1 − 0.5·√roughness`（粗糙 0.5 → 光滑 1.0），阈值 0.9 以下才启用；电介质跳过。
- 存活路径 `throughput /= P_RR` 保持无偏。
- **教训（过曝根因）**：早期版本除以终止概率 `1−P_RR`（应为生存概率 P_RR），每次弹射把间接光虚高 1.8~5.3 倍，多弹射累积后白墙/地板/天花板全面过曝、阴影被压没——这是本项目排查过的最大过曝 bug 之一。

### 4.4 电介质与介质栈

- 判定：`metallic<0.5 && opacity<0.99 && |eta−1|>0.01` → 电介质。
- 反射/折射按 Fresnel 分支采样；折射进入/离开介质时维护 `MediumStack`（eta + 吸收系数），按 Beer's law `exp(−σ·d)` 着色。
- 阴影射线穿玻璃：`gpu_transparentShadow` 最多 4 段穿越电介质，逐界面乘 Schlick 透射率 `1−F`，透射率过低判定遮挡。

### 4.5 路径正则化

深弹射时将有效粗糙度放宽为 `max(roughness, 0.01·(depth+1))` 仅用于**采样分布**（BSDF 评估仍用真实粗糙度），使高光表面上的路径存续、方差下降，与参考实现一致。

---

## 五、光源系统

### 5.1 自发光网格（面积光）

- 场景仅 4 个发光材质：`MASTER_Interior_01_Paris_Lantern`（吊灯）、`Paris_Ceiling_Lamp`（吸顶灯）、`Paris_CeilingFan`（吊扇）、`Paris_Wall_Light_Interior`（壁灯），共 44,024 个发光三角形。
- **两级重要性采样**：
  1. 按光源对象（材质）功率 CDF 选择对象，选择权重 ∝ `power/(dist²+area)`（距离加权，近处小光源有足够采样率）；
  2. 对象内按三角形**面积前缀和**均匀采样三角形，再均匀采样重心坐标（折叠到三角形内）。
- **K 多样本平均**：粗糙表面 K=4、光滑表面 K=1 个 NEE 样本平均，降低直接光方差。
- PDF 换算：`pdfSA = P(obj)/Area(obj) × dist²/|cosθ|`；`w_nee = pdfSA²/(pdfSA²+bsdfPdf²)`（power heuristic）。
- 钳制：总和一次软膝钳制（光滑 5 / 粗糙 15，保留 35% 过量），避免逐样本钳制对亮源的系统性低估。

### 5.2 HDRI 天空（环境光）

- 内景加载 `san_giuseppe_bridge_4k.hdr`（Radiance HDR，4096×2048）后，天空提供窗光与冷暖对比。
- 亮度 CDF 重要性采样：对 CDF 二值搜索选像素 → 像素概率密度 → 立体角 PDF（`pixelPdf·nPixels/(2π²·sinθ)`）。
- 与隐式逃逸的 MIS 互补：NEE 记录 `misSkyCovered/misSkyW`，弹射射线逃逸命中天空时乘 `1−misSkyW`。
- `RENDER_SKY_SCALE` 缩放天空辐射（概率分布不变，仅幅度缩放），用于艺术化窗光强度。

### 5.3 方向太阳（delta light）

- 确定性贡献：`radiance = sunRadiance × bsdf × NdotL × T`（delta 光无法被 BSDF 采样，无 MIS/PDF）。
- 阴影射线用 `gpu_transparentShadow` 穿过玻璃（最大距离 1e30）。
- 配置：`RENDER_SUN_AZ/EL/INT`。**低仰角（EL=12°）是关键**——高仰角阳光打不进房间深处；对 Bistro 内景，AZ=90°/EL=12° 的阳光穿过窗户在地板形成光池，地板亮度与官方对齐到 −6%。

### 5.4 透明阴影

`gpu_transparentShadow(org, dir, maxDist)`：循环 4 段，命中电介质 → 乘 Schlick 透射率 `1−F` 并从界面后继续；命中非电介质 → 判定遮挡；总透射率 <5% 判定遮挡。

---

## 六、材质系统

### 6.1 色彩空间

- baseColor 与 emissive 纹理采样后做 sRGB→线性：`pow(texel, 2.2)`（GPU 逐像素；CPU `Material::getBaseColor` 同步）。
- 粗糙度/金属度/法线等数据通道不做 gamma。

### 6.2 Packed Specular（Bistro 约定）

- Bistro 的 Specular 贴图是 **16×16 常量 DXT5 小图**，通道语义：**G = 粗糙度、B = 金属度**（实测：木头/布 G=0.741、B=0；`Metal_Chrome1` G=0.349、B=1.0）。
- `packedSpecFlags`：0=普通、1=packed（G 粗糙度/B 金属度）、2=packed+gloss 模式（`RENDER_GLOSS=1` 时粗糙度=1−G，A/B 实验用）。
- **结论**：按"粗糙度"解释与课程参考实现一致（chrome 0.35 半光、木头 0.74 哑光），为默认。

### 6.3 玻璃启发式

FBX 中多数玻璃材质 opacity=1.0 且无 IOR 键。加载时：材质名含 `glass` → `ior=1.5, opacity=min(opacity,0.9)`；`opacity<0.99 且 ior≈1`（液体）→ `ior=1.5`。内景窗玻璃实际是 `frozen_glass`（磨砂玻璃，op 0.9，介电质透光）。

### 6.4 材质参数审计结论

G-buffer 审计证实：金属度/粗糙度管线正确（Chrome 金属 1.0、木头粗糙 0.74）；场景中 97% 像素粗糙度>0.6、94% 金属度=0——"塑料感"主要由粗糙度 0.74 的资产常量与噪点淹没高光造成，而非管线错误。

---

## 七、自发光系统与标定

### 7.1 标定关系（与参考实现等效）

| | 参考实现 | 本引擎 |
|---|---|---|
| 发光亮度 | texel^2.2（忽略 FBX 发光色） | FBX 发光色 0.5 × 1000 × texel^γ |
| 曝光 | 512（内景） | 1.1 |
| 有效辐射 | ~512 × texel^2.2 | ~550 × texel^γ（比值 1.07，标定一致）|

全场景光照都来自灯具，发光倍率整体缩放会被曝光抵消（Reinhard 前线性），但各类钳制（NEE 5/15、隐式 200、firefly 双门）不满足尺度不变性——**任何"修复"×1000 的尝试都会破坏标定**。

### 7.2 发光对比度 γ=5 + 通量守恒补偿

- **动机**：texel^2.2 响应下，贴图中灰 texel（~0.25，灯杆/灯框/玻璃面板区域）辐射亮度 ~23 → 显示 0.96——吊灯杆、灯框全部白亮，与官方（只有灯泡与灯体发光）不符。
- **实现**：逐像素发光改为 `pow(texel, 5.0)`（GPU `gpu_getHitInfo` 与 CPU 烘焙同步）；同时 `emissionFactor ×= avg22/avg5`（γ=2.2 平均与 γ=5 平均之比）做**通量守恒补偿**——总光通量与响应对比度解耦：灯泡仍白亮、中灰区域变暗、房间亮度不变。
- **效果**：红墙 0.395 与官方 0.394 精确对齐；天花板灯带从"整片白亮"恢复为离散灯泡亮点。

### 7.3 吊扇灯去饱和

`Paris_CeilingFan_Emissive` 贴图最亮区域实测为暖黄色 (0.79,0.68,0.46)，而官方灯盘为白光。加载时对该材质的发光贴图做**保亮度去饱和**（`ImageTexture::desaturate`，亮度保持、RGB 置灰），再重烘焙平均值。

### 7.4 发光方向轴（emission lobe）

- **数据结构**：材质级 SoA 数组 `emissionAxis(float3)`、`emissionLobeK(float)`、`emissionLobeU(float)`；混合模型 `lobe = U + (1−U)·pow(max(0, dot(光子方向, 轴)), k)`，U 为均匀地板（保留灯具侧面发光）。
- **分配**：Ceiling_Lamp/CeilingFan/Lantern → 轴 (0,−1,0)、k=2；Wall_Light → 轴零向量（**用发光三角形自身法线**，壁灯式向房间外发光）、k=1.5；全部 U=0.3（`RENDER_EMI_UNIFORM`）。
- **两处应用**（MIS 一致性）：NEE 贡献乘 lobe(−wi)；隐式命中乘 lobe(−ray.direction, shapeNormal)。
- **教训（光子方向）**：NEE 中 `wi` 指向光源，光子沿 **−wi** 传播——第一版传了 `+wi`，方向轴完全静默失效（天花板亮度纹丝不动且无任何报错），靠逐区测量 + 方向审查才定位。

---

## 八、降噪器（image.cpp）

### 8.1 设计思想

320 spp 的 MC 噪声 σ 与纹理细节对比度同量级，传统"用辐射差拒邻居"的滤波器会**被噪声自身拒之门外**（噪声中心像素拒绝同样带噪的邻居，滤波器退化为 passthrough）。本降噪器的设计原则：

1. **噪声自拒的化解**：辐射差比较改用 3×3 局部均值（Lm），对噪声稳定，真实边界（阴影/几何）两侧 Lm 差仍大、保持边缘停止；
2. **纹理保护与去噪解耦**：albedo 相似度权重负责纹理（拒绝跨木纹/布纹边界平均），宽松的辐射项负责平坦区强平滑；
3. **场景通用性**：所有阈值相对鲁棒统计量（中位数）——对任意场景亮度、任意 spp 零调参。

### 8.2 处理流程（postProcess）

```
relativeClamp（每 AOV: 亮度 p99.9×8 相对安全网）
  → filterVar（3×3 混合 Var 与空间方差 E2−dot(E,E)）
  → fireflyClamp（预滤波: >6×3×3中位数 且 >6×3×3均值 才钳）
  → 归一化（lumScale = 合成中位数亮度; radiance/=scale, Var/=scale²）
  → 每 AOV 中位数 Var（varMed）
  → 7 遍 filterRadiance（5×5 高斯, log 域, 自适应步长）
  → 反归一化
  → fireflyClamp（滤波后二次——见 8.4）
  → 重组 finalColor = Dd+Ds+Id+Is+emission
```

### 8.3 filterRadiance 权重模型

- **log 域滤波**：对 `log1p(radiance)` 加权平均（噪声更接近高斯分布，高光不糊）。
- **自适应步长**：`step = 1<<pass`，`Var>12×varMed → ×4`、`>3×varMed → ×2`，**上限 16**（±64px 可达范围）——上限是"漂浮椅子"教训的修复：步长 64 时 ±256px 采样范围会把小接触阴影从四周填平。
- **五项权重相乘**：
  1. 法线幂门控 `dot(N_p,N_q)^1024`：**漫反射通道用 shapeNormal（几何法线）、镜面用 surfaceNormal**——表面法线含法线贴图逐像素扰动，5° 抖动在幂 1024 下权重归零，曾使占能量 65% 的 Id 通道滤波完全失效；
  2. 平面距离门控（shapeNormal 与邻域方向的 tanθ）——阻止跨几何平面混色；
  3. 辐射差（Lm 域）：`k −= |Lm_p−Lm_q|/sigmaL`，`sigmaL = max(√Var/3, 0.05·局部亮度, 0.10·√varMed)`——三路相对化：局部噪声、局部亮度、每图噪声地板；
  4. albedo 相似度：`exp(−da²/2σ²)`，σ=0.15——木纹/布纹即 albedo 变化，这是纹理存续的关键（离线实验 corr 0.09→0.54）；
  5. 材质差（metallic/specular/opacity）。
- 截断 `k<−7.5 → w=0`；镜面额外乘 `max(roughness, 0.04)`（光泽反射不抹平）。
- **方差传播**：`Var' = Σw²Var/(Σw)²`，供后续 pass 自适应步长。

### 8.4 Firefly 处理（双门 + 双重时机）

- **双门**：`亮度 > 6×3×3中位数 且 > 6×3×3均值` 才钳制到该上限。**教训**：只有中位数单门时，暗区中位数≈0，一切正常信号都"超 6×中位数"，间接通道被削掉 19% 能量。
- **双重时机**：预滤波（保护权重与方差估计）+ 滤波后（边缘白噪清理）——边缘停止权重按设计阻止剪影像素被平均，掠射角镜面 firefly 沿物体边缘存活，滤波后二次钳制只杀孤立白点（灯芯大面积连贯亮区局部均值高、不受影响）。

### 8.5 通用化验证（跨场景零调参）

同一组参数在 Bistro@320spp（4.06× 降噪）、ball@64spp（3.95×）、Cornell 上均有效；阴影结构/噪声比 1.67（旧版 1.33）。评估指标：`hf_flat`（平坦区 5×5 高频残差）、`corr`（最终细节与 albedo 细节的相关性）、`grain_gain`、地板阴影深度 `p50−p10`。

---

## 九、后处理管线

- 降噪后 `tonemap`：×曝光 → Reinhard `c/(c+1)` → 暖色调（R×t, B÷t）→ 饱和度提升 → clamp[0,1] → `gammaCorrect`（1/2.2）。
- 之后显示域效果：`bloom`（阈值 0.8 亮区提取 + 5 抽头高斯 + 0.2 强度）、`FXAA`（简化边缘方向模糊）。
- 输出文件名自动带时间戳：`render_YYYYMMDD_HHMMSS.png`。

---

## 十、调试与验证方法论

### 10.1 环境变量调试开关

| 变量 | 作用 |
|---|---|
| `RENDER_DUMPAOV=1/2` | 导出降噪前/后 4 个 AOV + 方差 + G-buffer（f32 二进制，<output>/aov/） |
| `RENDER_ALBEDO=1` | 导出 albedo AOV（验证纹理加载/UV 独立于光照与降噪） |
| `RENDER_DENOISE=0` | 关闭降噪（A/B 对照） |
| `RENDER_GLOSS=1` | Specular G 通道按光泽度解释（粗糙度=1−G） |
| `RENDER_SKY_SCALE` | 天空辐射缩放 |
| `RENDER_SUN_AZ/EL/INT` | 方向太阳方位角（度，+x 向 +z）/仰角/强度 |
| `RENDER_EMI_LOBE` | 发光方向轴指数（0=关闭） |
| `RENDER_EMI_UNIFORM` | 发光均匀地板 U（默认 0.3） |
| `RENDER_CEILING_EMI` | 贴顶灯具 emissionFactor 缩放 |

### 10.2 区域量化指标

与官方图同区域采样对比：地板（底部 20%、左 30%）、红墙（高 30-50%、宽 55-75%）、天花板/顶部（顶部 25%）、整体 median；噪点 `hf_flat`；白斑连通域分析（最大团块尺寸、团块数——区分真实灯芯与 firefly 碎片）。

### 10.3 资产取证

- Python 直解 DXT1/DXT5 块、逐通道统计发光贴图（亮簇/中灰簇/暗区）与 Specular 通道语义；
- emission AOV 判定"发光 vs 被照亮"（吊灯杆调查：γ=5 后杆已非发光体，亮杆是被邻近灯泡照亮的漫反射，官方亮窗背景使其不显眼）；
- 白屏诊断：VARDIAG `radMean≈1.085` + albedo 全白 = 纹理上传 OOM（见 2.4）。

---

## 十一、与官方渲染的量化对齐

最终渲染配置（1920×1080@320，内景）：

```bash
create model bistro_h models/Bistro_v5_2 BistroInterior.fbx models/Bistro_v5_2/san_giuseppe_bridge_4k.hdr
# 相机: pos(-0.833, 3.099, -1.471)  dir(0.986583, -0.152379, -0.035516)  fov 40.5  exposure 1.1
render bistro_h <args> gpu
# 环境: RENDER_SUN_AZ=90 RENDER_SUN_EL=12 RENDER_SUN_INT=110 RENDER_SKY_SCALE=8
```

区域指标（同区域采样，显示域亮度）：

| 区域 | 官方 | 本引擎 | 差距 |
|---|---|---|---|
| 地板 | 0.522 | 0.488 | −6.5% |
| 红墙 | 0.394 | 0.420 | +6.6% |
| 顶部结构 | 0.273 | 0.605 | 2.2× |
| 整体 median | 0.327 | 0.465 | +42% |
| 噪点 hf | — | 0.034 | 无回退 |

**剩余差距的归因**：顶部结构的亮度来自资产灯具形态差异——官方的上部结构处于阴影（嵌入下照式灯具），本资产的贴顶灯具/吊灯上开孔发光照射上部结构；发光均匀地板 U=0.3 是"灯具侧面发光可见（官方特征）"与"上部结构暗"之间的折中点。

---

## 十二、已知限制与后续方向

1. **顶部结构亮度**（0.605 vs 0.273）：进一步压低 U 或改灯具网格几何（把贴顶灯具改为嵌入下照形态）可继续收敛，但需接受灯具侧面发光更暗；
2. **OIDN 机器学习降噪**：传统降噪器已通过鲁棒统计通用化推到收益边界，官方级无噪需集成 OIDN（albedo+normal 引导）；
3. **方向太阳与 HDRI 太阳盘**：当前 delta 太阳与 HDRI 内可能存在的太阳盘有潜在双重计数风险，需在艺术调整时留意；
4. **CPU 后端**：发光 γ=5、方向轴等最新改动仅 GPU 端生效，CPU 后端未完全同步；
5. **时域累积（TAA）**：单帧离线渲染未实现，spp 累积即时间累积。

---

*报告版本 v1.0 · 2026-09-02 · 覆盖自项目启动至官方对齐的全部实现细节与踩坑记录*

## 十三、全代码正确性审计与修复（2026-09-13）

应"检查实现不正确的地方"要求，对 kernel、降噪器、配置管道、天空变换、CPU/GPU 一致性做了逐行审计，修复以下问题（内景 A/B 验证零回归，median +0.001）。

### 13.1 已修复（确定性 bug）
- **P0 · alphaCutout 未绑定**（console.cpp）：`aco` 数组算完却漏 `hostMat.alphaCutout = aco.data()`，野指针被 `cudaMemcpy` → UB、叶片 cutout 功能自上线即失效。教训：新增 SoA 需 `material.h 字段 + console 填充 + gpu_utils 上传` 三处齐全。
- **阴影光线不透叶**（render_gpu.cu `gpu_transparentShadow`）：此前仅玻璃透光，树叶把太阳/天空 NEE 整体挡死，与相机光线的打洞语义矛盾。现对 `alphaCutout && opacity<0.5` 直通，透光层数 4→8。树冠漏光自此生效。
- **applyAzimuthDarken 方位角差 180°**（component.h）：全管线 `phi=2π(u−0.5)`，此函数误用 `2πu`，`RENDER_SKY_BACKDIM` 暗化了相机前方而非背后。
- **GTR1/clearcoat 逆 CDF 底指数写反**（GPU+CPU）：正确式 `c²=(1−α^(2(1−u)))/(1−α²)`。Bistro clearcoat=0 故无感，清除潜伏 firefly 源。
- **天空 CDF 采样 off-by-one**（render_gpu.cu）：CDF 为 exclusive 前缀，应搜 [1,n] 取 texel=j−1；旧码搜 [0,n) 使重要性右移一 texel、末 texel 永不抽。
- **MIS 记录数组 4→8 + K 钳制**：`RENDER_NEE_K>4` 曾静默丢记录→隐式命中重复计入。

### 13.2 已修复（本轮三项 + 额外发现）
- **天空 MIS 权重错向 → 正确的平衡启发式**：NEE 天空侧乘 `w_nee=pn²/(pn²+pb²)`；BSDF 逃逸侧改为在**逃逸方向自身**求 `w=pb²/(pb²+pn²)`（`pn` 由新设备函数 `gpu_skyEnvPdfAt` 做 CDF 查表，`pb`=`prevBsdfPdf` 随分支携带）。旧码在 NEE 方向求 `1−w_nee` 却用在逃逸方向，使深度≥1 天空能量正偏。介电界面 delta pdf 不可比 → 逃逸侧保满权重。
- **delta sun 与锥聚焦亮锥互斥**：`GPURenderArgs.sunConeKill` + `gpu_sunConeMask`，当场景有解析太阳且开启锥聚焦时，把 HDRI 太阳锥从**光照**（sky NEE + depth>0 逃逸）里乘 0，但 depth-0 相机光路不动——太阳辉光仍可见，消除与解析太阳的双重计入。
- **stringlight NEE/隐式同域**：`ImageTexture` 双域烘焙 `emissionTexAvg`(γ5) + `emissionTexAvg22`(γ2.2)，NEE 按材质 `emissionGamma` 选取，修正字符串灯 NEE(γ5) 与逐像素(γ2.2) 的域错配。
- **额外发现：applySunConeFocus 方向反转**（component.h）：旧实现 `f=ambientDim+(1−ambientDim)·s` 把太阳中心压到 ambientDim、锥外反而全亮（与注释"压暗穹顶只留太阳锥"完全相反）。改为 `f=1−(1−ambientDim)·s`。

### 13.3 外景剩余差距的真实归因
标定测试揭示：上述穹顶/传输修正在旧外景配置下几乎不显现。**外景平场的真正原因是 ACES 曝光肩部**——旧 `SUN_INT=40 / SKY_SCALE=1 / exp=1.0` 使整帧 0.65–0.74 均匀挤入 shoulder（去饱和、上下对比恒 1.0、看不到天空）。分解验证：太阳关闭纯天空 median=0.255。重标定到 `SUN_INT=12 / SKY_SCALE=2 / exp=0.6 / WB_STRENGTH=0.7` 后：median≈0.46、街面(0.493)>顶部(0.449)出现明暗、左右分列 std 0.16（方向性显现）、R/B≈1.06（WB 0.4 太红 1.38、1.0 过蓝 0.82，0.7 为中性甜点）。

**结论**：外景与官方的剩余差距由 **相机构图（看不到天空/太阳盘）** 主导，而非渲染传输 bug。真正对齐需官方精确相机变换（工程上不可反推）或人工目视微调构图——这是 rig 级而非算法级问题。

### 13.4 第二轮取证修复（2026-09-14：吊杆发光 / SPP 下限 / 外景偏青 / MENU 镜像）

- **吊杆发光 = bloom 爬升 + NEE 平铺平均假光源（双根因）**。DUMPAOV 取证：杆列在全部 raw AOV（E/Dd/Ds/Id/Is）≈0，最终图却 0.68–1.0 → 能量来自后处理。修复：① bloom 最大 blur step 16→8（footprint ±63px→±15px，官方光晕是贴着灯的紧凑圈）；② NEE 发射从"整图平均平铺"改为**逐三角面按发光贴图 UV 重心采样**（CPU sample 与 kernel 同域），灯架/杆等黑区三角不再当灯用——此前它们每个都按 avg×factor≈140 发射，正是 GI 里杆发亮的物理源头。NEE 与隐式路径由此逐面一致。
- **下划线命名匹配静默失效（新 bug 类）**：`find("ceilinglamp")` 匹配不到 `Paris_Ceiling_Lamp`（lobe 从未生效）；stringlight 的 γ2.2 赋值嵌在灯具 if 块内（`Paris_StringLights_*` 不匹配 → 从未生效）。修复：材质名归一化（去 `_`/空格）后匹配，γ2.2 提升为独立判断。
- **灯具通量再平衡**：逐面发射使灯 NEE 总功率降 ~2.3×（内景整体 -13%）。新增 `RENDER_FIXTURE_GAIN`（标定值 2.0，exposure 1.75）；天花板 0.649→0.543 是 lobe 真正生效、向官方（≤0.35 方向）收敛，非回归。墙 0.383 / 中位 0.453 / 过曝 2.9%，灯芯保持 1.0。
- **SPP 实测（回答"降到 4 行不行"）**：不行。SPP 4/16/32/64 降噪后 median 0.21/0.20/0.28/0.32，相对 320 的 0.467 系统性变暗（64 仍暗 31%），而噪点指标几乎不变——**根因是低 SPP 下 raw 信号尖峰化**（能量集中于少数像素），降噪器的中位数归一化与 firefly 门把真实亮尖峰当噪声钳制。该管线可用下限在 ~128+。改进方向：门限按 SPP 自适应、鲁棒统计中位→均值混合。
- **外景偏青 = 灰色世界 WB 的蓝增益主导**（实测 no-tint 下 WB0.4→R/B 1.45、WB0.7→1.06，即 WB 本身在制造冷暖差）。修复：`RENDER_SUN_TINT="1 0.85 0.72"` 金色太阳 + WB 回调 0.6 → 整体 R/B 1.07→1.25、G/B 0.97→1.03、阴影 R/B 1.00→1.24（青味消除，暖调阴影符合官方下午光）。
- **MENU 镜像 = 缺失 FBX V 轴翻转（2026-11 复核确认的全局根因）**：此前的按材质 V 镜像特判只是让文字碰巧可读。离线正交 UV 光栅化对比证明：MenuSign 黑板在 raw UV 下整体 180°（标题在下、菜单在上），`v'=1−v` 后与官方版面完全一致（木框/标题/菜单/装饰线全部对齐）；`Bistro_Sign_Main` 霓虹、`Shopsign` 的 "Le Petit Coin" 同样由倒置恢复正向。根因：FBX UV 为 V-up（UE4 导入时统一翻 V），而 DDS 采样按 top-down 行序，之前只有个别招牌暴露了该差异。修复：`importFbx` 对 `.fbx` 启用 `aiProcess_FlipUVs`（`RENDER_FBX_VFLIP=0` 可回退做字节级 A/B）；删除 MenuSign 按材质名的 mode-2 V 镜像特判。通用旋钮 `RENDER_UVFLIP_U=<子串,..>` 保留为按面包围盒中心镜像 U 的调试开关。CPU/GPU 共用同一套翻转后的 UV，法线贴图/切线基随之一致。**基于镜像 UV 标定的 v11 band LUT 已删除，旧交付归档（见 §13.6 前注）**。

### 13.5 SPP 自适应降噪器（2026-09-15：低 SPP 系统性变暗修复）

**结论**：低 SPP 的"系统性变暗"（bias）已修复，**可用下限从 ~128 提升到 ~64**（32 勉强、16 预览级、4 粗糙预览）。320 档**零回归以最强形式验证**：重构后代码重渲 1080p@320 与交付 PNG **逐像素字节一致**（`byte-identical: True`，480p@320 同样字节级复现）。4spp 仍比 320 暗 ~54%，这是 MC 信息下限（每像素 4 个样本 + 空间重构），不是降噪器偏差，任何全局增益都救不回来。

**实现**（全部在 `image.cpp postProcess`，新增 spp 参数管道；`console.cpp` 传入 `args.spp`）：

- **(a) firefly 门限 ×k**：`k = clamp(sqrt(320/spp), 1, 8)`，作用于滤波前/后全部 8 处 `fireflyClamp`。原理：低 spp 下合法亮尖峰对局部中位数的超额量 ~1/spp 增长，320 调定的 6× 门限在低 spp 会钳制真实信号。varMed 阶梯门（12×/3×）与 sigmaL 下限**不改**——`Var/varMed` 与归一化亮度下限是 spp 不变的相对量。
- **(b) lumScale 退化中位数回退**（修一个**预存脆弱性**）：480p@4spp 下 >50% 像素 4 个样本全 miss 光源，raw 中位数**恰好为 0**，lumScale 落到 1e-6 地板 → 归一化爆炸 → 降噪输出全黑（首版扫拍实测 median 0.0545 vs 320 的 0.46）。修复：raw 4-AOV 亮度均值 SPP 稳定（~0.217@4 … ~0.217@320），当 `median ≤ rawMean/16` 时回退 `lumScale = rawMean/8`。320 档 median(0.0779) > rawMean/16(0.0136)，交付路径完全不受影响。
- **(c) 能量守恒增益**：末端对 4 个 AOV 乘 `gain = r320 × rawMean / dnMean`，**spp ≥ 320 死区 gain≡1**（保证零回归）。关键设计点：目标**不是** raw MC 均值——320 档交付标定本身包含降噪器的 ~24% 保留率损失（Jensen log 域低估 + 钳制），恢复 raw 均值会把 320 图亮 25%。正确目标是"本帧 320spp 输出的平均亮度" = `r320 × rawMean`。`r320` 默认 **0.80**（bistro 内景交付管线实测 0.759：DENOISE 日志 refGain=1.054@r320=0.80 → r=0.80/1.054），`RENDER_DENOISE_RET320` 按场景覆盖；**自校准法**（避免统计域陷阱）：用 `RENDER_DENOISE_RET320=0.5` 渲一次 320spp，读 DENOISE 日志 `r320_true = 0.5 / refGain`（refGain 在死区也打印，增益不施加）。gain 钳 [0.5, 3.0]。
- **已放弃的方案**（数据驱动）：按帧用降噪输出尖峰度 `S_dn = dnMean/dnMedian` 自估 r320 的幂律拟合——实测噪声 ±15-20%，且 4spp 时 S_dn=256 完全脱离拟合分布（估出 r320=0.31，错 2 倍）。保留 S_dn 仅作诊断日志。
- **DENOISE 日志**：`lumScale / spp / k / Sdn / r320 / refGain / energyGain`。

**objPower 首三角形问题（实测判定"不修"）**：NEE 对象功率原读首三角形亮度，4 盏灯具 3 盏首面是黑框 → objPower≈0，对象选择退化到单灯（直接光方差偏大，均值无偏——ptPdf 除掉了选择权重）。"修复"为逐面真实功率和**看似正确**，但实测 Dd 均值 0.149→0.220（**+48%**）：power-heuristic 的 `w_nee = pn²/(pn²+pb²)` 中 `pn ∝ pPick`，选择权重一变，NEE/隐式两估计器的能量分裂就变，而隐式路径的材质级 MIS 是近似（本征有偏）→ 图像统计漂移。交付标定建在旧行为上，零回归优先 → **保留旧行为**，作为已知方差项（代码注释记录了完整推理与数据）。

**验证数据**（480×270，内景 sun az90/el12/int85、FIXTURE_GAIN 2.0、exposure 1.75；Δmedian 相对同场 320）：

| spp | gain | median | Δmedian | 交付版同点 | noise90 |
|----:|-----:|-------:|--------:|----------:|--------:|
| 4   | 1.84 | 0.210 | −54% | −56%（1080p） | 0.924 |
| 16  | 1.57 | 0.313 | −32% | **−58%** | 0.875 |
| 32  | 1.44 | 0.362 | −21% | **−41%** | 0.795 |
| 64  | 1.29 | 0.402 | −13% | **−31%** | 0.740 |
| 128 | 1.18 | 0.437 | −5%  | — | 0.727 |
| 320 | 1.00 | 0.460 | 0（字节级） | — | 0.681 |

（16/32/64 档改善 18-26 个百分点；noise90 随 spp 单调下降；各档 AOVSTAT Dd=0.149 恒定 = 与交付版同统计。）

**流程教训（本次踩中，永久记录）**：

1. **每场景必须带完整环境变量**：内景最终渲染 = `RENDER_SUN_AZ=90 RENDER_SUN_EL=12 RENDER_SUN_INT=85 RENDER_FIXTURE_GAIN=2.0`（delta sun 穿窗是内景主直接光，日志行 `Directional sun: az=90 el=12 intensity=85` 可核对；tonemap 用默认）。外景 = `RENDER_SUN_AZ=-45 RENDER_SUN_EL=45 RENDER_SUN_INT=12 RENDER_SKY_SCALE=2 RENDER_SUN_TINT="1 0.85 0.72" RENDER_WB_STRENGTH=0.6 RENDER_TONEMAP=aces RENDER_SKY_FOCUS_DIM=0.05 RENDER_SKY_FOCUS_CONE=15`（交付日志可核对行：`Directional sun: az=-45 el=45 intensity=12` + `Sky sun-cone focus: dim=0.05 cone=15deg` + `Sun-cone lighting kill: on`；曾误记 EL=55 且漏 TONEMAP/FOCUS → 全图 median −13% 假差异）。**复现交付图前先 grep 交付日志这三行核对 env**。漏掉 sun env 曾使 Dd 假暗 20×，追了 3 个错误假设才定位。
2. **console `mkdir(outDir)` 是单层**：嵌套新输出目录会静默失败（stb 写图失败无报错）→ 新目录先 shell `mkdir -p`。
3. **统计域**：AOVSTAT 打印 RGB 通道和域（权重和 3.0），`luminance()` 是 BT.709（权重和 1.0）——均衡光下恰好 3×，跨域比数值会得出假 bug（本次"rawMean/24"假警报即源于此）。

---

*报告版本 v1.2 · 2026-09-15 · 增补 SPP 自适应降噪器与低 SPP 验证数据*

### 13.6 白天外景标定（2026-09-17：对齐官方白天参考图）

> **历史章节（pre-UV）**：13.6–13.13 的标定与交付都完成于 FBX UV 镜像 bug 修复前
> （贴图上下镜像）。以下数值、指标和交付图仅作历史记录，不能作为当前基线。
> v11 band LUT 已于 2026-11-25 删除，旧图归档在 `gallery/archive_pre_uvfix/` 与
> `output_gpu/archive_pre_uvfix/`。UV 修复见 §13.4；修复后的基准脚本见
> `scripts/render_bistro_official_match.sh` 与 `scripts/ab_daylight_480p.sh`。

用户提供官方**白天**外景渲染图（1920×1061），要求白天效果与官方一致。标定过程与结论：

**官方白天基准**（从参考图实测）：median 0.349 / mean 0.404 / 过曝 0.02% / R/B 1.019（中性白平衡）；地面亮（cobbleFg 0.69、sunlit 0.75）但**立面深绿暗**（0.19）、阴影偏蓝（shadow R/B 0.76）、雨棚 0.22。构图：相机在街道对面**人眼高度**（Vespa 中心 (0.533,0.585)、横幅/路牌/两块菜单牌为地标），路缘弧线占画面下 1/4。

**最终白天配置**（1080p@320，交付 `output_gpu/archive_pre_uvfix/daylight/final2/`）：

```
RENDER_SUN_AZ=-90 RENDER_SUN_EL=55 RENDER_SUN_INT=12 RENDER_SUN_TINT="1 0.95 0.88"
RENDER_SKY_SCALE=0.05 RENDER_SKY_TINT="0.75 0.9 1.35"
RENDER_EMISSION_SCALE=0.008 RENDER_WB_STRENGTH=0.4
RENDER_TONEMAP=aces RENDER_SKY_FOCUS_DIM=0.05 RENDER_SKY_FOCUS_CONE=15
相机: pos(-17 3.2 0.7) dir(1 -0.11 -0.09) fov 50, exposure 0.85
```

实测对齐：median 0.365（官方 0.349，+4.6%）、mean 0.421（+4.3%）、blown 0.039%、R/B 1.076、awning 1.39×、facade 1.7×（残差主因：黄昏 HDR 天光即使染蓝仍不如真白天 HDR 干净；立面 albedo 实测线性 0.11 与官方同资产）。

**关键发现**：

1. **太阳必须正左（az=-90）**：官方阴影纯向右 → 光线沿 +z；立面法线 -x 与光线垂直 → 零直射（深暗）。az=-45/-70 都会把立面打亮（v1/v2 facade 0.63/0.60）。
2. **黄昏 HDR 当白天天光必须染蓝**：新增 `RENDER_SKY_TINT`（SkyMap 逐通道乘子，CDF 不受影响）。暖灰天光会把绿立面冲成中性灰（实测官方立面 RGB G 主导 0.16/0.195/0.17，我染蓝前 0.46/0.47/0.46 全灰）。**注意 WB 强度会把 tint 中和回去**（gray-world 把"蓝"当色偏纠正）→ 白天配置 WB 降到 0.4。
3. **灯具白天必须几乎全灭**：`RENDER_EMISSION_SCALE`（全局自发光乘子，含 NEE 面光源）——外景灯不在 FIXTURE_GAIN 的名单里，0.008 才够（官方白天只有彩色灯泡读作小饱和点）。
4. **曝光逻辑反转**：黄昏配置是"强环境+低曝光"；白天官方是"强太阳+弱天光+高曝光"（INT12/exp0.85 对比黄昏 INT12/exp0.6——太阳弱、天光更弱、曝光抬高保住地面纹理不死白）。
5. **相机拟合方法论**：NCC 坐标下降会被明暗模式误导（与构图无关）；地标最小二乘会因世界坐标不可靠而退化。**有效路径 = 程序化地标检测（Vespa 蓝色 blob 连通域）+ 逐轴单参数视觉批**：camE→k5（z 避开桩列）→n2（高度 3.2+俯角 0.11 定垂直构图）→yaw -0.09 定水平。

**交付文件**：最终白天外景 `output_gpu/archive_pre_uvfix/render_bistro_exterior/render_20260917_112407.png`（1080p@320，源 `output_gpu/archive_pre_uvfix/daylight/final2/`）；牌子特写验证 `board_close2/`；官方对比图 `/tmp/audit/text_sbs2.png`。

**已知残差（如实记录）**：① 立面亮度仍 ~1.7× 于官方深绿——根因是仓库自带 `san_giuseppe_bridge_4k.hdr` 是黄昏 HDR，暖灰天光无论怎么染蓝/压暗都替代不了真白天 HDRI（尝试过程见下）；② 左侧菜单牌朝向与官方不同（其 MENU 面朝向另一侧，本相机看到空白背板——实例朝向差异，非贴图 bug）；③ 灯丝灯泡比官方略大（bloom 足迹）。**换一张真白天 HDRI（如 sunny_sky 类）作为 sky 参数即可进一步逼近官方**。

**合成白天天空 HDR 尝试（未成功，留档）**：用 Python 生成 RGBE 蓝天空（zenith 蓝→horizon 亮→地面暗）。三轮修正：① flat-scanline 行头 stb 拒收（需 `#?RADIANCE` 签名+`-Y/+X` 文本尺寸行+`(2,2,hi,lo)` RLE 头）；② 引擎加载器把 HDR `×255 钳到 8bit`，值 >1.0 会截顶（天空需预缩到 max≤1）；③ 正确 RLE 写出后渲染指标与黑天完全一致——合成天空在该管线未生效（原因未定位，疑似 sky CDF/上传路径对 8bit 天空另有假设）。**结论：别合成，直接用真白天 HDRI 文件。**

### 13.7 GPU 性能与显存实测（2026-09-21）

**已落地（均通过"同代码同 env 渲染逐字节一致"验证）**：

1. **`__launch_bounds__(TILE_W*TILE_H, 2)`**（render_gpu.cu 的 renderKernel）：基线 210 寄存器 → 每 SM 只能驻 1 个 256 线程 block（2048 上限的 **12.5% 占用**）；强制 2 blocks/SM 后 128 寄存器（ptxas 报 1072B spill/676B reload），但本内核是访存延迟受限（BVH 遍历 + 3.76GB 纹理数组），更多常驻 warp 收益远大于 spill 代价。
2. **阴影快速路径**：host 侧把材质分类为"可证不透明遮挡体"——`!alphaCutout` 且 `opacityFactor × 纹理最小alpha ≥ 0.99`（最小 alpha 在载入时按每 16 texel 扫描；3 通道纹理隐含 alpha=255）。新字段 `GPUMaterialBuffer::shadowOpaque`（material.h 字段 + console 填充 + gpu_utils 的 upMat/cuf 两处 + kernel 使用）。kernel 里 `gpu_transparentShadow` 命中这类材质时直接 `blocked=true` 返回，**跳过整套 hit-info**（baseColor/roughness/metallic/emission 四次纹理采样 + 6 个 powf gamma 链）——等价性可证：opacity ≥ 0.99 使 cutout 分支（需 <0.5）与 dielectric 分支（需 <0.99）都不可达，旧路径必然返回 blocked=true。外景 113/132、内景 60/71 材质进入快路径。

**实测（每档渲两遍取 PNG mtime 差，排除加载时间）**：

| 场景 | 基线 | 新 | 加速 | 输出 |
|---|---:|---:|---:|---|
| 外景 480×270@256 | 23.8 s | 18.5 s | **1.29×** | 逐字节一致 |
| 内景 480×270@320 | 31.4 s | 22.7 s | **1.38×** | 逐字节一致 |
| 外景 1920×1080@320（含加载） | 392 s | 267 s | **1.47×** | 逐字节一致 |

**显存实测**（加载+1080p 渲染峰值，nvidia-smi）：**4685 MiB** = 纹理 3.76 GB（80%）+ 几何/BVH 0.41 GB + 逐像素缓冲 0.41 GB（196 B/px）+ 上下文 0.26 GB。同批纹理磁盘 BC 原生只有 **0.73 GB**，法线贴图占纹理 50%（1.88 GB，源全是 ATI2/BC5）。

**进一步降显存 / 提速的评估结论**：
- **2 通道法线**（存 X,Y，内核重建 Z）：−0.94 GB。CPU 侧已有 `uint8_t((sqrtf(1-x²-y²)*0.5+0.5)*255)` 的量化路径，内核用同一整数取整即可**保持字节一致**。低风险，小提速（法线带宽减半）。
- **纹理保留 BC 块驻显存 + 内核解码**：−3.03 GB（峰值 ~1.7 GB）。CPU 解码全部是整数取整（expand565 整数乘除、`(2a+b+1)/3`、`(a+b+1)/2`、BC4/5 查表、alpha×17），CUDA 可逐位复刻 → 同样能保持字节一致。带宽约为原 1/5，但随机访问按 L2 sector 粒度，实际提速不确定（±10% 量级），主要价值是显存。工作量 1-2 天。
- **不做**：深度/RR 调整（实测 16→4 仅 −8%）；NEE K 调小（等质量下近似中性）；`--use_fast_math`（5-10% 但破坏字节可复现的零回归验证，只适合作可选开关）。
- **光线重排序/按材质分批着色**（用户点名评估）：教科书收益 1.3-2×，但需要波前架构——每条光线的状态（方向/吞吐/介质栈 8 深度/MIS 记录/RNG）约 120-160 B 必须进队列，配合多阶段 kernel 或网格同步；这是渲染器核心重写，周级工作量且对已标定画面回归风险高。便宜的折中"主光线 Morton 排序"只覆盖主命中相干性，约 1.05-1.15×。**同等投入下更推荐自适应逐像素采样**（kernel 已用 Welford 累积方差）：高 SPP 下 1.5-3× 墙钟，代价是输出不再逐像素确定（需与降噪器联合验证）。

### 13.8 纹理 BC 压缩驻显存 + 内核解码（2026-09-21，实现项 3+4）

**做法**：源文件是 BC1/BC3/BC5 的纹理不再解压成 RGBA8 上传，而是把原始块留在显存（0.5-1 B/texel），kernel 在采样时解码（`bcDecodeTexel`，逐位复刻 material.cpp 的整数取整：expand565 整数乘除、`(2a+b+1)/3`、`(a+b+1)/2`、BC4/BC5 查表、BC5 的 Z 重建含截断转换）。**项 3（2 通道法线）被此方案吸收**：BC5 法线直接以 1 B/texel 存储（比 uchar2 的 2 B 更省），Z 由内核重建，与 CPU 完全一致。

**实测**：
| 场景 | 纹理显存 | 1080p 峰值 | 速度（480p@256 相邻对比） |
|---|---:|---:|---|
| 外景 | 3.76 GB → **0.73 GB** | 4685 → **1915 MiB（−59%）** | 39.2s → 38.4s（**无损耗，快 2%**）|
| 内景 | 2.00 GB → **0.40 GB** | — | — |

**正确性**：同二进制开关 A/B（`RENDER_BC_TEX=0` vs `1`）在两场景均**逐字节一致**；另用独立 Python 复刻逐 texel 校验了全部 DXT1 贴图（内景 55 张、外景 109 张）解码一致。开关：`RENDER_BC_TEX=0` 全关、`RENDER_BC_FMT` 位掩码（1=BC1/2=BC3/4=BC5）用于定位。

**过程中修掉的三个真问题**：
1. **内核栈溢出**：BC 解码器里的局部查表数组把每线程栈顶过 1KB 默认上限 → 每次启动 4 万+ "Stack overflow" 且 CUDA 上下文被污染（后续 cudaMalloc 失败）。修：查表改纯标量函数 + `cudaDeviceSetLimit(cudaLimitStackSize, 4096)`。
2. **DXT5 的 alpha 语义**：CPU 的 `decompressDXT5` 先写插值 alpha，随后 `decompressDXT1` 覆盖 alpha 通道 → 实际生效的是彩色块的 1-bit alpha。内核必须复刻这一行为，否则植被 cutout 全错。
3. **CPU 改过的贴图不能走 BC**：`desaturate()`（吊扇灯自发光图）改写了 CPU 侧像素，内核从原始块解码就对不上 → 新增 `ImageTexture::cpuModified`，此类贴图回退 RGBA8（内景因此是 212 BC + 1 RGBA8）。

**验证方法论教训（重要）**：内核重新编译会改变 FP 的 FMA 融合/指令调度，产生 ulp 级差异 → **跨重建比较字节一致会被误判**（本次 BC 改造后，同一份数学的 RGBA8 路径渲染结果也与旧二进制不同）。**零回归验证必须在同一二进制内做功能开关 A/B**；跨重建只能用统计等价性（区域指标 + 噪声分布）判断。

### 13.9 自适应逐像素采样 + 波前管线（光线重排序/按材质分批）（2026-09-23）

用户点名的三项性能/质量功能，一次交付并全部通过同二进制字节级 A/B 验证。

**核心重构（零回归前提）**：原 `tracePath` 的逐反弹着色体抽成共享设备函数 `gpu_shadeBounce`（render_gpu.cu），路径跨反弹状态装进 `GPUPathState`（render_gpu.h：ray/throughput/pathRough/rng/介质栈/MIS 记录/prevBsdfPdf/prevBaseColor/depth）。megakernel 把它放在寄存器里循环调用；波前管线把它放在显存里逐阶段调用。**每条路径的随机流不变**（useed = baseSeed + s×0xABCD，消耗顺序一致），`split` 的 AOV 累加顺序不变 → 两条管线逐位等价。

**关键验证发现**：`gpu_shadeBounce` 内联进两个不同 kernel 时，nvcc 对函数边界处的 FMA 融合决策不同 → ulp 级差异经路径混沌放大，480p@64 下 65% 像素不同（亮度差中位数 0、符号平衡、AOVSTAT 仅 Id +0.33%——纯 FP 噪声，非逻辑 bug）。把 `gpu_shadeBounce` 标 `__noinline__` 后两条 kernel 调用同一份 SASS：**megakernel 与波前逐字节一致**（480p@64 md5 相同、AOVSTAT 全等），实测性能代价仅 ~2%（状态本就走 local memory）。

**功能 1：自适应逐像素采样（`RENDER_ADAPTIVE_SPP=1`）**。`spp` 变为预算上限；每像素在 Welford 累积上做收敛判定：四个 AOV 通道亮度的相对标准误差 `RSE = sqrt(var/n)/(|mean|+1e-3)` 全部 < `RENDER_ADAPTIVE_THRESH`（默认 0.02）即提前停止；`RENDER_ADAPTIVE_MIN`（默认 32）保底、`RENDER_ADAPTIVE_CHECK`（默认 8，宿主取整到 2 的幂）为检查间隔。天空/平坦像素几十个样本即停，阴影/高光边缘像素吃到预算——同样墙钟下噪声预算花在刀刃上。输出方差与均值按实际样本数 n 归一；`ADAPTSTAT` 行报告 avg/min/max/earlyStop；降噪器的 SPP 自适应门改吃有效平均 spp（`getLastGpuAvgSpp()`）。关闭时与固定 spp 路径逐字节一致。

**功能 2+3：波前管线（`RENDER_WAVEFRONT=1`，render_wavefront.cu）**。每样本一轮：`wfGenKernel`（相机光线+路径态生成，跳过已收敛像素）→ 逐反弹循环（[`wfRayKeyKernel`+CUB 基数排序=**光线重排序**，方向八面体编码 2×15bit Morton 键] → `wfTraceKernel` 求交 → [`wfMatKeyKernel`+CUB 排序=**按材质分批**，同材质命中聚簇着色] → `wfShadeKernel` 调 `gpu_shadeBounce` → `cub::DeviceSelect::Flagged` 流压缩）→ `wfAccumKernel`（样本并入逐像素 Welford 累积 + 与 megakernel 同公式的收敛判定）→ `wfFinalizeKernel` 输出与 megakernel 完全相同的缓冲布局。每条路径状态 ~324B 驻显存（1080p 约 0.7GB，全套队列+累积 ~1.5GB）。无原子写辐射数据（每像素每样本只属于一条路径）→ 排序/压缩只改队列顺序，不改任何结果。

**验证矩阵（480×270@64 外景白天配置，同二进制开关 A/B）**：

| 对照 | 结果 |
|---|---|
| mega fixed vs 波前（排序关） | **逐字节一致** |
| 波前 排序开/关、材质分批开/关 | **逐字节一致**（排序不改结果，只改性能） |
| mega 自适应 vs 波前 自适应 | **逐字节一致**（ADAPTSTAT avg=60.9/earlyStop=8719 全等） |

**实测性能**：外景 480×270@64：mega 8.5s / 波前 16.5s（1.9×，小分辨率下 launch/同步开销占比高）；1080p@64：mega 90.4s / 波前 111.7s（**1.24×**）。波前的显存往返税在该场景真实存在但可控；`__noinline__` 代价 ~2%。

**自适应实测**（ADAPTSTAT avg/min/max/earlyStop）：480p 外景@64 预算 thresh0.05：avg 60.9、6.7% 早停；480p 内景@32 预算 thresh0.02：avg 25.0、29.6% 早停（省 22% 样本）；1920×1061 外景@2048 预算 thresh0.02：avg 2018、仅 1.5% 早停、3704s——**该场景在 2% RSE 下几乎全场都是"难像素"**，自适应在此主要是"预算上限+按像素分配"的保险机制（难像素吃满 2048，天空/平坦区提前停），而非墙钟加速器；早停率高的场景（内景）墙钟收益才显著。降噪器在高有效 spp（>320）下自动落在死区（energyGain=1.0、k=1.0），不产生亮度漂移。

**验证矩阵（同二进制开关 A/B，md5 逐字节）**：

| 场景 | 对照 | 结果 |
|---|---|---|
| 外景 480×270@64 | mega fixed vs 波前（排序关） | **逐字节一致** |
| 外景 480×270@64 | 波前 排序开/关、材质分批开/关 | **逐字节一致** |
| 外景 480×270@64 | mega 自适应 vs 波前 自适应 | **逐字节一致**（ADAPTSTAT avg=60.9 全等） |
| 内景 480×270@16 | mega vs 波前、mega_ad vs wf_ad | **逐字节一致**（玻璃/介质栈覆盖） |
| Cornell 64×64 | mega / 波前+排序+分批 | **逐字节一致** |


**新增 console 命令**：`setenv KEY VALUE` —— 运行期改环境变量，一次模型加载跑多配置 A/B（外景加载 3-5 分钟，避免每配置重启）。验证脚本：`scripts/run_wavefront_ab.sh`。

**使用建议**：生产渲染继续走 megakernel（同图快 ~24%）；波前用于大分支场景研究、排序/分批实验基线，或显存充足时的等价替代。自适应采样两管线通用，是高 SPP 无噪渲染的实际杠杆。

> **本条已于 2026-11-29 被 13.16 推翻**：此后新增的按材质间接光缩放、发光 gamma、叶卡着色等分支把 `renderKernel` 的寄存器压力推到 `REG:128 + 2752B spill`（占用率 25%），1080p 交付帧实测波前反超 **2.06~2.40×**。当前交付默认 = `RENDER_WAVEFRONT=1`（≥1080p；小分辨率预览仍走单体，波前在 480p 慢 13%）。

### 13.10 真白天 HDRI 标定（2026-09-23：替换黄昏 HDRI，对齐官方白天外景）

13.6 的残差结论（"黄昏 HDRI 染蓝替代不了真白天"）在本轮落地执行：从 Poly Haven 拉取正午晴空 `qwantani_noon_puresky_4k.hdr`（太阳 el≈50°，与标定的 delta 太阳 el=55° 仅差 5°），替换仓库自带黄昏 HDRI。

**天图预处理（scripts/rotate_sky_hdr.py，自研）**：把 HDRI 太阳盘平移到 delta 太阳方向（az=-90），使内核的 sun-cone lighting kill（方向空间，正确）完整覆盖 HDRI 太阳、直射光只由 delta 太阳投射。**必须用纯偏航旋转**（只移 u 坐标）：第一次用 Rodrigues 全旋转把地平线光晕转成了倾斜亮弧（失真），偏航旋转保持天空竖直梯度自然。HDR 读写复用 make_nosun_hdr.py 的 stb 兼容 RLE 格式（修了两处 numpy 兼容 bug）。

**新发现的潜伏 bug（已修）**：`component.h applySunConeFocus` 的经纬→方向公式 `(cosφ, ·, sinφ)` 与内核/sphereToDir 的 `(−sinφ, ·, cosφ)` 差 90° 方位——太阳锥聚焦一直打在偏离目标 90° 的位置（13.6 的"暗环境+太阳锥"配置实际压暗了错误的方位）。已改为内核同域公式。13.6 旧配置若重渲会因此变化（变好）。

**太阳锥杀的正确用法**：`RENDER_SKY_FOCUS_DIM=0.999`（<1 即开 sunConeKill，但穹顶压暗量 0.1% 可忽略）——真实白天 HDRI 不需要聚焦压暗，只需要"HDRI 太阳盘不重复参与照明"。

**标定矩阵**（480×270@64，分区中位数/官方，scripts/attic/calibrate_daysky*.sh）：

| 配置 | median | cobbleFg(0.808) | facadeGreen(0.137) | awning(0.212) | vespa(0.351) |
|---|---|---|---|---|---|
| 旧黄昏 HDR（13.6 交付） | 0.365 | — | 1.7× | — | — |
| qwantani INT=8 SKY=1 H=0.5 | 0.389 | 0.77× | 1.87× | 1.18× | 1.21× |
| qwantani INT=9 SKY=1 H=0.5（定稿） | 0.397 | 0.79× | 1.94× | 1.22× | 1.25× |
| qwantani INT=10 SKY=0.7 H=0.35 | 0.395 | 0.80× | 2.01× | 1.27× | 1.28× |

**探查结论（如实记录）**：① `RENDER_SKY_BACKDIM`（-x 方位压暗）与 `RENDER_SKY_HORIZON`（仰角衰减）对绿立面亮度**几乎无效**——取证确认立面照明以街面反弹（Id 通道）为主、直射天光占比小，剩余 ~1.9× 差距属 GI 分布差异（与 13.6 记录的 1.7× 同类残差），非旋钮可消；② 雨棚"偏白不红"= 高光照明冲淡固有色，全局饱和度旋钮收效有限。③ 真白天 HDRI 把整体色偏从"灰绿"拉回正确色系（绿立面/红雨棚/暖街面/蓝影），R/B 1.064（官方 1.019）。

**新旋钮**：`RENDER_SATURATION`（显示域饱和度，image.cpp 此前声明未实现，本轮补上；1.0=关闭保证历史渲染零回归）；`RENDER_SKY_BACKAZ`（方位角压暗中心，sun-az 约定，修正原硬编码中心偏移 90° 的问题）；`RENDER_CURVE="x0,y0 ..."`（显示域亮度对比度曲线，Fritsch–Carlson 单调三次 Hermite，1024 项 LUT，image.cpp 新增——官方的"压中间调、保高光"调色任何全局 sun/sky 旋钮都无法复现：实测阳光街面/中位数比值官方 2.31，物理调参上限 ~1.7。该曲线逐像素沿自身亮度缩放、不动色相；默认关闭零回归）。

**定稿配置**（scripts/attic/pre_uvfix/render_bistro_final_daylight.sh）：`qwantani_yaw55_4k.hdr`（正午天偏航旋转），SKY_SCALE=0.6 SKY_TINT="0.88 0.97 1.12"（蓝天光→官方蓝阴影）HORIZON=0.5 HTRANS=0.6，SUN az=-90 el=55 int=14 tint"1 0.93 0.83"（微金），FOCUS_DIM=0.999 CONE=12（太阳锥杀），EMISSION_SCALE=0.008，ACES + WB0.2 + SATURATION1.2 + exp0.70 + CURVE"0,0 0.40,0.35 0.66,0.81 1,1"，自适应 2048/0.02。480p 标定余量：median 0.347/街面 0.807/雨棚 0.226（官方 0.349/0.808/0.212）；立面 ~1.7×（GI 分布残差，如实保留）。

**交付记录（2026-09-23，`output_gpu/archive_pre_uvfix/final_daylight/render_20260923_155832.png`，1920×1061，有效 2026spp+降噪，31min）**：median 0.380（官方 0.349，+8.9%）、**街面 0.801（官方 0.808，0.991）**、顶部 0.950、雨棚 1.268、立面 2.035（GI 残差）、Vespa 1.531、R/B 1.071（官方 1.019）、过曝 0.20%、噪点 hf_flat 0.0160——**图面无可见 MC 噪点**（对比：此前 320spp 交付有明显色噪）。ADAPTSTAT avg=2026/2048（2% RSE 下该场景难像素占绝对多数，早停 1.1%）；DENOISE 死区 energyGain=1.0 无亮度漂移。

**渲染过程事故记录（工具教训）**：compare 脚本的 side-by-side 输出曾因 shell glob 展开覆盖同名输入 PNG（毁了一张 35 分钟成图）——已在 scripts/compare_official.py 加防覆盖保护，render 脚本改为显式取最新文件。

### 13.11 视觉问题取证与太阳方位角修正（2026-09-23 下午，v2/v3 配置）

用户反馈白天外景"整体发白、Vespa 只剩一部分蓝、雨棚残破不可见"。逐区域取证（裁剪对比 + 区域 RGB 采样 + albedo AOV + 四通道光分解 RENDER_DUMPAOV）：

**取证结论**：
1. **albedo 全部正确**（深绿立面/红雨棚/蓝 Vespa/暗绿灌木）——问题 100% 在光照与调色。
2. **AOV 通道分解**：平台 Dd=0.466（直射太阳）远超前景 0.383——**平台在直射阳光里**；立面 Dd≈0、纯反弹照明；Vespa 是 Dd+Id（漫射）而非镜面。
3. **官方影向测量**（官方图阴影指向右下 = 世界 +z 且朝相机 -x）：官方太阳在建筑**后上方偏右**（az≈-45~-60），不是 13.6 定的 az=-90。az=-90 时 el55 的太阳越过屋顶把平台/Vespa/灌木全部打爆（官方这些都在建筑阴影里，只有前景街面受光）。
4. bloom 仅 +0.4% 亮度（排除）；天空强度/树荫透过对泛白影响甚微（排除）；Vespa 泛白 = 强白光照射（太阳金色调+街面暖反弹）把蓝色冲到灰白。

**修复（scripts/attic/pre_uvfix/render_bistro_final_daylight.sh v3 配置）**：
- **太阳 az=-90→-50**（天图太阳盘同步偏航旋转到新方位，锥杀继续生效）：建筑自然遮住平台/灌木/Vespa，前景街面保持受光，影向与官方一致（右下）。
- **太阳色温中性化**（"1 0.93 0.83"→"1 0.96 0.90"）+ **天光染蓝加强**（SKY_TINT "0.65 0.88 1.45"）：Vespa 从灰白恢复蓝调（R/G/B 由 0.34/0.34/0.34 转为 0.34/0.35/0.38 蓝主导）。
- **调色**：饱和度 1.5（实现 image.cpp 的 saturationBoost 死代码）、亮度对比度曲线（阴影压暗+高光肩部，RENDER_CURVE 单调三次 LUT）、WB 0.15、曝光 0.78。
- 新增旋钮：`RENDER_BLOOM`（bloom 开关，取证用）、`RENDER_LEAF_SHADOW_TINT`（树荫透过率，本场景实测不为主因）、`RENDER_SKY_BACKAZ`（方位压暗中心）。

**v4 交付记录（`output_gpu/archive_pre_uvfix/final_daylight_v4/bistro_daylight_final_v4.png`，1920×1061，有效 2028spp+降噪，31min）**：cobbleFg 0.811（官方 0.808，1.004）、awning 1.128、R/B 1.036、mean 0.396、无噪点；发白/Vespa 灰白/雨棚漂白三项已修。残差：立面 ~1.8×、Vespa 银蓝偏浅、雨棚比官方暗、median 0.266 vs 0.349。

### 13.12 阴影区照明配比 + 降噪器纹理损失（2026-09-24，用户三轮反馈驱动）

全图量化对比（v6 vs 官方）给出两组结构性差距：①阴影区（立面/灌木/门框/招牌）亮度 1.5-2.3× 且饱和度只有官方 1/2-1/3——根因是我们的 GI 反弹强（暖白街面反弹照亮一切阴影区）而官方是"弱反弹+强蓝天光"；②前景砖石高频梯度只有官方 0.30×——降噪器把低对比度着色纹理磨平。

**修复 1：`RENDER_INDIRECT_SCALE`（render_gpu.h/gpu_shadeBounce）**。深度>0 的全部辐射贡献（反弹点 NEE、天光逃逸、发光命中、delta 太阳）统一乘该系数——直接光（深度 0）不动，深度>0 各估计器之间的 MIS 配对同缩放（能量缩放而非再平衡，无偏性保持）。默认 1.0 零回归。外景 0.7 + SKY_SCALE=1.6：立面 0.28→0.20、灌木 0.23→0.18、招牌 0.18→0.17（官方 0.14/0.11/0.15），Vespa 保持蓝调且变深，街面保持受光。

**修复 2：降噪器两处（image.cpp）**。问题定位：7 遍滤波**无条件用邻域加权平均替换中心像素**，albedo 门控只保护"albedo 边缘"（σ=0.15 的强色差），低对比度着色纹理（风化痕/积垢）被反复平均磨平；且没有"噪声已足够低就别动"的机制——2028spp 的干净输入也会被磨。
- **方差引导混合**：每遍写回时按像素相对 MC 噪声（sqrt(Var)/亮度）混合滤波值与原值——噪声远低于阈值（默认 `RENDER_DENOISE_NOISE_TARGET=0.05`）的像素保留原样，firefly（Var 巨大）照常滤除。高 spp 输入自动近似直通（"干净不动它"），低 spp 自动全力降噪，320spp 行为基本不变。0=旧行为。
- **albedo 高频细节回注**：`RENDER_DENOISE_DETAIL`（0=关，交付 1.2）——G-buffer 首击 albedo 是无噪声的，其高频残差（albedo−3×3 均值）是纯纹理，按通道乘法回注到降噪后辐射（四 AOV 线性可加，逐 AOV 施加等价于对总和施加）。
- **分区冷暖分级**：`RENDER_SPLIT_WARM`/`RENDER_SPLIT_COOL`（0=关）——官方白天配色的结构特征是"暖阳+冷影"，全局 WB/太阳色温无法复现（调暖太阳会重新暖化阴影反弹、把蓝漆冲灰）。实现在 gammaCorrect 末尾按亮度 smoothstep(0.15..0.75) 分区：高光 R×(1+w·s)/B×(1-0.6w·s)，阴影 B×(1+u·(1-s))/R×(1-0.6u·(1-s))。交付 w=0.08/u=0.12。

**v9 交付（`output_gpu/archive_pre_uvfix/final_daylight_v9/bistro_daylight_final_v9.png`，1920×1061，有效 2026spp+降噪）**：v8 反馈"整体偏蓝"（全局 R/B 0.80）后重平衡——天光蓝染减弱（"0.60 0.84 1.50"→"0.80 0.92 1.22"）、太阳加暖（"1 0.85 0.70"）、WB 0.3、加分区冷暖分级（w0.08/u0.12）。结果：**全局 R/B 0.960（官方 1.019，蓝色偏色消除）**、街面 R/B 转暖、cobbleFg 1.034×、雨棚 0.956×、立面 1.505×（持续 GI 残差）、Vespa/平台偏暗（0.66/0.80×，建筑遮阳重于官方树影斑驳的结构差异）、median 0.267 vs 0.349。v9 配置在 v8 基础上：SKY_SCALE=2.3 SKY_TINT="0.80 0.92 1.22" SUN_TINT="1 0.85 0.70" WB0.3 + 分级。
- **mcVar 快照修正**：`filterVar` 会用 3×3 空间方差（E2−E²）覆盖渲染器的 MC 采样方差——空间方差在纹理区**任何 spp 都很高**（纹理是信号不是噪声），方差引导混合因此被钉死在 1。修复：filterVar 前快照真 MC 方差（mcVar），随 AOV 一起归一化，混合改用真采样噪声（filterRadiance 新增 mcVar 参数）。

**v8 交付（`output_gpu/archive_pre_uvfix/final_daylight_v8/bistro_daylight_final_v8.png`，1920×1061，有效 2028spp+降噪）**：v11 平衡配置（az=-50 el=55 int=14 tint"1 0.90 0.80"、SKY_SCALE=2.6 SKY_TINT"0.60 0.84 1.50"、INDIRECT_SCALE=0.6、ACES+WB0.25+SAT1.8+exp0.70+CURVE、自适应 2048/0.02）。区域对比：Vespa (0.24,0.28,0.39) 蓝色清晰可见（v4 时是银灰）、立面 1.47×（原 1.76×）、灌木 1.59×（原 1.83×）、平台 0.70×（原 1.85×——本配置平台从过亮转为略暗，与官方树影斑驳的平台接近度提升）、街面 1.12×、R/B 0.80（整体仍偏冷——强蓝天光的代价）。**遗留**：立面/门框仍 1.5-2×（反弹+缺 AO 的 GI 残差）、整体偏冷、Vespa 浅蓝 vs 官方浓蓝。纹理梯度 0.28× 的根因在降噪器之外（官方的锐利微阴影/AO/mip 级过滤），降噪器侧已交付方差混合+细节回注两个旋钮。

**Vespa 银色问题专项取证（v4 交付后用户二次反馈"蓝色完全看不到，变成反光的银色"）**：gbuffer 证实 Vespa 材质读取正确（baseColor 蓝、rough 0.5、metal 0.03、F0 0.04）；三轮 AOV 通道分解定案：v4 配置下 Vespa 处于建筑阴影（Dd≈0），其照明**几乎全部由暖色街面反弹（Id，R 通道主导）构成**——金色调太阳晒暖的街面把暖光弹回 Vespa 蓝色漆面，叠加 ACES 高光去饱和，显示为银灰。天光（蓝）本应对冲，但街道峡谷遮挡使其到达量不足。**修复路径**：① 太阳色温中性化（"1 0.90 0.80"）切断暖弹来源；② **天光加强（RENDER_SKY_SCALE 1.3-1.6×）+ 染蓝**——让 Vespa 的峡谷天光照明压过暖弹，B 通道重新主导；③ 饱和度 1.6-1.8。实测排除项：BACKDIM/tanh/更低 SKY_SCALE（无效或方向错）；强暖阳（街面更暖但 Vespa 反弹 R 回弹，回退）。**结果（v6 交付 `output_gpu/archive_pre_uvfix/final_daylight_v6/bistro_daylight_final_v6.png`）**：Vespa body (0.356,0.361,0.420) B 1.18×R、rear (0.343,0.360,0.449) B 1.31×R——蓝调清晰可见（对比官方 rear (0.232,0.374,0.516)，G/B 已贴近，R 仍高——暖弹残差）；街面 (0.80,0.80,0.86)、雨棚红可见、无噪点。



### 13.9 自适应采样 + 波前管线 + 去斑(2026-09-26,完成项:自适应/重排序/材质分批/降噪)

**1) 自适应逐像素采样**(`RENDER_ADAPTIVE_SPP=1` 开启;MIN=32/THRESH=0.02/CHECK=8 可调):
kernel 每像素循环内每 adaptiveCheck 个样本检查一次四个 AOV 亮度均值的相对标准误(RSE),全部低于阈值即提前退出;输出按每像素实际样本数 n 归一。每样本 RNG 由样本序号决定 → 早退=取全量序列前缀,可复现。ADAPTSTAT 行输出 avg/min/max/earlyStop%。
**实测(外景 480p,cap 1024)**:avg=1002.4、earlyStop 仅 **2.2%**——本场景(鹅卵石地面高频阴影+植被+小灯)几乎没有"便宜像素",自适应在此场景节省有限;均匀提高 spp 才是消噪主杠杆(uniform 1024:noise90 −17%,亮度 +6% 是难区真实信号收敛)。

**2) 波前管线 = 光线重排序 + 按材质分批**(`render_wavefront.cu`,`RENDER_WAVEFRONT=1`):每 (pixel,sample) 路径为 GPUPathState 记录,逐弹射阶段 kernel:wfGen → [wfRayKey+radixSort 光线重排序] → wfTrace → [wfMatKey+radixSort 材质分批] → wfShade(与 mega 共用 gpu_shadeBounce)→ DeviceSelect 压缩 → wfAccum(与 mega 同收敛公式)→ wfFinalize。
**正确性不变量**:每路径独立 curandState、无辐射度原子操作、队列顺序不影响结果 → 同二进制开关 A/B 统计等价(实测 median/mean/noise90 与 mega 四位小数一致)。
**性能实测**:480p@256 **5.3× 慢于 mega**(122s vs 21s——每弹射 2 个 radix sort + 5 次启动 + 全局内存路径状态往返,staging 开销在小队列下主导);1024 队列下 3.1×(462 vs 149s)。**结论:V100+本场景下 mega kernel 是主力;波前保留作逐弹射优化的载体**(更大的分辨率/更贵的着色才能摊销)。

**3) 终段去斑**(`image.cpp`,`RENDER_DESPECKLE=<thresh>`,默认 0.20,0=关):gamma 后显示域单遍 3×3 中值替换色度离群点。降噪器的边缘感知权重会保护高对比边界上的残余噪点(灯泡晕/植被边),该 pass 专杀此类孤立离群点。实测 256spp:speckle −56%、noise90 −21%;阈值-细节权衡曲线(0.10→细节 71%/0.20→88%/0.30→94%)已实测,0.20 为拐点。

**消噪配方(交付)**:`RENDER_ADAPTIVE_SPP=1 + spp=1024(预算)` + 默认去斑 + 降噪器。1080p 终图见 output_gpu/archive_pre_uvfix/final_noise/。

### 13.13 官方配色结构特征：P1-P4 全实现（2026-09-27，用户四轮反馈驱动）

用户要求"每个地方的颜色和官方一样"，方案 P1-P4 全部落地（`scripts/attic/pre_uvfix/render_final_v10.sh` 一键复现，交付 `output_gpu/archive_pre_uvfix/final_daylight_v11/bistro_daylight_final_v11.png`）：

**P1 日光分离 AOV（`sunMask` 通道）**：`PerPixelData.sunMask` + kernel 累加深度-0 太阳贡献（锥抖动经阴影射线平均=天然软阴影 matte）+ 宿主读回 + console→`Photo.sunMask`。`RENDER_DUMPAOV` 导出 `sunmask.f32`。实测 mean sunliness 0.193，可视化确认阳光/阴影分区正确。

**P2 sun-keyed split-tone**：`RENDER_SPLIT_KEY=sun` 时暖/冷分区键从"显示亮度"换成 P1 的日光 matte（`sunnliness=blur(sunMask)/总亮度`，smoothstep）——暖只加在真受光像素、冷只加在阴影像素。原静态变量改为 `Photo.splitWarm/splitCool/splitKeySun` 渲染期字段（否则会话内 setenv 不生效，标定脚本实测发现）。

**P3 自动标定（`scripts/attic/calibrate_fit.py`）**：单会话（一次模型加载）内坐标下降扫 7 个渲染期参数（sun tint×3/WB/split×2/indirect），480p@64 每评估~13s，分区 log-luma + R/B 双项打分。完整 52 评估：score 7.24→**6.64**，最优 sun(1.03,0.85,0.70) wb0.5 split_w0.08 split_c0.07 ind0.48，写 `best_params.json`。

**P4a SSAO（`RENDER_AO=1`）**：位置缓冲切线平面遮挡（12 taps/半径12px，逐像素旋转去带），只作用间接通道（直接光已有追踪阴影）；OIDN 路径按像素间接占比折算施加。门框过亮 2.2×→1.9×。

**P4b 精确 sRGB（`RENDER_SRGB_EXACT=1`）**：baseColor 用真分段 sRGB EOTF 替代 pow2.2（默认关零回归）；实测差异细微（~0.005），保留为可选旋钮。

**P4c OIDN 集成（`RENDER_OIDN=1`）**：external/oidn/ 预编译 v2.2.0（CMake 自动探测+RPATH），RT 滤镜 CPU 设备，albedo+normal 引导，HDR 输入。**关键**：放在自研滤波之前喂原始 AOV（单次降噪）——双重降噪纹理梯度 0.0101，单次 0.0239（2.4× 保留）。

**P4d LUT 亮度分带（`RENDER_GRADE_BANDS`；标定值已于 2026-11-25 移除）**：`scripts/make_lut_grade.py` 按亮度 9 带中位数增益拟合（抗内容错位），管线 gammaCorrect 末段分段线性施加。因 grade 是最后一步无下游，**离线对成图施加新 bands ≡ 重渲**（省 70 分钟）：v10→v11 median 0.270→0.306、mean 0.397（官方 0.404）、street 0.98×。该 LUT 拟合自镜像 UV 的渲染，已从所有 preset/脚本删除；解析与实现保留，待 UV 修复后重新拟合。

**v11 交付指标（pre-UV 历史值；LUT 已移除）**：R/B 1.053（官方 1.019）、mean 0.98×、median 0.88×、street 0.98×、awning 0.81×、facade 1.54×（GI 残差）、Vespa 蓝色清晰 0.77×、hf_flat 0.022（无可见噪点）。**遗留**：facade 1.5×（纯反弹 GI 分布，需更强 AO 或官方 rig）、Vespa 饱和度浅于官方浓蓝、整体仍略冷略暗——均为 rig/几何级差异，配色结构（暖阳冷影+各固有色分区）已按官方特征实现。

**2026-11-25 UV 修复后状态**：FBX V 翻转（§13.4）改变了所有贴图采样，上述数字不再适用；v11 LUT 已删除，交付图/脚本归档（`output_gpu/archive_pre_uvfix/`、`scripts/attic/pre_uvfix/`）。重新标定（2026-11-25）：在 PnP 官方机位、修正 UV、480p/320spp 与真实后处理链上扫描曝光×单调曲线，定稿 **exposure 0.6535 + 9 点 `RENDER_CURVE`**（见 `kDaylightRig`）。实测 median 0.345（官方 0.349）、cobble 0.814（0.808）、awning 0.207（0.212）、top 0.345（0.312），zone MAE 0.049；facade 0.242（官方 0.137）与 Vespa 0.253（0.351）是固有色/光照残差——二者基础亮度重叠且修正方向相反，纯亮度曲线无解，需材质/GI 级调整。LUT 未重拟合，当前不需要。

### 13.14 GPU 后处理管线 + OIDN CUDA 设备 + fast_math 开关（2026-11-22）

三项性能项一次交付：

**1) 后处理 GPU 化（`RENDER_POST_GPU=1`，`src/image_gpu.cu`）**：`Photo::postProcess` 的完整 CUDA 镜像——relativeClamp / filterVar / fireflyClamp / 归一化 / NL-means 多尺度阶梯（log 域 + 5 项边缘感知权重 + mcVar 噪声引导混合）/ AO / albedo 细节回注 / energyGain / emission 降噪 / 重组 / tonemap(WB) / bloom / gamma(ACES/tanh + saturation + curve LUT + split-tone + grade bands) / despeckle / FXAA 全部 kernel 化。抽样统计（1/7、1/13、1/4）使用与 CPU 相同的步长，样本回 host 做 `nth_element` 中位数；结束时回写全部 host 缓冲（AOV / finalColor / emission / oidnColor / sunliness），下游 save / DUMPAOV / 服务端预览编码无感。CPU 后处理代码零改动（默认路径零回归）。**验收（ball 512×512@512spp，同二进制开关 A/B）**：DENOISE 日志逐项一致（lumScale=0.0567 Sdn=3.18 refGain=0.825），输出 PNG **100% 像素一致**（max absdiff 1，uint8 舍入级）；GPU 后处理全程 59ms（upload 28 + denoise 25 + display 1 + download 4）。注意：该路径与 CPU 构建的浮点结果跨编译器存在 ulp 级差异，验收标准为统计等价；字节级 A/B 标准仍适用于默认 CPU 路径。

**2) OIDN CUDA 设备（`RENDER_OIDN_DEVICE=gpu`，默认 cpu）**：预编译 OIDN 2.2 包自带 `libOpenImageDenoise_device_cuda`。实测发现 CUDA 后端**不能解引用普通 host malloc 内存**（报 "image data not accessible by the device"）——OIDN 调用统一走 `oidnRunRT`（image_gpu.cu，CLI 与服务端共用）：GPU 模式下 color/albedo/normal 经 `oidnNewBuffer` 设备缓冲 staging（`cudaMemcpy` 进/出，UVA 寻址）；**任何失败（设备创建 / commit / filter 执行 / staging / 拷回）自动回退 CPU 设备**（历史 shared-image 路径，字节级不变）。实测 GPU vs CPU 设备输出：85% 像素逐字节一致、其余 ±1（后端 FP 差异），median/mean/std 全部一致。

**3) `--use_fast_math` 开关（CMake `-DRENDERER_FAST_MATH=ON`，默认 OFF）**：§13.7 的评估落地——CUDA kernel 提速选项，代价是破坏字节级可复现验证（ulp 级 FP 差异），只用于吞吐实验；构建摘要打印状态，默认关闭零影响。

组合验证：`RENDER_POST_GPU=1 + RENDER_OIDN=1 + RENDER_OIDN_DEVICE=gpu` 单管线全通（POSTGPU 173ms 含 OIDN GPU 滤波）。`render_server` 同步编译 image_gpu.cu，渐进预览链（每 chunk 边界的 `encodePreview`）与精修终帧直接受益。

**独立代码审计（交付当轮，22 项逐项对照 CPU 语义）**：发现并修复 3 处——① P0：sunliness 缓冲在 `DoDenoise` 关闭时未写入但被 `kGamma` 按指针非空消费（垃圾显存），改用 `sunlinessReady` 标志门控（与 CPU 的 `sunliness.empty()` 回退 luma 键语义对齐）；② P1：`photo.oidnColor` host 副本原在 OIDN 后立即赋值（缺 AO/energyGain 乘子且中途失败残留旧值），改为最终回传段从 device 同步（与 CPU 原地修改语义一致，失败回退路径零残留）；③ P2：回传段半更新态以注释标注（概率极低，接受）。修复后回归：常规 A/B 100% 像素一致（maxdiff 1），`RENDER_DENOISE=0 + RENDER_SPLIT_KEY=sun` 组合 100% 一致且 maxdiff 0。已核对一致项 19 个（NL-means 全权重项、firefly 双门、AO hash/tap、detail、energyGain r320 死区、WB/bloom/gamma/despeckle/FXAA/emission/重组、抽样 stride、缓冲生命周期无泄漏、server encodePreview 衔接、CMake 覆盖、符号一致性）。已知限制：DevBuf 每次调用全量 cudaMalloc/Free（约 0.3KB/px），server 逐 chunk 调用时有毫秒级开销，跨 chunk 缓存列为后续优化项。

### 13.15 Foliage P0/P1：逐像素叶色 + 覆盖率感知冠层阴影（2026-11-26）

背景：吊篮叶片仍"塑料/荧光绿"。取证发现两个实现问题：

1. `RENDER_FOLIAGE_*` 原先乘在 `baseColorFactor` 上，但 12 个 `Foliage_*` 材质都是 `bc=tex`（factor 为白色），去饱和对白色 factor 是空操作；荧光感其实来自贴图色 + 过曝高光（吊篮区 G>0.6 像素 22% vs 官方 8%，饱和度反而更低 0.27 vs 0.35）。
2. 阴影射线对 alphaCutout 是二值判定（过滤后 alpha<0.5 全透、≥0.5 全挡）。480p 下吊篮仅 ~30px，mip 平均 alpha 落在 0.5 附近，冠层几乎不产生自阴影。

实现：

- `GPUMaterialBuffer::foliage`：load 时按名称标记（12 个材质；`Plantpots` 不含 "foliage/leaves/flowers/hedge/bush/grass" 关键词，不误标）。`gpu_getHitInfo` 对 foliage 逐像素做 luma 保持的 sat/gain/tint 变换，并同步作用于降噪器的 level-0 albedo guide。
- `RENDER_LEAF_TRANSMISSION`：覆盖率感知阴影——每张叶卡 `T *= (1-alpha) + alpha*transmission`（alpha 为 mip 过滤后的覆盖率），替代二值分支。未设置时旧路径字节级不变；`-1` 显式强制旧路径（A/B 诊断）。
- `applyFoliageEnvFromEnv()`：统一解析 `RENDER_FOLIAGE_*` / `RENDER_LEAF_*`，console 与服务端共用（服务端此前从未安装 `RENDER_LEAF_SHADOW_TINT`）。

定版（`kDaylightRig`）：ALBEDO 0.45 / SAT 1.30 / TINT 0.90 0.97 1.08 / TRANSMISSION 0.20。480p 实测吊篮：饱和度 0.27→0.28、过曝像素（G>0.6）22%→18%；P1 的差分集中在冠层（0.58% 像素，均值 0.004），480p 下收益有限（mip 已把叶间空隙平均掉），主要收益在 1080p+ 的冠层自阴影与叶间层次。

**P3（同轮）：卡片着色收敛**。`RENDER_FOLIAGE_NORMAL_BEND=0.25`（法线向 +Y 弯曲，打破整片卡片同向）、`RENDER_FOLIAGE_ROUGH_MIN=0.55`（高光从锐利点扩成叶面宽光泽）、`RENDER_FOLIAGE_SPEC=0.50`。480p 吊篮：饱和度 0.282→0.293、green 0.205→0.209、glow 0.180→0.183（噪声内）；cobble/awning/facade 分区不变，基线护栏 PASS。`scripts/daylight_baseline.json` 已更新为该状态——后续 P2 等改动必须继续通过 `check_daylight_baseline.py`，不得低于此基线。

**P2（同轮）：薄片透射瓣**。`gpu_evalBSDF`/`gpu_pdfBSDF`/`gpu_sampleBSDF` 增加第四个混合瓣（权重 0.35，采样半球的 -N 方向）：背光方向只返回 `baseColor × RENDER_LEAF_TRANSMISSION / π × |N·L|`，透射色与 P1 的阴影透过率共用同一旋钮，能量一致（反射 + 透射 < 1）。太阳/灯光 NEE 允许 foliage 的背面方向并用 `|N·L|`，天空反向由 BSDF 采样 + escape MIS 覆盖；`pdfBSDF` 对 `V≈-L` 的退化半向量做了保护。480p 吊篮：饱和度 0.293→0.314、glow 0.183→0.167，差分 2.3% 像素（质心在吊篮），无新增 firefly；全局 median -0.008（自适应采样/降噪的噪声级），基线护栏 PASS。基线已更新到 P2。

**1920 交付帧验收（2026-11-27，`output_gpu/delivery_p2/delivery_1920.png`，已入库为 `gallery/delivery_20261127.jpg`，1920×1061，有效 2010spp，3.85h）**：无 NaN、无新增 firefly（luma>0.99 占 0.60%，其中 R 通道 4.33%——暖阳砖石的高光裁剪）。原生 1:1 吊篮：sat 0.351（官方 0.376）、glow 0.146（官方 0.120）——**P2 在交付分辨率下才真正体现**（480 预览的 sat 0.314 低估了它）。原生全局：median 0.3817 vs 官方 0.3483（+0.033）、p25 +0.036、p75 -0.022、R/B 1.186 vs 0.978；分区 facadeGreen +0.096 / topStrip +0.060 / awning +0.004 / cobble -0.017 / vespa -0.065。

**预览与交付的色调差异根因**：AO 半径是像素单位（`RENDER_AO_RADIUS=12`）。480p 下 12px 覆盖约 2.5% 画面宽度，1920p 下只剩 0.6%，屏幕空间 AO 大幅减弱 → 1920 帧的阴影/中间调比 480 标定亮 ~0.03。因此 480 基线不能用于 1920 帧。已新增 `scripts/daylight_baseline_1920.json`，`check_daylight_baseline.py` 按图像宽度自动选择 480 预览 / 1920 交付基线。后续若做分辨率无关 AO（世界尺度或按高度缩放半径），属于有意的色调变更，需同步更新 1920 基线。

残留：全局暖偏（R/B 1.186 vs 0.978）、灯杆金属与花盆过亮、叶片饱和度略高（sat 0.351 vs 0.376 已接近，但叶面高光仍偏亮）。

### 13.16 交付管线切换到波前（2026-11-29，1920 交付帧 2.4× 提速 + 逐位 parity）

起因：1920×1061/2010spp 交付帧要跑 2.4~3.8h。取证结论是**架构 + 硬件代际**，不是代码 bug：`renderKernel` 把整条路径放在寄存器里逐反弹循环，加了 13.12/13.15 的按材质缩放、发光 gamma、叶卡分支后 `REG:128 + STACK:2752B spill`，占用率被钉在 25%；`nvidia-smi dmon` 实测 SM 95%、显存带宽仅 9~18% —— 典型**延迟受限**（内核注释自认 memory-latency bound）。V100 无降频（1380MHz），单路径 ~37 万 SM 周期。13.9 当年"生产继续走 megakernel"的建议正是在这次回归之后失效的。

**先补 parity 缺口，再切路径**。审查 `render_wavefront.cu` 发现 13.12 之后新增的两件事只在单体路径实现，波前路径静默缺失：

1. `wfAccumKernel` 没有应用 `Material::indirectScale`（按材质首命中间接光缩放）——意味着 13.14/13.15 的 MENU 黑板修复在波前管线上**完全不生效**（id48 亮度会回到 0.42 而不是 0.27）；
2. `WFPixelAccum` 没有 `matID`、`wfFinalizeKernel` 不输出、host 不回读——AOV 的 materialID 通道（分区验收脚本的掩码来源）整条丢失。

修复严格按单体顺序移植（scale→matID→clampF→sum→sum²→++n→收敛判定，缩放作用在 clamp **之前**，因此均值与方差同时看到缩放后的 Id/Is，与 [render_gpu.cu](file:///home/biwenbin/VSCodeProjects/RenderEngine/src/render_gpu.cu) 逐位同序）。

**逐位验证（960×530@320，`RENDER_ADAPTIVE_SPP=0`，同二进制仅切 `RENDER_WAVEFRONT=0/1`）**：PNG 数组 `array_equal=True`、max diff **0/255**；`gbuffer(17ch)/rad_Dd/Ds/Id/Is/sunmask` 全部 max diff **0**；materialID 通道 100% 一致（97.4% 非零、83 个材质）；MENU id48 luma 两路径同为 0.2654（修复值在波前生效的直接证据）。

**性能**：

| 口径 | megakernel | wavefront | 提速 |
|---|---|---|---|
| 1920×1061@64spp（同会话背靠背 A/B） | 455.92s | 221.64s | **2.06×** |
| 480×270@256spp | 236.05s | 270.93s | 0.87×（小分辨率反而慢） |
| 1920×1061 交付帧（预算 2048/自适应） | 8701s（`delivery_shadow`） | **3628s**（`delivery_wf`） | **2.40×** |

交付帧吞吐 4.09e9 paths / 3628s ≈ 1.13M paths/s（单体同图 ≈ 0.47M）。两帧 ADAPTSTAT 有效样本量一致（avg 2010.0 vs 2009.4，earlyStop 1.9%），所以提速不是靠少采样换来的。**小分辨率预览不要开波前**（每样本 30+ 次 launch/同步的固定开销 + 每路径 ~324B 显存往返，480p 下净亏 13%）；建议 ≥1080p 才用。

**1920 交付帧质量验收（`output_gpu/delivery_wf/`，含 13.14 琥珀灯罩修复）**：`check_daylight_baseline.py` 1920 基线门槛**全 PASS**（global median 0.363 / mean 0.414 / p10 0.080 / p25 0.191 / p75 0.586 / blown 0.0046；cobbleFg 0.794、facadeGreen 0.247、awning 0.209、topStrip 0.379、vespa 0.299；吊篮 sat/green/glow 6 项全过）；`scripts/validate_daylight_report.py` 6/6 PASS（MENU 板 0.276 vs 官方 0.264、玻璃 0.101 vs 0.105、灯杆金属 0.255 vs 0.228、卵石 0.717 vs 0.690）；阴影分区 mean 0.274 vs 官方 0.272；灯罩 (0.791,0.514,0.243) R/G 1.54 / R/B 3.25（官方 R/G 1.44 / R/B 2.84，已脱离纯红，仍略偏暖）。与上一版单体交付帧对比：materialID 100% 一致、三个分区 luma 差在第 4 位小数、mean |diff| 0.646/255、>2 级仅 1.73% 像素——差异集中在灯罩，即本轮有意的 gamma 变更。

**结论**：交付默认改为 `RENDER_WAVEFRONT=1`（1080p+）；两管线的字节级等价性由 `scripts/check_pipeline_parity.py` 守护（`python3 scripts/check_pipeline_parity.py <单体帧目录> <波前帧目录>`，两边都需 `RENDER_DUMPAOV=1`），任何只加在单体侧的按材质缩放 / AOV 输出，都必须同步移植到 `wfAccumKernel`/`wfFinalizeKernel`，否则波前帧会静默丢效果。注意波前默认**不打进度条**（每 8 个样本一次 D2H 同步会拖慢主循环），`RENDER_VERBOSE=1` 可恢复。

**自适应阈值放宽被否决（同轮 A/B，`RENDER_ADAPTIVE_THRESH 0.02→0.04`、`MIN 48→32`，960×530/预算 2048/波前/同种子）**：avg 有效样本 2014.4 → 1991.9（**仅省 1.1%**），earlyStop 1.7% → 2.8%，按 `var_*` AOV 反算的逐像素 RSE 中位数两帧相同（全体 0.098 vs 0.096，阴影区 0.125 vs 0.124，比值 0.99~1.01），亮度漂移 <0.2%。原因是本场景在 2048spp 下的实际 RSE 中位数约 0.10（阴影区 0.125），**远高于 0.04 阈值**，所以放宽阈值只影响极少数暗像素/Sky 尾巴，撬不动主体采样预算——自适应在此场景是"预算分配保险"，不是加速器。两帧墙钟（2030s vs 2560s）不可比：同卡有他进程（12GB SegMamba）间歇占用。**维持 `0.02 / 48`**，不要再为提速重复这一轮实验。

### 13.17 硬件纹理对象：实测否决（2026-11-29）

`GPUMaterialBuffer::texObjects` 自初始化起就标着 `BROKEN, use texData`。原始失效模式不是算法错，而是**显存**：旧实现同时持有 `cudaArray + cudaTextureObject` 与一份 `float4` 原始数据，Bistro 的 213 张 2048² 贴图要 ~28GB；显存被挤压时 `cudaMallocArray` 失败被静默跳过，该纹理宽高置 0、采样回退白色 → 全场景白屏且无报错（2.3 节）。现在贴图已 BC 压缩驻显存（0.73GB）+ RGBA8 mip 链（1.25GB），所以才值得重新评估。

**先算清楚改造要付多少**：

- CUDA **不支持** BC/DXT 压缩纹理数组（这是 OpenGL/D3D 的能力），要上硬件采样必须解压成 RGBA8 常驻：L0 合计 5.66GB + 现有 mip 1.89GB = **7.54GB**，相对现在净增 **+5.5GB**。
- CUDA **没有 textureGrad**。路径追踪的次级光线没有屏幕空间导数，硬件三线性/各向异性无法自动表达；只能用 `tex2DLod` 逐 tap 取，LOD 计算、各向异性 tap 分布、解码域平均仍得自己做。
- 硬件双线性权重是定点（8bit 小数），且 BC 由我们自己的整数解码 → 改造后帧不再逐位可复现（CPU/GPU 交叉验证与历史帧对比失效）。

**再实测它到底能拿回多少**（1920×1061 / 16spp / maxDepth 12 / 关自适应与降噪，同二进制同种子，内核计时，取"Calling renderGPU"到进程退出的墙钟；每组 2-3 次）：

| 配置（波前，交付路径） | 内核墙钟 | 相对基线 |
|---|---:|---:|
| 完整软件采样（4 tap 双线性 + BC 解码 + mip 链 + 各向异性 + 域平均） | 28s（27–31） | 基线 |
| 临时探针：最近邻单纹素（1 load + 1 decode，无双线性/mip/各向异性） | 24s（23–24） | **−16%** |
| `RENDER_ANISO=1 / 2 / 4` | 31 / 30 / 30s | 无差别 |
| `RENDER_LOD_SCALE=0`（强制 level 0，绕开 mip 链） | 29s ×2 | 无差别 |
| `powf` → `__powf`（域平均） | 27–28s | 无差别 |
| 单体路径：完整 / 最近邻探针 | 45s / 32–33s | **−27%** |

**结论**：成本既不在 powf、也不在 mip 链、也不在各向异性 tap 数，而在**双线性的 4 次散列 load + 4 次 BC 解码本身**。整条纹理内存路径的上限约 **17%**（交付路径），而硬件方案受"必须保留自有 LOD/tap/域平均"限制最多拿回约 12%，代价是 +5.5GB 显存、失去 BC 原生驻留与逐位一致、以及 2.3 节那种静默失败风险。**因此不做改造，保留软件采样器**；纹理这条提速路线到此关闭，后续提速杠杆应放在跨样本调度/多卡等别处（单体路径的 −27% 只是因为它的占用率被 `REG:128 + 2752B spill` 拖低，而它已不是交付路径）。

**实验陷阱（记录以免重犯）**：第一版探针用 `RENDER_TEX_PROBE=2` 想单独关掉域平均，但 `gpu_sampleTexture` 里的判据是 `if (d_texProbe)`，2 也是真值 → 提前走了最近邻分支，于是"关域平均"和"关全部采样"测出同样的 24s，一度误判 powf 是瓶颈。**探针的取值必须用 `==1` 这类精确比较**，否则测的是另一个分支。

### 13.18 波前阶段剖析：跨样本调度/多进程分帧否决，占用率修复 −24%（2026-11-29）

用 CUDA event 对每个阶段单独计时（1920×1061、16spp、maxDepth 12、关自适应/降噪，16 个样本累计）：

| 阶段 | gen | 光线排序+key | trace | 材质排序+key | shade | 流压缩 | 累加 | 合计 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| ms | 0 | 46 | 4476 | 32 | **22334** | 6 | 0 | 26893 |
| 占比 | 0.0% | 0.2% | 16.6% | 0.1% | **83.0%** | 0.0% | 0.0% | 100% |

**跨样本调度（否决）**：排序/材质分批/流压缩/gen/累加合计 **0.3%**，shade+trace 占 99.6%；内核阶段墙钟 ≈28s 对应 GPU 忙碌 26.9s（96%），没有流水线气泡可填。让不同样本的阶段互相重叠，上限就是那 0.3%（而且排序本来就不改结果，13.9 已证逐位一致）。**不做。**

**多进程分帧（否决）**：GPU 已饱和——实测 2 个并发 960×530@64（同相机同种子）合计 84s，而单进程 38s×2=76s，反而慢 10%（L2/上下文争用），且每进程要各自再占 ~5GB（纹理+BVH）。注意分帧本身有正确做法：**sample splitting**（各进程跑不相交的样本区间、最后合并累加器）没有 AO/降噪接缝问题，tile 分帧才有；它在这里无效的唯一起因是同卡已经满载。多卡时 sample splitting 才是正解（代价：分部求和再合并 ≠ 顺序累加，浮点上不再逐位一致）。**不做。**

**顺带发现的真正瓶颈（已修）**：`cuobjdump -res-usage` 显示 `wfShadeKernel` 是 **REG:255 / STACK:1184** —— 255 是硬件上限，256 线程/块意味着每 SM 只能驻留 1 个块 = 8 warp = **12.5% 占用率**；而 shade 占 83% 的时间，所以整条管线实际上被这一处拖住。加 `__launch_bounds__(256, 3)`（寄存器预算 ≤85）后 REG:80 / STACK:1536，占用率 37.5%。

**测量方法（重要，先前版本用错过口径）**：`std::cout` 重定向到文件是块缓冲的，靠"日志里出现 `Calling renderGPU`"来定标内核起点**无效**（标记行延迟刷盘，测到的是半个窗口）。可信的两个口径是：① CUDA event 直接夹住每个阶段（只计 GPU）；② console 自己的 `Timer`（`console.cpp:207`，覆盖 render+读回+post+存盘，不含场景加载）。16spp 时内核只占 `Done in` 的 ~31%（27s / 86s），所以**内核收益在墙钟上会被固定开销摊薄**，两者必须分开写：

| 配置 | REG | STACK | 内核 GPU ms（event） | `Done in` 墙钟（1920×1061/16spp，3 对交错） |
|---|---:|---:|---:|---:|
| 无 launch_bounds | 255 | 1184 | 26893 | 94.5 / 94.8 / 92.2s（均值 93.8） |
| `(256,2)` | 128 | 1424 | 21305 (−20.8%) | — |
| **`(256,3)`（采用）** | **80** | **1536** | **20266 (−24.6%)** | **86.3 / 85.3 / 84.8s（均值 85.5，−8.9%）** |
| `(256,4)` | 64 | 1568 | 20503 (−23.8%) | — |

三对样本完全分离（lb3 最大值 86.3 < nolb 最小值 92.2），且墙钟差 8.2s ≈ 内核差 6.6s，两个口径互洽。交付帧（2010spp）内核占比升到 ~96%，故墙钟收益接近内核收益——**端到端实测见 13.19 末段（2567s，与外推一致）**。且**不需要重渲**——产物逐位相同：spill 只是把数值原样搬到 local memory，不改任何算术，960×530@320 与改动前参考帧 `array_equal=True`、PNG max diff 0，gbuffer(17ch)/rad_Dd/Ds/Id/Is/sunmask 全部 max diff 0，materialID 100% 一致。

修复后 shade 仍占 78%、trace 21%。后续试验过的两条路都没通过（数据见 13.19）：BC 块调色板上提（省 2.4/4 次块读取）与 NEE 辅助函数 `__forceinline__`→`__noinline__`（怀疑其活跃值并进调用者寄存器池）。前者 REG 不变但 STACK +272B、墙钟无收益；后者在同样配额下 STACK 反而更高（1616 vs 1536），说明**决定一切的只是 launch_bounds 的配额**，内联限定符不改变内在压力。再往上推占用率（`(256,6)` → REG:40 / 48 warp / 75% 占用率）三对交错全部更慢（89.6s vs 85.7s）——spill 增长吃掉了多出的 warp，**37.5% 就是当前结构的拐点**。

### 13.19 放宽逐位一致：采纳 fast_math，并重建验收方法（2026-11-30）

**决策**：交付路径不再要求逐位一致，以解锁占用率/算术级优化；前提是**渲染质量不得下降**。

**先修方法，再谈优化。** 放弃逐位一致后"没退化"需要新定义，而绝对阈值站不住：实测**纯换一次随机种子**（定义上质量中性）相对基准帧就有 max **139** LSB、**55%** 像素 >4 LSB、MENU 板中位 **+2.44%**。任何 `≤8 LSB` / `≤0.5%` 的门槛都会把合法改动毙掉；反过来它对真回归也没有分辨力。于是补了两件基础设施：

1. **`RENDER_SEED=<unsigned>`**（`console.cpp`，默认仍 0x1234）：只换随机流、不改其他任何东西，用来产出"合法抖动"的对照帧。已验证默认种子下新构建与已交付基准**逐位一致**（`array_equal=True`、全部 AOV diff=0），即开关本身惰性。
2. **`scripts/quality_gate.py` 的 control 模式**：第三个参数传入"同相机/同配置/同预算、仅换种子"的对照，容差由对照自身偏离推导——材质 ROI 要求 `|候选| ≤ |对照|×1.5`（下限 0.3%），像素级要求 `>16LSB 占比 ≤ 对照×1.3`。全局与 sunmask 分区因掩码稳定保留 0.5% 绝对阈值；噪声（RSE 比 ≤1.02）、火苗（≤+0.15pp）、系统偏置（≤0.15% 满量程）、NaN 保持绝对，因为它们是分布量。
   **区域掩码一律取参照帧**：gbuffer 的 materialID 是"首样本命中"，换种子会重排小 ROI 的边缘像素归属，而 MENU 黑板只有 5.6k 像素且板面/白字对比极强——**光是掩码变化就能移动 ROI 中位 ~2%**，与光照无关。

**采纳：`RENDERER_FAST_MATH` 默认改为 ON**

| 判据 | 数据 |
|---|---|
| GPU 内核时间 | 21.18s → **19.39s（−8.4%）**，两次重复差 0.02s |
| 分解 | `wfShadeKernel` 15.70→13.82（**−12.0%**），`wfTraceKernel` 4.45→4.53 不变 —— 与"只改算术、不改遍历"一致 |
| 质量门禁（对照标定） | **PASS**：`>16LSB` 1.59%（对照 10.39%）、`>4LSB` 19.66%（对照 54.98%）、max 92（对照 139）、RSE 比 ≤1.005、火苗 0.203% vs 0.202%、偏置 −0.008% FS —— **它与基准帧的差异比"同一套代码换个随机数"还小** |
| CI 字节不变量 | `mega == wf == 关排序 == 关分批` 四条 md5 相同；服务端 `chunked == one-shot` **byte-identical**（Dd/Ds/Id/Is/Em 逐项 identical）；cancel 冒烟 PASS |
| 交付影响 | 端到端实测见下 |

**端到端交付帧实测（2026-12-01，`output_gpu/delivery_wf_fm/`，与上一节的外推对照）**：用当前构建（launch_bounds + fast_math 默认 ON）跑同一 1920×1061/自适应 2048 配置，GPU 空闲（无同卡进程、1380MHz 无降频）：

| 口径 | 墙钟 | 相对上一版波前帧 | 相对原始单体 |
|---|---:|---:|---:|
| 原始单体 `delivery_shadow` | 8701s | — | 1.00× |
| 波前 `delivery_wf`（fast_math OFF） | 3628s | 1.00× | 2.40× |
| **`delivery_wf_fm`（launch_bounds + fast_math）** | **2567s** | **1.41×** | **3.39×** |

`Done in 2535.8s`（console 计时）、有效 2009.4 spp（与基准 2009.4 相同，earlyStop 1.9%）、2.4e9 paths/2536s ≈ 0.81M paths/s。**外推得到验证**：按"内核 −24.6% × −8.4%"外推 ~2506s，实测 2536s，误差 1.2%。

验收（全部 PASS，`output_gpu/delivery_wf_fm/acceptance.txt`）：

- `quality_gate.py`（以 `delivery_wf` 为参照）：各分区中位亮度漂移 ≤0.24%、噪声 RSE 比 0.999–1.002、火苗 0.635% vs 0.636%、有符号偏置 −0.006/255；`>16LSB` 1.64%、max 96（无 1920 对照帧，仅告警）。
- `check_daylight_baseline.py` 1920 基线：**17/17 PASS**（median 0.363、mean 0.414、p25 0.191、p75 0.586、blown 0.0046；五个分区与吊篮 6 项全过）。
- `validate_daylight_report.py`：**6/6 PASS**（MENU 0.276/0.264、玻璃 0.101/0.105、灯杆 0.255/0.228、卵石 0.716/0.690）。
- 阴影分区 mean **0.274**（官方 0.272）；灯罩 (0.791,0.514,0.243) R/G 1.54 / R/B 3.25（官方 1.44/2.84）——与琥珀修复版**完全一致**。

即：**1.41× 的提速没有换来任何可测的质量变化**。

**旧注释把代价记错了地方。** CMakeLists 原文断言 fast_math "BREAKS the byte-level A/B regression standard"——那是未经验证的猜测。**同一次构建内**所有内核统一受影响，所以项目赖以回归的那些 A/B 字节不变量（跨路径、跨开关、跨分块）全部保持，CI 照常绿。真正失去的是**跨构建与跨实现**的一致性：CPU 参考实现与 GPU 不再逐位相同，`bcDecodeTexel` 里为对齐 host SSE2（无 FMA）手写的 `__fmul_rn/__fsub_rn` 链失去意义。做 CPU↔GPU 互验、或复现 2026-11-30 之前的帧，需用 `-DRENDERER_FAST_MATH=OFF` 构建；已入库的 `delivery_wf` 帧属于后者，仍然有效（fast_math 帧与其在统计上不可区分）。

**本轮否决的候选（留档以免重跑）**

| 候选 | 判据 | 否决原因 |
|---|---|---|
| BC 块调色板上提（4 tap 平均只落 1.56 个块） | REG 不变、STACK +272B；两轮 A/B 无收益（88.9 / 86.3 vs 87.1） | 同块 4 次读取本已命中 L1，省 load 不缩短依赖链；调色板反而掉进 local memory |
| NEE 辅助 `__forceinline__`→`__noinline__` | inline + `(256,6)` 同样 REG:40 且 STACK 更小 | 寄存器压力不来自内联，只来自 launch_bounds 配额；noinline 白付 ABI 开销 |
| 占用率推到 75%（`(256,6)`） | 三对交错全慢 | spill 增长吃掉 warp 收益 |

**本轮纠正的三个方法错误**（同样留档）：① 用日志标记定标内核起点无效——`std::cout` 重定向是块缓冲的（13.18 已更正）；② 我曾声称"`__fdiv_rn`/`__fmul_rn` + double log2 在非 fast_math 下行为中性"是**错的**：`log2(double)` 比 `log2f` 更准、`__fmul_rn/__fsub_rn` 阻止了本已存在的 FFMA 收缩，两者都会改帧（实测 max 63 LSB），补丁已整体回退——而且它对 fast_math 版也毫无帮助（锁定前后差异分布一致）；③ 门禁最初用绝对阈值而未对照标定，已重建。

**剩余杠杆**：再快只能降低 shade 的工作量——把 NEE 阶段与续接阶段拆成两个内核（让每段活跃值集合真正变小，有实际工作量）；~~`RENDER_NEE_K` 4→2 属于质量换速度，会被噪声判据拦下~~（**该猜测已被 13.20 的 A/B 推翻：本 daylight rig 下 K=2 省 25.7% 且质量不可测，已采纳**）；跨机扩展只剩多卡 sample splitting（代价：分部求和 ≠ 顺序累加）。

**附：本机 CI 环境问题（与上述无关，尚未修）**。`scripts/ci.sh` 用全新的 `build-ci` 目录配置时，在 CMake 的 CUDA 编译器探测阶段失败：host g++ 13.3 解析 `/usr/include/math.h` 的 `__iseqsig_type<_Float128>` 报"template argument 1 is invalid"，而手动 `nvcc -c` 同一文件正常——触发点在 CMake 传入 compiler-id 的额外参数。既有 `build/` 目录因 cache 早已成型而不受影响，GitHub Actions 的镜像也可能不同。**这条只影响"能否跑 ci.sh"，不影响本轮任何结论**（其断言已逐条手工验证）。

### 13.20 NEE K 4→2：内核 −25.7%，质量不可测（2026-12-01）

上一节末尾把"`RENDER_NEE_K` 4→2"当成"质量换速度、会被噪声判据拦下"——**本轮实测推翻了这条猜测**。这里记录为什么、以及它对本场景的适用范围。

**背景**：面积光 NEE 占 shade 内核 53% 时间（K 是它的线性乘子），而阴影射线在 shade 内核里内联执行，是当前最大的单项开销。在投入"阴影射线入波前队列"这类结构性重构之前，先用最便宜的手段探一下：直接砍 K。

**计时**（960×530，波前 `RENDER_WAVEFRONT=1`，`RENDER_ADAPTIVE_SPP=0`，320 spp，同种子，单进程连续渲染；首个渲染有 warm-up 膨胀 ~210s，基准取末尾第三次 K=4）：

| K | 墙钟 | 相对 K=4 |
|---|---:|---:|
| 4 | 147.3s / 147.4s | 1.00× |
| 3 | 128.9s | −12.5% |
| 2 | 109.5s | **−25.7%** |

斜率与"NEE 占 53%"几乎完全一致（K 4→2 正好砍掉一半 NEE → −26% 总时长），这同时**交叉验证了 53% 这个归因是正确的**。

**质量（`scripts/quality_gate.py`，ref=K4 帧，control=同配置仅换 `RENDER_SEED`）**：

| 判据 | K=3 | K=2 |
|---|---|---|
| sunmask 分区 RSE 比 | 0.987–1.014 | **0.996–1.011**（shadow 0.2015→0.2018） |
| 全局中位 / 均值漂移 | −0.20% / — | −0.19% / −0.02% |
| 火苗占比 | 0.203%→0.205% | 0.203%→0.204% |
| 像素级差异 | 弱于种子对照 | 弱于种子对照 |

即：**噪声没有变大**。原因是本 rig 的灯被压得很暗（`RENDER_LAMP_GAIN=0.15`、emission scale 0.008），NEE 面积光在这张图里几乎不携带能量，但阴影射线照样要付 BVH 遍历的钱——砍 K 省的是时间，不是方差。

唯一的 FAIL 是 862 px 的 MENU 玻璃 ROI（K=3 −1.63%、K=2 −1.28%，对照 −0.47%），已证伪为噪声，**不是 NEE 偏差**：

- 该 ROI 在 AOV 上 **97.8% 来自 Id（间接漫射），Dd 份额只有 0.2%**——K 在物理上最多只能移动它 0.2%；
- 位移**非单调**（K=3 比 K=2 更偏），K 变动会重置该顶点的 RNG 消耗序列，等价于换一次随机流；
- 同一 ROI 的 8-bit 中位在三个同配置种子的帧之间就漂 **7.1%**（862 px + 8-bit 量化，中位是阶梯量）；
- 1920 交付帧上同一 ROI 的位移**翻成 +0.85%**（960 上是 −1.28%）。

**落地**：`RENDER_NEE_K=2` 只写进 `kDaylightRig`（[scene_presets.h](file:///home/biwenbin/VSCodeProjects/RenderEngine/src/scene_presets.h)），**全局默认仍是 4**——室内场景灯就是主光，K 是真实的质量参数，不能一起砍。已验证预设驱动的 K=2 帧与 A/B 帧 PNG **md5 相同**。

**交付帧**（`output_gpu/delivery_wf_k2/`，1920×1061 / 自适应 2048，GPU 空闲）：

| 口径 | 墙钟 | 相对上一版 | 相对原始单体 |
|---|---:|---:|---:|
| 原始单体 `delivery_shadow` | 8701s | — | 1.00× |
| 波前 `delivery_wf`（fast_math OFF） | 3628s | — | 2.40× |
| `delivery_wf_fm`（launch_bounds + fast_math） | 2567s | 1.41× | 3.39× |
| **`delivery_wf_k2`（+ NEE K=2）** | **1928s** | **1.33×** | **4.51×** |

`Done in 1897.0s`、有效 2007.7 spp（基准 2009.4，earlyStop 2.0%）。验收全 PASS（`output_gpu/delivery_wf_k2/acceptance.txt`）：

- `check_daylight_baseline.py`：**17/17 PASS**（median 0.363、mean 0.414、p25 0.191、p75 0.586、blown 0.0046）。
- `validate_daylight_report.py`：**6/6 PASS**（MENU 0.276/0.264、玻璃 0.101/0.105、灯杆 0.255/0.228、卵石 0.717/0.690）。
- `quality_gate.py`（vs `delivery_wf_fm`）：分区 RSE 比 0.999–1.014、亮度漂移 ≤0.85%、火苗 0.635% 完全相同。
- 阴影 mean **0.274**（官方 0.272）；灯罩 (0.791,0.514,0.243) R/G 1.54 / R/B 3.25——与前两版**完全一致**。

**顺带否决的微优化（留档）**：把 NEE 光源选择的两个 10 元素循环（原代码在每个 k 里完整重算，共 2×K×10 次除法）提出 k 循环、用局部数组缓存权重。实测 K=2 109.9s vs 109.5s（**无收益**：除法不在关键路径，且数组落入 local memory），并且重排后**不再逐位一致**（fast_math 的近似除法在缓存/重算两条路径上去舍入不同，p99 相对差 1.2e-7）——已整体回退。

**剩余杠杆**：NEE 仍占 53% 内核时间，但 K 已到质量下限（再降到 1 等于关掉面积光 NEE，间接光方差与 MIS 行为都会变）。下一个可选大项仍是**阴影射线入波前队列**（预期 1.3–1.8×），但它 1.3–1.8× 的论据（"单次内联遍历比排队光线贵 5.7×"）来自一次未按光线数归一、未入库的插桩，**投入前必须先做最小探针**：只入队 + trace + resolve（不支持透明阴影），在 1920/16 上测内核时间，门禁 ≥1.25× 才继续。

### 13.21 浏览器外景对齐交付帧 + WS 唤醒/会话回收 + 拖动回退（2026-12-03）

**问题**：浏览器默认 `model=bistro`（内外景合并）的街景与 `delivery_wf_k2` 明显不同——灰、蓝、平。取证结论：

1. `RENDER_CURVE` 是进程 env、编码时读取：合并场景沿用旧 S 曲线（0.4→0.27），交付帧用 daylight quantile 曲线（0.35→0.43）→ 浏览器中间调被压暗。
2. `RENDER_SKY_TINT` 是加载期烘焙：合并场景为 `0.88 0.95 1.12`（蓝），交付为中性 `0.95 0.98 1.00` → 阴影偏冷。
3. `kCombinedRig` 没设 `RENDER_BLOOM=0`，阳光街面触发 bloom 阈值 → 整帧雾化。
4. `kCombinedStreetRig` 停留在 2026-11-21：SUN_INT 18（交付 14）、无 INDIRECT_SCALE（实际 1.0，交付 0.52）、WB 0.55、SAT 2.0、SPLIT_COOL 0.07。
5. 交付的 `AO_STRENGTH=0.50 / AO_RES_SCALE=1`、denoise detail 0、MENU/灯杆金属/植被 knobs 都只在 daylight 路径，合并场景缺失。

**修改**（`src/scene_presets.h`）：共享 env（曲线/天空/AO/bloom/材质/植被）改为交付标定值；室外 profile 补齐所有 per-view 的 daylight 值（SUN_INT 14、INDIRECT 0.52、WB 0.5、SAT 1.8、SPLIT_COOL 0、BLOOM 0）。`LOD_SCALE=0.75` 保留（540p 预览清晰度取舍）。灯罩 amber 烘焙与 `INTERIOR_BLOCKER` 有意不引入（合并场景有真实内景、灯具是内景主光）。

**实测（browser 977×540 / 128spp / OIDN，服务端 `/image`）**：

| 指标 | 参考 delivery_wf_k2 | 浏览器合并场景 | 差 |
|---|---:|---:|---:|
| global median | 0.3616 | **0.3631** | +0.4% |
| global mean | 0.4152 | 0.3934 | −5.2% |
| p10 / p25 / p75 | 0.0833 / 0.1976 / 0.5962 | 0.0787 / 0.1833 / 0.5653 | −5.5% / −7.2% / −5.2% |
| 阴影<0.1 R/B | 1.223 | 1.100 | 不再偏蓝 |

对照：独立外景同机位 977×540 控制帧 median 0.3525、cobbleFg −0.3%，说明**合并场景剩余的 −13% 前景卵石亮度来自模型/材质合并（合并 FBX 的纹理/材质路径），不是显示 rig**。窗后真实内景、灯罩未 amber 化、LOD 0.75 是保留差异。

**WS / 会话**：

- `EventChannel` 增加 self-pipe，WS 线程由 200ms `SO_RCVTIMEO` 轮询改为 `poll(client, wakeFd)` + 25s keep-alive ping；实测预览事件到达浏览器 **1–2ms**（旧上限 200ms）。
- session GC 时先 `channel->close()` 再删除，WS 主动发 Close；新增 `POST /api/sessions/{id}/close`，页面 `pagehide` 用 `sendBeacon` 释放（实测 `RENDER_SESSION_TTL=8` 下 9.8s 收到 Close；关页后 session 立即 404）。
- 客户端 `postJson` 检查 HTTP 状态，提交遇 404 自动重建 session；保存按钮在链终帧前不再请求 `/image`。E2E：刷新 → 服务端删 session → 客户端自动重建（s-2→s-3）。

**拖动**：单层深度网格在快速甩动时必然拉长。现在 `tickWarp` 每帧比较源帧与当前相机，偏差 >0.35rad / >1.2m 或源帧 >2.5s 时回退到旧帧模糊（不做重投影）；背景补洞层透明度 0.45，降低 ghost。E2E：快速甩动 `warpActive=false`（无长条），慢速拖动 `warpBuilt 1→6` 且画面跟手。

**室内**：新曲线抬中间调后，合并内景 960×540/128spp/曝光 2.4 中位亮度 **0.488**（p10 0.221 / p90 0.749 / blown 0.03%），不再需要提高 exposure tier（保持 2.4）。

> **→ 13.22 更正了本节的底层归因**：服务器路径当时从未设置天空 CDF，Dd/Id 能量被重新分配；13.21 的 “median +0.4%” 是对错误能量分配的巧合补偿。13.22 修复后已重新标定。

### 13.22 交付模式：浏览器终帧与 CLI 逐字节一致（2026-12-03）

**根因（比 13.21 的曲线/天空差异更底层）**：`RenderServer::makeRenderArgs` 只填了 camera/spp/sun/physical，**从未设置 `args.skyCDF / skyCDFSum / skyWidth / skyHeight`**（console 在 `console.cpp` 里设置）。波前着色器的天空 NEE/MIS 因此走 null-CDF 分支：同样的 320×180/32spp 对照，服务器 Dd=0.080 / Id=0.196，CLI Dd=0.160 / Id=0.082（Dd 恰好 0.5×、Id 2.4×），合成后经 AO（只作用于间接）与降噪，整帧明显偏暗。另：`encodePreview` 只填 `channels.finalColor`，没有填 split AOV / baseColor / emission，而 CLI 的 `postProcess` 会消费它们。

**修复**：
1. `makeRenderArgs` 从 `task.scene` 取天空 CDF 四件套。
2. `encodePreview` 按 console 顺序填 `directDiffuse/directSpecular/indirectDiffuse/indirectSpecular/baseColor/emission`。
3. **交付模式**（`RENDER_SHOWCASE_MODEL=bistro-delivery`）：
   - 新增 `bistro-delivery` 场景 = 独立 `BistroExterior.fbx` + qwantani，preset `daylight`；放在 `bistro` 之前，默认启动顺序仍以 kCombinedRig 收尾。
   - `run()` 只安装 showcase 场景的 rig（否则天空/灯具加载期烘焙只能有一个）；`createSession` 拒绝其他场景并返回 `showcaseModel`，客户端自动切换。
   - `POST /api/sessions/{id}/home` 恢复服务端保存的**精确 preset 相机/显示值**（不是 JSON 往返后的浮点），并 bump generation。
   - 交付请求带 `fidelity=1, denoiseQuality=2`：编码用 CLI 的降噪质量 2 + 自适应**有效平均 spp**（`getLastGpuAvgSpp()`），而不是 2048 预算。
   - 交付模式的默认渲染超时 4h（2048spp 单 chunk），`RENDER_RENDER_TIMEOUT` 仍可覆盖。
   - 客户端：`?model=bistro` → 409 自动切 `bistro-delivery`，隐藏场景切换器，面板出现“交付帧 2048spp”；点击后锁相机、走 `/home` + 1920×1061/2048spp/自适应/单 chunk，完成后自动下载 `/image`。`pagehide` 仍会释放 session。

**逐字节验证**：服务器交付渲染 977×540 / 128spp / maxDepth 6 / adaptive 48-8-0.02 / OIDN / fidelity 与 CLI 同配置控制帧 **md5 完全相同**（`5c728c9d4599df9ce1c19332603e2798`）；AOV Dd/Ds/Id/Is 均值逐项相等（320×180/32spp 无降噪对照，PNG MAD=0）。

**完整 1920×1061 / 2048spp 实测**（2011s 渲染 + 编码，`sort/matbatch=1`；未开排序时 2426s）：与 `delivery_wf_k2` 静态帧**统计一致但不是 md5**——median 92.754 vs 92.764、mean 105.890 vs 105.894、平均绝对差 **0.175 LSB**、>2 LSB 像素 0.75%、max 75；`ADAPTSTAT avg=2007.7` 与 DENOISE 行完全相同，但 earlyStop 41433 vs 41438：**5 个像素在 2048spp 自适应阈值上做了不同早停**，OIDN 再把这点差异扩散到邻域。根因是自适应早停对浮点/调度极敏感，不是 rig/场景/编码差异。若必须逐字节，交付模式需要改为调用 CLI 二进制（或把自适应早停做成确定性）。当前“统计一致”已满足观感/验收口径。

**合并场景重新标定（修复后）**：天空 CDF 修好后合并外景被正确计算，原来的 0.65/14/0.52 读数为 median 0.325（参考 0.362），所以 `kCombinedStreetRig` 改为 SUN_INT=15、INDIRECT_SCALE=0.63，`bistro` preset 曝光 0.675。977×540/128spp 实测：median **0.380 vs 0.362（+5.1%）**、mean 0.411 vs 0.415（−1.0%）、p25 0.192 vs 0.198、p75 0.582 vs 0.596、cobbleFg −4.4%、awning −3.9%、facade +5.2%、阴影 R/B 1.21 vs 1.22。交付模式（`daylight` preset）不受这些合并场景参数影响，仍是 0.65/14/0.52。

**室内（修复后）**：合并内景 960×540/128spp/曝光 2.4 中位 **0.427**（p10 0.109 / p90 0.565 / blown 0.12%），仍在 0.35–0.50 目标内。天空 CDF 修好后室内不再被错误的天空采样额外提亮（修复前 0.488），曝光档保持 2.4。

**启动方式**：
```
env -u LD_LIBRARY_PATH RENDER_TOKEN=devtoken RENDER_SHOWCASE_MODEL=bistro-delivery \
  ./build/render_server 127.0.0.1 9151
# 打开 threejs/index.html?token=devtoken —— 会自动切到 bistro-delivery
```
默认（不设置 `RENDER_SHOWCASE_MODEL`）= 原合并内外景浏览模式。
**2026-12-10 起**四个静态交付 plate（内景 1/2、外景 1/2）统一用
`./scripts/delivery_browser.sh <plate>` 启动（一 plate 一进程，逐 plate 下发
preset spp/maxDepth/NEE/adaptive 与原生比例机位，见 §13.26）。

### 13.24 内景交付帧对齐官方 Falcor 图（2026-12-05）

**目标**：`preset interior` / `interior2` 的静态交付帧与 `reference/official_bistro_interior1.png`（吧台全景）和 `official_bistro_interior2.png`（吧台近景）在色彩、光照、纹理上一致。口径：1920×1061（官方原生长宽比，FOV 只在该比例复现构图）、4096 spp、OIDN。

**相机（PnP 解算，`scripts/pnp_camera.py`）**：以 Wine 网格为 3D 参照解 plate1：420/448 inliers、1.15 px 中位（p90 1.79）；plate2 以 plate1 为已知渲染二次解算：203/217、0.90 px，距 plate1 9.12 m / 5.45°。得到 plate1 pos(-1.196851, 3.076539, -1.721735) fov 37.8244、plate2 pos(7.432833, 3.412304, -4.649867) fov 37.7849，写入预设。

**光照**：官方 pyscene 为纯自发光（`emissiveFactor *= 1000`，无太阳/天空），`kInteriorRig` 逐项复现（SUN_INT=0、FIXTURE_GAIN=1、EMI_LOBE/UNIFORM/AXIS=1/0/0、FIXTURE_EMI_GAMMA=2.2），曝光 0.85 按全局 mean/median 标定：去保真帧 median 0.330 / mean 0.347，官方 0.331 / 0.349。

**材质保真 `RENDER_WINE_FIDELITY=1`**：逐条采纳 pyscene——玻璃/瓶 ior 1.55、水/酒 1.33、冰 1.31；`volumeAbsorption` 以 Beer 定律 σ 直接传入内核（白 12.29/16.52/20.30、红 117.13/251.91/294.34、啤酒 11.79/25.46/58.37、瓶 102.68/168.02/246.80 每米），不再由 baseColor 派生 sigma（其 60/m 上限表达不了红酒蓝端 294/m）。pyscene 还把玻璃/液体 roughness 覆盖为 0（冰 0.1）、metallic 0；粗糙度贴图绑定会压过标量因子，因此保真模式下解绑这些贴图。加载日志：`wine fidelity: 7 ior, 4 absorption materials`。数据通路：MaterialData → GPUMaterialBuffer → HitInfo.absorbSig/hasAbsorb → MediumStack.push（`sampling.h` 每个 hit 携带系数，采样函数无 model 指针）。

**显示端标定（两步，先 WB 后 S 曲线）**：
1. **噪声/纹理分离**：官方图更“糙”，但中频段（2-8 px，高斯带通）与我们的比值在 0.89-1.71（多数 1.0-1.2）——逐像素 HF 差主要来自官方 Monte-Carlo 颗粒，不是纹理缺失，因此**不做**激进细节注入（`RENDER_DENOISE_DETAIL` 保持 0）。
2. **对比度**：官方图轻度去噪（σ=1.2）后 p10/p90 仅从 0.117/0.588 变为 0.126/0.576，说明色调差是真实的。用去噪版官方做 16 点分位匹配得到 `RENDER_CURVE`（Fritsch–Carlson 单调三次）：我们的 p10/p90 0.156/0.557 → 0.124/0.574（官方 0.126/0.576），中位保持 0.330。
3. **白平衡**：`RENDER_WB_STRENGTH=0.25`（Von Kries 灰世界，合成图 repost 实测于最终保真帧）把 R/B 1.410→1.365、sat 0.303→0.285（官方 1.356；sat 原图 0.291/去噪 0.285）。与曲线叠加后**实测全局**：median 0.330（官方 0.331）、mean 0.346（0.349）、p10 0.123（原图 0.117/去噪 0.126）、p90 0.575（0.588/0.576）、R/B 1.365（1.356）、sat 0.285（0.291/0.285）、blown 0.41%（原图 0.48%）。
4. **否决的选项**：`RENDER_GRADE_BANDS`（9 带中位比拟合）会把全局 R/B 推到 1.407、sat 0.303、左墙 R/B 1.82→1.92——分带中位数被不同内容主导，弃用。

**验收工具**：`scripts/interior_compare.py`（全局 + 分区表，o_R/B、r_R/B、sat），`scripts/interior_curve_fit.py`（分位匹配复拟合），`scripts/interior_report.py`（一键 sbs/标注/1:1 分区 crop + HF/中频表）。**已知残差**：同一帧内 plate1 左红墙比官方暗 ~8-12% 且更饱和（R/B 1.88 vs 1.63），右墙区（画框上方）亮 ~16-18%——这是灯光空间分布/多次弹射差异，全局曲线不能同时修正两个方向；其余区（天花、地板、吧台前脸、座椅）在 ±10% 内。plate2 的 `wallRight` 验证框实际落在过曝吊灯上（median 1.000），报告按“吊灯/过曝光斑”解读。

**Spp 稳定性与离线重调色（2026-12-06）**：交付帧是 4096 spp，而曲线/曝光是在 320 spp 上标定的；`SPP_REF=320` 以上的降噪能量增益恒为 1.0，OIDN 的保留率随 spp 上升可能变化，因此交付前必须实测 320→4096 的漂移。为此新增三个工具：
- `render <model> <args> [cpu|gpu] [spp]`：可选 spp 参数，一次加载内做多 spp 探测（`render bistro v gpu 1024`）。
- `RENDER_DUMP_COMPOSITE=<dir>`：在 `recompositeFinal` 后把**显示前线性合成**（即 `finishDisplay` 的输入，RGB float32 + meta.txt 记录 w/h/exposure/wb）落盘。交付渲染必开，单个帧约 24 MB。
- `repost <args_id> <composite.f32> <w> <h> <out.png>`：对落盘合成图离线重跑显示链（tonemap/WB→exposure→bloom→ACES→pow→曲线→去斑），与进程内路径同一份代码，因此**改曲线无需重渲**。`scripts/interior_composite_fit.py` 在合成图上复现显示链前段并做分位匹配，用于交付后按实际 spp 的合成重新拟合 `RENDER_CURVE`。

**交付帧结果（2026-12-06，4096 spp）**：两帧由 `preset interior` / `interior2` 直接渲出（`output_gpu/interior_delivery/p1|p2/`），4096 spp 合成图（`c1`/`c2`）落盘后按实际 spp 复拟合曲线、`repost` 重新显影；`verify.sh` 实测 repost 与进程内 PNG **逐字节一致**（max|d|=0），因此交付 PNG 与“万次采样直出”是同一管线，只差按交付合成精调的曲线。最终显影参数全部烘焙进 `kInteriorRig` / `kInterior2Rig`，`preset` 单条命令可复现。

- **plate1 全局**（二次微调后的最终交付）：median 0.331（官方 0.331）、mean 0.348（0.349）、p10 0.125（去噪 0.126）、p75 0.493（0.494）、p90 0.575（官方去噪 0.576 / 原图 0.588）、R/B 1.354（1.356）、sat 0.283（0.285）、blown 0.41%（0.48%）。分区（r/官方去噪）：ceiling 1.02、barFront 1.00、floorFg 1.00、chairsMid 0.98、canopyWood 1.08、wallLeft 0.91、backbar 0.84、wallRight 1.14——同前文已记录的灯光空间分布残差（右墙画框上方偏亮、左红墙偏暗且更饱和），全局曲线无法同时修正两个方向。
- **plate2 全局**（最终交付）：median 0.384（官方 0.380）、mean 0.451（0.450）、p10 0.127（去噪 0.128）、p75 0.675（0.673）、p90 0.919（0.920）、R/B 1.221（1.207）、sat 0.232（0.228）、blown 3.45%（4.05%）。plate2 的灰世界更强（`kInterior2Rig` 里 `RENDER_WB_STRENGTH=1.0`）。分区：shelves 1.02、menu 1.01、taps 0.96、barFront 0.96、jars 1.14、chairsRight 0.92、glass 0.83、barTop 0.85（白盘堆区：官方高光截断成纯白，我们保留盘缘纹理与微绿反光，中位差主要来自该局部）。
- **材质模型补充**（首轮落地）：官方薄玻璃按 α 混合（直通 ×(1−α)³ + 白 Sheen，`RENDER_GLASS_THIN/GLASS_ENV`），玻璃区从 −40% 收敛到 −17%；金属/厚玻璃补统一环境项 `RENDER_SPEC_IBL`（`0.65+0.35×rough` 权重），Brushed_Metal/龙头/青铜从 −30% 收敛到 −5% 内。纹理保真用报告的 HF/中频表核对：中频段（2-8 px）render 0.019-0.053 vs 官方去噪 0.015-0.050，无纹理缺失（逐像素 HF 差主要来自官方 Monte-Carlo 颗粒）。
- **玻璃二次校准**（`RENDER_GLASS_SHEEN_MODE=2`、`RENDER_GLASS_TRANSMISSION=0.953`）：官方 6.1% α 混合玻璃的观感来自“追踪到的房间 + 灯罩/窗格火花 + 平方掠射白边”，不是白色 Fresnel 纱。模式 2 在相机可见的 α 混合玻璃命中处补一次深度 0 镜面追踪、取命中发光体为火花，叠加 `(schlick−0.0466)²` 白边；每折叠透射 0.953 对齐官方 α（0.953×(1−0.061)≈0.939 对官方每层 0.9387）。否决：模式 1（Fresnel 加权白纱，640 探测呈乳白雾状）、反射衰减 <1（统计接近但杯体发黑、灯罩玻璃连带全局能量 −7%）、alpha-cut 0（细玻璃丢失）。
- **饼干罐与金属**（`RENDER_JAR_ROUGH=1.0`、`RENDER_JAR_ALBEDO=0.85`）：罐内容物解绑作者粗糙贴图（0.737 贴图在我们管线下偏亮偏油）并乘 0.85 albedo，jars 区 1.35→1.14；`RENDER_SPEC_IBL` 0.20→0.35，台面/龙头维持 −5% 内。否决：`RENDER_SPEC_IBL_UP`（仰角加权环境，barTop 反而 +18%，方向相反）。
- **纹理**（`RENDER_NORMAL_LOD_BIAS=2.5`）：法线贴图降 2.5 mip 采样，1:1 下墙面灰泥/木纹微浮雕可见（HF/中频统计不变，纯视觉细节）。两条 `RENDER_CURVE` 均在二次渲染的 4096 spp 合成图上复拟合（`--fit`）：p1 R/B 1.364→1.354（官方 1.356）、p2 1.230→1.221，分位精确对齐；repost 复验仍 max|d|=0。
- **复验**：`sh output_gpu/interior_delivery/verify.sh`（双图报告 + 合成分位拟合 + repost 一致性）；并排/分区 crop 在 `output_gpu/interior_delivery/report_p1|p2/`。

### 13.25 外景交付帧对齐官方两张白天图（2026-12-07）

**目标**：`preset daylight`（官方外景图 1，街角）与新 `preset daylight2`（官方外景图 2，侧街咖啡座）的静态交付帧，与 `reference/official_bistro_exterior{1,2}_daylight.png` 在光照、色彩、纹理材质上逐像素对齐。口径与内景轮相同：1920×1061 官方原生画布、自适应 2048 spp 预算、OIDN、波前交付管线；验收为全局分位 + 分区比值 + 真逐像素指标（MAE/PSNR/容差内像素占比）。

**相机**：plate1 沿用 2026-11-25 的 PnP 解（0.47px 中位）。plate2 是新机位：官方图 2 与 plate1 视野几乎不重叠（SIFT 桥接只有 11 个几何内点），改为**猜测视角→PnP 桥接**两轮法——先由 plate1 的 3D 对应点反推侧街几何，在 (x≈2.5-7, z≈6.5-9.5) 沿立面排布 8 个猜测机位渲染对比，再以最佳猜测帧（pos(4.0,1.15,6.6), dir(-0.95,-0.03,-0.25), fov 50）为已知渲染重新解算：`scripts/pnp_camera.py` 新增 **6-DOF roll 回退**（no-roll 优化无共识集时采用无约束种子），得 plate2 pos(13.615148, 2.221595, 11.964417) dir(-0.750664,-0.009096,-0.660621) fov 38.0，25/30 内点、0.539px 中位（roll<0.5°，世界 up 保留）。解算后 1:1 叠图确认构图。

**光照/材质（plate1，1920 逐材质掩蔽取证驱动）**：新增通用逐材质杠杆 `RENDER_MAT_INDIRECT/ALBEDO/SPEC/EMISSIVE`（model.cpp，`名字:值;名字:r,g,b` 分号表，indirect 乘性、走既有 first-hit indirect AOV 通道，CPU/GPU 一致）。分区中位数掩盖了真实结构（vespa 区 54% 是鹅卵石），**掩蔽到材质**后才可比：
- `MASTER_Wood_Painted3`（绿立面，44% 区占比、100% Id）1.868×→0.990×：indirect 0.55；
- `Vespa` 漆面 1.229×→1.020×：indirect 0.85 + 整叶高光 ×0.6（洗白的主因是宽高光不是色相，sat 0.446 vs 0.464）；
- `Pavement_Cobblestone_Wet` 阴影街面 0.833×→0.963×：indirect 1.15（与立面反向，证明全局 INDIRECT 无解）；
- 全局：SKY_SCALE 2.3→3.0 + 冷天光 `0.82 0.94 1.18`、INDIRECT 0.52→0.42、SUN_TINT `(1.03,0.85,0.70)`→`(1.00,0.92,0.84)`、WB 0.5→0.7、SPLIT_WARM 0.08→0.04、streetlight gain 0.57→0.50、foliage albedo 0.45→0.32；
- 二轮 1920 反馈：`Pavement_Brick` 0.65（日光广场砖 1.355×）、`MASTER_Glass_Exterior` spec 0.35（橱窗反光 3.3×官方近黑玻璃）、`Paris_Table` 0.55、`Foliage_Paris_Flowers` 0.6。
- 三轮（2026-12-09）：橱窗亮斑的真凶不是镜面（spec 0.7→0.1 对掩蔽比值**零影响**），而是透过玻璃的**间接光**——`MASTER_Glass_Exterior` indirect 0.30 把 plate1 掩蔽比值 3.3→1.19、leftFacade 区 1.20→1.17，同时把 plate2 facadeRight 1.36→0.84（该区 78.5% 是同一块玻璃）。plate2 深露台：INDIRECT_SCALE 0.42→0.58（streetMid 0.68→0.81、bottle 0.71→0.91、flowerBox 0.54→0.65），并用 `MASTER_Wood_Painted3` 0.42 + `Awnings_Fabric` 0.55 两个逐材质补偿压回立面/雨棚底面避免过冲（awningTop 1.49→0.85）。雨棚 R/B：albedo B tint 1.25→1.6，2.43→2.31（官方 2.10）。
- 太阳 el/az 网格（55-70°×-35~-65°）实测对 plate2 明暗不敏感——**否决**“官方太阳更高”假设；官方图 2 的深露台是灯串+曲线结构，非几何。

**显示端（每图一条曲线）**：`scripts/exterior_curve_fit.py` 在交付合成图上做分位传输（放宽扩张钳位 2.6——11 月的平台失败是 slope→0 塌缩，>1 的扩张安全）。plate1 曲线把 p10/p25/p50/p75/p90 精确落在官方去噪 0.083/0.162/0.361/0.600/0.846；plate2 的官方分布对比度远大于 plate1（median 0.123、p90 0.873），其曲线中段需要 2.6 扩张。**分位传输只对齐全局 CDF，不保证分区**：三轮对 plate2 新合成复拟合的曲线虽然全局分位更准，MAE 反而 0.1042→0.1054、zone 整体被压低（facadeRight 0.91→0.80）——回滚到 round2 拟合曲线后 MAE/zone 双双更优。曲线选择以 MAE+zone 联合判定，而非分位命中。颗粒：官方图 1 hf_flat 0.0677 vs 交付 0.0507 → `RENDER_GRAIN=6`（离线扫 2-8/255 定标，命中 0.0691）；官方图 2 更糙（0.1208），plate2 的 grain 单独定标。

**验收工具**：`scripts/exterior_compare.py`（全局 + 双图分区 + **真逐像素** MAE/RMSE/PSNR/容差占比，同画布不缩放）、`scripts/exterior_report.py`（sbs/标注/1:1 crop + HF/中频）、`scripts/zone_forensics.py`（gbuffer 材质掩蔽 × 官方同掩蔽像素的显示域对比）、`scripts/regen_daylight_baseline.py`（1920 基线 JSON 再生）。

**交付结果（2026-12-07 final 轮，1920×1061 @自适应 2048 spp + OIDN + grain）**：

> **复现口径（2026-12-07 修正）**：交付帧是**进程内直出**的 preset 渲染
> （`preset daylight` / `daylight2` + `render`），不是 repost 再显影。当初以为
> repost 与进程内逐字节一致，验证发现外景 rig 用 sun-keyed split-tone，而
> composite 归档里没有 sunmask，repost 会**静默退化到 luma 键**（R/B 差 ~0.02、
> 约 20% 像素差 2/255）。已修复：`RENDER_DUMP_COMPOSITE` 现在把
> `sunliness.f32` 与 `composite.f32` 一起落盘，`repost` 自动加载——480p 实测
> repost 与进程内渲染**逐字节一致**（sha256 相同）。因此：交付帧 = 预设直出 PNG；
> 归档合成 + sunliness 可在不重渲的前提下复现同一帧。另：1920 进程内渲染在
> 同一二进制、空闲 GPU 下跨进程逐字节可复现（两次独立渲染 sha256 相同，已验证）。

- plate1（`gallery/delivery_exterior_p1_20261207.jpg`，2026-12-09 三轮终帧）：median 0.344（官方 0.349）、mean 0.401（0.404）、p10 0.072（0.074）、p25 0.152（0.155）、p75 0.604（0.606）、p90 0.865（0.865）、R/B 1.012（1.019）、sat 0.222（0.239）、blown 0.00%（0.02%）、hf_flat 0.0705（0.0677，grain 5）；分区比值 cobble 1.04 / facade 1.13 / leftFacade 1.17 / awning 1.14 / topStrip 1.02 / rightStreet 1.02 / basket 1.11 / vespa 0.78（掩蔽到车漆本体 1.02，区中位被树影边缘的阴影街面主导）；逐像素 MAE 0.1143、PSNR 15.78dB、|Δluma|<0.05 39.0%。
- plate2（`gallery/delivery_exterior_p2_20261207.jpg`，2026-12-09 三轮终帧）：median 0.122（官方 0.123）、mean 0.242（0.255）、p10 0.009（0.015）、p25 0.042（0.040）、p75 0.302（0.324）、p90 0.846（0.873）、R/B 1.094（1.108，WB 1.0）、sat 0.314（0.286）、blown 3.89%（3.67%）、hf_flat 0.1174（0.1208，grain 6）；逐像素 MAE 0.1042、PSNR 15.05dB、|Δluma|<0.05 46.6%。分区：whiteBldg 0.97 / facadeRight 0.84 / awningTop 0.85 / tableFg 0.92 / bottle 0.82 / streetMid 0.76 / flowerBox 0.63 / bulb 0.51——阳篷下天光分配结构性差已收窄一半以上（bulb 区中位被压暗的窗面主导，灯核本身 0.9+）。
- **逐像素残差的构成**：官方图自带 MC 颗粒（我们已用同强度 grain 匹配其统计，但噪声序列不同——逐像素差里约 0.04-0.06 是两幅独立噪声场叠加的本底）；其余集中在树影/藤影边缘与橱窗反光（GI 分布差异）。**位级一致不可能跨渲染器达成**；本轮把可系统化的部分（曝光/曲线/色偏/材质亮度/颗粒统计）全部对齐到官方分位，逐像素指标作为上限追踪。

**已知残差（2026-12-09 三轮后）**：① awning R/B 2.31 vs 2.10（B tint 1.6 已收 0.12，剩余为织物光照色温差，albedo 侧无更多杠杆）；② plate2 flowerBox 0.63 / bulb 区 0.51（阳篷下天光分布；`RENDER_MAT_EMISSIVE=Paris_StringLights:4/8` 实测对露台亮度仅 +1-2%，官方 bulb 的亮是曲线顶端而非发射，否决；bulb 区中位由压暗的窗面主导，灯核本身 0.9+）；③ 树冠光斑结构（官方叶影更柔、我们的 sunfleck 更碎，影响 vespa 0.78/topStrip；`RENDER_SUN_SOFT` 全局软化会糊建筑硬边，否决）；④ 官方图自带 MC 颗粒，本帧以同强度独立噪声匹配其统计——逐像素本底差 ~0.04-0.06 无法归零，跨渲染器位级一致不可达。注：plate2 MAE 0.1019→0.1042 微升，但结构性分区（facadeRight 1.36→0.84、bottle 0.66→0.82、whiteBldg 0.85→0.97）大幅向官方收敛——MAE 由噪声本底主导，分区比值才是光照/色彩/材质对齐的度量。

### 13.26 静态交付帧的逐 plate 实时浏览（2026-12-10）

**目标**：浏览器里的实时预览和“交付帧”按钮，与 §13.24/§13.25 的四张静态交付帧（内景 1/2、外景 1/2）使用同一份场景、机位和显示标定，而不是合并场景的近似值。

**为什么不是一个 `bistro` 场景直接改参数**：静态交付帧来自独立 CLI 进程——内景是 `BistroInterior_Wine.fbx` + 纯自发光 rig（无太阳/天空），外景是 `BistroExterior.fbx` + qwantani 日光 rig + `INTERIOR_BLOCKER`；内景两张各有自己的 WB/曲线，外景两张各有自己的 INDIRECT/AO/逐材质/曲线/grain。`RENDER_*` rig 是**进程级**的（天空/灯具/材质在加载期烘焙，曲线/grain/AO 在编码期读取），一个进程只能有一套。合并场景（双 FBX 同一 BVH）与独立交付场景的几何/遮挡/玻璃/灯具本来就不同，逐像素一致不可达。因此采用**一 plate 一进程**：每个进程用 `RENDER_SHOWCASE_MODEL` 只安装该 plate 的 preset rig，浏览器按需连接。

**实现**：
- `kModels` 新增四个交付场景：`bistro-interior-delivery`（preset `interior`，Wine）、`bistro-interior2-delivery`（`interior2`，Wine）、`bistro-delivery`（`daylight`，Exterior）、`bistro-delivery2`（`daylight2`，Exterior）。默认（未设 `RENDER_SHOWCASE_MODEL`）仍只服务合并内外景漫游；新 plate 的 rig 不参与默认启动序列，避免污染合并场景的既有标定（旧行为保持）。
- 会话 JSON 新增 `preset` 与 `renderDefaults`（宽高、spp、maxDepth、NEE K、adaptive 四件套、曝光），值直接解析自 preset/rig。浏览器不再硬编码外景的 2048/12/K2：
  - IDLE/DRAG 用同一 preset 的 maxDepth、NEE K、`RENDER_OIDN` 质量 2（`fidelity=1`）；预览分辨率按交付画布 1920×1061 的原生比例取（默认 960×531、拖动 320×177），不再用 16:9 裁切。
  - 相机保留 preset 的完整基向量：内景两张 PnP 机位的 up 不是世界 up（带前倾分量与极小 roll）。旧客户端只用 direction 重建 yaw/pitch，实时画面与交付帧的相机基向量不完全相同；现在 `applySessionCamera` 用 `lookAt` 重建基向量并回读为 YXZ 的 yaw/pitch/roll，鼠标视角只改 yaw/pitch。
  - 交付按钮先 `POST /home` 恢复服务端保存的精确相机/曝光/显示值，再按 `renderDefaults` 单 chunk 渲染（内景 4096spp / maxDepth 16 / 无自适应；外景 2048 自适应 / maxDepth 12 / K2），完成自动下载 PNG。
- 启动器 `scripts/delivery_browser.sh <plate>[,<plate>...]`：按固定端口 9151–9154（内景 1/内景 2/外景 1/外景 2）逐个启动 `RENDER_SHOWCASE_MODEL` 服务与静态页；多 plate 时页面设置面板出现“内景 1 / 内景 2 / 外景 1 / 外景 2”切换。每个被访问的 plate 会常驻一份完整场景（内景 Wine ~15GB），16GB 卡一次只开一个，32GB+ 再考虑多选。`demo.sh` 的 `MODEL` 传四个交付 id 之一时也会自动进入对应交付模式。契约检查：`scripts/run_server_delivery_plates_check.sh`（四 plate 的 409/201、`renderDefaults`、启动 rig 序列、默认模式拒绝）。

```bash
./scripts/delivery_browser.sh interior1      # 内景交付帧 1（官方 Falcor 图 1）
./scripts/delivery_browser.sh interior2      # 内景交付帧 2（吧台近景）
./scripts/delivery_browser.sh exterior1      # 外景交付帧 1（街角）
./scripts/delivery_browser.sh exterior2      # 外景交付帧 2（侧街咖啡座）
./scripts/delivery_browser.sh interior1,exterior1   # 多 plate + 切换器（注意显存）
```
（端口固定 9151–9154；若默认 `./demo.sh` 已占用 9151，先停掉它，或用
`PORT_BASE=9251 ./scripts/delivery_browser.sh ...` 换一组端口。）

**一致性的边界（重要）**：
- **交付按钮 vs 静态 PNG（2026-12-10 实测，非推演）**：
  - 外景 1（自适应 2048）：服务端交付渲染与 CLI 交付帧 **PNG sha256 逐字节一致**（`accd3ec0…`），显示前合成图也逐字节一致（`063b4fb7…`），ADAPTSTAT 两边同为 avg=2004.1/早停 2.2%。此前"自适应可能有像素分叉"的担心不成立——同 seed 下早停决策本身是确定的。
  - 内景 2（固定 320spp 验证配置）：服务端与 CLI **sha256 一致**（`b1a6fbb…`），DENOISE 统计逐行相同。
  - 验证过程中修掉一个真 bug：服务端把 payload 的 `adaptiveMin` 钳制为 `max(2,v)`，内景交付特意传的 0（关闭自适应）被静默改成开启（avg 181/320、energyGain 1.59 vs CLI 1.00，图像 mean 差 24/255）。已改为 ≤0=关闭。
  - **会话 TTL 边界**：交付渲染 38-45 分钟，远超会话 TTL（默认 15 分钟）。没有浏览器 WS 挂着时，必须周期性地 GET 会话（或连 events WS）保活，否则 GC 会取消渲染、留下部分累积的假结果（曾观测到 904s"完成"的假象）。`RENDER_SESSION_TTL` 可调。
- **实时预览 vs 交付帧**：同 rig、同曲线/WB/grain/AO/材质、同 maxDepth/NEE/降噪质量，但预览是 960×531@128spp（拖动 320×177@8spp），噪声与 OIDN 细节必然不同；光照/色调/构图一致。用户一旦移动相机，画面就不再是交付机位。
- 合并内外景漫游模式仍保留，但它不是交付 plate：模型/BVH/光照与独立交付场景不同，不能拿它和静态 PNG 做逐像素比较。

**预览加速（2026-12-10，交付同步的实测与优化）**：

- **OIDN 运行时缓存**：`oidnRunRT` 过去每次调用都 `oidnNewDevice(CUDA)` + 重建
  filter + 4 个 staging buffer——RT 权重每次重新上卡，~1s/chunk，是预览链编码侧
  的最大开销。现在 device/filter/buffers 进程级持久、随画布增长，CPU device 同样
  缓存；任何 CUDA 失败永久回退 CPU（语义不变）。
- **OIDN D2D 直通**：GPU 预览路径原先每 chunk 跨 PCIe 四次（AOV 下载→上传进
  OIDN→结果下载→再上传），新增 `oidnRunRTDevice` 全设备内中转。960×531 编码链
  **1.03s → 0.57-0.75s/chunk**（denoise 1033→556ms）。
- **GpuPostCtx 复用**：`postProcessGPU` 的 ~20 个 DevBuf（0.3KB/px）从每 chunk
  cudaMalloc/Free 改为 thread_local 持久——即 §13.14 挂账的"跨 chunk 缓存"项。
- **实测（V100，bistro-delivery）**：idle 960×531@128 首帧 **7.59→4.03s**、
  总时长 42.4s 不变（GPU -bound）；drag 320×177@8 **2.02→0.84s**（客户端 drag 档
  降为 maxDepth 6 + NEE K1：过渡帧由本地深度重投影跟手，停手后 idle 链按 preset
  完整参数精修）；高清档可用：1280×708@128=62.7s、1920×1061@64=59.9s。
- **交付一致性保护**：render payload 新增 `parity:1` → `Photo::cpuParity` 强制
  CPU 显示链 + CPU OIDN 设备（CLI 逐字节路径），即使进程开了
  `RENDER_POST_GPU/RENDER_OIDN_DEVICE=gpu`。浏览器"交付帧"按钮固定带该旗标；
  实测 parity 输出与纯 CPU 服务**逐字节一致**（sha256 相同），非 parity 预览帧
  与之不同（统计等价）。`?idleRes=` 自定义档位现在跟随 plate 原生宽高比。

### 13.27 视角续算缓存（机位记忆）+ 预览交互修复（2026-12-11）

**背景**：§13.26 的浏览器复测暴露两类问题——其一，交付服务默认没开 GPU 预览链
（拖动档 1.54s/帧），且 warp 重投影回退门限过紧（0.35rad/1.2m/2.5s），快甩时画面
"先冻结再跳变"；其二，离开精修过的机位再回来（按 R 回初始机位最典型）必须从 0 样本
重新精修约 40s——但累积缓冲是按像素组织的，**机位完全相同**时这份状态其实仍然有效。

**交互修复**：
- `delivery_browser.sh` 启动环境加 `RENDER_POST_GPU=1 RENDER_OIDN_DEVICE=gpu`
  （交付帧走 `parity:1` CPU 链不受影响）：拖动档 **1.54→0.47s/帧**（14 帧连测全过）。
- warp 回退门限放宽到 0.6rad/1.8m/4s，快甩不再频繁冻帧。
- UI：`.re-panel` 从 `right:12px` 移到 `right:56px`——旧位置会盖住按钮栏里面板自己的
  开关按钮（"实时统计"打开后无法关闭）；设置/统计面板改为双向互斥；统计面板新增
  `warp 跟手`（显/冻结/拒源）与`提交节奏`（拖/提/让路）两行诊断，2Hz 刷新——这些是
  纯浏览器侧计数，服务端日志看不到，面板化后可直接复测。
- `scripts/nocache_http.py`：python http.server 无 `Cache-Control`，浏览器启发式缓存
  在迭代期持续供给旧 main.js（表现为"修复无效"）；换带 `no-store` 的静态服务器。
- `RENDER_SESSION_TTL=7200`（交付浏览会话不应 15 分钟被 GC 重建）。
- **相机序列化精度**：session/preview 事件 JSON 默认 ostream 6 位有效数字，
  `-23.0117931` 输出 `-23.0118` 再回传解析成 `-23.0118008`（float 尾位不同）——
  这是 §13.26 相机基向量"看似同步"的隐性偏差，也是续算缓存键失配的根因。
  现在统一 `setprecision(9)`（float32 精确往返）。
- **renderStatus 完成门修复（既有 bug）**：REST 的 `completed` 此前用 `encoded` 把关，
  而 progressive 链每个 chunk 编码都会置位——最终 chunk 的 final PNG 尚未落地时报
  completed，REST 轮询者 `GET /image?final=1` 404（WS 的 render-completed 本来就在
  编码后发布，浏览器路径无恙）。新增 `finalReady`（finalBytes 落地或"无帧可出"的
  短路径才置位）作 REST 门。

**视角续算缓存（第一级：精确键）**：
- `WavefrontRenderContext::snapshot/restoreAccumulation`：整份可续算状态
  （`accum` 逐像素累加器 + `sampleTag` + `adaptStats` + `nextSample` 计数）D2H/H2D
  到**主机内存**（显存归场景）。样本种子是 (像素, 绝对样本号) 的纯函数（§5.4/13.16），
  所以"快照→恢复→续算"与"从未离开"**逐位一致**（实测断言通过）。
- `RenderServer::ViewKey`：完整辐射键 = 量化相机（位置 1mm、方向/up 分量 1e-4、
  fov/focus/coc 1e-3——吸收 JSON 回环与浏览器欧拉重推导的 ~1e-5 漂移；跨桶只退化为
  冷启动，绝不误合并）+ 宽高/maxDepth/NEE K/seed/自适应三件套 + 太阳。
  **显示参数刻意不入键**（曝光/tint/sat/bloom/降噪），它们不改变累加器；
  spp/progressive 仅在自适应开启时入键（其早停时序依赖 chunk 计划）。
- 机制（全部发生在 GPU worker 线程，与 pendingReset 同规则）：
  - **懒快照**：视图切换触发重置前，把旧视图状态 D2H 一次（每切换一次，从不每 chunk）。
    ≥16spp 才缓存；blob > cap/4 跳过（交付画布 ~490MB 不挤占交互槽位）。
  - **命中恢复**：键命中 → H2D 恢复、链从缓存样本数继续；样本数 ≥ 新预算 → 走 A2
    零样本 reencode 直接回帧。恢复后 host blob 立即释放（设备态变 live）。
  - **失效**：`resetAccumulation:1` 显式请求（hard）删除该键槽位并冷启动（CLI 复测
    工具语义不变）；parity 交付链不缓存。LRU 上限 `RENDER_VIEW_CACHE_MB`（默认 1024，0=关）。
- 实测（V100，bistro-delivery，960×531@128 链）：

  | 场景 | 冷启动 | 重访（命中） |
  |---|---|---|
  | GPU 链 @128 完成 | 43.2s（首帧 4.53s） | **1.0s**（满质量帧） |
  | CPU 链 @64（位级对照） | 26.1s | 满预算命中 5.2s；从 40spp 续算 12.7s |

  - 逐字节断言：重访链最终 PNG sha 与冷启动/从未离开参考**完全一致**
    （`b9f561c4…` 三处相同）；parity 确定性回归通过；契约检查全 PASS。
  - 显存→内存账：960×531 槽位 ~95MB（188B/px），默认 1GB 上限 ≈ 10 个机位。

**第二级（相邻视角部分复用）——实现为默认关闭的预留层**：先用交付帧深度图做覆盖率
统计（`output_ext/overlap_probe.py`，960×531@128 深度 320×177，99.5% texel 命中）：
典型浏览移动（yaw 5–15° / 平移 0.2–0.5m）旧帧覆盖 73–94%，大甩 30° 剩 52%。据此实现
`RENDER_VIEW_RESUME_LEVEL=2`（**默认 1，行为与位级验证过的第一级一字不差**）：

- 精确键 miss 时，若缓存中存在机位差 ≤0.25m / 视角差 ≤4° / fov 差 ≤0.5° 的同参数槽位，
  把它的快照做 CPU 端重投影种子（`seedFromHostSnapshot`）：均值世界位置投进目标基向量
  （与 `Camera::generateRay` 同一套 w/u/v），前向最浅者胜，背向/掠射拒绝（法线必须同时
  面向两机位）；被接受像素的累加器按保均值缩放上填入，**样本数封顶**
  （`RENDER_VIEW_SEED_SPP`，默认 6），后续链正常续渲、先验自然稀释。任何一步失败/
  无槽位 → 普通冷链，绝不会更差。
- 隔离性：parity 交付、hard reset（`resetAccumulation:1`）、自适应链一律不种子；
  种子只影响预览。
- 实测（CPU 链 960×531@64，Δ=0.15m+2°）：种子覆盖 **435k/510k = 85.3%** 像素；
  最终帧 vs 冷链 **MAE 1.06/255、PSNR 40.5dB**（视觉不可分）；首帧 vs 收敛参考
  seed=6 时 25.18→**26.06dB（+0.9dB）**——而 seed=24 反而降到 25.64dB（旧视角偏差
  盖过方差收益），**种子权重宜小**，6 附近已是甜点。
- 结论：L2 的真实价值是"慢速环绕时中间帧更稳"，量级 ~1dB；**总时长不变**（链照样渲满
  预算）。因此保留实现与门控（供自动巡航/漫游类需求直接启用），但默认关闭——收益
  不构成默认开启的理由，位级路径（L1）才是重访场景的正解。

```bash
# 复测
python3 output_ext/viewcache_test.py              # CPU 链位级断言（需先起 CPU 链服务）
python3 output_ext/viewcache_l2_test.py           # L2 种子: 覆盖率 + seeded-vs-cold 差
python3 output_ext/viewcache_gpu_check.py 9153    # GPU 链重访回归
# 调参
RENDER_VIEW_CACHE_MB=0 ./scripts/delivery_browser.sh exterior1   # 关闭缓存
RENDER_VIEW_RESUME_LEVEL=2 RENDER_VIEW_SEED_SPP=6 ...           # 开启相邻种子
RENDER_VC_DEBUG=1 ...                                            # 键诊断转储
```

### 13.28 预览链异步化：per-thread 流 + OIDN 专属流（2026-12-12）

**问题**：GPU worker（波前 chunk）与 encode 线程（GPU 显示链 + OIDN）此前都在
**legacy 默认流**上：encode 的每个 kernel/memcpy 排进 worker 已提交的下一 chunk
之后，`cudaDeviceSynchronize` 还会连 worker 的在途 kernel 一起等。因此
"渲 chunk N+1" 与 "编码 chunk N" 在 GPU 上严格串行——§13.26 的 OIDN 缓存把单次
denoise 从 1.03s 压到 0.55s，但这 0.55s 仍然叠在渲染时间上（实测 wall ≈
Σrender + Σencode）。

**改动**：
- 两个 CUDA TU 统一 `--default-stream=per-thread`：每个线程的隐式 kernel 发射、
  memcpy、`cudaStreamSynchronize(0)` 绑定到**自己**的流（二进制已验证引用
  `cudaLaunchKernel_ptsz` / `cudaMemcpy_ptds` / `cudaStreamSynchronize_ptsz`）。
- `image_gpu.cu` 的 4 处 `cudaDeviceSynchronize()`（阶段计时 + 门控）改为
  `cudaStreamSynchronize(0)`——只等本线程，不再等 worker 的 chunk。
- **OIDN 绑专属非阻塞流**：`oidnNewCUDADevice(&dev, &stream, 1)`。OIDN 是预编译
  库，若落在 legacy 流上会隐式同步所有 blocking 流、把两边重新串起来。暂存拷贝
  与 filter 都在该流上，与调用线程流之间用一个 `cudaEvent` 单点交接
  （`oidnExecuteFilter` 同步语义保证返回即完成）；库不支持显式流时回退
  `oidnNewDevice` 并把暂存拷回调用线程流（等价旧行为）。
- 共享缓冲审视：encode 读的是 worker 回传的 **host** AOV 副本（`PerPixelData`），
  设备侧 OIDN staging buffer 归 encode 线程独有——两线程无共享设备缓冲，并发安全。

**实测**（960×531，6×8spp chunk + denoiseQuality 3，机器同时跑外部训练任务，绝对
值不可比但结构量可比）：

| 量 | 值 |
|---|---|
| Σrender（6 chunk） | 28.4s |
| Σencode（6 次，0.12–1.0s） | 4.2s |
| wall（串行预期 ≈ 32.6s） | **29.7s** |

即 **~70% 的编码时间被渲染隐藏**（只剩首帧编码与末次编码暴露在关键路径上）。
单 chunk 请求（拖动档）不重叠也无回归；首帧延迟不变（8.9s→8.9s，GPU 被外部任务
占满时）。GPU 链终帧 vs CPU parity 链：MAE 2.62 / PSNR 37.85dB、均值/方差一致
（既有"统计等价、非逐字节"语义不变）。parity 交付链（CPU 显示链）完全不受影响。

**边界**：真·流并行受 SM 竞争约束——encode kernel 与路径追踪抢同卡算力，收益是
填掉编码在关键路径上的空窗，而非免费并行；显存分配（DevBuf 首次增长、
`cudaFree` 会话回收）仍是设备级同步点，只发生在首块/关会话。

## 许可证

MIT（见 [LICENSE](LICENSE)）。第三方组件：stb（public domain/MIT）、three.js（MIT）；`reference/` 为 Raym0nade（MIT © Meng Chu & Yuchen Yang）本地副本，不随本仓库分发；Bistro 场景资产与官方渲染图版权归 [NVIDIA ORCA](https://developer.nvidia.com/orca/amazon-lumberyard-bistro)。
