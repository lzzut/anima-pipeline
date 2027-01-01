# 第三方内容与使用范围

项目代码的 MIT 许可不代替第三方资源的授权。模型、LoRA、文本编码器、VAE、第三方节点和社区索引需另行获取；仓库只提供调用接口和配置示例。使用前请核对各自模型卡及资源作者的条件。公开下载不代表权利人允许再分发、商用或以其名义背书。

文档样图与控制台截图均为本项目设计的 100% 原创角色成图或脱敏界面记录，不含第三方商业角色或品牌素材；示例提示词仅用于说明接口与工作流参数。

## 标签表

`assets/data/danbooru_tags.csv` 来源于 [DominikDoom/a1111-sd-webui-tagcomplete](https://github.com/DominikDoom/a1111-sd-webui-tagcomplete)。仓库内为[上游快照](https://github.com/DominikDoom/a1111-sd-webui-tagcomplete/blob/209b1dd76b69e95ba6b1619ea5d13e68446607b7/tags/danbooru.csv)的筛选子集。以下保留该仓库的 [MIT 许可声明](https://github.com/DominikDoom/a1111-sd-webui-tagcomplete/blob/main/LICENSE)：

```text
MIT License

Copyright (c) 2022 Dominik Reh

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## 画笺 ArtDesk

控制台界面、3D 骨架示意图及独立 DSH 插件（`dsh-plugin/`）均由本项目独立编写。`dsh-plugin/` 仅针对可选的 `@deepseek-ai/cordis` 与 `@deepseek-ai/dsh-tools` 对等接口进行净室实现，不包含第三方插件源码或权重。`assets/workflows/artdesk` 下的 ComfyUI API JSON 由本项目构图代码生成，供已安装相应依赖的用户调用。它们使用中性示例，XL 路线的人物触发词与文件名为占位符。模型和插件名称用于标识依赖，不表示第三方背书。下载入口的上游模型卡、许可和账号要求各自适用。

## 开源工作流致谢与源链接

画笺内置的 14 条 API 编译路线与 3 份图生图画布模板均已在本地适配为开箱即用（不强制用户跳转外部页面）；为尊重原作者与上游项目，控制台界面内（网络检索、我的工作流、画笺工作流、工作流详情）均保留对应的可选访问链接：

- [Comfy-Org/workflow_templates](https://github.com/Comfy-Org/workflow_templates)（ComfyUI 官方通用工作流模板库）
- [Comfy-Org/MOSS-Image](https://huggingface.co/Comfy-Org/MOSS-Image)（MOSS SFT / Base 布局相关工作流参考）
- [circlestone-labs/Anima](https://huggingface.co/circlestone-labs/Anima) 与 [Gazingstars123/Anima-2.9B](https://huggingface.co/Gazingstars123/Anima-2.9B)（Anima 2.9B / Base / Gem 工作流参考）
- [KeithZ117/Comfyui-anima-sampler](https://github.com/KeithZ117/Comfyui-anima-sampler)（Anima Flow 采样器与工作流参考）
- [GumGum10/comfyui-anima-3-8B](https://github.com/GumGum10/comfyui-anima-3-8B)（Anima 3.8B 节点与工作流参考）
- [shin131002/ComfyUI-Anima-Remap](https://github.com/shin131002/ComfyUI-Anima-Remap)（Anima LoRA 层迁移节点参考）
- [Comfy-Org/Krea-2](https://huggingface.co/Comfy-Org/Krea-2)（Krea 2 工作流参考）
- [cagliostrolab/animagine-xl-4.0](https://huggingface.co/cagliostrolab/animagine-xl-4.0)（Animagine XL 4.0 工作流参考）

## 模型、节点与成图

仓库的 MIT 许可只涵盖发布者有权许可的内容。下表列的是调用关系，不能用它替代某个具体版本的许可。使用者另行安装 ComfyUI、模型和节点，仓库不附模型权重、第三方节点源码或厂商工作流包。

| 资源 | 已知依据与边界 |
|---|---|
| [Anima Base](https://huggingface.co/circlestone-labs/Anima/blob/main/LICENSE.md)、[2.9B](https://huggingface.co/Gazingstars123/Anima-2.9B)、[3.8B](https://huggingface.co/lylogummy/Anima-3.8B)、[Gem](https://huggingface.co/aivv73/Anima-Gem-3.8B) | CircleStone 条款对模型和衍生权重有非商业使用限制。第 2(e) 条单独允许使用输出（含商业用途，仍受明示禁止事项约束）；这不授权经营模型服务，也不许可第三方角色或商标。各版本还须核对衍生模型自己的条件。 |
| [MOSS SFT](https://huggingface.co/OpenMOSS-Team/MOSS-Image-SFT) 与 [MOSS 姿态适配器](https://huggingface.co/thedeoxen/MOSS-Image-pose-control-lora) | 模型卡标注 Apache-2.0。工作台自行生成骨架图并组装调用参数；组合 Anima 时仍需满足 Anima 的许可。 |
| SDXL OpenPose ControlNet（如 `OpenPoseXL2.safetensors`）与 Anima LLLite 姿态补丁（如 `anima-lllite-pose-*.safetensors`） | 可选的用户自备姿态引导权重（仓库不附权重），分别用于 SDXL 与 Anima 2.9B 单人骨架适配器；请按各自来源模型卡许可下载至 `models/controlnet/` 或 `models/model_patches/`。 |
| [Krea 2](https://huggingface.co/Comfy-Org/Krea-2)、[Anime 微调](https://huggingface.co/ricecake/Krea-2-Anime-tuned-Turbo) | 基础发布页指向 Krea 2 Community License。未能独立确认每个微调版的附加条件，不推定可商用或可再分发。 |
| [Animagine XL 4.0](https://huggingface.co/cagliostrolab/animagine-xl-4.0)、[Nova XL](https://civitai.com/models/376130) | 前者标注 CreativeML Open RAIL++-M；后者需核对具体版本页。人物 LoRA、画风 LoRA、编码器、VAE、美学评分模型各有自己的条件。 |
| [ComfyUI](https://github.com/Comfy-Org/ComfyUI)、[Anima-Remap](https://github.com/shin131002/ComfyUI-Anima-Remap) 等 | 通过本地服务调用已安装节点。迁移后的文件仍属于第三方模型相关资产，不纳入本仓库 MIT 许可。 |
| [Real-ESRGAN](https://github.com/xinntao/Real-ESRGAN) | 上游仓库标注 BSD-3-Clause；权重需由使用者按其条款另行下载至 `models/upscale_models`，仓库不附权重。 |
| [Handy](https://handy.computer/)、[Handy Voice](https://github.com/lzzut/handy-voice)、[Node.js](https://nodejs.org/) | 可选本机离线语音转写依赖，由使用者自行安装并遵守各自许可；仓库仅提供本机调用适配。 |

## 人物、提示词与样图

- `artdesk/data/community.psv` 是适配索引：人物和作品名、预制外观、版本号、文件名、摘要及必要激活词。词库使用语言模型辅助起稿和复核校正，不包含权重；版本和摘要只能确认文件对应关系，不证明训练素材、激活词或角色的授权。
- **商标与角色名指示性使用声明（Nominative Use Disclaimer）**：词库文本索引（`artdesk/data/people.psv`、`artdesk/data/men.psv`、`artdesk/data/cast_index.csv`、`artdesk/data/community.psv`）与文档示例中所提及的任何第三方作品名、角色名、画师标签或社区模型名，均仅作兼容性识别、提示词检索与技术说明之指示性引用；相关商标与角色知识产权归各自权利人所有，本仓库与其不存在隶属、合作、授权或背书关系，亦不随仓分发任何第三方角色美术资产或模型权重。
- **全部随仓库发布的展示图与样图（按本仓库 MIT 许可提供）**：`artdesk/web/pose-wave.png`（单人左手挥手）、`artdesk/web/pose-duo.png`（双人击掌）、`artdesk/web/pose-pat.png`（双人身高对齐摸头）、`artdesk/web/pose-group.png`（三人共享舞台：交谈 + 指星），以及 `docs/samples/` 下的全部 15 份原创角色样图/拼图/脱敏 UI 截图与 `docs/sample_prompts.json` 均为本项目独立设计的 100% 原创角色成图或本机脱敏界面截图，不含第三方商业角色，且已移除工作流与 EXIF 元数据。实际生成依赖各自底模，使用第三方底模权重输出时请同时遵守对应底模许可（见上表）。
- 公开版本不附任何受限第三方插件的词库、模板、样图包或专用节点。新增第三方内容时应记录来源、版本、许可及允许分发的范围。
