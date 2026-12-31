# 面向场景化陪伴的音乐推荐系统设计与实现

项目研究学习、运动、睡前放松和通勤四个场景的音乐推荐。当前可在本地检索曲目、记录分场景评分、核实人声并导出标注。场景推荐模型和对话式歌单生成仍在开发中。

## 在 Windows 上运行标注台

已在 Windows 11 和 Python 3.13 上测试。在项目根目录打开 PowerShell 并安装依赖。

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

首次建库需要按数据集许可自行获取 [Spotify Tracks Dataset](https://www.kaggle.com/datasets/maharshipandya/-spotify-tracks-dataset)。将压缩包保存为 `05_曲库与标注/华语曲库/spotify-tracks-dataset.zip`，包内根目录应包含 `dataset.csv`。当前脚本校验的版本有 114,000 行、89,741 个曲目 ID 和 114 个分类。生成简体检索名时需要 Windows 的语言转换接口。

```powershell
Set-Location -LiteralPath "05_曲库与标注"
python "华语曲库/整理曲库.py"
python 曲库.py 周杰伦 --数量 3
python -B annotate.py --open
```

首次查询会创建 `曲库.sqlite3`。以后可直接在同一目录运行最后一条命令，访问 <http://127.0.0.1:8765/>。按 Ctrl+C 停止服务。

标注页面支持直接评分。华语评分表由整理脚本生成，另一份可选的器乐候选工作簿需另行准备。操作、快捷键和备份方式见[音乐标注使用说明](05_曲库与标注/音乐标注使用说明.md)。

## 测试

完成建库后，在 `05_曲库与标注` 目录运行以下命令。测试使用数据库的临时副本，覆盖查询、评分、修订冲突、表格导入和导出。

```powershell
python -B -m unittest test_annotate
```

## 独立实验

下列脚本在 `data/` 目录中，依赖单独准备的来源文件、特征和试标记录。运行标注台无需这些文件。

| 脚本 | 用途 |
| --- | --- |
| `prepare.py` | 整理 [MTG-Jamendo](https://github.com/MTG/mtg-jamendo-dataset)、[Song Describer](https://zenodo.org/records/10072001) 与 [DEAM 第三方复现包](https://zenodo.org/records/23005409) 的本地数据 |
| `train_mtg_pilot.py`、`train_deam_baseline.py` | 分别验证上传者标签预测和情绪属性回归 |
| `pilot_features.py`、`pilot_page.py`、`pilot_review.py` | 准备试标特征、生成试听页并统计人工评分 |
| `study_demo.py` | 使用本地试标快照演示学习场景的小样本预测 |

## 本地数据与备份

仓库不含音频、数据集、数据库、个人评分或学校材料。使用数据前需核对各来源的许可。保存评分历史时，请先停止服务，再单独备份 `05_曲库与标注/曲库.sqlite3`。从 GitHub 克隆代码无法恢复本地评分。
