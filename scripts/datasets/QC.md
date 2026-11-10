# 公开数据集清洗协议

正文在平台仓库 **`BanzhiFlywheelWeb/DATASET_QC.md`**：登录 BanzhiFlywheel 后 `GET /DATASET_QC.md` 下载（与「数据平台 · 质检」页「清洗协议」按钮相同）。

改协议请改该文件，合并后 `bash BanzhiFlywheelWeb/split.sh gateway <sha>` 上线。

实现代码：`scripts/datasets/ds_qc.py`（`dsw-1` 上常同步为 `/root/ds_qc.py`）。登记与巡检：`PATROL.md`。
