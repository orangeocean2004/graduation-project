"""在 Windows 上运行 python 整理曲库.py，依赖 xlsxwriter。已有评分表不会被覆盖。"""
import csv
import ctypes
import io
import re
import zipfile
from collections import Counter
from pathlib import Path

import xlsxwriter

ROOT = Path(__file__).resolve().parent
BOOK = ROOT / "华语歌曲评分表.xlsx"
SOURCE = "https://www.kaggle.com/datasets/maharshipandya/-spotify-tracks-dataset"
ALIASES = dict(pair.split("=") for pair in """
Jay Chou=周杰伦|Eason Chan=陈奕迅|G.E.M.=邓紫棋|JJ Lin=林俊杰|Faye Wong=王菲|Jacky Cheung=张学友
Andy Lau=刘德华|Eric Chou=周兴哲|Leon Lai=黎明|Stefanie Sun=孙燕姿|Ekin Cheng=郑伊健|Alan Tam=谭咏麟
Mayday=五月天|Andy Hui=许志安|Leslie Cheung=张国荣|Hins Cheung=张敬轩|Danny Chan=陈百强|Z.TAO=黄子韬
Terence Lam=林家谦|David Tao=陶喆|Jody Chiang=江蕙|Karen Mok=莫文蔚|Kay Tse=谢安琪|Joey Yung=容祖儿
Wu Bai=伍佰|Denise Ho=何韵诗|Aaron Kwok=郭富城|Anita Mui=梅艳芳|Fish Leong=梁静茹|Jolin Tsai=蔡依林
Tanya Chua=蔡健雅|Hebe Tien=田馥甄|Sodagreen=苏打绿|Cyndi Wang=王心凌|No Party For Cao Dong=草东没有派对
Yoga Lin=林宥嘉|Leehom Wang=王力宏|Miriam Yeung=杨千嬅|Fiona Sit=薛凯琪|George Lam=林子祥|Janice Vidal=卫兰
Ronghao Li=李荣浩|A-Mei Chang=张惠妹|Joker Xue=薛之谦|Leo Ku=古巨基|Hacken Lee=李克勤|Daniel Chan=陈晓东
Sally Yeh=叶倩文|Lu Han=鹿晗|LaLa Hsu=徐佳莹|Cheer Chen=陈绮贞|Khalil Fong=方大同|Rainie Yang=杨丞琳
Teresa Teng=邓丽君|Kelly Chen=陈慧琳|Jordan Chan=陈小春|Jeff Chang=张信哲|WeiBird=韦礼安|Crowd Lu=卢广仲
EggPlantEgg=茄子蛋|Keung To=姜涛|Sammi Cheng=郑秀文|Sam Hui=许冠杰|Priscilla Chan=陈慧娴|Vivian Chow=周慧敏
""".strip().replace("\n", "|").split("|"))


def simple(text):
    buf = ctypes.create_unicode_buffer(len(text) * 4 + 2)
    if not ctypes.windll.kernel32.LCMapStringEx("zh-CN", 0x02000000, text, -1, buf, len(buf), None, None, 0):
        raise ctypes.WinError()
    return buf.value


def read_tracks():
    tracks = {}
    with zipfile.ZipFile(ROOT / "spotify-tracks-dataset.zip") as z:
        rows = csv.DictReader(io.TextIOWrapper(z.open("dataset.csv"), encoding="utf-8-sig"))
        for row in rows:
            row.pop("")
            genre = row.pop("track_genre")
            if genre not in ("mandopop", "cantopop"):
                continue
            key = row["track_id"]
            assert re.fullmatch(r"[0-9A-Za-z]{22}", key)
            original, genres = tracks.setdefault(key, (row, set()))
            assert original == row
            genres.add(genre)
    result = []
    for row, genres in tracks.values():
        names = [ALIASES.get(a, simple(a)) for a in row["artists"].split(";")]
        result.append(dict(row, track_genre="|".join(sorted(genres)),
                           title_search=simple(row["track_name"]), artist_search="、".join(names)))
    assert len(result) == 1879
    return sorted(result, key=lambda r: ("mandopop" not in r["track_genre"], -int(r["popularity"]), r["track_id"]))


def save_table(data):
    with (ROOT / "华语曲目特征.csv").open("w", encoding="utf-8-sig", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=data[0].keys())
        writer.writeheader()
        writer.writerows(data)
    if BOOK.exists():
        print("已保留原有评分表。")
        return
    with xlsxwriter.Workbook(BOOK, {"strings_to_formulas": False, "strings_to_urls": False}) as wb:
        ws = wb.add_worksheet("熟歌评分")
        guide = wb.add_worksheet("评分说明")
        def style(bg, fg, size=10, bold=False, align="left"):
            return wb.add_format(dict(font_name="微软雅黑", font_size=size, font_color=fg,
                                      bg_color=bg, bold=bold, align=align, valign="vcenter", indent=1))
        banner = style("#11334A", "#FFFFFF", 14, True)
        hint = style("#E0F3EF", "#114E48")
        header = style("#17645E", "white", 10, True)
        enter = style("#934717", "white", 10, True)
        lines = [style(c, "#17374A") for c in ("#FFFFFF", "#F0F5F8")]
        blanks = [style(c, "#783409", align="center") for c in ("#FFF8E8", "#FFF0D7")]
        cols = ["歌名（检索）","歌手（检索）","熟悉程度","学习","运动","睡前放松","通勤","演唱语言","人声","唤醒度","备注","流派分类","原始歌名","原始歌手","专辑","track_id"]
        ws.hide_gridlines(2)
        ws.freeze_panes(3, 2)
        ws.set_zoom(90)
        ws.set_tab_color("#17645E")
        for i, width in enumerate([35,23,15,10,10,14,10,16,11,12,30,20,38,28,32,32]):
            ws.set_column(i, i, width)
        ws.merge_range("A1:J1", "华语曲库    /    熟歌评分                                     1,879 个曲目 ID", banner)
        ws.merge_range("A2:J2", "筛选歌手，先填熟悉的歌。橙色列可填写。0 不适合，1 可以接受，2 适合。没听过可留空，详见「评分说明」。", hint)
        ws.set_row(0, 34)
        ws.set_row(1, 27)
        ws.set_row(2, 26)
        for j, col in enumerate(cols):
            ws.write(2, j, col, enter if 2 <= j <= 10 else header)
        ws.autofilter(2, 0, len(data)+2, len(cols)-1)
        for i, r in enumerate(data, 3):
            ws.set_row(i, 21)
            genre = {"mandopop":"华语流行","cantopop":"粤语流行","cantopop|mandopop":"两类均有"}[r["track_genre"]]
            values = [r["title_search"],r["artist_search"]] + [None]*9 + [genre,r["track_name"],r["artists"],r["album_name"],r["track_id"]]
            for j, value in enumerate(values):
                ws.write(i, j, value, blanks[i%2] if value is None else lines[i%2])
        for first, last, options in [
            (2,2,["熟悉","重听确认","不熟悉"]), (3,6,["0","1","2","未知"]),
            (7,7,["普通话","粤语","闽南语","英语","其他","多语","纯音乐","未知"]),
            (8,8,["有","无","未知"]), (9,9,["低","中","高","未知"])]:
            ws.data_validation(3, first, len(data)+2, last, {"validate":"list", "source":options,
                               "error_title":"无效选项", "error_message":"请使用下拉选项或留空。"})
        guide.hide_gridlines(2)
        guide.set_column("A:A", 18)
        guide.set_column("B:B", 108)
        guide.merge_range("A1:B1", "如何给熟悉的歌打分", banner)
        guide.set_row(0, 36)
        tips = [
            ("开始","先筛选一位熟悉的歌手。记忆清楚可选“熟悉”，重新听过这个版本选“重听确认”。每首歌只在第一张表填写一次。"),
            ("独立评分","四个场景分别评分。0 不适合，1 可以接受，2 适合。未评留空，无法判断填“未知”。不用为了凑数猜分。"),
            ("学习","安静阅读或做题时，这首歌会让你分心吗？"),
            ("运动","中等强度有氧运动时，能否跟着节拍持续运动？"),
            ("睡前放松","临睡前休息时，音乐的突变或紧张感会妨碍放松吗？"),
            ("通勤","坐公交或地铁时，被报站打断后仍愿继续听记 2，偶尔想跳过记 1，经常想停掉记 0。"),
            ("演唱语言","按该版本实际演唱判断。流派、歌名和歌手都不能直接确定语言。"),
            ("人声与唤醒度","演唱、哼唱和对白均算有人声，确认整首后再填“无”。唤醒度表示音乐的活跃程度，和喜欢程度分开。"),
            ("版本","简体检索名及部分常用歌手中文别名只用于查找。按原名、专辑与曲目 ID 核对版本，同名可能有多条。"),
            ("抽样","优先展示华语流行分类，组内按数据源记录的流行度降序。熟歌评分用于个人试标，正式评测需另抽独立样本。"),
            ("来源","Spotify Tracks Dataset · Maharshi Pandya · 仅曲目元数据及特征，无音频。点击下方链接查看数据说明与许可。")]
        for i, (label, detail) in enumerate(tips, 1):
            guide.set_row(i, 32)
            guide.write(i, 0, label, header)
            guide.write(i, 1, detail, lines[i%2])
        guide.write_url("B13", SOURCE, string="Kaggle 原始数据集")


if __name__ == "__main__":
    tracks = read_tracks()
    print(Counter(t["track_genre"] for t in tracks))
    save_table(tracks)
