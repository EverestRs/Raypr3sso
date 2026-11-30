# attic — 标定时代的一次性脚本

这些脚本是一次性标定/实验产物，不再维护。保留供考古：想知道某个标定值
"当时怎么来的"就看这里。注意：`pre_uvfix/` 时代的颜色/交付结论已被
2026-11 的 FBX UV 修复作废，只有物理/算法结论仍然有效。

| 脚本 | 当时用途 |
|------|----------|
| `calibrate_daysky.sh` / `calibrate_daysky2.sh` / `calibrate_daysky2b.sh` | 白天天空标定的三轮参数扫描（§13.6） |
| `calibrate_fit.py` | 单会话坐标下降自动标定 7 个渲染期参数（README §13.13 P3） |
| `denoise_lab.py` | 降噪器权重实验台（离线迭代用，正式验收走 `run_ball_tests.sh`） |
| `grade_lab.py` | LUT 调色分级实验（生产拟合工具是 `../make_lut_grade.py`） |
| `demod_bisect.py` | **NL-means 完整权重的 Python 复现**（albedo 解调实验——结论：失败，见 README §8；调试降噪器时仍有参考价值） |

运行方式不变（`python3 denoise_lab.py` 之类），但它们假定的工作目录、
env 与标定基线是 2026-09 时的状态，结果不保证可复现。

## pre_uvfix/ — FBX UV 修复前的旧交付

2026-11 FBX UV 修复（`aiProcess_FlipUVs`，见 README）之前，FBX 贴图被
垂直镜像采样，所有基于那批渲染做的调色/交付都已作废：

| 脚本 | 当时用途 |
|------|----------|
| `render_final_v10.sh` | v10 P1–P4 全功能交付（渲染期 LUT 已从脚本删除） |
| `render_bistro_street_calibrated.sh` | 2026-11-21 街景标定交付（LUT 已删除） |
| `render_bistro_final_daylight.sh` | v9 白天外景交付（§13.6 光照 rig） |
| `render_bistro_exterior_daylight.sh` | §13.6 黄昏 HDRI 染蓝天光版 |
| `render_final_both.sh` | megakernel/wavefront 双渲染最终交付 |
| `adaptive_ab.py` | 自适应采样预算 A/B（分区亮度 + `var_*` 反算噪声 + 帧差）。对应实验见 §13.16：`thresh 0.02→0.04 / min 48→32` 在本场景只省 1.1% 样本、噪声不变，已否决 |

这些脚本里的 **band LUT 值已全部删除**——它们拟合自镜像贴图，是 UV
错误的补偿，不能复用。输出已移到 `output_gpu/archive_pre_uvfix/`。
UV 修复后的基准与重新标定见 `scripts/render_bistro_official_match.sh`
和 `scripts/ab_daylight_480p.sh`。