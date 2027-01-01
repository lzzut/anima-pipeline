# Anima Pipeline · 画笺 ArtDesk

本地二次元多模型出图工作台与 LLM 提示词流水线：集 **可视化 Web 控制台（画笺 ArtDesk）**、**全路线图生图（Img2Img）**、**3D 骨架共享舞台（1–6 人）**、**14 条多模型单/双采工作流（默认 1.5× 二段细化）**、**AI 助手与独立 DeepSeek Harness 插件（`dsh-plugin/`）**，以及 **命令行联网研究 + 美学排序流水线** 于一体。

> **样图声明**：所有展示图片均由本机工作流生成，图片仅供参考，实际出图效果会随底模、种子、提示词与硬件环境变化。本仓库展示的界面截图与全部样图均采用本项目设计的 100% 原创角色与脱敏环境生成，不含第三方商业角色，且已清除工作流与 EXIF 元数据。

[控制台完整说明](docs/ARTDESK.md) · [全部样图与提示词目录](docs/SAMPLES.md) · [功能边界速查](docs/ARTDESK.md#功能边界速查) · [14 条工作流 JSON](assets/workflows/artdesk/) · [DSH 插件 (`dsh-plugin/`)](dsh-plugin/) · [数据与安全边界](docs/SECURITY.md) · [第三方内容与许可](docs/THIRD_PARTY_NOTICES.md)

---

## 1. 开箱体验与控制台界面

安装依赖后在仓库目录运行 `python -m artdesk` 或双击 [ArtDesk.cmd](ArtDesk.cmd)（公开版默认仅监听 `http://127.0.0.1:8766/`）。

- **初次配置向导**：首次在浏览器打开会自动弹出 4 步逐项配置向导（① 本机 ComfyUI 服务地址 → ② 模型目录 → ③ 可选 DeepSeek 写稿 API → ④ 可选 AI 助手与语音输入）。暂不需要的步骤可单步或全部跳过，之后随时点击右上角小齿轮（⚙）即可重新打开。引导状态仅存于浏览器 `localStorage`，API Key 仅留内存、不写入磁盘。
- **双工作区隔离**：默认进入「**我的工作流**」，直接读取本机 ComfyUI 已保存画布或导入 ≤ 5 MB 的 JSON，纯手填原提示词、默认不套模板，避免与自定义底模写法冲突；切换到「**画笺工作流**」即可启用离线点选词库、14 条路线自动编译、二段细化、3D 骨架与 AI 助手。两个工作区均原生支持**图生图**（选用当前成图或上传本机 PNG/JPEG/WebP、实时调节重绘幅度与按底图比例设画幅）。详见 [工作流与独立工具](docs/ARTDESK.md#工作流与独立工具)。

![画笺 ArtDesk 初次打开的 4 步逐项配置向导（图片仅供参考）](docs/samples/ui_setup_wizard.png)

![画笺工作流主界面：路线选择、高清 1.5 倍二段细化、画风标签与实时双段提示词预览（图片仅供参考）](docs/samples/ui_workspace.png)

---

## 2. 3D 骨架共享舞台与多角色构图

在「画笺工作流」中，3D 骨架现通过 **3 类多路线适配器覆盖 10 条内置路线**：`MOSS 姿态 LoRA` 覆盖全部 5 条 MOSS 双采（`moss_anima29` / `moss_anima38` / `moss-gem` / `moss-krea` / `moss_anima_base`）、`SDXL OpenPose ControlNet` 覆盖 `nova_xl` / `animagine_xl`、`Anima LLLite 姿态补丁` 覆盖 `api` / `anima_flow` / `anima29_krea`；其中 **2–6 人共享舞台与区域身份蒙版锁定用于 `moss_anima29`**。点击顶栏「3D 骨架」即可在网页内直接拖拽关节与多人站位，支持 **1–2 人离线点选词库**、**3–6 人网页/API 群像（`ensemble-v1`）**，并可导入/导出画笺 JSON（`artdesk-pose-v1`）、单帧 OpenPose（COCO 18 / BODY_25）关键点，以及**一键导出 OpenPose-18 PNG** 或绑定到「**我的工作流**」的任意 `LoadImage` 槽位。

![画笺 3D 骨架共享舞台界面：三人偶自由站位、互动快捷动作、缩放与前后层级控制（图片仅供参考）](docs/samples/ui_skeleton_stage.png)

以下四组对照图均为**网页 3D 骨架输入（左）→ 本机 `MOSS SFT → Anima 2.9B` 1.5× 二段细化原图（右）**，全部采用 100% 原创角色，图片仅供参考：

### 单人示例（原创角色 · 左手挥手）

![网页 3D 骨架（左手挥手）与原创角色海音在海边石栏步道的全身成图对照（图片仅供参考）](artdesk/web/pose-wave.png)

完整全身构图，未裁切：原创角色海音正面微笑，右手自然垂下、左手抬至脸侧挥手，双脚稳落海边石板地面。参数：`moss_anima29` 1.5× 细化（首段 `768×1024` → 二段 `1152×1536`）、种子 `920001`、画风标签 #2。

### 双人互动示例（原创角色 · 击掌）

![网页 3D 骨架（双人击掌）与原创角色林栖、白汐在阳光温室中的全身成图对照（图片仅供参考）](artdesk/web/pose-duo.png)

完整全身构图，未裁切：林栖与白汐立于同一水平地面，身高比例、接地线与掌心紧贴击掌接触对齐输入骨架。参数：`moss_anima29` + 区域蒙版 + 1.5× 细化（`1152×896` → `1728×1344`，降噪 `0.26`）、种子 `881001`（[查看全尺寸单图](docs/samples/oc_duo_highfive.jpg)）。

### 双人身高差互动示例（原创兄妹 · 轻抚头顶）

![网页 3D 骨架（双人摸头）与原创兄妹周屿、周岁在薰衣草庭院的全身成图对照（图片仅供参考）](artdesk/web/pose-pat.png)

完整全身构图，未裁切：较高人偶 A 与较矮人偶 B（比例 `0.90 / 0.81`）按同一水平地面脚底对齐，轻抚头顶动作、身高差与视线落点自然衔接。参数：`moss_anima29` + 区域蒙版 + 1.5× 细化（`1152×896` → `1728×1344`，降噪 `0.26`）、种子 `882001`（[查看全尺寸单图](docs/samples/oc_duo_headpat.jpg)）。

### 三人共享舞台示例（原创角色 · 交谈 + 指星）

![网页 3D 骨架（三人交谈与指星）与原创角色穗音、青岚、澄川在星空天文台露台的全身成图对照（图片仅供参考）](artdesk/web/pose-group.png)

完整全身构图，未裁切：左侧与中央面对面交谈，右侧抬头抬手指向星空；三人脚底同落石砖地面，各自身份与服装由骨架区域蒙版分别锁定。参数：`moss_anima29` + `ensemble-v1` + 1.5× 细化（`1152×896` → `1728×1344`，降噪 `0.26`）、种子 `880201`（[查看全尺寸单图](docs/samples/oc_trio_observatory.jpg)）。

### 共享舞台核心机制与边界

1. **编号绑定身份，而非左右位置**：A–F 绑定对应人物名称与外观，可跨中线自由移动、缩放与调整「置前 / 置后」覆盖次序；遮挡时点击编号即可选中对应人偶。
2. **快捷互动与精调**：选定发起人与互动对象后，可一键应用「交谈 / 对视 / 牵手 / 击掌 / 摸头 / 指星 / 换位」，再微调单关节深度与角度；点「应用骨架」生效，变更设定后需重新写稿。
3. **两段协同 + 自适应区域蒙版**：MOSS 首段利用 [MOSS 姿态权重](https://huggingface.co/thedeoxen/MOSS-Image-pose-control-lora) 与完整场景描述构建站位、接地与光影；Anima 第二段按每位角色实际骨架生成柔边蒙版（含头冠/手部区域保留、按头径自适应羽化半径与前景优先遮挡扣除），将各角色英文条件约束至自身区域，同时保留全局光影与画风标签。
4. **出图边界**：骨架属于扩散引导而非三维硬约束；手指接触、密集遮挡及 4 人以上小脸仍受 seed 与模型能力限制。多人模式禁用单人物 LoRA 与画风 LoRA（可叠加第二段画风标签）。

| 写稿入口 | 适用人数 | 操作 | 出图风险 |
|---|---|---|---|
| 点选词库 | 1–2 人 | 直接点人物、场景、动作与氛围；启用骨架后由舞台互动替代预设双人互动词 | 固定拼接可能与复杂姿势冲突，出现背景简化、串脸或手部偏差 |
| 网页写稿 | 1–6 人 | 先定编号与姿态、应用骨架，再复制框架交给网页模型并粘回分段 JSON | 网页模型可能漏人、混淆归属或写错接触关系，改姿态后须重写 |
| API 写稿 | 1–6 人 | 同样先固定编号与姿态，显式点击后调用已配置的 DeepSeek 官方接口 | 可能计费；结构校验通过不等于画面、光影或手指必然无瑕疵 |

---

## 3. 14 条多模型路线、图生图、1.5× 二段细化与画质控制

控制台内置 **4 条单采**（Anima 2.9B 原生、Anima Flow、Nova XL、Animagine XL）与 **10 条双采**（涵盖 `MOSS SFT`、`Anima 2.9B / 3.8B / Gem`、`Krea 2 Anime Turbo` 组合），围绕纯画质与提示词可靠性内置多项机制：

- **全路线图生图（Img2Img）与双采防漂移校准**：任意内置单采/双采路线均可通过顶栏「图生图」或成图下方「以此图图生图」载入底图（自动将首段空潜空间替换为 `LoadImage → ImageScale → VAEEncode`），支持 `重绘幅度 0.10–0.98` 滑杆及快捷档位（`轻度微调 0.35` / `均衡重绘 0.58` / `大幅重绘 0.78`）、`居中裁切 / 拉伸适配`、`按底图比例设画幅`，以及双采二段低降噪自动封顶防漂移，可与 3D 骨架、1.5× 二段细化与「换种子再出一张」无缝叠加。

- **全 10 组双采协作规则**：首段负责构图、站位、光照与角色辨识，二段按目标底模（Anima / Gem / Krea）的语言与风格特长精修五官、材质与层次，减少两段互相覆盖。
- **全 10 条双采自适应 1.5× 二段细化**：单人默认 `768×1024 → 1152×1536`，多人默认 `1152×896 → 1728×1344`（可选 1.25× 均衡或原尺寸）。`artdesk/core/group_detail.py` 为全部 10 条双采按人数与倍率配置校准降噪表（保留已验证的 `MOSS → 2.9B` 单人 `0.28 / 0.32`、多人 `0.26 / 0.30`），并在复刻记录中写明实际 `detail_denoise`。
- **防串色、防冲突与室内窗光自适应**：多角色构图拦截共享标签中的发色/瞳色/彩色服饰泄露（不误伤天空、枫叶等环境色）；校验景别与视角矛盾（如特写要求露出鞋履）；室内场景自动将室外光照映射为窗边定向光，避免强硬户外日光词破坏室内空间；按阶段与人数自动适配负向词（MOSS 反写实、人数防多余人物、引号内可见文字自动保护）。

---

## 4. 时段、天气与室内外光影实图（100% 原创角色）

以下 6 场景展示双采工作流（含 `moss_anima29` 1.5×、`moss-gem` 1.5× 与双人室内窗光区域蒙版）在清晨、黄昏、雨夜、秋日、月夜书屋与雪夜下的光影、材质与层次表现，图片仅供参考：

![时段、天气与室内外窗光 6 场景原创角色实图拼图（图片仅供参考）](docs/samples/time_weather.jpg)

| 场景 | 原创角色 | 路线与参数 | 原尺寸单图 |
|---|---|---|---|
| 晨光花庭 · 丁达尔光束 | 若叶 | `moss_anima29` 1.5× (`1152×1536`) · Seed `920111` · 画风 #2 | [oc_01_morning_garden.jpg](docs/samples/oc_01_morning_garden.jpg) |
| 晚霞天文台 · 暮光室内 | 沈晴 | `moss-gem` 1.5× (`1152×1536`) · Seed `910201` | [oc_02_sunset_dome.jpg](docs/samples/oc_02_sunset_dome.jpg) |
| 雨夜灯街 · 积水倒影 | 夜雨 | `moss_anima29` 1.5× (`1152×1536`) · Seed `920113` · 画风 #2 | [oc_03_rain_neon.jpg](docs/samples/oc_03_rain_neon.jpg) |
| 秋日枫阶 · 暖色逆光 | 枫羽 | `moss_anima29` 1.5× (`1152×1536`) · Seed `920114` · 画风 #2 | [oc_04_autumn_maple.jpg](docs/samples/oc_04_autumn_maple.jpg) |
| 月光书屋 · 室内窗光双人 | 林栖 × 白汐 | `moss_anima29` 1.5× (`1728×1344`) · 区域蒙版 · Seed `910202` | [oc_05_moonlit_library.jpg](docs/samples/oc_05_moonlit_library.jpg) |
| 雪夜暖灯廊道 · 冷暖对比 | 霜雪 | `moss_anima29` 1.5× (`1152×1536`) · Seed `920116` · 画风 #2 | [oc_06_snow_lantern.jpg](docs/samples/oc_06_snow_lantern.jpg) |

---

## 5. 画风标签对比与镜头视角控制

![画风标签同 Seed 开关对比与低角度仰拍、高角度俯拍实图（图片仅供参考）](docs/samples/look_and_camera.jpg)

- **上排（同 Seed 画风标签对照）**：单采 `Anima 2.9B`（`route="api"`，Seed `920201`，`768×1024`，原创角色星弥）。左侧关闭画风标签呈现偏赛璐璐动画质感，右侧仅开启画风标签 #2 即切换为厚涂暖光质感，角色与构图基干保持稳定。画风标签仅作用于支持的 Anima 阶段，与画风 LoRA 互斥。
- **下排（镜头视角控制）**：`moss_anima29` 1.5× (`1152×1536`，画风 #2) 分别执行 **低角度仰拍**（晴岚海岸悬崖，Seed `920211`）与 **高角度俯拍**（澄夏喷泉庭院，Seed `920212`），透视纵深与人物动作各司其职。

---

## 6. 同提示词多 Seed 抽卡与本机美学排序

![樱花海边铁道口同提示词 4 连 Seed 抽卡与本机美学评分优选（图片仅供参考）](docs/samples/multi_seed.jpg)

保持完全相同的正负提示词、路线（`moss_anima29` 1.5× `1152×1536`，画风 #2）与采样设置，仅连续变更 4 个 seed（`930101`–`930104`），再由本机离线加载的 [`kawaimasa/kawai-aesthetic-scorer-convnextv2`](https://huggingface.co/kawaimasa/kawai-aesthetic-scorer-convnextv2) 按等级期望分自动打分（`1.15` / **`1.80` 优选推荐** / `1.01` / `1.22`），金框标出得分最高的 Seed `930102`。美学分反映当前批次审美模型偏好，不替代人工核查人物与手部细节。

全部 18 组样图的脱敏正负提示词、路线与种子参数见 **[`docs/SAMPLES.md`](docs/SAMPLES.md)** 与 **[`docs/sample_prompts.json`](docs/sample_prompts.json)**。

---

## 7. 独立工具与本机工作流管理

- **我的工作流**：读取本机 ComfyUI 已保存画布或导入自定义 JSON（≤ 5 MB），支持自定义模板占位符 `{{prompt}}`、采样器种子策略（随机/固定/沿用）与「换种子再出一张」；支持**实时比例画幅调整**（自动识别 `Empty*LatentImage`、`ImageScale → VAEEncode`、`PrimitiveInt` 宽高节点与 `RSMultiCharacterSampler`，`GetImageSize` 自动画幅工作流给出明确提示），支持**图生图底图直传与重绘幅度调节**（自动预选 `VAEEncode` 上游 `LoadImage` 槽位，支持一键选用「当前成图」或上传本机 PNG/JPEG/WebP、调节 `denoise` 并自动导出图生图/控制 ZIP 包），以及 **`LoadImage` 3D 骨架槽位绑定**（一键注入渲染后的 OpenPose-18 骨架图或导出含控制图的骨架 ZIP 包）。
- **随附图生图画布工作流模板（`assets/workflows/img2img/`）**：内置 3 份脱敏 ComfyUI 画布格式图生图工作流（`anima29_img2img.json`、`anima_flow_img2img.json`、`animagine_xl_img2img.json`），可直接放入 ComfyUI 工作流目录或经「我的工作流 → 导入 JSON」开箱即用，无需额外下载图生图专用权重。
- **开源工作流致谢与源链接（非强制访问）**：画笺内置的 14 条编译路线与 3 份图生图模板均已在本地适配为开箱即用，无需跳转外站即可直接使用；控制台「网络检索」「我的工作流」「画笺工作流」及「工作流详情」内均已附上对应上游源工作流与作者主页链接供感兴趣的用户查阅（含 [Comfy-Org/workflow_templates](https://github.com/Comfy-Org/workflow_templates)、[Comfy-Org/MOSS-Image](https://huggingface.co/Comfy-Org/MOSS-Image)、[circlestone-labs/Anima](https://huggingface.co/circlestone-labs/Anima)、[Gazingstars123/Anima-2.9B](https://huggingface.co/Gazingstars123/Anima-2.9B)、[KeithZ117/Comfyui-anima-sampler](https://github.com/KeithZ117/Comfyui-anima-sampler)、[GumGum10/comfyui-anima-3-8B](https://github.com/GumGum10/comfyui-anima-3-8B)、[shin131002/ComfyUI-Anima-Remap](https://github.com/shin131002/ComfyUI-Anima-Remap)、[Comfy-Org/Krea-2](https://huggingface.co/Comfy-Org/Krea-2)、[cagliostrolab/animagine-xl-4.0](https://huggingface.co/cagliostrolab/animagine-xl-4.0)）。
- **图片超分**：调用 ComfyUI 原生分块放大节点，支持当前成图或本机 PNG/JPEG/WebP（上限 315 万像素、单边 ≤ 4096），优先排序动漫专用 2×/4× 权重，另存不覆盖原图。
- **本机图库**：索引已配置 ComfyUI 输出（向下两层）与工作台成图，支持目录筛选、排序、快捷键看图、悬停/大图一键**复制图片**到本机剪贴板（`Ctrl+C`）、**单张/批量删除**（二次确认后永久删除原图与缩略图缓存，不经外部服务）；缩略图缓存在本机 `output/artdesk/gallery-cache`（约 768 MiB 自动回收），不向外发图。
- **拖入模型库与 Anima LoRA 迁移**：支持 SafeTensors 张量头自动分类与 GGUF 导入（单文件 ≤ 64 GiB，不覆盖同名文件）；配合 [ComfyUI-Anima-Remap](https://github.com/shin131002/ComfyUI-Anima-Remap) 支持 Anima 28→40、28→52、40→52 单人人物 LoRA 跨层临时迁移。
- **运行诊断与网络检索（下载中心）**：按路线列出缺件与来源，区分目录扫描、站点可达与实际成图；实时在工作台内联回传 ComfyUI 报错与日志（无需切换黑框）。**网络检索**支持连接镜像（`hf-mirror.com` / `civitai.red`）或官方原站（`huggingface.co` / `civitai.com` / `api.github.com`），按类型（LoRA、扩散模型、整合模型、文本编码器、VAE、ControlNet、模型补丁、超分模型、视觉编码器、自定义节点、开源工作流）进行**模糊搜索 / 精确搜索**（例如文本编码器搜“千问”返回多版本并提示补充详细版本号精确锁定；LoRA 搜角色名可搭配完整适配底模或完整模型名精确锁定），仅直接下载安全的 SafeTensors / GGUF 文件。工作流检出缺失节点或权重时会自动触发网络检索并展示待补齐队列条；检索开源工作流未命中时，可调用已连接 AI 或复制一句话提示词到网页 AI 辅助搭建基础工作流（**醒目提醒：AI 搭建的工作流质量无法保障，可能能运行但出图质量未必理想**）。

---

## 8. AI 助手与独立 DeepSeek Harness 插件（`dsh-plugin/`）

顶栏「**AI 助手**」提供三种通道，共用同一套白名单 `v: 1` 动作与节点指令协议（不执行任意代码或系统命令）：

- **免密钥网页指令（立即试用）**：切到「画笺工作流」→ MOSS SFT → Anima 2.9B 普通场景 → 顶栏「AI 助手 → 网页指令 → 填入指令 → 应用指令」，无需 API Key 即可在骨架画布预览「A 摸 B 的头」，不会自动出图。
- **内置 DeepSeek Harness 对话直出与 AI 实时自定义拓展（安装工作台自带，非独立插件）**：连接 Harness 或开启 API 对话后，即可在底栏直接对话出图、精细调图，或通过 **`/customize` 实时为工作台新增/修改拓展功能模块**：
  - **斜杠命令防误触**：`/draw`（`/artdesk`）显式进入出图模块、`/customize`（`/build`、`/ext`）新增或修改工作台拓展模块、`/rollback`（`/回滚`）零额度回滚拓展版本（支持 `/rollback <版本号>` 与 `/rollback list`）、`/search` 纯检索问答、`/framework` 切换提示词框架、`/status` 免额查状态；未输入斜杠时自动按语义分流。
  - **自动备份与任意版本回滚**：每次通过 AI 新增、修改或手动管理（启停、移动槽位、删除）拓展模块前，服务端都会在 `output/artdesk/customizations/history/` 落盘不可变快照（永久保留 `v0 初始纯净工作台` 基线）。聊天气泡内附带 **`[↩ 立即回滚到 vX]`** 按钮，顶栏「**拓展 → 备份与回滚**」提供完整时间线与一键回滚上一版；故障模块自动隔离并提供卡片内一键回滚/暂停按钮。
  - **四槽位排版规范（防乱塞）**：所有自定义模块必须挂载于受控规范槽位——`ext_shelf`（**默认**：左栏操作区上方折叠区，用户未额外说明位置时代码强制归入此槽位）、`prompt_assist`（提示词下方）、`canvas_foot`（画布下方）、`quick_modal`（顶栏「拓展」收纳弹窗内）；同槽位多模块自动手风琴折叠、主体限高 `280px` 滚动，并强制执行 HTML 白名单消毒、CSS 作用域锁定与 JS 全局对象隔离。
  - 提示词框架默认走画笺内置框架，也可切换为「联网检索」或「自定义框架」。同样支持 API 对话、一键附图修改及基于 [Handy](https://handy.computer/) + [Handy Voice](https://github.com/lzzut/handy-voice) + Node.js 22+ 的本机离线中文语音输入。12 个可复制场景模板见 [AI 助手使用说明](docs/ARTDESK.md#ai-助手对话调节点改动作)。
- **可选 DSH 外部桥接包（[`dsh-plugin/`](dsh-plugin/)）**：除工作台内置能力外，仓库同时附带可装入 DeepSeek Harness 客户端侧的 Cordis 插件包 `dsh-plugin-artdesk`（`>= 0.2.0-rc.1`），向客户端智能体注册三个工具：
  - `artdesk_status`：通过 `GET /api/options` 与 `POST /api/link`（`{ op: "state" }`）读取当前版本、可用路线、骨架站位与节点状态。
  - `artdesk_send_plan`：校验 `plan.v === 1` 与序列化体积 ≤ 50,000 字节并阻断疑似密钥字段后，向已开启指令桥的画笺标签页投递计划，严格遵守工作台自身的 `allowQueue` 出图许可开关。
  - `artdesk_draw`：高层直出工具，支持 `framework`（`artdesk` / `search` / `custom`），仅在用户显式 `/draw` / `/artdesk` 或明确要求出图时触发，不干扰普通搜索问答。
  - **严格仅回环**：仅允许 `127.0.0.1` / `localhost`，拒绝重定向与非回环目标。支持直接从 GitHub 安装（`dsh plugin --profile web add "github:lzzut/anima-pipeline#path:/dsh-plugin"`），配置与用法见 [`dsh-plugin/README.md`](dsh-plugin/README.md)。

---

## 9. 命令行工作流（自选 / 自动 / 多模型场景入口）

除可视化画笺控制台外，本仓库完整保留可脚本化的命令行出图流水线：自动模式先用配置的文本模型联网研究人物，再将事实、换装、动作、镜头、背景与光照逐层协调为可执行提示词，提交本地 ComfyUI 并按本机美学模型排序选图。命令行自动流程默认 `1girl, solo`。

### 提示词生成链：先拆职责，再协调画面

```mermaid
flowchart TD
  A[手动输入 或 自动选角与门控] --> B[真实联网研究与来源正文]
  B --> C[人物事实卡与逐条语义核对]
  C --> D[服装设计]
  D --> E[场景与动作设计]
  E --> F[构图协调：动作和镜头各司其职]
  F --> G[结构化写作：可见身份与画面状态]
  G --> H[环境与光照设计]
  H --> I[动作 表情 镜头最终文字协调]
  I --> J[本地契约检查及条件式语义审查]
  J --> K{是否通过}
  K -->|需修正且未达上限| L[仅修问题字段及必要依赖并复核]
  L --> J
  K -->|通过| M[编译并冻结实际正负提示词]
  M --> N[本地 ComfyUI 单张 或 同提示词多 seed]
  N --> O[本地美学排序与图片画廊]
```

详细调用顺序、修正边界（人物事实最多 2 轮、画面修正最多 3 轮、单次任务预算恢复）与微调地图见 [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)。

### 两条 CLI 工作流与 14 路线场景入口

| 线路 | 文件与节点 | 默认采样设置 |
|---|---|---|
| `api` | [`assets/workflows/workflow_api.json`](assets/workflows/workflow_api.json)，`KSampler` + `ModelSamplingAuraFlow` | 50 步，4 组采样器组合可选或随机：`euler+sgm_uniform` / `res_multistep+linear_quadratic` / `er_sde+beta57` / `uni_pc+ddim_uniform` |
| `anima_flow` | [`assets/workflows/workflow_anima_flow.json`](assets/workflows/workflow_anima_flow.json)，`AnimaFlowCorrectiveSampler` | 50 步，`cfg_mode=const`、`flow_solver=flow_euler`、`flow_schedule=flow_diffusers_linear_shift`、`flow_shift=3.0` |
| `--studio` | [`assets/workflows/artdesk/`](assets/workflows/artdesk/) 14 条路线 | 4 单采 + 10 双采，按底模分段写作并支持旧稿回放，见 [`docs/SCENE_STUDIO.md`](docs/SCENE_STUDIO.md) |

启用画风标签时默认 CFG 为 **3.7**，不启用时从 **3.5–5.0** 随机取值；命令行默认尺寸 **1024 × 1536**，支持原生 bf16 与 int8 权重。人物选材上限为 **2026-07（含 7 月）**（按角色首次公开登场日期），规则见 [`anima_pipeline/characters/anima_source_policy.py`](anima_pipeline/characters/anima_source_policy.py) 与 [`anima_pipeline/characters/character_gate.py`](anima_pipeline/characters/character_gate.py)。

### 安装与本地配置

建议 Python 3.10+ 与可运行对应工作流的本地 ComfyUI（本仓库不捆绑模型权重）：

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Anima 2.9B 常规权重放置位置（文件名不同时请同步调整 `anima_pipeline/config.py`）：

| 文件 | 常规目录 |
|---|---|
| `Anima-2.9B-preview-v1.safetensors` | `ComfyUI/models/diffusion_models/` |
| `Anima-2.9B-preview-v1_int8_convrot.safetensors` | `ComfyUI/models/diffusion_models/` |
| `qwen_3_06b_base.safetensors` | `ComfyUI/models/text_encoders/` |
| `Anime_2.9B_vae(qwen_vae1).safetensors` | `ComfyUI/models/vae/` |

PowerShell 会话环境变量示例（也可将 `.env.example` 复制为 `.env`，内置 `.env` 读取器仅加载 `DEEPSEEK_API_KEY`）：

```powershell
$env:DEEPSEEK_API_KEY = '填写你自己的密钥'
$env:DEEPSEEK_BASE_URL = 'https://api.deepseek.com'
$env:DEEPSEEK_MODEL = 'deepseek-flash'
$env:COMFY_URL = 'http://127.0.0.1:8188'
```

**常用启动命令**：

```powershell
# 启动可视化画笺控制台（默认 http://127.0.0.1:8766/）
python -m artdesk

# 多模型 14 路线场景入口预览
python -m anima_pipeline studio --choose --dry-run

# 自选命令行入口（详见 docs/CUSTOM_ENTRY.md）
python -m anima_pipeline custom --list
python -m anima_pipeline custom --dry-run
python -m anima_pipeline custom

# 自动本地出图入口（单次本地任务，无平台发布）
python -m anima_pipeline auto --dry-run
python -m anima_pipeline auto --workflow moss_anima38 --dry-run
python -m anima_pipeline auto --workflow api --count 1 --theme 和服
python -m anima_pipeline auto --workflow anima_flow --count 5 --route deepseek
```

**启用本机美学排序**（需按 CPU/CUDA 环境先安装 PyTorch）：

```powershell
# 先在 requirements.txt 中取消 torch / transformers 注释，或直接安装：
python -m pip install "torch>=2.2" "transformers>=4.46,<5"
python -c "from transformers import pipeline; pipeline('image-classification', model='kawaimasa/kawai-aesthetic-scorer-convnextv2')"
```

评分器按 **SS=5、S=4、A=3、B=2、C=1** 计算加权期望分；运行时启用离线模式，需提前在新进程中完成下载验证。完整参数菜单与社区人物 LoRA 可选查询（默认关闭）分别见 [`docs/CUSTOM_ENTRY.md`](docs/CUSTOM_ENTRY.md) 与 [`docs/SCENE_STUDIO.md`](docs/SCENE_STUDIO.md#社区人物-lora)。

### 代码目录与微调地图

```text
anima-pipeline/
├── ArtDesk.cmd                   # Windows 一键启动画笺控制台
├── anima_pipeline/               # 命令行流水线（custom / studio / auto / artdesk）
│   ├── config.py                 # 模型、画风、采样、预算与提示词链配置
│   ├── paths.py                  # 统一资源路径定位
│   ├── cli/                      # 自选菜单、场景入口与自动选角
│   ├── characters/               # 人物卡、事实核验、来源与选材门控
│   ├── prompting/                # 设计、写作、审查、修正与提示词编译
│   ├── research/                 # 联网搜索、抓页与标签查询
│   └── rendering/                # ComfyUI、美学评分与图片画廊
├── artdesk/                      # 画笺可视化控制台（python -m artdesk）
│   ├── server.py / harness.py / bridge.py
│   ├── core/                     # 编译引擎、词库、二段细化、AI 拓展与导出
│   ├── pose/                     # 3D 骨架、多路线适配器、区域蒙版与群像
│   ├── media/                    # 运行时、我的工作流、图生图、图库、超分、导入与下载
│   ├── ai/                       # API 对话、DSH 会话与语音转写
│   ├── data/                     # 词库与社区纯文本索引
│   └── web/                      # 前端页面、样式、脚本与 4 张骨架展示图
├── assets/                       # 静态资源集中目录
│   ├── data/danbooru_tags.csv    # 静态标签库
│   └── workflows/                # CLI 双工作流、artdesk/ 14 份 API JSON 及 img2img/ 3 份画布模板
├── docs/                         # 使用文档、安全与许可说明、100% OC 样图
├── dsh-plugin/                   # 独立 Cleanroom DeepSeek Harness 本地回环插件
├── .env.example
└── requirements.txt              # 核心依赖（底部含可选美学评分依赖说明）
```

| 想调整的内容 | 优先阅读／修改 |
|---|---|
| 模型、采样组合、画风池、CFG、预算与场景池 | [`anima_pipeline/config.py`](anima_pipeline/config.py) |
| 画笺路由、3D 骨架、区域蒙版与二段细化降噪表 | [`artdesk/core/engine.py`](artdesk/core/engine.py)、[`artdesk/pose/skeleton.py`](artdesk/pose/skeleton.py)、[`artdesk/pose/regions.py`](artdesk/pose/regions.py)、[`artdesk/core/group_detail.py`](artdesk/core/group_detail.py) |
| 双采协作规则、景别/属性校验与提示词编译 | [`anima_pipeline/prompting/scene_formats.py`](anima_pipeline/prompting/scene_formats.py)、[`anima_pipeline/prompting/anima_prompt_pipeline.py`](anima_pipeline/prompting/anima_prompt_pipeline.py) |
| 自选菜单与自动选角入口 | [`anima_pipeline/cli/custom_entry.py`](anima_pipeline/cli/custom_entry.py)、[`anima_pipeline/cli/pipeline_character.py`](anima_pipeline/cli/pipeline_character.py) |
| 人物事实核验、来源优先级与门控 | [`anima_pipeline/characters/anima_character_card.py`](anima_pipeline/characters/anima_character_card.py)、[`anima_pipeline/characters/anima_source_policy.py`](anima_pipeline/characters/anima_source_policy.py) |
| 实际采样图、候选生成与本机美学排序 | [`anima_pipeline/rendering/comfy_runner.py`](anima_pipeline/rendering/comfy_runner.py) |
| DSH 本地回环插件 | [`dsh-plugin/lib/index.js`](dsh-plugin/lib/index.js) |

---

## 10. 安全、隐私与许可边界

- **仅本地出图与回环监听**：公开版不包含任何平台发布代码、社交账号登录工具、排期或操作系统计划任务。控制台与 `dsh-plugin/` 均仅开放本机回环（`127.0.0.1` / `localhost`），请勿将无认证端口暴露至公网。
- **凭据不落盘**：DeepSeek / 可选对话 API Key 仅读取环境变量或保存在浏览器页面内存，不写入设置文件或任务元数据；不提取浏览器 Cookie。
- **净室与原创样图**：本仓库全部展示图片（`artdesk/web/pose-*.png`、`docs/samples/*`）均为 100% 原创角色生成图或脱敏界面截图，不含商业 IP 样本，已剥离工作流与 EXIF 元数据。运行后产生的 `output/` 默认被 `.gitignore` 忽略，分享前请自行核查内嵌元数据与本地路径。
- 详细数据流与第三方模型许可边界请分别查阅 [`docs/SECURITY.md`](docs/SECURITY.md) 与 [`docs/THIRD_PARTY_NOTICES.md`](docs/THIRD_PARTY_NOTICES.md)。
