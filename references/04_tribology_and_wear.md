# 04 · 真实摩擦学、三层写实度与循证接触磨损

## 1. 三层写实度规范（按受力区域控制磨损）

| 层级 | `wear_mode` | 默认启用 | 包含内容 | 严格禁止 |
|---|---|---|---|---|
| **Tier 0｜无瑕展示** | `"pristine"` | 仅明确要求绝对无瑕/光学玻璃时 | 精准光学反射 + Bevel 棱角高光 + 极微粗糙度变化 | 任何划痕、污渍、落灰 |
| **Tier 0.5｜出厂微公差** | **`"factory_micro"`** | **全部商业新品默认** | `ShaderNodeBevel` 棱角高光 + 双频 3D 粗糙度呼吸（±0.02–0.03）+ 工艺级 µm 微纹 + 柔和缝隙 AO | **零随机划痕、零自动全边掉漆、零无依据落灰、零全模型指纹雾斑** |
| **Tier 1+｜循证使用痕迹** | `"contact"` | 仅当用户要求做旧或参考照片确证 | 真实接触路径上的物理光泽变化（`intact`）；仅在有独立破损证据时局部露底（`through`） | **严禁无门控全局划痕、严禁把全局噪声/划痕直连 `Metallic`** |

> 即使在商业旗舰新品（无人机、腕表、手机、汽车）中，真实摄影感来自 **Bevel 微棱高光 + 材质间粗糙度对比 + 柔和缝隙 AO + 高反差控光**，而不是往外壳上乱贴划痕！

### 真实包浆与旧化的三条「反噪点汤（Anti-Noise-Soup）」铁律
1. **粗糙度阶梯 > 颜色噪点**：真正让人一眼觉得「真」的不是满身斑驳颜色，而是**连续平滑的手握/压光高光带**（例如老工具手柄脊线 `R 0.28–0.42` 拉出柔和连续灯带）与**凹缝死哑氧化层**（`R 0.78–0.92`）的强烈粗糙度反差。
2. **大块平静低频色区**：氧化包浆与锈蚀按大块低频区域过渡，微颗粒只在掠射角隐约可见——**严禁全身均匀铺高对比中频噪点**（会把金属/铸铁变成干可可粉或粘土砂纸！）。
3. **仅限工作锋棱的细线抛光反光**：只在实际咬合齿尖、滚花外沿与受力倒角给极克制的暗抛光金属细线，**绝不在平坦受保护面制造白亮露底喷溅斑**。

### 重度风化烤漆 / 剥落锈蚀与五金年龄一致（与平滑手握包浆区分）
- **区分两类旧化**：老工具手柄的**压实氧化包浆**以大块平静低频色区 + 手握抛光高光带为主；而**重度风化油漆钢 / 鼓包烤漆 / 剥落锈蚀**（如老式绿漆提灯、工业旧箱）本身具有明显的物理厚漆层与锈壳起泡，必须同时满足三点：
  1. 优先用 `pf.fetch_scan()` 获取 2K 真实锈漆扫描，并给足 **`Bump Distance = 0.0006–0.0012 m`, `Strength = 0.60–0.75`** 叠加污垢与包浆起伏（切勿压扁成 `0.2 mm` 平滑光滑表面！）。
  2. 搭配**侧向掠射主光**（如 `textile_raking` 或侧掠射主光），用物理掠射影刻画每一道漆泡与锈脊。
  3. **全机五金包浆年龄一致**：主体壳体已重度锈蚀时，所有分槽子零件（提手丝架、灯盖、领环、黄铜旋钮、铆钉紧固件）必须匹配暗哑氧化包浆与积垢（`Roughness 0.42–0.65` + 氧化斑驳，或喷漆盖沿用同龄锈漆）——**严禁往锈蚀 vintage 机身上拧崭新刺眼的亮金黄铜件！**

---

## 2. 真实材料摩擦学物理方向表

不同材料受力后的光学变化方向**截然相反**，切勿一概用「变粗糙 + 发白」处理：

| 材料类别 | 高频接触/握持（`intact` 表层变化） | 粗糙度方向 | 颜色/露底物理法则 |
|---|---|---|---|
| **深色哑光 ABS / PC 塑料**（如手柄、机壳） | 晒纹微峰被磨平 -> 出现**打油发亮（Burnish）** | **下降（变亮）** `ΔR = -0.08 ~ -0.18` | **严禁发白提亮底色！**（塑料不是刮出银白底漆）；刮擦凹槽才局部略粗糙 |
| **全粒面真皮 / 苯胺皮** | 握持折痕与掌托区吸收油脂压实 -> 光泽增强、色泽微深 | **下降（变润）** `ΔR = -0.06 ~ -0.15` | 边缘可微显 Pull-up 浅暖色调；严禁叠加金属直线划痕 |
| **旧化/氧化钢铁（老工具/工业锻件）** | 长期手握与机械摩擦把氧化层**压实抛光（Compacted Oxide Burnish）**，呈深棕/黑褐低噪平滑润泽感 | **下降（变润）** `ΔR = -0.08 ~ -0.18` | **严禁 `bare = abrasion` 满屏白亮金属斑点或海绵面包皮噪点！** 仅在真实受撞齿尖/铆钉缘极少量露钢，且必须经独立 `through`/`fracture` 门控 |
| **阳极氧化铝 / 喷漆金属** | 轻擦仅改表层光泽；**唯有独立证据证明破损**才在高频凸棱露出高反裸金属 | 轻擦略升；露底裸金属降为 `0.14–0.22` | 破损遮罩必须在 **3D `OBJECT_BOX`** 空间采样（禁 2D UV 接缝直切！），并经接触区门控 |
| **汽车清漆 / 3K 亮光碳纤** | 洗车极细微太阳纹仅作用于 **`Coat Roughness` / `Coat Normal`** | `Coat Roughness` 局域微升 `+0.015 ~ +0.04` | 底层漆/碳纤完好，不改变底层颜色与金属度 |
| **织物 / 声学网布 / 麂皮** | 压迫仅改变绒毛倒向（Nap shift / Sheen 变化）或局部起球 | 微变，主控在 `Sheen` 与方向微起伏 | **严禁任何划痕贴图，严禁 `NG_AntiTile_VoronoiUV`** |
| **玻璃 / 蓝宝石镜头** | 仅在边缘或非光学区极稀微擦痕；核心视窗保持洁净 | 极弱局部微升 | 严禁大面积云雾指纹糊死通透度 |

---

## 3. 循证接触磨损工具（`pf.add_contact_wear()` & `pbr_wear`）

### 方式 A｜1 行挂接单处真实接触痕（修改粗糙度，不篡改底色/金属度）
```python
import pbr_skill as pf

pf.add_contact_wear(
    mat="M_Tool_Body",
    obj="Drill_Shell",
    kind="plastic",           # plastic / rubber / coating / metal / glass / wood / leather / fabric / stone
    action="grip",            # patch: touch / grip / press / rest | track: slide / insert / pivot / wipe / drag
    center=(0.0, -0.02, 0.08),
    motion=(0.0, 0.0, 1.0),   # 受力主轴方向
    length_mm=65.0,
    width_mm=28.0,
    depth_mm=14.0,
    evidence="user requested ergonomic palm grip sheen on handle",
    strength=0.55,
)
```

### 方式 B｜在原生着色器中精确分离「表层痕迹」与「独立破损露底」
```python
import pbr_wear as pw

# 1. 交集门控：痕迹 ∩ 真实接触区 ∩ (1 - 受保护区)；不传 through 则 loss 恒为 0
res = pw.trace(pattern_sock, contact_sock, protected=recess_sock, through=chip_sock,
               evidence="ref photo shows chipped bezel corner at 2 o'clock", tree=nt)
# res["intact"] -> 仅驱动外层粗糙度/光泽；res["loss"] -> 仅驱动破损露底 MixShader

# 2. 稀疏真实崩漆岛（两个独立遮罩平滑阈值交集）
loss_mask = pw.fracture(nt, area_sock, chip_noise_sock,
                        evidence="ref photo edge paint chips along front lip")

# 3. 完整四层掩码（表层 film / 避风区沉积 deposit / 接触压光 polish / 独立破损 loss）
masks = pw.layer_masks(nt, film=1.0, deposit=dust_sock, polish=grip_sock, loss=loss_mask,
                       protected=groove_sock, evidence="handle contact + recessed groove dust")
```

### 验收磨损落位
1. 静态检查：`pf.lint()` 自动捕获 `UNMASKED_SCRATCH_TEXTURE` 与 `WEAR_BREAKUP_UV_SEAM_RISK`；`pbr_wear.inspect_materials(bpy.data.materials)` 可额外追溯一切划痕通往 `Metallic` 的危险路径。
2. 黑白遮罩独显：`pf.solo_mask("M_Bezel", "Exposed substrate only", "mask_check.png")` 5 秒出黑白遮罩图，肉眼确认 90% 以上受保护面保持纯黑（完好）。
