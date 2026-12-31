"""学习场景手算课。运行 python study_demo.py，仅读取已有试标和特征。"""
import json
from pathlib import Path

import pandas as pd
from sklearn.ensemble import RandomForestClassifier


DATA = Path(__file__).resolve().parent


def load_examples():
    path = DATA / "results" / "pilot_partial_822498" / "ratings.json"
    ratings = pd.DataFrame(json.loads(path.read_text(encoding="utf-8-sig")))
    ratings.index += 1  # 保留试听页的原序号
    audio = pd.read_csv(DATA / "processed" / "pilot_audio.csv", index_col="track_id")
    catalog = pd.read_csv(DATA / "processed" / "mtg_catalog.csv", index_col="track_id")
    rows = ratings.loc[[1, 2, 3, 4, 5, 7, 8, 10, 11, 12], ["track_id", "学习", "人声"]]
    rows = rows.join(catalog[["title", "artist_id"]], on="track_id", validate="1:1")
    x = rows[["track_id"]].join(audio, on="track_id", validate="1:1").drop(columns="track_id")
    y = pd.to_numeric(rows["学习"].replace({"未知": None, "": None}), errors="raise")
    if x.isna().any().any() or rows.artist_id.isna().any() or not y.dropna().isin([0, 1, 2]).all():
        raise ValueError("请检查曲目特征、艺人和评分。")
    return rows, x, y


def predict_scores(rows, x, y, candidates):
    # 整批候选及同艺人曲目一起留出，未知评分永远不参与训练。
    train = y.notna() & ~rows.artist_id.isin(rows.loc[candidates, "artist_id"])
    model = RandomForestClassifier(n_estimators=100, random_state=42)
    model.fit(x.loc[train], y.loc[train].astype(int))
    # 某一折可能缺少整个等级，不能假定 predict_proba 总有三列。
    p = pd.DataFrame(model.predict_proba(x.loc[candidates]), index=candidates,
                     columns=model.classes_).reindex(columns=[0, 1, 2], fill_value=0.0)
    p["适配分"] = p[2] + 0.5 * p[1]
    return train.sum(), p


def main():
    rows, x, y = load_examples()
    print(f"输入 {x.shape[1]} 项声学特征，学习评分分布 {y.value_counts().sort_index().to_dict()}")
    print("\n一、同一模型选歌。假设用户要学习且全程无人声。")
    pool = rows.loc[[1, 2, 5, 11, 12]]
    candidates = pool.index[pool["人声"] == "无"]
    count, scores = predict_scores(rows, x, y, candidates)
    print(f"用其余 {count} 首已评分曲目训练，按适配分降序展示候选，最后揭晓人工评分。")
    print(scores.sort_values("适配分", ascending=False).join(rows[["title", "学习"]]).to_string())
    print("\n二、逐首留出，观察样本稀少时的错误。")
    print("序号 训练数  P(0)  P(1)  P(2)  适配分  人工  无人声筛选  曲名")
    for i, song in rows.iterrows():
        count, result = predict_scores(rows, x, y, [i])
        p0, p1, p2, score = result.loc[i]
        # 为便于对照，展示被过滤曲目的预测值，实际推荐只保留已确认无人声者。
        allowed = "保留" if song["人声"] == "无" else "排除"
        print(f"{i:>3} {count:>5}   {p0:.2f}  {p1:.2f}  {p2:.2f}  {score:.3f}"
              f"   {song['学习']}    {allowed}     {song.title}")
    print("各行使用不同训练集，仅演示预测过程。正式排名应使用同一个模型和独立候选池。")


if __name__ == "__main__":
    main()
