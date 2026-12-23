# 05 · Mode C：既有工程非破坏局部精修协议

> 当用户提供已有成品工程、并要求「只改某一个零件/某一种材质/某一层质感，别动原来的光和构图」时，严格执行本协议。

## 1. 五条绝对非破坏红线

1. **在副本工作**：另存为新文件名（如 `*_refined.blend`），永不直接覆盖客户原始工程。
2. **严守场景原貌**：除非用户明确要求，**绝不调用 `pf.studio()`**，绝不改动原有相机、世界 HDRI、已有灯光、曝光、`AgX` 色彩管理、采样/分辨率设置与动画关键帧。
3. **强制隔离共享网格与材质槽**：先用 `pf.inspect([target_obj])` 检查 `mesh_users` 与 `slot_count`，再用 `pf.fork_slot()` 隔离目标，确保同网格的其他实例和共用旧材质的其他零件 100% 不受波及。
4. **单层精准修改**：只动用户点名的那一个物理层（例如只调表圈拉丝粗糙度、只调碳纤清漆透明度、只加手柄握持光泽），不要顺手重构整个材质或擅自加划痕。
5. **同机位、同灯光 A/B 复核**：保持完全一致的机位、灯光与色管，仅对比改前/改后目标区域的清晰度、反光与邻接边界，确认非目标零件像素零漂移。

---

## 2. 标准 4 步精修代码模板

```python
import sys; sys.path.insert(0, r"<skill_dir>/scripts")
import pbr_skill as pf

# Step 1: 只读体检目标对象，确认共享实例数、槽位索引与当前 UV/尺度
info = pf.inspect(["Watch_Bezel"], check_uv=True, check_camera=True)

# Step 2: 非破坏隔离（若网格多用户则自动单用户化 + 深拷贝材质与嵌套节点组，不重复复制贴图！）
fork = pf.fork_slot("Watch_Bezel", slot_idx=0, new_name="M_Bezel_BrushedTi_v2", isolate_mesh=True)
mat  = fork["material"]

# Step 3: 仅在 mat.node_tree 上做局部手术
# - 修正粗糙度/清漆/法线强度，或按需调用 pf.apply_factory_micro(mat, part_size_m=0.042)
# - 若用户仅要求添加局部真实握持/磨损，调用 pf.add_contact_wear(mat, "Watch_Bezel", ...)

# Step 4: 仅体检改动材质 + 同机位快速预览对比 + 打包另存
rep = pf.lint([mat.name])
assert rep["status"] == "PASS", rep
pf.render_preview("refine_check.png", width=1280, height=720, samples=48)  # 自动还原原分辨率与采样
pf.pack()
```

---

## 3. 常见局部精修场景速查

| 用户诉求 | 精准手术部位 | 切忌误操作 |
|---|---|---|
| “手柄摸上去太像干塑料，加点常握的润感” | `pf.fork_slot()` + `pf.add_contact_wear(..., kind="plastic", action="grip")` 降局部粗糙度 | 不要加随机划痕，不要调亮黑色底色 |
| “碳纤维清漆发雾不够通透” | 降低 `Coat Roughness` 至 `0.02–0.04`，断开/替换粗糙的 `Coat Normal` | 不要破坏底层 3K 编织的 `Base Color` 与 `Normal` |
| “这个零件和其他零件共用材质，只把它改成拉丝黄铜” | `pf.fork_slot(obj, slot_idx, isolate_mesh=True)` + `pf.conductor("brass")` 换 `BsdfMetallic` | 严禁直接改原共享材质 |
| “只调大拉丝细腻度/木纹方向” | 仅调目标槽的 `Mapping.Scale` / 旋转，必要时仅对目标单对象跑 `pf.fix_uv([obj])` | 不要重算整个场景所有对象的 UV |
| “金属太亮/发死白，压暗一点质感” | 仅微调 `Base Color` / `Roughness` 或切换 `ShaderNodeBsdfMetallic(F82)` | 不要擅自改全局曝光或关闭场景主灯 |
