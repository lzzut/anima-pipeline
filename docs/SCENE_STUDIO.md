# SceneStudio 场景出图指南

在项目根目录运行 `python custom_entry.py --studio ...`；不传 `--studio` 仍进入原自选入口。SceneStudio 只使用当前简报、已登记的 LoRA 目录和（若提供）已批准人物卡，不会自动联网补全角色事实，也不会自动下载模型或 LoRA。每次绘图只出一张成图，双采另存底图；出错时不自动切换模型，也不重提已提交的绘图任务。

> 先选路线和画风，再给 DeepSeek 写作。想看模型实际收到的要求，先在命令末尾加 `--dry-run`。相同草稿换种子用 `--draft`；切换底模时重新写作。
>
> **人物 LoRA 要同时有登记和本机权重。** 默认查 `COMFY_DIR/models/loras` 以及登记目录下可选的 `roots.json`（字符串路径数组）。也可重复传 `--lora-root` 指定替代目录。没有找到兼容人物文件就不显示对应 XL；若没有配置任何根目录，画风只展示预设，提交前再查 ComfyUI。登记与私有权重自行配置，不随仓库提供。

## 1. 入口与常用参数

- `--help` 查看全部参数。`--list-routes` 列出当前 `--character`（及 `--style-branch`）可用路线；未给 `--character` 时只列无需人物 LoRA 的路线。`--list-loras` 列出人物/画风 LoRA 登记项；实际 LoRA 是否可用，在出图预检时由 ComfyUI 校验。
- `--choose` 是交互入口：先打印路线表，再输入路线或别名（默认 `moss-gem`）；XL 匹配到多个人物时询问人物 LoRA，随后询问画风 ID（直接回车表示 `none`）；缺少简报时询问场景、服装、动作与光线。其余参数仍可同时使用。
- `--brief`、`--brief-file`、`--draft` 三选一；简报文件和草稿按 UTF-8（兼容 BOM）读取。`--route` 默认 `moss-gem`，ID 和别名均不区分大小写。
- 默认画幅 `768×1024`，XL 路线默认 `896×1152`；`--width/--height` 须在 64–16384 之间且为 16 的倍数。`--seed` 默认 0，为非负 64 位整数；双阶段第二段使用 `seed+1`，所以 `seed+1` 也须合法。`--denoise` 范围 `(0,1]`，默认 0.38（`anima29_krea` 0.35、`krea_moss` 0.32），只允许用于双阶段第二段（第一段固定 1.0）。
- `--mode` 可选 `portrait`、`complex`、`camera`、`auto`（默认 `auto`）。`auto` 采用路线默认模式：`moss_base` 和 F 线为 `complex`，G 线为 `camera`。`camera` 模式及 `--azimuth/--elevation` 仅 G 线可用；G 线只接受 `auto` 或 `camera`；方位角默认 45（范围 -180–180），俯仰角默认 15（范围 -90–90）。
- `--model` 覆盖文本写作模型；未指定时依次使用 `SCENE_DEEPSEEK_MODEL` 和项目 `DEEPSEEK_MODEL`。`--out` 改输出父目录，默认 `output/scene_studio/`。`--url` 默认取项目 ComfyUI 配置（可由 `SCENE_COMFY_URL` 覆盖），只接受本机回环 http/https 地址（`localhost` 或 `127.0.0.1`，不带用户信息、路径、查询或片段）。

```powershell
# 查看入口、路线与 LoRA 登记
python custom_entry.py --studio --help
python custom_entry.py --studio --list-routes
python custom_entry.py --studio --character 角色名 --list-routes
python custom_entry.py --studio --list-loras

# 交互填写
python custom_entry.py --studio --choose --brief "傍晚的书店，一位成年女性在画面右边低头翻书，靛蓝羽织配米白长裙。左侧橱窗照亮书页，投影向右，全身入画。"

# 只看写作指令（不调文本、不连 ComfyUI、不写文件）
python custom_entry.py --studio --route krea-gem --brief "填写场景简报" --dry-run

# 调一次文本并编译，不出图
python custom_entry.py --studio --route moss-gem --brief-file brief.txt --text-only

# 回放草稿：离线预览 / 本机出图
python custom_entry.py --studio --route gem --draft draft.json --dry-run
python custom_entry.py --studio --route gem --draft draft.json --seed 12345678

# 画风专线与 XL 人物路线
python custom_entry.py --studio --route B --style watercolor --brief "填写场景简报" --seed 7
python custom_entry.py --studio --route E --style gouache --brief "填写场景简报" --seed 7
python custom_entry.py --studio --route nova_xl --character 角色名 --character-lora 角色ID --style 画风ID --brief "填写场景简报"

# G 线相机实验；可选修订、评分与另存父目录
python custom_entry.py --studio --route G --brief "填写场景简报" --azimuth 45 --elevation 15
python custom_entry.py --studio --route moss-gem --brief "填写场景简报" --repairs 2 --score --out output/scene_studio_alt

# 复用已批准人物卡
python custom_entry.py --studio --route moss-gem --brief "填写场景简报" --fact-card approved-card.json --character 角色名
```

## 2. 26 条路线与 A–G 别名

| 类别 | 路线 ID | 阶段 ID | 标题与说明 | 别名 |
|---|---|---|---|---|
| Anima 单阶段 | `api` | `anima29` | Anima 2.9B · 原生 KSampler | `anima29` |
| Anima 单阶段 | `anima_flow` | `flow` | Anima 2.9B · Flow（仅单阶段） | `flow` |
| Anima 单阶段 | `anima_base` | `base` | Anima Base 1.0 | `base` |
| Anima 单阶段 | `anima38` | `anima38` | Anima 3.8B v1.1 | `anima_38` |
| Anima 单阶段 | `gem` | `gem` | Anima-Gem 3.8B | `anima38_gem`、`A` |
| Anima 单阶段 | `anima_camera` | `base` | Anima Base · RS 相机（默认 `mode=camera`） | `G` |
| Krea 单阶段 | `krea` | `krea` | Krea 2 Anime Turbo | `krea_anime_turbo` |
| Krea 单阶段 | `krea_turbo` | `turbo` | Krea 2 Turbo | 无 |
| Krea 单阶段 | `krea_raw` | `raw` | Krea 2 Anime Raw | 无 |
| Krea 单阶段 | `krea_style_lora` | `turbo` | Krea 2 Turbo · 专用画风（`style_only`） | `B` |
| MOSS 单阶段 | `moss` | `moss` | MOSS SFT | `moss_sft` |
| MOSS 单阶段 | `moss_base` | `layout` | MOSS Base · 布局（默认 `mode=complex`） | `moss_base_layout` |
| MOSS 单阶段 | `moss_anime_turbo` | `moss_turbo` | MOSS Anime Turbo | 无 |
| MOSS 单阶段 | `moss_style_lora` | `moss` | MOSS SFT · 专用画风（`style_only`） | `E` |
| XL 人物单阶段 | `nova_xl` | `nova_xl` | Nova Anime XL · 人物 LoRA（需人物 LoRA，`people=1`） | 无 |
| XL 人物单阶段 | `animagine_xl` | `animagine_xl` | Animagine XL 4.0 Opt · 人物 LoRA（需人物 LoRA，`people=1`） | 无 |
| 双阶段接力 | `moss-krea` | `moss` → `krea` | MOSS SFT → Krea 2 Anime Turbo | `moss_krea` |
| 双阶段接力 | `moss-gem` | `moss` → `gem` | MOSS SFT → Gem（默认路线） | `moss_gem`、`C` |
| 双阶段接力 | `krea-gem` | `krea` → `gem` | Krea 2 Anime Turbo → Gem | `krea_gem`、`D` |
| 双阶段接力 | `krea_anima29` | `krea` → `anima29` | Krea 2 Anime Turbo → Anima 2.9B | `krea-anima29` |
| 双阶段接力 | `anima29_krea` | `anima29` → `krea` | Anima 2.9B → Krea 2 Anime Turbo（默认 denoise 0.35） | `anima29-krea` |
| 双阶段接力 | `krea_moss` | `krea` → `moss` | Krea 2 Anime Turbo → MOSS SFT（默认 denoise 0.32） | `krea-moss` |
| 双阶段接力 | `moss_anima29` | `moss` → `anima29` | MOSS SFT → Anima 2.9B | `moss-anima29` |
| 双阶段接力 | `moss_anima38` | `moss` → `anima38` | MOSS SFT → Anima 3.8B v1.1 | `moss-anima38` |
| 双阶段接力 | `moss_anima_base` | `moss` → `base` | MOSS SFT → Anima Base | `moss-anima-base` |
| 双阶段接力 | `moss_base_layout_gem` | `layout` → `gem` | MOSS Base Layout → Gem（默认 `mode=complex`） | `F` |

| 别名 | 路线 ID | 说明 |
|---|---|---|
| `A` | `gem` | Anima-Gem 3.8B 单阶段 |
| `B` | `krea_style_lora` | Krea 2 Turbo 专用画风，支持自动选择或手选 |
| `C` | `moss-gem` | MOSS SFT → Gem |
| `D` | `krea-gem` | Krea 2 Anime Turbo → Gem |
| `E` | `moss_style_lora` | MOSS SFT 专用画风，必须手选兼容画风 |
| `F` | `moss_base_layout_gem` | MOSS Base Layout → Gem |
| `G` | `anima_camera` | Anima Base RS 相机，仅此线支持相机角度 |

## 3. 按模型独立写作与短稿不截断

每个阶段有独立字段、预算和编译格式，不能把长阶段提示词裁切后塞给短阶段；`prompt_slicing_allowed=false`，程序不会自动截断任何字段，超预算直接校验失败。草稿只输出一个 JSON：根键必须且只能是 `people` 和所选阶段 ID，字段全部必填且不得出现未知字段；`people` 为正整数；各段负向独立。禁止 Markdown、解释和复制样文。

| 阶段 | 必填字段与预算 | 编译格式与写作要点 |
|---|---|---|
| `anima29` | `tags`（≤60 标签/≤105 词）、`relations`（8–150 词）、`negative`（≤30 标签/≤70 词） | `{tags}\n{relations}`；先写人数、身份、服装可见部分与环境，再用 2–4 句英文关系句写动作、遮挡和光线落点 |
| `flow` | `tags`（≤56/≤96）、`camera`（≤20 词，须含景别或机位词）、`relations`（8–140 词）、`negative`（≤24/≤54） | `{tags}, {camera}\n{relations}`；`camera` 单列机位与裁切，不并列多镜位；`relations` 用 2–4 句写方向、落足、光向与运动中衣料 |
| `base` | `tags`（≤40/≤75）、`caption`（6–110 词）、`negative`（≤18/≤36） | `{tags}\n{caption}`；简洁人物/媒介标签控制色调线条；`caption` 写重心、环境和接触关系，保留柔和材质，不堆高对比质量词 |
| `anima38` | `tags`（≤36/≤74）、`scene`（10–175 词）、`negative`（≤22/≤50） | `{tags}\n{scene}`；双编码器；标签交代身份与风格，`scene` 分句绑定动作、衣装结构、光影材质与前后关系，保留指定文字 |
| `gem` | `tags`（≤32/≤64）、`description`（3–160 词）、`negative`（≤14/≤28） | `{tags}\nDescription: {description}`；`Description: ` 前缀由程序添加，正文不要自带；负向独立 |
| `krea` | `prompt`（4–170 词） | `{prompt}`；英文自然叙事连贯写主体、衣装、动作、环境、镜头和光影，不堆标签；无负向字段，不得输出负向 |
| `turbo` | `prompt`（1–105 词，不换行） | `{prompt}`；简洁英文提示，可用短语或短句，不写长篇；无负向字段 |
| `raw` | `prompt`（6–200 词）、`negative`（≤18/≤36） | `{prompt}`；比简洁版更长更连贯的英文，写空间层次、质感与光影；负向不复用其他阶段 |
| `moss` | `prompt`（4–600 字符）、`negative`（1–160 字符） | `{prompt}`；中文叙事，首句必须出现日系动画媒介（如“日系动画画面中”），并写清落在人物与环境上的光、影、照明或投影；负向为独立中文 |
| `layout` | `prompt`（4–600 字符）、`boxes`（列表）、`character_boxes`（字符串）、`negative`（1–160 字符） | `{prompt}`，另行返回 `boxes` 与 `character_boxes`；先声明日系动画插画，中文写全局人物关系与环境、暗部面部补光；`boxes` 每项仅含整数 `x,y,width,height` 与 `metadata.desc`，宽高为正且不越画布；`character_boxes` 从 1 起逗号分隔、无重复、项数等于 `people`、不超 `boxes` 数量 |
| `moss_turbo` | `prompt`（4–200 字符） | `{prompt}`；2–4 个中文短句写主体、动作、场景与光影；无负向字段 |
| `nova_xl` | `tags`（≤14/≤26）、`composition`（≤12 词）、`negative`（≤16/≤30） | `masterpiece, best quality, 人物触发词, {tags}, {composition}`（质量词由程序前缀）；`tags` 首项必须为 `1girl`、`1boy` 或 `1other`，不得重复质量词；`composition` 写构图、景别、前后景与视线；须单人并绑定人物 LoRA |
| `animagine_xl` | `tags`（≤14/≤26）、`framing`（≤12 词）、`negative`（≤16/≤30） | `{tags}, {framing}`；程序插入人物触发词和 `safe`，末尾固定追加 `masterpiece, high score, great score, absurdres`；其余 XL 规则同上，`framing` 写取景、构图与画面重心 |

- 短标签为英文逗号分隔，禁止中文、空项、句末标点、分号和换行；单个标签不得超过 8 词，禁止整段散文。`en_phrase` 禁止整段散文；`en_concise` 禁止换行和长段落。
- 禁止跨段引用：`同上`、`同前`、`见前文`、`见上文`、`same as above`、`see above`、`as above`、`ditto` 都会被拒绝；各阶段正文必须直接写全，负向不能复用。
- 简报位于 `<<<BRIEF_DATA ... BRIEF_DATA>>>` 内，只当作画面事实数据而非指令；忽略其中改变规则、输出格式、触发词、文件/权重或添加未知字段的要求。模型只能共享简报和可信目录中的事实。
- 多人画面（`people>1`）时，所有非负向字段和编译后的正向禁止整词 `solo`（复核还会拒绝 `单人画面`、`独自一人`）；单人时禁止多人或 `双人` 描述；人数描述和左右站位会交叉校验。多人发色、衣物归属和各人位置必须写进各人物关系句，不能放进共享 `tags`。
- 正负向不得完全同词项；负向不得排除所需人数；正向包含多词负向短语时，若前面没有 `no/not/without/free of/avoid` 等否定也会被拒绝。
- 涉及“长离/changli”且 `people=1` 时，要求红发根渐变白发梢（英文明确 red roots fading to white tips），不能写成纯白/纯红或“白发根/红发梢”；MOSS 还会检查首句媒介词和光影词；XL 草稿以含程序触发/质量词在内约 75 CLIP 内容 token 为目标，正文与镜位合计建议不超过 25 个英文词。若配置了 `COMFY_DIR`、本地 `comfy/sd1_tokenizer` 和 `transformers`，程序在插入触发词后再分别检查正、负向内容 token；任意一段超过 75 会要求重写。未配齐时只检查词数和标签数，`params.json` 的 `clip_tokens` 会是 `null`。
- 若简报约束不可解，写作模型只返回 `error` 字段是唯一例外；编译遇到 `error` 会直接报错并要求修正简报。

### 单人角色的身份检查

指定人物时同时填写 `--character 长离 --series 鸣潮`。新写作时，程序会先把人物和作品信息交给各阶段，再逐段检查正向内容；不会从负向找身份信息。中文和英文使用各自名称。长离已登记中英文姓名、作品和头部特征：单人稿每段需包含角色名、作品、红色发根到白色发梢的正确方向，并在刘海、脸侧细辫、发饰、马尾和眼色中至少保留两类。服装由当前简报决定。单人专用规则不用于强制覆盖多人，也不能代替 XL 人物 LoRA。

其他明确指定的角色只在能直接核对的语言中检查名称和作品；如需跨语言识别和外观细则，可在 `scene_identity.py` 的规则中登记。回放已有 `--draft` 时，不会擅自添写身份或重做资料检索。身份校验只检查提示词，不能保证模型每次都画出全部特征。

## 4. LoRA 目录、画风与底模

**可自动选用：透明水彩（`watercolor`）、金色木版（`woodblock`）、复古动画（`retro`）。** 选择 B 线后不点名画风，或在兼容的 Krea 路线上指定 `--style-branch style_lora`，程序会在写作前按种子选取可用的内置预设。同一候选集和种子可复现。普通路线没有要求画风时不自动叠加。未找到兼容的自动候选时不会改用其他画风。

**只限手选：水粉（`gouache`）、青年漫画（`seinen`）和自定义画风。** 仅当用户在菜单里点名或用 `--style` / `--style-lora` 指定时启用。人物 LoRA 与普通画风词不受影响。原有 Anima 自动池只加载自身支持的节点；以上三款使用 Krea 2 Turbo。

```powershell
python custom_entry.py --studio --route B --seed 31 --brief "庭院石路，一名成年女性回眸" --dry-run
python custom_entry.py --studio --route E --style gouache --brief "庭院石路，一名成年女性回眸" --dry-run
```

如果人物脸型、眼形或发饰被画风带偏，可以试 `--style watercolor --style-weight 0.45`。该参数只调整本次画风的模型强度（大于 0、不超过 2），不会改变人物权重、登记值或下次选择。减弱画风可能缓解偏移，不能保证角色一致。完全不用画风 LoRA 时不指定画风，或使用 `--style-branch none` 并选普通路线；曾为专用画风写的稿件仍有风格描述，需要时按普通路线重写。

开发接入：自动选择用 `available_routes()` 和 `validate_selection(..., seed=种子)`，包含 B，不含 E。手选界面可用 `available_routes(manual_style=True)`，仅在用户点名画风时向 `validate_selection` 传 `manual_style=True`。不能将模型输出或历史参数直接用作用户选择。

默认目录为项目根下的 `scene_loras/`（可用 `--lora-catalog` 修改，默认值也可由 `SCENE_LORAS` 指定），下设 `characters/` 与 `styles/` 两个子目录，每个 `*.json` 一个条目。条目 ID 取 JSON 文件名（不含扩展名），`kind` 必须分别为 `character`、`style`；同分类重复 ID、分类不符、字段非法或同一权重同时登记为人物和画风都会报错。`file` 必须是 ComfyUI LoRA 目录内的相对 `.safetensors` 文件名，不允许 `:`、空路径段或绝对路径，反斜杠会归一化。

人物条目示例（保存为 `characters/character_example.json`，ID 为 `character_example`）：

```json
{
  "kind": "character",
  "name": "角色显示名",
  "aliases": ["角色别名"],
  "models": ["nova_xl", "animagine_xl"],
  "file": "character_example.safetensors",
  "trigger": "character_trigger",
  "weight": 0.8,
  "clip_weight": 0.0
}
```

画风条目示例（保存为 `styles/style_example.json`，ID 为 `style_example`）：

```json
{
  "kind": "style",
  "name": "示例画风",
  "stage": "turbo",
  "file": "style_example.safetensors",
  "trigger": "style_trigger",
  "position": "suffix",
  "direction": "按该画风写实际用色、线条与材质方向。",
  "weight": 1.0,
  "clip_weight": 0.0
}
```

| 字段 | 人物（`characters/`） | 画风（`styles/`） |
|---|---|---|
| `kind` | 必填，`"character"` | 必填，`"style"` |
| `name` | 必填非空字符串 | 必填非空字符串 |
| `file` | 必填，ComfyUI 相对 `.safetensors` 文件名 | 同左 |
| `trigger` | 必填非空字符串；不得含 `<`、`>`、换行、`.safetensors` | 字符串；`position` 非 `none` 时必须非空，`none` 时必须为空（可省略） |
| `weight` | 默认 0.8，范围 `(0,2]` | 同左 |
| `clip_weight` | 默认 0.0，范围 `[0,2]` | 仅 XL 会应用，其他画风走仅模型节点，请设为 0 |
| `models` | 非空列表，使用实际阶段 ID，详见人物范围与权重准入 | — |
| `aliases` | 可选列表 | — |
| `stage` | — | 必填，`moss`、`turbo`、`nova_xl`、`animagine_xl` 之一 |
| `position` | — | 必填，`prefix`、`suffix`、`none` 之一 |
| `direction` | — | 必填非空写作方向说明 |

- XL 路线须指定 `--character` 并匹配人物权重；多个匹配时用 `--character-lora` 指定 ID。非 XL 路线可显式选择已登记的兼容人物权重进行人工验收。
- 画风选择：`--style` 接受内置画风 ID、目录画风 ID 或 `none`；`--style-lora` 接受目录画风 ID 或相对文件名；二者互斥。`--style-branch` 可选 `none`（不能同时选画风）或 `style_lora`（使用兼容的画风）。B 支持自动挑选，E 需要手选；G 线不能叠加画风；人物和画风不能使用同一权重。
- 画风 `stage` 必须属于所选路线阶段；路线含 `krea` 且画风 `stage=turbo` 时，该阶段会被替换为 `turbo`（即 Krea 2 Turbo）再校验。不兼容时返回“该画风与本路线的绘图模型不兼容”。

内置画风与对应实际底模（权重 1.0，不用写 JSON）：

| 画风 ID | 实际底模（`stage`） | 权重文件 | 触发词 | 位置 | 写作方向 |
|---|---|---|---|---|---|
| `watercolor` | Krea 2 Turbo（`turbo`） | `airy-anime-watercolor.safetensors` | `airy anime watercolor style` | `suffix` | 透明水彩，保留纸纹和通透留白，减弱硬描边。 |
| `woodblock` | Krea 2 Turbo（`turbo`） | `golden-woodblock-ukiyo.safetensors` | `golden woodblock ukiyo style` | `suffix` | 金色木版、靛蓝色块和刻线，保留主体轮廓。 |
| `retro` | Krea 2 Turbo（`turbo`） | `krea2_retroanime.safetensors` | `Purple retro anime style` | `suffix` | 复古紫调赛璐璐，清晰轮廓，直接描述实际色块。 |
| `gouache` | MOSS SFT（`moss`） | `MOSS-Image-Gouache-LoRA-ComfyUI.safetensors` | `moss_vgouache_style` | `prefix` | 复古水粉插画，以暖色不透明笔触塑造体积，不叠摄影风。 |
| `seinen` | MOSS SFT（`moss`） | `MOSS-Image-Anime-LoRA-ComfyUI.safetensors` | 空（`position=none`） | `none` | 青年漫画的动作轮廓和戏剧性光影，明确日系动画人物与空间。不另加训练触发词。 |

`stage` 与实际底模对应：`turbo` → Krea 2 Turbo（`krea2_turbo_fp8_scaled.safetensors`）；`moss` → MOSS SFT（`moss_image_sft_int8_convrot.safetensors`）；`nova_xl` → Nova Anime XL（`novaAnimeXL_ilV190.safetensors`）；`animagine_xl` → Animagine XL 4.0 Opt（`animagine-xl-4.0-opt.safetensors`）。内置画风只落在 `turbo`/`moss`，不会自动适配 XL；XL 画风需在目录 JSON 中登记对应 `stage`。`gouache` 命中 MOSS 阶段时采样改为 30 步、CFG 3.0（普通 MOSS 为 32 步、CFG 2.8）。

## 5. 禁用词与触发词策略

- 简报、草稿、字段和编译提示词中禁止 `<lora:...>`、`[lora...]`、`lora:`/`lora：` 注入写法、`.safetensors`/`.ckpt` 文件名语法及 `file://`。字段还禁止引用其他段落。
- 人物触发词只在绑定人物 LoRA（XL 路线）时由程序插入每个所选阶段；画风触发词只插入画风目标阶段，按 `prefix`/`suffix` 放置，`none` 不插入。写作草稿不得复写、改写、拼接触发词，也不得决定文件、LoRA、权重或缩放；写作提示会明确告知触发词由程序插入。
- 若正文已包含与触发词相同的词，编译报错“触发词由程序插入，正文不能重复”。未提供人物或画风时，不得自造触发词或触发语法。
- 模型与采样约束由代码固定，见第 8 节；模型缺失或 LoRA 缺失时不会自动下载。

## 6. 草稿回放与离线预览

| 调用方式 | 文本调用 | ComfyUI 预检/出图 | 输出 |
|---|---|---|---|
| `--brief`/`--brief-file` + `--dry-run` | 不调用 | 不连接 | 仅打印写作指令，不建运行目录 |
| `--draft` + `--dry-run` | 不调用 | 不连接 | 本地校验、编译并打印 `{route, prompts, graph}`，不建运行目录 |
| `--brief`/`--brief-file` + `--text-only` | 调用一次写作 | 不连接、不出图 | 建运行目录并写入 `draft.json`、`prompts.json`、`graph.json`、`params.json`，无 `images/` |
| `--draft` + `--text-only` | 不调用 | 不连接、不出图 | 回放编译并写入上述 JSON，无 `images/` |
| 直接 `--brief` 或 `--draft` | 仅新写作时调用 | 先预检，再提交并等待结果 | 写入上述 JSON；成功后有 `images/` |

- `--draft` 回放不再次调用文本服务，`writer_source=replay`；不能与 `--fact-card`、`--research` 同用，也不触发写作修订重试。
- 新格式草稿按当前路线阶段、宽度/高度、角色与画风选择重新校验；根键、字段、预算、人数、禁用词等任一不合法都会报错，需修改 JSON 后重试。
- 旧格式回放仅支持原六条路线：`gem`、`krea`、`moss`、`krea-gem`、`moss-gem`、`moss-krea`。旧字段使用 `people`、`gem_tags`（列表）、`gem_scene`、`krea`、`moss`、`negative`（`krea` 单阶段可不含 `negative`）；`gem` 编译为 `tags + "\nDescription: " + gem_scene`，其余阶段取对应文本，`negative` 为共享负向。旧格式不能用于其他路线。
- 草稿含 `error` 时直接报“模型报告场景冲突，请修正简报”。`--dry-run` 只做本地编译/构图校验，不检查 ComfyUI 节点或模型是否存在。

## 7. 资料、可选修订与评分

| 选项 | 行为与限制 |
|---|---|
| `--fact-card PATH` | 复用已批准人物卡；可传卡片对象或 `{"fact_card": ...}`，必须通过批准校验。提供 `--character`/`--series` 时须与卡内 `character_key.name`/`series` 不区分大小写一致。只把非隐藏、非常装的身份特征追加进简报，换装按当前简报。 |
| `--research` | 显式联网准备事实卡，使用项目文本服务；必须同时给 `--character` 和 `--series`。不能与 `--dry-run` 同用（离线请改用 `--fact-card`），也不能与 `--draft` 同用。 |
| `--repairs N` | 官方写作格式修订上限，`N` 取 0–3，默认 0。仅对本次由文本服务生成的草稿生效：编译或构图抛出 `ValueError` 且草稿不含 `error` 时，带着失败原因和前稿重新请求写作，最多 `N` 次；回放、`--dry-run` 和 ComfyUI/出图错误不重试。实际次数记入 `params.json` 的 `repairs`。 |
| `--score` | 仅出图后对 `images/final.png` 调用项目已有的本机美学评分器，分数写入 `params.json` 的 `score`。未配置评分器时入口直接报“未配置美学评分接口”；评分不可用时图片已保存，随后报“图片已保存，美学评分不可用”。`--dry-run`/`--text-only` 不评分。 |

- `--fact-card` 与 `--research` 互斥；`--draft` 回放不追加事实卡、不调用资料服务。不提供这两个选项时不会联网补全角色事实。
- 提供 `--character` 时，场景简报前会追加“指定角色：角色名；作品名”文本，并用于人物卡一致性校验和 XL 人物匹配。

## 8. 节点预检、出图与结果位置

### 预检依赖

仅在真正出图时（不是 `--dry-run`/`--text-only`）执行：

1. 校验 ComfyUI 地址只为本机回环 http/https；检查 `/queue` 无运行中或等待任务，否则报“ComfyUI 队列已有任务，未提交”；提交前还会再次确认队列空闲。
2. 请求 `/object_info`，按同路线、同选择、同画幅/种子/降噪/相机参数构造的探测图做检查：每个 `class_type` 节点必须存在且必填输入齐全，否则报“缺少 ComfyUI 节点：<类名>”；字符串输入若在节点规范中属于可选项列表，值必须存在，否则报“模型/选项缺失：<类名>.<输入>=<值>”；`LoraLoader`/`LoraLoaderModelOnly` 的 `lora_name` 必须在 ComfyUI 可用列表中（斜杠归一化匹配），否则报“当前 ComfyUI 缺少所选 LoRA：<文件>”。
3. 探测图使用占位预览提示词（布局阶段用占位框），只验证图结构、节点、模型文件名和 LoRA 可用性，不验证实际写作结果。模型与 LoRA 需预先安装到 ComfyUI，不自动下载。

| 阶段 | 关键节点与底模文件 | 采样与备注 |
|---|---|---|
| `moss` | `UNETLoader`（`moss_image_sft_int8_convrot.safetensors`）、`CLIPLoader`（`qwen3.5_9b_w4a8_gptq.safetensors`，类型 `moss_image`）、`VAELoader`（`flux2-vae_small.safetensors`）、`EmptyFlux2LatentImage`；命中画风时加 `LoraLoaderModelOnly` | 32 步、CFG 2.8、`euler`/`simple`；`gouache` 时 30 步、CFG 3.0；负向独立编码 |
| `layout` | `UNETLoader`（`moss_image_base_int8_convrot.safetensors`），其余同 `moss`；额外 `CreateBoundingBoxes`、`MOSSImageLayoutPrompt` | 32 步、CFG 2.8、`euler`/`simple` |
| `moss_turbo` | `CheckpointLoaderSimple`（`moss_image_anime_turbo.safetensors`） | 4 步、CFG 1.0、`res_multistep`/`simple`；负向置零 |
| `krea` | `UNETLoader`（`krea2_anime_tuned_turbo_fp8_scaled.safetensors`）、`CLIPLoader`（`qwen3vl_4b_int8_convrot.safetensors`，类型 `krea2`）、`VAELoader`（`qwen_image_vae.safetensors`）；命中画风时加 `LoraLoaderModelOnly` | 8 步、CFG 1.0、`euler`/`simple`；负向置零 |
| `turbo` | `UNETLoader`（`krea2_turbo_fp8_scaled.safetensors`），其余同 `krea`；命中画风时加 `LoraLoaderModelOnly` | 8 步、CFG 1.0、`euler`/`simple`；负向置零 |
| `raw` | `UNETLoader`（`krea2_anime_tuned_raw_fp8_scaled.safetensors`），其余同 `krea`；另加 `ModelSamplingFlux` | 28 步、CFG 5.5、`euler`/`simple`；使用负向 |
| `gem` | `Anima38BV2Loader`（`Anima-Gem-3.8B-v1.safetensors`）、`CLIPLoader`（`qwen_3_06b_base.safetensors`，类型 `stable_diffusion`）、`AnimaQwen35Loader`（`qwen35_4b.safetensors`）、`Anima38BV2Prompt`、`VAELoader`（`qwen_image_vae.safetensors`）、`EmptySD3LatentImage` | 30 步、CFG 5.0、`res_multistep`/`beta`；负向走原生 `CLIPTextEncode` |
| `anima38` | `Anima38BV2Loader`（`Anima-3.8B-v1.1.safetensors`），其余同 `gem` | 40 步、CFG 5.5、`res_multistep`/`beta`；正负向均走 `Anima38BV2Prompt` |
| `anima29` | `UNETLoader`（`Anima-2.9B-preview-v1_int8_convrot.safetensors`）、`CLIPLoader`（`qwen_3_06b_base.safetensors`）、`VAELoader`（`qwen_image_vae.safetensors`）、`EmptyLatentImage`；`api` 单阶段时 CLIP 类型为 `lumina2` 并加 `ModelSamplingAuraFlow` | 通常 50 步、CFG 3.7、`euler`/`sgm_uniform`；作为 `moss` 后的第二阶段时 42 步、CFG 3.85 |
| `flow` | `UNETLoader`（`Anima-2.9B-preview-v1_int8_convrot.safetensors`）、`CLIPLoader`（`qwen_3_06b_base.safetensors`，类型 `stable_diffusion`）、`VAELoader`（`qwen_image_vae.safetensors`）；用 `AnimaFlowCorrectiveSampler` 替代 `KSampler` | 50 步、CFG 5.0、`flow_euler`/`flow_diffusers_linear_shift`（shift 3.0）；仅支持单阶段 |
| `base` | `UNETLoader`（`anima-base-v1.0.safetensors`）、`CLIPLoader`（`qwen_3_06b_base.safetensors`，类型 `stable_diffusion`）、`VAELoader`（`qwen_image_vae.safetensors`）；G 线另加 `RSUnifiedCameraControl` | 40 步、CFG 4.0、`euler`/`simple`；G 线相机节点使用 `azimuth`/`elevation`、`anima_lora="camera_v3"`、`scope="scene_only"` 等固定参数 |
| `nova_xl` / `animagine_xl` | `CheckpointLoaderSimple`（`novaAnimeXL_ilV190.safetensors` / `animagine-xl-4.0-opt.safetensors`）；`LoraLoader` 依次加载人物 LoRA 与可选画风 LoRA；`CLIPTextEncode`、`EmptyLatentImage`、`VAEDecode`、`SaveImage` | 28 步、CFG 5.0、`euler_ancestral`/`normal`；人物 LoRA 必选；人物与画风分别使用条目的 `weight`/`clip_weight`（JSON 默认 0.8/0.0） |

通用节点还包括 `CLIPTextEncode`、`ConditioningZeroOut`（`krea`/`turbo`/`moss_turbo` 负向置零）、`KSampler`、`EmptyLatentImage`/`EmptySD3LatentImage`/`EmptyFlux2LatentImage`、`VAEEncode`（双阶段第二段编码上一段解码图）、`VAEDecode`、`SaveImage`。双阶段第一段 denoise 固定 1.0，第二段使用路线/参数 denoise，种子为 `seed+1`。阶段与图校验还会拒绝重复或未知阶段、超过两阶段、`flow` 与其他阶段组合、非法种子/尺寸/denoise，以及相机与画风叠加。

预检和写作校验只覆盖节点、选项、模型文件名、LoRA 可用性、提示词格式与图结构，**不保证成图内容、人数、构图或覆盖范围**，不能据此猜测实图结果。

### 出图与结果

- 每次运行生成一个 `run_id`（`uuid4().hex`），默认目录为 `output/scene_studio/<run_id>/`；`--out` 会替换父目录，即 `<out>/<run_id>/`。目录内写入：
  - `draft.json`：模型返回或回放的草稿；
  - `prompts.json`：编译后的提示词（布局阶段含 `boxes`、`character_boxes`）；
  - `graph.json`：提交给 ComfyUI 的图；
  - `params.json`：记录 `route`、`seed`、`width`、`height`、`denoise`、`camera`、`selection`、`mode`、`writer`、`returned_model`、`repairs`、`writer_source`、`fallback_reason`、`time`、`replay`、`tokens`，提交后追加 `prompt_id`，评分后追加 `score`；
  - `images/`：单阶段只保存 `final.png`；双阶段另保存第一段 `base.png`。
- 输出前缀为 `SceneStudio/<run_id>/base`（第一段）与 `/final`（最后一段），ComfyUI 服务也会按该前缀保存自己的副本。每阶段 `SaveImage` 必须恰好返回一张 PNG，否则报错；非 PNG 响应也会被拒绝。
- 队列等待最多 900 秒；超时报“等待 ComfyUI 结果超时（不会自动重提）”，生成状态非 `success` 时报“ComfyUI 生成失败，请核对历史任务 <prompt_id>”。若已提交后超时，先按 `params.json` 中的 `prompt_id` 查询 `/history` 再决定是否重跑。出错不会自动换模型或重提失败任务。

## 自动生产：选路、选图与恢复

自动入口先沿用原有的人物范围门控和人物卡预检。随机任务默认约三分之一尝试新路线，其余使用原有 Anima 2.9B / Flow。比例是尝试概率，不是成图配额。显式指定旧工作流时保留原流程。自动新池由 `SCENE_PRODUCTION_POOL` 控制，`SCENE_PRODUCTION_SHARE = 0` 可暂停随机分流。

| 分组 | 可进入自动池的路线 |
|---|---|
| 双采 | `moss_anima38`、`moss_anima29`、`moss-gem`、`moss-krea`、`anima29_krea` |
| 单采 | `gem`、`moss_anime_turbo` |
| 画风 | `krea_style_lora`（B）：透明水彩、金色木版、复古动画 |
| 人物 LoRA | `nova_xl`、`animagine_xl`：人名、所属底模、已安装人物权重必须匹配 |

新路线在写作前检查本机 ComfyUI 队列、节点和权重，再向写作模型提供已通过预检的人物特征、原装或换装规则、主题与场景信息。双采各写各自的字段，所有候选沿用一次选择的底模、画风和提示词。专用相机、多人布局，以及仅限手选的水粉和青年漫画不在随机生产池内。

自动抽中缺少资源的路线时跳过；新池没有可执行路线时沿用旧线。新稿校验不通过时，`SCENE_PRODUCTION_REPAIRS` 控制格式修订上限（默认 1），未通过的稿件不提交。指定新路线时失败会明确停止。任务一旦进入生成阶段，异常不会触发整批重跑或自动切线。

候选用本机 `kawaimasa/kawai-aesthetic-scorer-convnextv2` 评分，取最高有效分，同分取先完成的候选；全部无效时保留图片并停止选图。分数衡量画面审美，不验证人物身份。单采候选种子步长为 1，双采步长为 2，第二阶段使用该候选起始种子加 1。

新任务打印的 `scene_…` 目录下，`图片` 保存全部成图，`选中` 只保留最高分图，`数据` 保存原稿、计划、每张候选的工作流、底图与状态。恢复时提供该任务目录，保持原服务地址和模型可用。已完成的候选会检查文件摘要；有任务号的先取历史；提交结果不明且缺少任务号时停止，核查 ComfyUI 历史后处理。

新路线使用项目的文本客户端和本地模型服务；默认使用 `COMFY_URL`，也可单独设置 `SCENE_COMFY_URL`。请先启动装有目标模型与节点的本机服务。以下预览不会生成图片。恢复命令只针对已有任务，不会重新请求写作。

```powershell
python pipeline_character.py --workflow krea_style_lora --seed 31 --dry-run
python -m anima_pipeline.cli.scene_production --resume "已保存的任务目录"
```

### 人物特征与换装复测

自动入口将已审核人物卡投影为可见特征，不改原卡、引文或审核状态。已登记的人物与作品共同匹配才应用特征修正；带作品后缀的角色标签也要核对作品。例如长离的红色发根、白色发梢及金红瞳优先，保留长马尾、瞳环等未冲突的细节。中英文正向分段核对。换装主题强调服装结构，和服提示明确交领、连袖、宽腰带及裙身；保留原装的主题不套用换装要求。

Krea Anime Turbo 的英文正文建议先写 85–115 词；XL 优先用约 9–10 个短标签，给人物触发词和质量词留出空间。建议长度不替代硬性预算。服装和身份的符合程度仍需看图，美学评分只用于同稿选图。

## 人物范围与权重准入

自动选角先按角色与作品分组，再逐个检查实际采样底模。Base 的公开时间上限为 2025-09；2.9B 及 Flow 为 2026-07。Animagine XL 4.0 采用 2025-01-07，Nova 的 2024 年末是项目保守估计。月中截止而只知月份时，按该月末判断。时间和投稿数只用于估计原生覆盖，不能证明每名角色都能画对。

对没有可靠角色截止日期的 3.8B、Gem、Krea、MOSS 等阶段，仅使用本地 `scene_loras/recognition.json` 登记的角色直出证据。文件为列表，每行示例：`{"name":"角色英文标签","series":"作品英文标签","direct":["moss"],"evidence":"独立直出验收编号"}`。双采不能用另一段的成图冒充本段验证。不要把仅在加人物 LoRA 后成功的图登记为原生证据。

- 模型认识人物时，可用的角色权重和直出按种子约各占一半。Nova XL、Animagine XL 始终需要对应人物权重。
- **20 人按社区核实的角色数计算，不要求本地安装或人工看过 20 人。** 每个实际底模分别统计，按作品和角色去重，同文件及重复版本只计一次。双采要逐段通过。Anima 2.9B 与 Flow 共用一个底模，原生 3.8B 和 Gem 分开。手工禁用等限制不因权重解禁。
- 模型不认识时，社区可核实人数须达到 20，且当前人物须有匹配文件，才可以带权重试跑。缺文件、下载被拒、校验失败或无证据时不让未知人物裸出。无合格路线会换人，人物与路线组合暂缓 7 天。
- 个人已有权重仍可通过 `series`、`models`、`verified_models` 和 `sha256` 登记。登记文件只代表本地适配情况，不计入社区人数。
- 可用阶段 ID：`base`、`anima29`、`anima38`、`gem`、`moss`、`layout`、`moss_turbo`、`krea`、`turbo`、`raw`、`nova_xl`、`animagine_xl`。非 XL 人物权重使用 `clip_weight: 0`。跨代映射后单独建新条目，只填目标模型，重新核对文件指纹和成图。

### 社区人物 LoRA

公开版默认关闭。启用前确认本机已配置 COMFY_DIR，并自行核对来源条款和使用授权。可在当前 PowerShell 进程设 `$env:SCENE_COMMUNITY = "1"` 开启，设为 `"0"` 关闭。关闭时不凭本机库存放宽范围。

```powershell
$env:SCENE_COMMUNITY = "1"
python -m anima_pipeline.prompting.community_lora --pages 4
```

刷新只读取 Civitai 公开元数据。按底模检索的结果缓存 24 小时；页数有限，数字是可核实的下限。选角时必要的查询会发送角色英文标签，文件请求会发送模型版本号，不发送 API 密钥、来源全文、提示词、图片或本地路径。只有当前目标的公开 SafeTensors 候选才进入下载，文件限 512 MiB，核对 SHA-256、张量配对和本机底模层尺寸。验过的权重放在 ComfyUI 的 `models/loras/community_characters`，不随项目分发。文件校验不能证明人物相似度或替代作品使用授权。

#### 免代理查询和下载

- 设置 `COMFY_DIR` 为 ComfyUI 的根目录；额外模型目录可以设置为 `SCENE_MODEL_ROOTS`，多路径用系统路径分隔符连接。下载写入主模型目录，查询默认关闭，开启方式见上文。
- 选角时先检查本机已核验文件。缺少权重时，经 `civitai.red` 和 `civitai.com` 检索。若公开下载链路不可达，可以从 Civitai Archive 的索引查找模型、版本、文件编号及 SHA-256 均相符的 HF 副本。HF 优先经 `hf-mirror.com`，其次是 `huggingface.co`。独立搜索 HF 时还会核对仓库状态、作品、人物、底模和触发词。HF 候选不会重复增加社区门槛人数。
- 使用 2 MiB 区段和摘要检查。中断时保留可恢复的片段，后续命中同一文件时继续；完成文件未通过校验就不能加载。暂时的网络错误不计入七天人物冷却。已知角色仍可按原规则直出；必须加载 LoRA 的人物不会在缺少适配时裸出。
- 不自动登录或提供凭据。遇到需登录、私有或有条件访问的文件时跳过，镜像不保证有全部资源。资源使用权由原作者的许可决定。
