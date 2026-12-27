# 改动列表 / Change Log

相对于 THA4 原版 `character_model_mediapipe_puppeteer.py`（固定 `VideoCapture(0)`、无视频源选择、单窗口布局）。

**活跃开发：** `E:\easyvtuberstudio-develop\`  
**EasyVtuberStudio 发布总库根目录：** 对外发布总库（文档权威副本）  
**代码包历史快照：** `face-puppeteer-ui-enhancements-ai-code/his/`

---

---

## 2026-12-27

### 新增 · 显卡失效后软重启（f-076）

- **问题**：显卡驱动复位后，本进程的 CUDA 永久失效，推理每帧立刻报错。卡死检测和 30 秒画面检测都不触发，只能手动重开。2026-12-26 发生过两次。
- **处理**：新增 `soft_restart.py`。连续报错或长时间没有结果时探测显卡，确认失效就换新进程，并自动载入原来的角色（含 THA3），全程不弹窗。显存不足时先释放一次显存，仍失败才重启。10 分钟内最多 3 次。
- **开关**：`EVS_SOFT_RESTART=0` 关闭；agent 命令 `soft_restart` 手动触发。日志在 `workspace/diagnostics/debug-soft-restart.log`。
- **诊断**：推理报错的文字现在写入日志（原先用 pythonw 启动时会丢失）。
- **测试**：`smoke_soft_restart.py` 各部分通过。完整程序的软重启、直播伴侣能否自动找回窗口尚未验证。
- **备份**：改动前的文件在 `face-puppeteer-ui-enhancements-ai-code/his/2026-12-27_12-05-47/`。

---

## 2026-12-26

### 修复 · 审查发现的六项问题

- **推理卡死会锁死界面，停滞检测会误触发**：
  - 新增 `model_render_guard.py` 代替渲染锁。持锁超过 12 秒（首次准备 CUDA Graph / TensorRT 时为 60 秒）就放弃旧调用，新线程用新的锁和普通 PyTorch 路径继续；界面线程等这把锁也以此为上限。连续放弃 3 次后停止重试并提示重启。
  - 画面 30 秒不变，且期间面捕姿态确实变化，才算停滞。推理已停才重载模型，推理还在出帧时只重建呈现端。
- **路径含中文时蒙版、THA3 角色图、图片输入源读写失败**：改用 `safe_file_io.py` 里不受系统代码页限制的读写函数。
- **新图层继承已删图层的晃动蒙版**：删除或新建图层时，清掉该编号的晃动状态和蒙版文件（`slot_N/region_wobble_mask*.png`）。
- **环绕宿主下拉框 `NameError`**：`basic_layer_window.py` 补上 `find_layer_slot` 导入。
- **设置文件可能整份丢失**：先写临时文件再替换，并保留较早的一份 `.bak`；文件损坏时读 `.bak`，坏文件改名为 `.damaged`。图层文件同样先写再替换。
- **`debug-86a17c.log` 无限增长**：与其他诊断日志一样，16 MB 轮转一份 `.1`。GIF 跳帧记录改为每秒最多一行，附次数。
- 验证：24 项针对性检查和 20 个冒烟测试通过。完整程序的真机运行和真实显卡卡死未测。

## 2026-11-26

### 修复 · 简易区域晃动恢复匀速（f-068）

- 现象（用户反馈）：上一轮性能优化后，区域晃动的待机摆动时快时慢；GIF、环绕运动正常。
- 原因：
  - 晃动的摆动时间 `_time_s` 是每帧累加的，原来每次加的是物理步长，最多 `DT_MAX` = 0.05 s。出图线程每有一次超过 50 ms 的帧间隔，晃动就永久丢掉超出的那部分时间。
  - GIF 和环绕运动按墙钟取时间（`motion_time_s`），不受影响，所以只有晃动变得不匀速。
  - 晃动代码本身上一轮没改过。上一轮推理从约 10 帧/秒提到 30–48 帧/秒，GPU 上和出图线程的竞争增加：实测出图单帧最长 83 ms（优化前 63 ms），输出出现过 481 ms 的停顿。超过 50 ms 的间隔变多，丢掉的摆动时间就变多，而且不规律。
- 修改：`region_wobble.py` 的 `_integrate_angle_spring` 中，摆动相位改为按真实经过的时间推进；弹簧物理仍使用最多 0.05 s 的步长，保证数值稳定。相邻两帧间隔在 0.1–50 ms 之间时，输出与之前逐位相同。
- 验证（用户当前设置：待机摆动，速度 1.65，强度 1.5）：
  - 规则 60 帧/秒：修改前后逐位相同，与理想正弦的偏差都是 0。
  - 模拟停顿（15–20 ms 为主，3% 的间隔为 60–480 ms，停顿比例是按实测 p95/最大值设定的假设）：发布版 60 秒落后 6.9 s，最大偏差 39.6°；修复后偏差为 0。
  - `smoke_region_wobble`、`smoke_layer_runtime`、`smoke_output_fps` 和主程序导入都通过。真机运行时出图线程没有报错，输出约 65 帧/秒。
- 排除：上一轮给晃动示意图做的防闪烁改动（`_BufferedBitmapView`）。在每秒 150 个投递消息的负载下实测，原 `StaticBitmap`、现缓冲面板、加 `Update()` 三种写法都是 120/120 帧按时上屏，所以不是原因，未改动。

## 2026-11-25

### 部署 · DEPLOY 提示改为中英双语

- 范围：`DEPLOY.bat` 及它调用的 PowerShell 脚本里所有面向用户的文字，包括菜单、确认提示、步骤标题、`[OK]/[跳过/SKIP]/[缺失/MISSING]/[警告/WARN]` 校验行、错误和完成提示。涉及 `deploy_menu`、`deploy_prompts`、`deploy_portable`、`deploy_common`、`bootstrap_portable`、`bootstrap_output_enhancement`、`bootstrap_tha4_teacher`、`install_teacher_in_root`、`fetch_upstream_assets`、`portable_environment`、`reconcile_portable_layout`、`verify_deploy`、`verify_mouse_student`、`verify_tha4_student`、`addon_paths`。
- 写法：中文在前。短句写成一行“中文 / English”，长句分两行。`DEPLOY complete.`、`DEPLOY failed:` 等原英文原样保留，排障文档和日志检索不受影响。附加组件的中文名放在 `deploy_menu.ps1`，`addons_manifest.json` 不变。
- 编码：
  - 加了中文的 `.ps1` 一律存为 UTF-8 带 BOM，否则 Windows PowerShell 5.1 会按系统 ANSI 码页读脚本。
  - `DEPLOY.bat` 存为 UTF-8 不带 BOM（带 BOM 会破坏第一行）。只在批处理自己输出文字时切到代码页 65001；运行 PowerShell 之前恢复用户原来的代码页，结束时也恢复。这样部署过程中 pip、Python 等工具的输出解码方式和以前一样。
- 不变：功能和退出码不变，菜单返回的包 ID 不变。pip、Python 辅助脚本（`locked_runtime.py`、`resource_modules.py` 等）自己的输出仍是英文。它们以 `-I` 运行，输出又被重定向；改成中文要同时改两端的编码，风险大于收益。出错时外层 PowerShell 会给出双语的失败说明。
- 顺带修正：`verify_deploy.ps1` 缺 output_enhancement 运行环境时，原提示写成“[2] face_puppeteer”，应为 [3]。
- 验证（Windows PowerShell 5.1.19041，本机）：
  - 15 个脚本解析无错，都带 BOM。
  - 菜单：输入 `136` 返回 `mouse_student, face_puppeteer, output_enhancement`；输入 `19` 报双语错误。
  - 确认提示输入 `n`：取消，退出码 1。
  - `verify_deploy` 全部附加组件通过；`verify_mouse_student`、`verify_tha4_student` 通过；空目录和不存在的目录走失败分支，提示为双语。
  - 完整的 `deploy_portable.ps1 -PackageIds mouse_student,output_enhancement -Confirmed` 跑通，退出码 0，用时 26 s，`.deploy_complete` 已还原。
  - `DEPLOY.bat` 副本（部署步骤换成桩脚本）从代码页 936 启动：输出字节为正确的 UTF-8；PowerShell 运行期间代码页是 936；结束后恢复为 936；退出码成功 0、失败 1。
  - 未在真实控制台窗口里肉眼查看字体显示。

## 2026-11-24

### 性能 · THA4 推理加速（Phase 3，输出逐像素不变）

基准：`experiments/puppeteer_load_preview/bench_tha4_infer.py`（RTX A4000 / torch 1.13.1，bai_450k，FP16；同进程交错跑，`ui` = 模拟 UI 线程抢 GIL）。报告在 `workspace/diagnostics/bench_tha4_infer_*.json`。

| # | 改动 | idle | UI 负载 | 画质 |
|---|------|------|---------|------|
| P3-1 | THA4 SIREN 常量网格缓存（`tha4/nn/image_processing_util.py`、`siren_morpher_03.py`、`siren_face_morpher_00.py`）：位置网格/基础网格每帧重建 → 缓存；去掉每帧 3–4 次 `torch.tensor(..., device=cuda)` 带来的流同步 | 17.10 → 15.31 ms | 25.96 → 20.57 ms | max_diff 0 |
| P3-2 | `output_enhancement/tha4_infer_runtime.py`：pinned 回读 + CUDA Graph 回放（worker 线程试跑通过才启用：max_diff ≤ 4 且不慢于 eager；失败保留 eager）；换模型/切精度/停源释放图 | 15.31 → 14.93 ms | 20.57 → 17.32 ms | max_diff 0 |
| — | 合计（FP16） | **1.15×** | **1.50×**（p50 28.9 → 16.6 ms） | 与改动前参考帧逐像素一致 |
| — | 合计（FP32 回退路径） | 1.12× | 1.45× | max_diff 0 |

未采用：3.3 跳过未用输出（实测 0 收益，其余输出是计算主输出的中间量）；`sys.setswitchinterval(0.001)`（UI 负载下无可测差异）；ORT-DirectML（可导出 ONNX，FP32 12.78 ms，max_diff 18 未过 ≤ 4 画质关；该偏差是 SIREN 固有放大，见下节；TensorRT 见下节）。启动日志会出现一行 `THA4 CUDA Graph enabled (...)` 或未启用原因；`agent_runtime_diagnostics` 的 `graph` 字段在 THA4 下返回同一状态。真机（摄像头面捕）Inf 对比待测。

### 性能 · UI 线程减负、诊断开关、启动（Phase 0 / 1 / 2 低风险 / 4，输出不变）

基准：`experiments/puppeteer_load_preview/bench_ui_thread_paths.py`（旧实现原样对照，检查逐字节一致）。报告在 `workspace/diagnostics/bench_ui_thread_paths_*.json`。设计条目：evs-design **f-075**。

| # | 改动 | 修改前 → 修改后 |
|---|------|-----------------|
| 0.1 | 新开关 `EVS_PERF_DIAG`（`perf_diag.py`；按用户要求**默认开**，`EVS_PERF_DIAG=0` 关闭）：1 Hz 呈现快照与 8 处热路径节流埋点受开关控制；e5 日志由 `e:\.cursor\debug-e5b45c.log` 改到 `workspace/diagnostics/debug-e5b45c.log`，16 MB 轮转；看门狗保持常开；`debug_log_path` 只建一次目录 | 关闭时快照 IO 0.31 ms/次 → 0（默认开时照旧约 0.31 ms/秒）；`debug_log_path` 0.37 → 0.003 ms |
| 0.2 | `LiveScenePresenter.character_frames`：带新模型帧的上屏次数（Out 口径不变）；诊断 `out_char_unique_1s`，agent `live_char_frames` | 诊断项 |
| 1.2 | 摄像头预览先 flip 再缩放后转色；取帧不再整帧复制 | 2.83 → 2.45 ms（逐字节一致）；省 0.50 ms 复制 |
| 1.3 | 头部角度文本框 ≤ 10 Hz（`ui_anim_timer`） | 3.49 → 1.16 ms/秒 |
| 1.5 | THA3 颜色转换移到推理 worker；THA3/THA4 构建 wx 图改连续通道抽取 | THA3 UI 3.36 → 0.14 ms；THA4 worker 3.10 → 0.14 ms（每推理帧） |
| 1.6 | MediaPipe 检测 worker 空闲等待 1 s 再退出 | 派发 0.187 → 0.023 ms/帧；60 帧 1 个线程 |
| 2.3 | 预乘 6 遍 → 4 遍；live-scene 投递 `owned=True` 省两份整帧复制 | 2.49 → 1.46 ms（全组合逐值一致）；省 0.86 ms |
| 4.1 | 启动依赖探测成功结果落盘缓存（`workspace/cache/python_probe_cache.json`，环境签名 + 7 天，`EVS_PROBE_CACHE=0` 关闭） | 1.306 s → 0.007 s/次启动 |
| 4.2 | 后台线程预建 CUDA 上下文 | UI 首次上卡 124 → 2 ms（模拟） |

### 性能 · TensorRT 安装与 THA4 可选 TensorRT 路径（3.4）

- **安装**：`deps/pip/runtime-artifacts.json` 新增 `trt` 档（`tensorrt-cu11-libs`/`-bindings 10.13.0.35` + `nvidia-cuda-runtime-cu11 11.8.89`，版本与 sha256 写死；libs 直接锁 pypi.nvidia.com 上的真实 wheel，不用会在安装时另行下载的源码壳）。已装入 `runtime\venvs\common`（约 1.7 GB，`pip check` 通过）。**已并入 DEPLOY [6] output_enhancement**：`bootstrap_output_enhancement.ps1` 在装完 DirectML 后，若该运行时的 torch 看到计算能力 ≥ 7.5 的 NVIDIA GPU，就按锁定档 `trt` 安装并校验导入；失败只警告，不影响 [6] 其余部分；`EVS_DEPLOY_SKIP_TENSORRT=1` 跳过。`verify_deploy.ps1` 报告 TensorRT 状态（可选项，不计失败）。菜单文字、`addons_manifest.json`（size_hint 800 → 2500 MB）同步更新。四个分支（新装 / 已装 / 跳过变量 / 无可用 GPU）都在本机实跑通过。
- **启用**：后处理栏“推理后端”选 TensorRT 时，THA4 Student 先在 worker 上导出 ONNX，再由后台线程构建引擎（约 30–35 s/个，缓存 `workspace/cache/tha4_trt/`，期间 PyTorch 出画），试跑通过后热切换。否则保持 PyTorch，日志写明原因。SR/RIFE 在此选项下仍回落 DirectML（vendored `ezvtb_rt` 需要的 `tensorrt_rtx`+`pycuda` 未装）。新文件 `output_enhancement/tha4_trt.py`。
- **画质关**：THA4 的 SIREN 会放大任何内核差异（PyTorch CPU 对 CUDA 同为 FP32 也有 max 18），“对 eager max_diff ≤ 4”对 TensorRT 不可能达到。改为：与 FP32 参考比，平均差和超 4 像素占比都不超过同精度设置下 PyTorch 路径的 1.25 倍（`EVS_THA4_TRT_GATE_FACTOR` 可调），且须比 eager 快。
- **实测（bench `tensorrt` 变体，同进程交替）**：用户 FP16 设置下 FP16 引擎被否决（平均差 0.217 > 0.213，超 4 像素 1.84% > 1.66%；速度约 2.8×），改用 FP32 引擎：空闲 15.97 → 14.46 ms（1.10×），UI 负载 20.02 → 19.14 ms（1.05×），画质对 FP32 参考平均差 0.022（现用 FP16 为 0.17）。FP32 设置下：18.51 → 12.97 ms（1.42×），UI 负载 1.43×。
- **修正**：`tha4/nn/image_processing_util.GridChangeApplier` 单位矩阵原按首帧精度缓存，跨精度复用会使输出依赖历史（FP16 偏移 max 88）。现按 dtype 分别缓存；PyTorch FP16/FP32 与改前参考帧逐像素一致。
- **调试日志常开**：`EVS_PERF_DIAG` 默认开（`=0` 关闭）。

### 修复（同日，用户实测反馈）

- **THA3 角色面部不随面捕变化**（本轮 1.5 引入的回归）：`tha3_source._apply_infer_result` 函数后段残留一行局部 `import cv2`，使整个函数内的 `cv2` 成为局部名；新加的 `cv2.cvtColor` 在它之前执行，抛出 `UnboundLocalError`，推理结果全部没有应用。用户实测诊断：THA3 `infer_n` 约 28/s，`finish_n`/`live_push` 为 0。已删除该行。用真实 THA3 渲染 → worker 转换 → `_apply_infer_result` 复测：结果正常发布，wx 字节与原实现一致。另用 AST 扫描本轮所有改动文件，没有其他“局部 import 遮蔽”。
- **简易区域晃动示意图频闪**：预览用原生 `wx.StaticBitmap`，每 50 ms 动画帧 `SetBitmap` 都先擦背景再画，Windows 上会闪。改为双缓冲面板 `_BufferedBitmapView`（`BG_STYLE_PAINT` + `AutoBufferedPaintDC`，不擦背景），对外接口不变。每帧重设相同文字的两个状态标签也改为文字变化时才更新。实窗测试：连续换帧 9/9 绘制正确，鼠标捕获与坐标正常。闪烁的视觉消除需用户在整机确认。

不做（理由见 f-075）：1.4 快照 generation 复用（实测 0.12 ms/tick，改写点难覆盖）、2.1/2.2/2.6、2.4（当前 AA=1.0 收益 0）、模型加载整体后台化（UI 部分仅约 40 ms）。整机摄像头场景 S1–S4、py-spy、30 分钟长跑待测。

---

## 2026-11-01

### 发布 · THA3 与 THA4 同套 live 链 + 姿态平滑

| # | 改动 |
|---|------|
| R1 | 后处理栏 **姿态平滑**（1–10 帧平均，默认 1=关） |
| R2 | THA3 输入/输出改走 THA4 同套：OSF pacing、infer snapshot、`LiveScenePresenter`；`prepare_target_presentation` 不再截走上屏 |
| R3 | 长时偶发卡死 **未修**：保留 e5 NDJSON（1Hz 快照 + UI/infer 看门狗栈），待长测 |

---

## 2026-10-31

### 发布 · 角色输出帧跟推理 + 张嘴记忆

| # | 改动 |
|---|------|
| R1 | **角色像素**在 infer finish 推 `LiveScenePresenter`，不再被慢 `display_timer` 采样拖到目测 ~10fps |
| R2 | **面捕张嘴 / 声音张嘴**写入 seed，切回非鼠标模式时恢复；OSF 不再强制 face |
| R3 | 不可见遗留记入热点 **#1/#4 待修**：display_timer 2–6Hz、捕获面板 UI 占用、mailbox coalesce、Out 标签含重复帧 |

---

## 2026-07-25

### 发布 · 长时诊断最小化 + 面捕修正 + 种子记忆入库

| # | 改动 |
|---|------|
| R1 | **长时诊断脚手架最小化**：`longrun_diag` 默认关眼部洪泛；全量采样仅 `EVS_LONGRUN_DIAG=1`；倾斜 T2 忽略 neck_z 饱和误报 |
| R2 | **OSF**：近远 `face_size` 符号修正；眨眼/wink 分类（peer 开度 + dominance）与 wink hold 不继承 blink |
| R3 | **种子持久化记忆**：`workspace/load_preview_ui_state.json`、`basic_layers/`、`region_wobble_mask*.png` 随 GitHub/HF 发布 |
| R4 | **图层拖转卡顿**：拖动中不再每帧 `refresh_all`+双写盘；CallAfter latest-wins 合并 present，松手一次落盘 |

---

## 2026-06-24

### 发布 · 去除 debug 脚手架

| # | 改动 |
|---|------|
| D1 | **移除长跑诊断脚手架**：删除 `longrun_freeze_debug.py` / `longrun_watchdog.py` 及主程序内 NDJSON 埋点（`debug-3353ed.log`、perf/startup 计时、pulse/watchdog 子进程） |
| D2 | **保留生产修复**：ULW 独立线程投递、输出停滞自愈（`output_stall_watch_timer`）、infer worker stuck 愈合逻辑不变 |
| D3 | 发布版错误仅写 **stderr**，不再默认落盘诊断日志 |

> 以下 **「当前版本（2026-05-xx）」** 等为历史归档段落，新功能以文首日期章节为准。

---

## 2026-06-19

### 呼吸 · 立绘按钮

| # | 改动 |
|---|------|
| B1 | **呼吸幅度增益**：面捕「模型传入」呼吸区新增滑块 **1×–3×**（`breathing_amplitude_gain`）；写入 `mouth_settings` 持久化 |
| B2 | 顶栏 THA3 按钮文案 **「加载立绘」→「加载上次立绘 / Load Last Portrait」**（与「加载上次 THA4 Student」命名一致） |

### 图层 · 环绕跟随（orbit host）

| # | 改动 |
|---|------|
| G6 | **与…一起环绕 / Orbit with…**：跟随层为 `circular` + `orbit_host_slot_id`，运动学读宿主轨道参数 + 自身近远缩放；各层**独立**辅助槽做前后遮挡 |
| G7 | 选中跟随层时轨道编辑环显示**宿主**轨道；`BindingContext.orbit_frame_plan` 缓存避免每帧重算 |
| G8 | 旧存档 `motion_mode: orbit_satellite` 加载时迁移为 `circular`；解除辅助槽时恢复跟随层可见性 |

---

## 2026-06-16

### HF Bucket 完整发行 · 瘦包 NN 外置

| # | 改动 |
|---|------|
| H1 | 公开 Bucket **liketocode789/EasyVtuberStudio**：完整 CORE 目录 + `data/ezvtb_nn/` ONNX（~350 MB） |
| H2 | GitHub CORE **移除** `data/ezvtb_nn/*.onnx`；`verify_fresh_extract` / `build_github_zip` 同步 |
| H3 | DEPLOY **[5]**：`ezvtb_nn_weights` 包首选 Bucket 拉取，回退 `import_ezvtb_nn_weights.ps1` |
| H4 | 文档：`HF_BUCKET_MIRROR.md`、`packaging/hf_bucket_README.md`（桶首页 README） |

---

## 2026-06-15（续）

### 输出增强 f-055 · f-056 · f-058 · f-060

| # | 改动 |
|---|------|
| O1 | **`output_enhancement/`** 模块：`EnhancementPipeline` 挂于 `_compose_present_rgba` 之后；默认全关 = 恒等 |
| O2 | **DEPLOY 档位 [5] output_enhancement**：onnxruntime + pyanime4k；ONNX 至 `addons/output_enhancement/ezvtb_data/`（GitHub 瘦包从 HF Bucket 拉取） |
| O3 | **后处理 UI**：SuperResolution (NN)、Frame Interpolation (NN/RIFE)、NN 推理后端、THA Student FP16 |
| O4 | **f-057** 慢任务进度：首次启用 SR/RIFE/TRT 时后台加载 + 非模态进度 |
| O5 | **`smoke_output_enhancement.py`**：pipeline 关闭时输入输出哈希一致 |

---

## 2026-06-15

> 详尽设计/排障记录见研发手册 `record/easyvtuberstudio条目设计手册.md`（圆周运动、ix-023/ix-025 校准、窗口捕获）。本节为面向发布的汇总。

### 图层 · 圆周运动 · 无限层扩展

| # | 改动 |
|---|------|
| G1 | **圆周运动**：图层 **运动 → 圆周运动**；轨道中心/半径/速度/平面倾斜/近远缩放；**同步/反向跟转** 倾斜轨道 |
| G2 | **辅助槽征用**：运动图层可征用另一槽位堆叠顺序实现前后遮挡切换；辅助槽仅借 z 序，**不**交替显示两图层素材；不可选另一圆周图层作辅助 |
| G3 | **轨道编辑 UI**：选中圆周图层显示轨道环 + 绑定点（非方框）；拖轨道改 `orbit_pivot`；`numpy_edit_chrome` / `layer_interaction` 专用路径 |
| G4 | **绑定+轨道**：`orbit_binding_shift` 轨道中心随绑定移动；编辑高亮/点选不含运动相位 |
| G5 | **堆栈通用化**：`collect_stack_layer_draws` / `resolve_stack_layer_draw` 支持动态槽位增删（L2 基础） |

### 鼠标面捕 · 三区校准

| # | 改动 |
|---|------|
| C1 | **中心区一致**：示意图/区内外判定/face_size 统一 `clamped_to_surface()`；手拖区同步 `gaze_neutral` |
| C2 | **三条校准界限（ix-025）**：path A 标定朝向；path B 摄像头动态增强；Mouse ix-023（同按钮 + UI-B07 周期）；周期 = 自动点对应按钮 |
| C3 | **校准后中性点**：`mouse_center_zone_calibration_point` 与 fitted 区中心对齐，避免贴边错位 |
| C4 | **ix-022 方向化缩放**：往上出中心区缩小、往下放大（`face_size_from_vertical_zone_exit`）；左右仍为 UI-B08 平移↔倾斜 mix |

### 图层快捷键 · GIF 播放（f-062 子集）

> **状态：🟡 部分可用·待验收（2026-06-18）** — 2026-06-18 修热键 `immediate` 参数名错误（曾致按热键无效）；设置/性能已缓解，见 `TROUBLESHOOTING_QA.md` Q16b–Q16d。

| # | 改动 |
|---|------|
| L1 | **全局热键**：`layer_hotkey_registry.py` + `BasicLayerSlot.hotkey_bindings`；图层窗录制键位 |
| L2 | **动作**：显隐切换；GIF **播一次** / **显示播一次后隐藏** / 循环 / 停止（**已移除**全部「按住」类动作，见设计手册 f-062 难以实现） |
| L3 | **`apply_layer_hotkey_action`**：主窗与外部触发共用；`smoke_layer_hotkeys.py` |
| L4 | **启动加固**：`EVT_HOTKEY` 可用性守卫；HWND 就绪后再注册热键；图层窗独立顶层 `parent=None` |
| L5 | **热键总开关**：后处理栏「启用图层快捷键」，**默认关**；勾选后才懒加载 `LayerHotkeyRegistry` |
| L6 | **启动崩溃修复**：`wx.HotKeyEvent` 在 wx 4.2 不存在，改 `wx.Event`；图层窗延迟到控件面板建完后再打开 |
| L7 | ~~按住显示播一次~~ **已移除**（2026-06-18）：`hold_to_*` 改列设计手册「难以实现」；旧绑定加载时自动迁移 |
| L11 | **性能/卡死**：去掉每帧按住轮询；热键/GIF 副作用改 `CallAfter` 轻量重绘；面捕与 THA 推理 worker **latest-wins** 单次 `CallAfter` |
| L8 | **切换快捷键动作**：下拉改热键行为时 `reload_layer_from_asset` 清缓存并重置 GIF 待机态 |
| L9 | **稳定性/性能**：动作切换 `CallAfter` 防下拉闪退；按住热键轻量重绘；`play_once` 仅可见时持续刷新 |
| L10 | **快捷键设置修复**：重建快捷键 UI 时屏蔽 `EVT_CHOICE` 误写盘；草稿行（未录键）可持久化；启动后再 `sync` 注册 |
| L12 | **热键无效根因修复**：`notify_layer_composite_dirty(immediate_capture=)`；热键按需写盘；非 GIF 切换动作不再清缓存；详情刷新跳过无谓快捷键 UI 重建 |

### 窗口捕获 · 长时性能

| # | 改动 |
|---|------|
| W1 | **抓取方式缓存**：稳定后单路径 PrintWindow/BitBlt，不再每帧三连试 + 全图亮度评分 |
| W2 | **worker 优化**：长边缩至 1280 再面捕；抓取 ≥0.35s 清缓存换路径；同帧跳过重复 MediaPipe |
| W3 | **`smoke_window_capture.py`**：缩略图亮度与缓存失效无 GUI 回归 |

### 文档与维护

| # | 改动 |
|---|------|
| D1 | **`docs/CODEBASE_MAP.md`**、**`docs/BUG_HOTSPOT_CHECKLIST.md`** 入库；`DOC_INDEX` / `HANDOVER` 链入 |
| D2 | **`refresh_bug_hotspot_checklist.ps1`** + git hooks；`sync_develop_to_fork` 同步前刷新热点清单 |

---

## 2026-06-13

> 详尽设计/排障记录见研发手册 `record/easyvtuberstudio条目设计手册.md`（条目 2026-06-13(a)–(f)）。本节为面向发布的汇总。

### 透明输出 · wx-free 管线 · 帧率 / 窗口模型

| # | 改动 |
|---|------|
| T1 | **present 管线 wx-free + 单输出窗**：透明档隐藏 `OutputFrame`，分层窗（ULW）成为唯一输出兼编辑面；鼠标（选中手柄→编辑 / 空白→拖窗）与方向键微调改由 ULW 的 Win32 WNDPROC 处理，回调贯通 `TransparentCaptureWindow` → 主窗编辑入口。其余背景档（黑键/纯色/图片）仍用 `OutputFrame` |
| T2 | **输出帧率「对半砍」根因修复**：消除采集分支与显示路径的**双重全栈合成**、以及「每帧推理即同步全合成」打满 UI 线程的回归；present 改回纯 `display_timer` 驱动（按显示上限节流 + 去重），复用显示已合成的透明底真 alpha 帧 |
| T3 | **输出帧率计数补帧**：`_note_display_fps_tick()` 移到 ULW 真正交付帧处（`_deliver_capture_premultiplied`，全档唯一计数点），修「显示与实际帧率对不上」 |
| T4 | **残影消除**：采集不再回读铺灰底 + 色键，统一复用显示路径透明底单次合成（`compose_output_stack_rgba`），抗锯齿边缘移动残影根因消除 |
| T5 | **三窗启动**：主控件 / 图层 / 输出三窗一同启动，输出窗优先出现，便于直播软件按名记忆窗口 |

### 任务栏标签与图标

| # | 改动 |
|---|------|
| I1 | **全窗统一 exe 图标**：`MainFrame`/`ControlsFrame`/`OutputFrame`/`WebcamPreviewPopupFrame`/图层窗及 ULW 均用同款 `.ico`（多尺寸 `IconBundle`） |
| I2 | **去 python 宿主标签**：建窗前设 `AppUserModelID`（`EasyVtuberStudio.FacePuppeteer`），任务栏改用各窗图标；ULW `WS_EX_APPWINDOW` 保留独立标签 |
| I3 | **ULW 静态识别外框**：点击穿透 / 不入任务栏 / 不可激活的分层窗在 ULW 外画一圈识别边框（中心透明、随 ULW 移动、不入采集）；输出框尺寸锁定 |

### 背景与图层窗 · 选中编辑

| # | 改动 |
|---|------|
| L1 | **背景下拉重构**：四档改名重排「透明 / 自选纯色背景 / 自选图片 / 黑键」，背景统一合成进 ULW；新用户默认「透明」；输出窗标题改为 `easyvtuberstudio_output`（内部值常量与持久化映射不变） |
| L2 | **图层窗按需打开**：仅勾选「启用图层混合」才打开图层窗；「加载立绘 / 加载其他立绘」按钮文案统一 |
| L3 | **选中编辑修复**：真透档选中高亮即时刷新（采集签名含 `selected_slot_id`）；高亮框内部填极小非零 alpha → 框内可拖动且采集不可见；点输出窗（ULW）不误取消选中、点桌面/外部正确取消选中、点图层不再误拖窗 |
| L4 | **移除「角色边缘闪烁」档**：默认改「无效果」，旧持久化 `flicker` 归一化为 `none` |

### 图层绑定 · 随躯干左右倾斜贴合

| # | 改动 |
|---|------|
| B1 | **绑定随左右倾斜贴合增强**：身绑锚点与精灵不再只跟「动态增强整图自动倾斜」，改为同时跟随黑盒图像源（THA）自身的躯干左右倾斜；动态增强**关闭**时也保持贴合，不再「钉死/脱位」 |
| B2 | **倾斜来源纠正**：躯干左右倾斜取自黑盒 `body_z(roll)`（而非此前误用的 `head_x/head_y` pitch/yaw）；按 `body_tilt_opposite_to_head` 处理身体反头；引入经验符号 `BODY_BIND_BLACKBOX_ROLL_SIGN` 修正左右镜像（排除 `mirror_output` 死代码与输入自拍镜像干扰） |
| B3 | **周期方向标定解耦**：「标定朝向」周期校准提到无条件执行，不再因关闭动态增强而静默失效 |
| B4 | **随倾跟随拆双增益（图层系统可调）**：「射线映射」面板新增两条滑条 **随倾位移 / Lean shift**（只动锚点位置，0–150%）与 **随倾转动 / Lean rotate**（只转精灵，0–150%），独立可调；解决「关闭自动移动缩放时纠正参数过大→轻微动作造成巨大图层位移」（射线长力臂放大角度的几何问题）；持久化并从旧单增益键自动迁移 |
| B5 | **绑定移动去延时**：修双重平滑（display 已上游 EMA、绑定层再次 EMA）→ 绑定**位置即时跟随**、仅对**跟转**保留 EMA 抑抖；「平滑跟随」开启 = 跟转抑抖且位置无延时 |

---

## 2026-06-04

| # | 改动 |
|---|------|
| L1 | **三栏布局持久化修复**：分割条拖动与窗缩放/移动写入 `main/animation/right_sidebar_splitter_sash_ratio`；拖动中 80ms 防抖布局 + 250ms 防抖写盘；恢复布局时不再误触发立即保存 |
| L2 | **校准控件迁至预览行**：「标定朝向」「输出动态增强校准」及周期勾选/间隔 Spin 移至立绘+摄像头预览**右侧** `preview_calibration_column`（自后处理栏迁出） |
| L3 | **完整调参窗四边可缩放**：`CONTROLS_MIN_CLIENT_WIDTH` 降至 ~1124px；`ControlsFrame` 不再在每次 resize 设 `SetMin/MaxClientSize` 锁死边框 |
| L4 | 本地目录更名：`tha4fork*` → `easyvtuberstudio-develop` / `easyvtuberstudio-main`（**非** GitHub 仓库名）；GitHub 仍为 **EasyVtuberStudio**；打包 junction 路径验收更新 |

---

## 2026-05-29

| # | 改动 |
|---|------|
| M1 | **Mouse + Audio 面捕（EasyVtuber 风格）**：Model Input 可选 `mouse_audio`；`mouse_mocap_driver.py` 合成 `MediaPipeFacePose`（全屏鼠标 → 头/眼，麦克风口型，程序化眨眼） |
| M2 | 修复鼠标模式下眼球水平转向与头部朝向相反的问题 |
| M3 | 持久化 `mocap_input_mode`；`smoke_mouse_mocap.py` 无 GUI 回归 |

---

## 2026-05-31

| # | 改动 |
|---|------|
| R1 | GitHub 仓库更名为 **`liketocood345/EasyVtuberStudio`**（曾用名 `EasyVtuber-with-THA3-THA4`）；文档与 `origin` 远程 URL 已对齐 |
| R2 | 全部项目 Markdown 文档统一软件名称为 **EasyVtuberStudio** |
| D1 | **DEPLOY 四档 Y/N**：`[1] basic_run` → `workspace/student_venv`；`[2] face_puppeteer`；`[3] tha3_models`；`[4] tha4_training` |
| D2 | 修复「已装 [1] 再装 [2]」：`SkipTorchInstall` 仍跑 requirements pip；复制 venv 后用 **`python -m pip`** 与 **`venv --upgrade`** |
| D3 | 面捕运行时：`MOCAP_INPUT_MODE_MEDIAPIPE` 导入缺失导致切换面捕崩溃 |
| D4 | `verify_deploy.ps1` 增加面捕 UI probe；文档 tier 编号统一 |

---

## 当前版本（fork 根目录，2026-05-29）

### 视频源与显示（2026-05-29）

| # | 改动 |
|---|------|
| W1 | **窗口捕获**视频源：OBS 式抓取 DroidCam 预览窗；与摄像头共用下拉；记忆窗口；**加载模型后**自动连接时优先窗口捕获 |
| W2 | **输出动态增强校准**：刷新缩放基准 + 水平归中（不改垂直基准）；开启自动移动缩放时平滑过渡 |
| W3 | THA3 变体下拉仍位于后处理栏；**朝向/输出动态增强校准**已迁至预览行右侧校准列（2026-06-04） |
| W4 | 音频驱动嘴型界面注明「有少量延时」 |
| W5 | 移除调试脚手架（`agent_debug` 等） |
| W6 | **默认启动完整调参窗**（`startup_show_full_controls`）；精简小窗改为可选（3 快捷校准按钮 + 打开完整窗） |
| W7 | 启动时不自动连视频源；**加载模型后**再 `refresh_and_autoload`（窗口捕获优先） |

---

## 当前版本（fork 根目录，2026-05-28 同步）

### 启动与窗口 / Launcher

| # | 改动 |
|---|------|
| 1 | （2026-05-28 及更早）紧凑启动窗：3 按钮 + 提示；**2026-05-29 起默认改为完整调参窗**（见上方 W6） |
| 2 | 完整调参窗 `ControlsFrame` **懒加载**，首次点击「Open Full Controls」才创建 |
| 3 | 紧凑窗 ↔ 完整窗可切换（`show_compact_launcher` / `show_full_controls_window`） |
| 4 | 未创建完整 UI 前用 `ValueState` / `SelectionState` 保证逻辑可运行（headless-safe） |
| 5 | 启动默认打开完整大窗并自适应尺寸（实验版 `load_preview`） |

### 模型加载 / Model

| # | 改动 |
|---|------|
| 6 | 加载模型后**立即**渲染默认中性位预览（无需摄像头） |
| 7 | 无脸部输入时保留上一帧预览，不强制回到 `Nothing yet!` |
| 8 | `Load Last Model` / `Load Other Model`，无效路径警告 |
| 9 | 未加载模型时可锁定交互控件（实验版；camfix 分支已取消锁定以便测摄像头） |

### 输出与显示变换 / Output & transform

| # | 改动 |
|---|------|
| 10 | 角色输出拆到**独立无边框输出窗**，记忆位置与大小 |
| 11 | 输出窗画布可拖动移动 |
| 12 | 人脸跟踪驱动自动平移/缩放（可开关） |
| 13 | 非线性缩放曲线 + 曲线预览区 + 峰位横移 + 当前点状态 |
| 14 | 倾斜驱动显示旋转、反转开关、负上限削弱模型 roll、倾斜补偿 |
| 15 | 镜像作为**最后独立步骤**，不影响倾斜语义 |
| 16 | 可调后处理抗锯齿 |
| 17 | 控件分栏：模型传入 / 输出动态增强 / 后处理 |
| 18 | 竖直滑块、横向三行布局等 UI 排版调整 |

### 持久化 / Persistence

| # | 改动 |
|---|------|
| 19 | 开关、双自动校准周期、背景、镜像、输出窗几何、上次模型路径等写入 `load_preview_ui_state.json` |
| 20 | **滑块记忆**：动态输出/后处理滑块写入 `display_transform_settings`（位移增益、缩放、曲线、抗锯齿等） |
| 21 | 分割条位置记忆 |
| 22 | **张嘴控制**：模式（面捕/声音）、面捕/声音嘴部参数、转换参数、虹膜大小等写入 `mouth_settings` |
| 23 | 再次打开完整控制窗时从磁盘重载嘴部与显示变换滑块状态 |

### 呼吸与嘴部 / Breathing & mouth（`mediapipe_face_pose_converter_00.py`）

| # | 改动 |
|---|------|
| 24 | 呼吸控件与反应式呼吸逻辑 |
| 25 | 嘴部输入：人脸 capture / 音频驱动切换 |
| 26 | 音频设备选择、平滑参数；OBS 风格横向音量条（绿/黄/红分区 + 峰值保持） |
| 27 | 音频状态显示实际设备名（`设备 / Device: ...`） |
| 28 | 呼吸区与嘴部区样式统一；`set_panel_enabled` 修正为启用 `breathing_panel` |
| 29 | 转换参数滑块与虹膜调整变更时自动触发状态保存 |

### 摄像头与视频源（实验版主脚本）

| # | 改动 |
|---|------|
| 30 | 视频来源下拉 + 刷新 + 状态（独立列，避免挤压） |
| 31 | DirectShow 设备名枚举（`pygrabber` / ffmpeg 列表 / WMI 回退） |
| 32 | 多索引探测（0–19）、多后端（DSHOW / MSMF） |
| 33 | DroidCam 项优先 MSMF，避免 DSHOW 回退导致闪退 |
| 34 | 后台线程打开摄像头，减少 UI 卡死 |
| 35 | MJPG/YUY2、分辨率尝试、帧有效性检查、预览 `SetData` |
| 36 | 支持视频文件/图片文件源（多格式 wildcard） |
| 37 | 预览/UI 刷新节流，降低卡顿 |

### 调查结论（不写入主程序逻辑）

| # | 结论 |
|---|------|
| A | **DroidCam 无画面/选源闪退**：隔离测试表明主要为 **DroidCam 客户端/虚拟摄像头配置** 问题，不单是 THA4 UI；摘要见 [docs/camfix/CAMERA_CHANGES_SUMMARY.md](docs/camfix/CAMERA_CHANGES_SUMMARY.md) |
| B | 本机 OpenCV 对 DroidCam 用 `CAP_DSHOW`+索引易异常；MSMF 更安全；**推荐窗口捕获**绕行 |
| C | camfix 历史脚本已归档；当前优先 **窗口捕获** + 本文档第二节 |

---

## 历史快照 `his/2026-05-27/`

该目录保存 **fork 首次打包草稿**（重组前的根目录副本），改动列表与上表「2026-05-28 同步」在打包时基本一致，但未包含此后在 develop 上继续做的摄像头细化与 camfix 调查文档。

详见同目录下旧版 `README.md`、`HANDOVER.md`。

---

## 涉及文件

| 文件 | 说明 |
|------|------|
| `experiments/puppeteer_load_preview/character_model_mediapipe_puppeteer_load_preview.py` | 主 UI |
| `talking-head-anime-4-demo/src/tha4/mocap/mediapipe_face_pose_converter_00.py` | 呼吸/嘴部/音频 |
| `packaged/bai_450k/` | 示例模型包（face 0010 / body 0045） |

---

## 后续归档约定

每次备份将 **`face-puppeteer-ui-enhancements-ai-code/`** 内容移入 **`his/yyyy-MM-dd_HH-mm-ss/`**（本地时间，精确到秒）。develop → fork 手动合并；流程见 [BACKUP.md](BACKUP.md)；可运行 `face-puppeteer-ui-enhancements-ai-code\archive_to_his.ps1`。

旧目录 `his/2026-05-27/` 为仅日期命名的首份快照，之后归档一律带时分秒。
