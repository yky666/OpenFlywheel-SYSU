# 三联蓝色资料架

外尺寸宽252 × 深257 × 高275 mm，来自2026-11-16用户产品图。模型坐标X为宽、Y为深、Z向上，-Y为前面，原点在包围盒中心。

保留三个开放槽、曲线高背侧板、矩形镂空、前挡板斜孔。三个前标签使用原照片透视校正贴图。仅有一个前侧视角，背面和底面细节暂用基础塑料结构。

板厚2.5 mm、架内底板高4 mm、前挡板高80 mm、净槽宽80.67 mm、质量400 g、摩擦0.5/0.4、恢复0.05均为估计。外轮廓已核对；动态和原生PhysX任务尚待验证。碰撞采用147个凸盒，三个槽位空腔保留，镂空孔使用连续薄板接触近似。

生成入口为`scripts/objects/make_file_rack.py`，共享尺寸和槽位来自`file_rack_geometry.py`。在仓库根目录执行`python -m scripts.objects.make_file_rack --photo reference.jpg --output <asset-dir>`。环境需要usd-core、numpy、trimesh、shapely、mapbox-earcut和Pillow。CPU预览执行`blender -b -t 4 --python scripts/objects/render_file_rack.py -- <asset-dir>`。

对应任务为`g1d_folder_return_to_rack`，暂取中槽。原`g1d_folder_return`的原位归还历史继续独立记录。
