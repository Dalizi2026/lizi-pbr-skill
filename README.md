# 🌰 栗子老师的材质 Skill v2.1.0

**用一句话，让 AI 在 Blender 里完成写实材质和布光。**

`lizi-pbr-skill` 适用于能操作 Blender 的 AI 助手（Agent）。你可以从白模开始，按参考图匹配材质，或在已有场景中只修改指定区域。生成的 Cycles 材质节点、贴图和灯光都能在 Blender 中继续编辑。

[从 1.3 升级](#从-13-升级) · [安装与验证](#安装与验证) · [三种用法](#三种用法) · [脚本与自检](#脚本与自检) · [许可与署名](#许可与署名)

## 快速开始

[安装完成](#安装与验证)后，让助手打开你要处理的模型，直接发送下面这句话。

> 请用 `$lizi-pbr-skill` 给当前模型制作写实材质和灯光。先检查尺寸、分件和 UV，保留原有造型，按各部分的用途选择材质。先给我一张预览，确认后再打包贴图、另存工程并输出成图。

| 你想做什么 | 需要提供什么 | 助手会处理什么 |
| --- | --- | --- |
| 从白模开始 | 模型，可补充实际尺寸和画面风格 | 区分部件、设置材质、调整纹理比例、设计布光 |
| 匹配参考图 | 模型、参考图和希望匹配的区域 | 分析颜色、光泽、纹理和光影，按指定范围还原 |
| 局部精修 | 已有场景、修改范围和要保留的内容 | 隔离目标材质，按原机位和光照对比修改前后 |

只需要材质时，可以补一句「保留现有灯光和构图，不渲染，打包贴图并另存工程」。如果助手无法直接读取当前场景，请附上文件或提供它能访问的路径。

## 从 1.3 升级

**仓库名、安装目录和调用名仍是 `lizi-pbr-skill`。** v1.3 已支持一句话处理白模、按实际尺寸生成 UV、按需获取扫描贴图和分区磨损。v2.1 保留这些能力，增加了参考图分析和单个材质槽的隔离编辑，并扩充了材质库与布光预设。

| 能力 | v1.3.0 | v2.1.0 |
| --- | --- | --- |
| 参考图匹配 | 主要依靠目视判断和材质配方 | 分析时排除过亮和过暗的像素，提取中间调与三组代表色，估计光泽、明暗氛围和重复纹理的间距 |
| 材质节点 | 11 个可复用节点组 | 扩展到 **23 个**，对相似材质细分表面处理方式，可分别控制底层纹理与表面清漆 |
| 布光与反射 | 5 种基础及专项布光模式 | 统一提供 **12 套布光预设**，可分别调整漫反射照明和镜面高光，定位反射来源并用遮光卡控制亮斑 |
| 局部修改 | 需自行检查网格和材质的共享关系 | 可按物体和材质槽隔离共享网格，复制材质与嵌套节点组，减少连带修改 |
| 表面细节 | 依靠材质配方和手工搭建 | 可查询 **12 种金属及合金**的光学数据，生成刻度与印字遮罩，控制微小倒角和粗糙度变化 |
| 交付检查 | 支持着色检查、遮罩检查与打包 | 增加对清漆发雾、薄膜偏色、皮纹尺度等问题的检查，可在另存重开后核验贴图打包状态 |

新增的 12 个节点组涵盖软粒面革、压纹革、光面革、丝绒、声学网布、硫化橡胶、喷砂金属、清漆碳纤、减反射玻璃、半透玛瑙、层纹大理石和斑点窑烧陶瓷。详见[材质配方与参数](references/02_optical_and_shader_recipes.md)。

### 已安装 1.3 的用户

1. 备份旧版 Skill 和原始文件。自备贴图在 `assets/textures/custom/`，按需下载的贴图在 `assets/textures/cache/`。
2. 把旧目录移出助手的搜索路径，按下节安装完整新版。只恢复自己的贴图和缓存，避免混用旧脚本、示例与参考文档。
3. 重新打开会话，确认版本为 `2.1.0`。旧文件先在副本上测试。新版调用同名节点组时可能重建接口，请复查手动修改过的节点连接。
4. 自定义脚本可从 `scripts/pbr_skill.py` 统一调用。旧版的三份 JSON 示例已移除，批量处理前请先验证现有脚本。

## 安装与验证

### 1. 准备环境

- **Blender 与 Cycles**　推荐 Blender 5.2 系列，已在 5.2.1 验证。其他版本请先检查节点与脚本兼容性。
- **AI 助手**　需要能读取 Skill 文件，并通过 Blender 后台命令行或已连接的 Blender MCP 执行 Python。
- **模型**　可提供 `.blend` 文件，或先把其他格式的模型导入 Blender。如果知道实际尺寸，请提供至少一个长度作为纹理和倒角的比例依据。

### 2. 放入 Skills 目录

从[官方仓库](https://github.com/Dalizi2026/lizi-pbr-skill) 选择 **Code → Download ZIP**。解压后，将直接包含 `SKILL.md` 的文件夹命名为 `lizi-pbr-skill`，放入助手识别的 Skills 目录。

支持项目级 `.agents/skills/` 的助手可使用以下目录结构。

```text
.agents/skills/lizi-pbr-skill/
├── SKILL.md
├── README.md
├── agents/
├── assets/
├── references/
├── scripts/
└── tests/
```

首次安装也可以在工作区根目录执行以下命令。

```bash
git clone https://github.com/Dalizi2026/lizi-pbr-skill.git .agents/skills/lizi-pbr-skill
```

其他助手请使用各自的 Skills 目录。保留完整文件夹，确保 `SKILL.md` 直接位于 `lizi-pbr-skill/` 下。无需通过 Blender 的插件安装器导入。

### 3. 验证安装

重新打开工作区或新建会话。支持 `$` 调用的助手可以直接选择 `$lizi-pbr-skill`，其他助手可写完整名称。先做一次只读检查。

> 请使用 `lizi-pbr-skill`，告诉我读取到的 Skill 路径和版本。只读检查当前场景的物体尺寸、材质槽、UV 和机位，列出需要确认的地方。不要修改文件或渲染。

预期看到 `v2.1.0` 和当前场景的检查结果。若助手只能给出通用建议，请确认它有权读取模型、运行 Blender，并且加载的是刚安装的版本。

## 三种用法

下面的指令都可以直接复制。按需补充想要的材质、光线方向、修改范围、分辨率、采样数和输出位置。无需填写节点名或着色器参数。

### 从白模开始

> 请用 `$lizi-pbr-skill` 处理当前白模。先检查模型比例、法线、UV 和材质分区，按部件的用途选择材质。让纹理大小符合真实尺寸，用光影表现轮廓和表面差异。保留原始几何结构，先给我整体预览和关键区域的近景。

如果不同部件共用一个材质槽，可以先让助手列出建议拆分的区域。你也可以直接描述希望的氛围，或从下表选一个布光起点。

| 画面目标 | 可选布光预设 |
| --- | --- |
| 中性校色、干净均衡的主光 | `neutral`、`neutral_commercial` |
| 明亮柔光、自然侧光与低饱和背景 | `editorial_bright`、`wabi_mineral` |
| 深色背景、受控反射、冷暖轮廓 | `metal_darkroom`、`luxury_dark`、`cold_warm_contour` |
| 掠射光突出纹理、背光表现透射、焦散表现折射 | `textile_raking`、`beverage_backlit`、`jewelry_caustics` |
| 室内窗光与环境倒影、室外日光 | `arch_interior`、`arch_daylight` |

已有完整空间时，建议明确要求保留原有布局，按实际开口和遮挡关系调整光线。布光预设会影响场景布置，使用前先确认是否需要保留原机位。

### 按参考图匹配材质

> 请用 `$lizi-pbr-skill` 参照我提供的图片，为当前模型匹配材质。分别判断底色、反光强弱、纹理方向和尺度，区分材质本身的颜色与光照造成的明暗。保留现有构图，先说明图中无法确定的细节，再给我对照预览。

有多张参考图时，可以标明每张图负责的内容，如整体氛围、局部纹理或光泽。单张照片会受曝光、白平衡和后期处理影响。缺少尺寸参照时，无法把像素间距直接换算成毫米。[查看照片分析方法](references/03_photo_mode_a.md)

### 只改指定区域

> 请用 `$lizi-pbr-skill` 只精修我选中的区域。先检查它是否与其他物体共用网格或材质，必要时隔离后再修改。保留其他材质、机位、灯光、曝光和动画。使用相同视角给出修改前后对比，另存为新文件。

可通过选中物体、提供材质槽名称或在截图中圈选来明确范围，再补充希望改变的属性。局部精修默认复用图像数据，若要直接改变贴图像素，请先复制图像并另存。[查看局部精修步骤](references/05_refine_mode_c.md)

### 如何指定交付内容

- **只交付工程**　要求保留原文件，打包贴图和字体，另存后重开检查。链接库、外部模拟缓存需要单独核对。
- **还需要成图**　说明分辨率、采样、渲染设备和输出格式。默认流程建议每像素 48 次采样（48 spp）试光，终图至少 112 spp。
- **需要比较差异**　固定机位、曝光和光照。先看整体，再按 100% 检查接触阴影、穿插、纹理尺度与高光。技术检查通过后仍需看图确认。

## 脚本与自检

通过助手使用时可以跳过本节。以下命令在包含 `SKILL.md` 的目录执行。将尖括号及其中的文字整体替换成实际路径，保留路径两侧的引号。若找不到 `python` 或 `blender`，请使用对应的可执行文件路径。

### 普通 Python

检查版本与内置资源。

```bash
python scripts/pbr_skill.py --version
python scripts/fetch_cc0_assets.py --verify
```

第一条应输出 `lizi-pbr-skill 2.1.0`。第二条核对内置资源是否完整。

列出可用的金属数据，或根据实测跨度和重复次数计算纹理间距。下例的 42 mm 跨度包含 21 个周期，单个周期为 2 mm。

```bash
python scripts/pbr_skill.py conductor
python scripts/pbr_skill.py pitch 42 21 --mm-per-px 0.5
```

独立分析照片和运行 Python 测试需要 NumPy 与 Pillow。请使用自己的参考图。

```bash
python -m pip install numpy Pillow
python scripts/pbr_skill.py photo "<参考图路径>" --periodic
python tests/test_python_core.py
```

照片分析返回 JSON。`measurements` 包含选区读数，`color_clusters` 和 `surface_finish_hint` 提供颜色与光泽线索，`scene_mood` 描述整体氛围。`--periodic` 用于估计重复纹理的周期。扫描检索和相关测试可能访问 Poly Haven。

### Blender 后台检查

前两条命令分别读取场景信息、检查材质与贴图打包状态。最后一条在独立的默认场景中运行集成测试。三条命令均不渲染。

```bash
blender --disable-autoexec -b "<工程路径>" --python-exit-code 1 -P scripts/pbr_skill.py -- inspect
blender --disable-autoexec -b "<工程路径>" --python-exit-code 1 -P scripts/pbr_skill.py -- lint --check-packed
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tests/test_blender52_skill.py
```

查看 `lint` 返回的 `status`、`errors` 和 `warnings`。在 Blender Python 中，把本仓库的 `scripts/` 加入 `sys.path` 后，可用 `import pbr_skill as pf` 调用同一组工具。调用 `pf.pack()` 后仍需另存，再重开并执行 `pf.lint(check_packed=True)`。

## 常见问题

**离线能用吗？** 内置 4 张 2K HDRI 和 25 张表面细节贴图。离线时可使用内置资源、已有缓存、自备贴图和程序节点。按关键词检索或下载额外扫描贴图需要网络。参见[自备贴图说明](assets/textures/custom/README.md)和[检索与缓存说明](assets/textures/cache/README.md)。

**材质看起来不够真实，先改什么？** 先查模型比例、倒角和纹理方向。再保持材质不变，单独调整光源位置和反射环境，观察高光与暗部的变化。确认照明合适后，再调整粗糙度、法线强度和局部磨损。

**换一台机器后仍然缺少资源怎么办？** 确认复制的是打包后另存的文件，检查缺失资源在打包时是否存在，并单独核查外部链接库、动画和模拟缓存。

## 深入阅读

[布光、UV 与检查规则](references/01_blender52_api_and_lighting.md) · [材质配方](references/02_optical_and_shader_recipes.md) · [照片分析](references/03_photo_mode_a.md) · [接触磨损与旧化](references/04_tribology_and_wear.md) · [局部精修](references/05_refine_mode_c.md)

## 许可与署名

**作者为栗子老师，抖音「是栗子老师呀」。[官方仓库](https://github.com/Dalizi2026/lizi-pbr-skill) 免费提供，严禁倒卖。** 原创代码、工作流与文档采用 [CC BY-NC-SA 4.0，详见 LICENSE](LICENSE)。上游 CC0 素材保留原许可。内置素材记录见[资源清单](assets/manifest.json)。
