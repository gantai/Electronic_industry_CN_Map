# -*- coding: utf-8 -*-
"""年表 → 一条一条带日期的记载,再分门别类成待核的行。

年表(人物年谱、单位大事记)与志书不同:不是一家一节,而是一行一事,行首
是日期。OCR 出来的稿子常见这几种排法,都认:

    1958年3月  调任上海无线电十三厂总工程师。     行首全日期
    1958年                                         年份单占一行(或作小标题),
    3月  调任……                                     底下各行只写月日
    | 1958年3月 | 调任…… |                         表格
    一九五八年三月,……                              中文数字
    1958—1962年 在清华大学无线电系学习               起止
    同年 / 是年 / 同月 / 春 / 年底                    承上一条的年份

行首折算不出日期的,接在上一条后头 —— OCR 照原书行宽硬断的行、一条记载
写成好几段的,都是这样。**不替史料编日期**:没写日期的段落不会另立一条、
冒用上一条的年份。

一份年表说的是一个人,还是一家单位,先从标题猜(「年谱」「生平」是人,
「大事记」、名字收在「厂」「所」上的是单位),猜不准时 `--kind` 指定。

    人物  →「人物」表:一条一行;写明了单位与职务的,就是一段任职,
            地图上那家单位的详情里列得出这个人
    单位  →「名称沿革」「机构沿革」两张表的候选行;名录里还没有的单位,
            另给一行「厂所名录」;单位年表里「某某任厂长」一类,也收成「人物」

抽出来的一律待核,「取否」不写 y 进不了工作簿。
"""

import os
import re
from datetime import date as _date

from . import cndate
from . import extract as EX

# ---------------------------------------------------------------- 日期

FW = str.maketrans("０１２３４５６７８９．／－～", "0123456789./-~")

_YEAR = re.compile(
    r"(?:(?P<era>民国)\s*(?P<ey>[0-9]{1,2}|[一二三四五六七八九十]{1,3})\s*年"
    r"|(?P<y>1[6-9][0-9]{2}|20[0-9]{2})(?![0-9])\s*(?P<nian>年(?!代))?"
    r"|(?P<cy>[〇○零一二三四五六七八九]{4})\s*年(?!代))")
_MD = re.compile(
    r"\s*(?P<m>1[0-2]|0?[1-9]|十[一二]?|[一二三四五六七八九])\s*月"
    r"(?:\s*(?P<d>[12][0-9]|3[01]|0?[1-9]|[一二]?十[一二三四五六七八九]?|三十一?|[一二三四五六七八九])\s*[日号]"
    r"|\s*(?P<xun>上旬|中旬|下旬|初|中|底|末|间|份))?")
_DOTMD = re.compile(r"[./-](?P<m>1[0-2]|0?[1-9])(?:[./-](?P<d>[12][0-9]|3[01]|0?[1-9]))?(?![0-9])")
# 年份之后的季节、上下半年 —— 只认到年,原写法记进注
_PART = re.compile(r"\s*(?P<part>春季?|夏季?|秋季?|冬季?|上半年|下半年|年初|年底|年末|年中|年内|初|底|末|间)")
# 没写年份、靠上一条补齐的说法。光一个「初」「底」不认 —— 「初中毕业」不是日期
_CTX_YEAR = re.compile(r"(?P<w>同年|是年|本年|当年|该年|这一年|翌年|次年|第二年)")
_CTX_MONTH = re.compile(r"(?P<w>同月|是月|当月|本月)")
_CTX_PART = re.compile(r"(?P<part>春季?|夏季?|秋季?|冬季?|上半年|下半年|年初|年底|年末|年中)")
_RANGE = re.compile(r"\s*(?:—+|–|-|~|至|到)\s*")
_AGE = re.compile(r"\s*[（(]?\s*(?:时年)?\s*(?P<age>[0-9]{1,3}|[一二三四五六七八九十]{1,4})\s*[岁周]\s*[）)]?")
_LEAD_SEP = re.compile(r"[\s,，:：、。.．·—–-]*")
# OCR 把年份里的 1 认成 l / I / |,0 认成 O / o —— 只修行首四位、像年份的那一截
_OCR_YEAR = re.compile(r"^([1lI|])([89])([0-9OoSB]{2})(?=\s*年|\s|[./-])")
_OCR_FIX = str.maketrans({"l": "1", "I": "1", "|": "1", "O": "0", "o": "0", "S": "5", "B": "8"})


def _ymd(y, m=0, d=0):
    return "%04d%02d%02d" % (y, m or 0, d or 0)


def _one(t, pos, ctx):
    """t[pos:] 起头的一个日期。返回 ((年, 月, 日), 下一个位置, 注) 或 None。"""
    notes = []
    m = _YEAR.match(t, pos)
    if m:
        if m.group("era"):
            n = cndate.cn_num(m.group("ey"))
            if n is None:
                return None
            y = cndate.ERA[m.group("era")] + n
        elif m.group("y"):
            y = int(m.group("y"))
        else:
            y = cndate.cn_num(m.group("cy"))
            if y is None:
                return None
        p = m.end()
        if m.group("y") and not m.group("nian") and t.startswith("年代", p):
            # 「1970年代」只知年代 —— 照样立一条(不然会黏到上一条的正文里),记在头一年,注明
            p += 2
            pt = _PART.match(t, p)
            if pt and pt.group("part") in ("初", "末", "中"):
                p = pt.end()
            return (y, 0, 0), p, ["原写「%s」,只知年代" % t[pos:p].strip()]
        # 光秃秃的年份后头隔着空格再写月(表格拆格再拼就是这样):「1958 3月」
        spaced = bool(m.group("y")) and m.end() > m.end("y")
        mo = d = 0
        md = _MD.match(t, p)
        if md and (m.group("nian") or m.group("era") or m.group("cy") or spaced):
            mo = cndate.cn_num(md.group("m")) or 0
            d = cndate.cn_num(md.group("d")) or 0 if md.group("d") else 0
            if md.group("xun"):
                notes.append("原写「%s」" % t[pos:md.end()].strip())
            p = md.end()
        elif m.group("y") and not m.group("nian"):
            dm = _DOTMD.match(t, p)
            if dm:
                mo, d, p = int(dm.group("m")), int(dm.group("d") or 0), dm.end()
        else:
            pt = _PART.match(t, p)
            if pt and (m.group("nian") or m.group("era") or m.group("cy")):
                notes.append("原写「%s」" % t[pos:pt.end()].strip())
                p = pt.end()
        if not (1 <= mo <= 12):
            mo = 0
        if not (1 <= d <= 31) or not mo:
            d = 0
        if not (1840 <= y <= 2030):
            notes.append("年份 %d 可疑" % y)
        return (y, mo, d), p, notes

    if not ctx:
        return None
    cy, cm = ctx
    w = _CTX_YEAR.match(t, pos)
    if w:
        y = cy + (1 if w.group("w") in ("翌年", "次年", "第二年") else 0)
        p = w.end()
        md = _MD.match(t, p)
        mo = d = 0
        if md:
            mo = cndate.cn_num(md.group("m")) or 0
            d = cndate.cn_num(md.group("d")) or 0 if md.group("d") else 0
            p = md.end()
        notes.append("「%s」承上条,记作 %d 年" % (w.group("w"), y))
        return (y, mo if 1 <= mo <= 12 else 0, d if mo and 1 <= d <= 31 else 0), p, notes
    w = _CTX_MONTH.match(t, pos)
    if w:
        notes.append("「%s」承上条" % w.group("w"))
        return (cy, cm, 0), w.end(), notes
    md = _MD.match(t, pos)
    if md:
        mo = cndate.cn_num(md.group("m")) or 0
        d = cndate.cn_num(md.group("d")) or 0 if md.group("d") else 0
        if md.group("xun"):
            notes.append("原写「%s」" % t[pos:md.end()].strip())
        if 1 <= mo <= 12:
            return (cy, mo, d if 1 <= d <= 31 else 0), md.end(), notes
    pt = _CTX_PART.match(t, pos)
    if pt:
        notes.append("原写「%s」,年份承上条" % pt.group("part"))
        return (cy, 0, 0), pt.end(), notes
    return None


def lead_date(s, ctx=None):
    """行首的日期。

    返回 {"start": YYYYMMDD, "end": YYYYMMDD 或 "", "raw": 原写法, "rest": 剩下的正文,
    "notes": [...], "ym": (年, 月)};行首不是日期就返回 None。
    ctx 是上一条的 (年, 月) —— 「3月」「同年」「春」这类只写半截的,靠它补齐。"""
    t = str(s or "").translate(FW)
    notes = []
    m = _OCR_YEAR.match(t)
    if m and not m.group(0).isdigit():
        fixed = m.group(0).translate(_OCR_FIX)
        notes.append("OCR 疑误:%s → %s" % (m.group(0), fixed))
        t = fixed + t[m.end():]
    got = _one(t, 0, ctx)
    if not got:
        return None
    (y, mo, d), p, more = got
    notes += more
    end = ""
    r = _RANGE.match(t, p)
    short = r and re.match(r"([0-9]{2})\s*年(?!代)", t[r.end():])
    if short and r.end() > p:
        # 「1958—62年」:止的那头省了世纪
        ey = y // 100 * 100 + int(short.group(1))
        if ey >= y:
            end, p = _ymd(ey), r.end() + short.end()
            r = None
    if r and r.end() > p:
        e = _one(t, r.end(), (y, mo))
        if e:
            (ey, emo, ed), p2, more = e
            # 「1958年3月—6月」:止的那一头只写了月,年份随起(ctx 补的)
            if ey >= y:
                end = _ymd(ey, emo, ed)
                p = p2
                notes += [n for n in more if "承上条" not in n]
    a = _AGE.match(t, p)
    if a and a.end() > p:
        notes.append("%s岁" % a.group("age"))
        p = a.end()
    sep = _LEAD_SEP.match(t, p)
    p = sep.end()
    # 「1958年」后头直接跟着汉字正文是常事;可跟着「代」「级」「型」就不是日期了
    rest = t[p:].strip()
    return {"start": _ymd(y, mo, d), "end": end, "raw": t[:p].strip(" ，,:：、"),
            "rest": rest, "notes": notes, "ym": (y, mo)}


# ---------------------------------------------------------------- 逐行读

PAGE = re.compile(r"<!--\s*p\.(\d+)\s*-->")
SENT_END = "。！？；.!?;」』）)"
_TABLE_SEP = re.compile(r"^:?-{2,}:?$")
_LIST = re.compile(r"^(?:[-*+]\s+|\d{1,3}[、)]\s*|\d{1,3}\.\s+|>\s*)")
# 像日期起头、却没认出来的行 —— 多半是 OCR 把数字认坏了,单列出来给人看
_DATEISH = re.compile(r"^[0-9lIOo〇○零一二三四五六七八九]{3,4}\s*[年.]")


def _lines(md_text):
    """→ (行号, 页, 正文, 是不是标题)。表格拆格再拼,列表记号、加粗去掉。"""
    page = 0
    for no, line in enumerate(str(md_text or "").splitlines(), 1):
        for m in PAGE.finditer(line):
            page = int(m.group(1))
        line = PAGE.sub("", line)
        s = line.strip()
        if not s or s.startswith("<!--") or s == "---":
            yield no, page, "", False
            continue
        head = False
        if s.startswith("#"):
            head = True
            s = s.lstrip("#").strip()
        if s.startswith("|"):
            cells = [c.strip() for c in s.strip("|").split("|")]
            if all(not c or _TABLE_SEP.match(c) for c in cells):
                continue
            s = " ".join(c for c in cells if c)
        s = _LIST.sub("", s).replace("**", "").replace("__", "").strip()
        yield no, page, s, head


def _join(a, b):
    if not a:
        return b
    if a[-1:].isascii() and a[-1:].isalnum() and b[:1].isascii() and b[:1].isalnum():
        return a + " " + b
    return a + b


def parse(md_text):
    """→ {"title", "entries": [...], "loose": [...], "preamble": [...]}

    每条 entry:date / end(YYYYMMDD)、raw(原写法)、text、page、line、notes。"""
    entries, loose, pre = [], [], []
    title = ""
    ctx = None
    pending = None
    blank = False
    for no, page, s, head in _lines(md_text):
        if not s:
            blank = True
            continue
        got = lead_date(s, ctx)
        if got:
            ctx = got["ym"]
            if not got["rest"]:
                # 只有日期 —— 「1958年」「1958年(23岁)」单占一行,是底下几条的小标题
                pending = (got, page, no)
                blank = False
                continue
            notes = list(got["notes"])
            # 年份小标题上的「(23岁)」归这一年底下的头一条
            if pending and pending[0]["start"][:4] == got["start"][:4]:
                notes = [n for n in pending[0]["notes"] if n.endswith("岁")] + notes
            entries.append({"date": got["start"], "end": got["end"], "raw": got["raw"],
                            "text": got["rest"], "page": page, "line": no,
                            "notes": notes})
            pending = None
            blank = False
            continue
        if not entries and not pending:
            if head and not title:
                title = s
            else:
                pre.append(s)
            if _DATEISH.match(s):
                loose.append({"line": no, "page": page, "text": s,
                              "why": "像是日期开头,却没认出来(OCR 认错了数字?)"})
            blank = False
            continue
        if head:
            # 节标题(「一、早年」「第二章」)不接进正文,也不打断承上的年份
            blank = True
            continue
        if _DATEISH.match(s):
            loose.append({"line": no, "page": page, "text": s,
                          "why": "像是日期开头,却没认出来(OCR 认错了数字?)"})
        if pending:
            got, pg, ln = pending
            entries.append({"date": got["start"], "end": got["end"], "raw": got["raw"],
                            "text": s, "page": page or pg, "line": no,
                            "notes": list(got["notes"])})
            pending = None
            blank = False
            continue
        prev = entries[-1]
        sep = "\n" if blank and prev["text"][-1:] in SENT_END else ""
        prev["text"] = (prev["text"] + sep + s) if sep else _join(prev["text"], s)
        blank = False
    # 年份倒退:年表按时间排,倒回去一大截的多半是 OCR 认错了年份(1985 ↔ 1958)
    last = None
    for e in entries:
        y = int(e["date"][:4])
        if last is not None and y < last - 1:
            e["notes"].append("年份倒退(上一条 %d 年)—— 核一核原书" % last)
        last = max(last or y, y)
    return {"title": title, "entries": entries, "loose": loose, "preamble": pre}


# ---------------------------------------------------------------- 是谁的年表

TITLE_TAIL = re.compile(
    r"(?:同志|先生|教授|院士|女士|工程师)?(?:的)?(?:生平)?(?:大事)?"
    r"(?:年表|年谱|简谱|纪事|大事记|编年|简表|活动年表|生平)(?:简编|初编|稿|长编)?"
    r"(?:\s*[（(][^）)]*[）)])?$")
HONORIFIC = re.compile(r"(?:同志|先生|教授|院士|女士)$")
UNIT_TAIL_RE = re.compile(
    r"(?:厂|所|院|局|部|公司|集团|大学|学院|学校|中心|实验室|研究室|处|站|基地|委员会|车间|工场)$")
PERSON_WORDS = re.compile(r"出生|生于|诞生|出世|逝世|病逝|去世|病故|小学|中学|入党|毕业")


def subject_of(title, fallback=""):
    """「《王甲同志生平年表》」→ 王甲;「上海无线电十三厂大事记」→ 上海无线电十三厂。"""
    for cand in (title, fallback):
        s = re.sub(r"^#+\s*", "", str(cand or "")).strip()
        s = re.sub(r"^[0-9]{1,3}[-_.、\s]+", "", s)          # 文件名前的编号
        s = s.replace("《", "").replace("》", "").strip(" 「」『』\"'")
        s = TITLE_TAIL.sub("", s).strip(" ·・:：—-_")
        s = HONORIFIC.sub("", s).strip()
        if s:
            return s
    return ""


def guess_kind(subject, title, entries, kidx):
    """人还是单位,连同理由一并给出 —— 猜错了好知道是哪一条把它带偏的。"""
    if subject in kidx:
        return "unit", "名录里有这家「%s」" % kidx[subject]
    if UNIT_TAIL_RE.search(subject):
        return "unit", "名字收在「%s」上" % UNIT_TAIL_RE.search(subject).group(0)
    if "大事记" in title:
        return "unit", "标题是「大事记」"
    if re.search("年谱|生平", title):
        return "person", "标题含「年谱/生平」"
    if any(PERSON_WORDS.search(e["text"]) for e in entries[:6]):
        return "person", "开头几条写着出生、求学一类"
    if re.fullmatch(r"[一-龥]{2,4}", subject):
        return "person", "名字是两到四个字,像人名"
    return "unit", "猜不准,按单位算 —— 不对就加 --kind person"


# ---------------------------------------------------------------- 认单位、职务

ROLE_TAIL = (r"(?:厂长|所长|院长|局长|部长|处长|科长|主任|书记|总工程师|工程师|技术员|"
             r"研究员|设计师|技师|讲师|教授|教师|会计师|顾问|委员|代表|主席|经理|组长|"
             r"助理|主管|负责人|校长|干部|学徒|秘书|社长|总监|队长|班长|段长|工人)")
ROLE_RE = re.compile(
    r"(?:任|担任|升任|调任|兼任|出任|改任|接任|任命为|提升为|晋升为|提拔为|被任命为|"
    r"当选为?|聘为|聘任为|受聘为)"
    r"([^，。；、,;：:（）()「」\s]{0,24}?" + ROLE_TAIL + ")")
ROLE_ONLY = re.compile(r"(?:副|代理?|常务|总|首席|主任)?" + ROLE_TAIL + "$")
# 「到某厂参观」不是任职 —— 光一个「到」「进」不算
MOVE = re.compile(r"任|调|进入|进厂|进所|分配|就职|工作|筹建|创建|组建|创办|主持|负责|领导|兼|聘|"
                  r"返回|回到|下放")


# 「调回工厂」「到工厂」—— 收在「工厂」上的动宾短语,不是厂名
NOT_UNIT = re.compile(r"^(?:调回|调入|调到|调往|回到|返回|进入|到|在|去|赴|本|该|原|此|各|全|下放|下)")


def _units_in(text, kidx):
    """这段话里提到的单位:名录里有的取规范名,其余照原文 —— 名录内的排前头。"""
    known = EX.known_in(text, kidx)
    covered = [a for a, c in kidx.items() if c in known]
    other = [n for n in EX.unit_names(text)
             if n not in known and len(n) >= 4 and not NOT_UNIT.match(n)
             and not any(a in n or n in a for a in covered)]
    return known, other


def _first_at(text, name, kidx):
    """名字(连别名)在这段话里头一回出现的位置。"""
    alts = [name] + [a for a, c in kidx.items() if c == name]
    hits = [text.find(a) for a in alts if a and a in text]
    return min(hits) if hits else -1


def pick_unit(text, units, kidx):
    """几家单位里,哪一家是这回任职的那家。

    「从甲厂调任乙厂总工程师」里两家都提到了,要的是乙厂。职务前头紧挨着的那家
    最可靠;没有职务,就取最后提到的 —— 来处在前、去处在后,是常见的说法。"""
    if not units:
        return ""
    at = {u: _first_at(text, u, kidx) for u in units}
    m = ROLE_RE.search(text)
    if m:
        inside = [u for u in units if m.start(1) <= at[u] < m.end(1)]
        if inside:
            return min(inside, key=lambda u: at[u])
    return max(units, key=lambda u: at[u])


def find_role(text, units=()):
    m = ROLE_RE.search(text)
    if not m:
        return ""
    role = m.group(1)
    for u in sorted(units, key=len, reverse=True):
        if u:
            role = role.replace(u, "")
    role = re.sub(r"^(?:的|该厂|本厂|该所|本所|厂|所|院)", "", role).strip()
    if len(role) > 8 or not role:
        mm = ROLE_ONLY.search(m.group(1))
        role = mm.group(0) if mm else role
    return role


# 单位年表里「王甲任厂长」—— 只认常见的姓起头的两三个字,宁缺毋滥
SURNAMES = set(
    "王李张刘陈杨黄赵吴周徐孙马朱胡郭何高林罗郑梁谢宋唐许韩冯邓曹彭曾肖田董袁潘蒋蔡余杜"
    "叶程苏魏吕丁任沈姚卢姜崔钟谭陆汪范金石廖贾夏韦付傅白邹孟熊秦邱江尹薛闫阎段雷侯龙史"
    "陶黎贺顾毛郝龚邵万钱严覃武戴莫孔汤温康施牛樊葛邢齐乔伍庞颜倪庄聂章鲁岳翟殷詹耿焦俞"
    "左柳祝舒阮柯纪梅童凌毕季裴霍涂苗谷盛曲翁冉骆蓝游辛靳柴蒙鲍喻祁蒲滕屈饶牟艾尤穆卓缪"
    "褚娄窦戚岑费冷晏卫米柏宗瞿桂佟臧闵苟邬卞姬仇栾隋刁巫寇桑郎甄仲虞敖巩佘麻苑迟邝芮")
COMPOUND = ("欧阳", "司马", "诸葛", "上官", "司徒", "东方", "端木", "皇甫", "令狐", "慕容")
_WHO_LEFT = r"，,。；;：:、\s（(由经和与及月日年旬"
PERSON_POST = re.compile(
    r"(?:^|(?<=[" + _WHO_LEFT + r"]))(?P<who>[一-龥]{2,4}?)(?:同志)?"
    r"(?:任|担任|出任|调任|兼任|升任|接任|改任|被任命为|任命为)"
    r"(?P<role>[^，。；、,;：:（）()\s]{0,10}?" + ROLE_TAIL + ")")
APPOINT = re.compile(
    r"任命(?P<who>[一-龥]{2,4}?)(?:同志)?为(?P<role>[^，。；、,;：:（）()\s]{0,10}?" + ROLE_TAIL + ")")


def _is_name(who):
    if who[:2] in COMPOUND:
        return 3 <= len(who) <= 4
    return who[:1] in SURNAMES and 2 <= len(who) <= 3


def people_in(text):
    """单位年表里点到的任职:[(人, 职务)]。"""
    out = []
    for pat in (PERSON_POST, APPOINT):
        for m in pat.finditer(text):
            who, role = m.group("who"), m.group("role")
            if _is_name(who) and (who, role) not in out:
                out.append((who, role))
    return out


# ---------------------------------------------------------------- 单位年表里的几件大事

FOUND = re.compile(r"成立|建立|创建|创办|组建|筹建|建厂|建所|始建|开办|正式命名|挂牌")
CLOSE = re.compile(r"撤销|撤消|撤并|停办|关闭|解散|撤厂|破产|注销|停业")
RENAME = re.compile(r"(?:改名|更名|改称|易名|定名|厂名改为|所名改为)(?:为|成)?\s*[「“\"『]?"
                    r"([^，。；、,;」”\"』（(\s]{2,30})")
LINEAGE = [
    ("合资", re.compile(r"合资")),
    ("合并", re.compile(r"(?P<into>并入|合并到|合并于)|合并|合组|合二为一")),
    ("分立", re.compile(r"分出|分立|分建|析出")),
    ("划归", re.compile(r"(?P<into>划归|划入|改属|归属|隶属|移交给?)")),
]


SELF_REF = re.compile(r"\s*(?:本厂|本所|本院|本公司|该厂|该所|我厂|我所|我院)")


def _new_name(text):
    m = RENAME.search(text)
    if not m:
        return ""
    nm = m.group(1)
    tails = list(EX.TAIL_RE.finditer(nm))
    return nm[:tails[-1].end()] if tails else ""


def source_of(book, page):
    return EX.make_source(book, page)


# ---------------------------------------------------------------- 一份年表 → 各表的候选行

def analyze(md_text, name="", kidx=None, kind=None, book="", city="", start_of=None):
    """一份年表从头走到尾。

    kidx:名录里的名字 → 规范名(EX.known_index 的那种);
    start_of:{规范名: 名录里写的始建 YYYYMMDD},拿来跟年表对照。"""
    kidx = kidx or {}
    res = parse(md_text)
    # 没有标题行时,开头那句短而带「年表」字样的才当标题;一大段导言不算
    lead = next((p for p in res["preamble"][:3]
                 if len(p) <= 30 and re.search("年表|年谱|简谱|纪事|大事记|生平", p)), "")
    title = res["title"] or lead or name
    subject = subject_of(title, name)
    if not subject:
        subject = subject_of(name) or "(未名)"
    if kind not in ("person", "unit"):
        kind, why = guess_kind(subject, title + " " + name, res["entries"], kidx)
    else:
        why = "--kind 指定"
    canon = kidx.get(subject, subject)
    book = book or re.sub(r"^#+\s*", "", title).strip("《》 ") or name
    out = {"name": name, "title": title, "subject": subject, "canon": canon,
           "kind": kind, "why": why, "book": book,
           "entries": res["entries"], "loose": res["loose"], "preamble": res["preamble"],
           "people": [], "names": [], "lineage": [], "units": [], "compare": []}

    def _row(e):
        return {"年月": e["date"], "止": e["end"], "事件": e["text"],
                "出处": source_of(book, e["page"]), "注": "；".join(e["notes"]),
                "原文": (e["raw"] + " " + e["text"]).strip(), "来自": name}

    if kind == "person":
        for e in res["entries"]:
            known, other = _units_in(e["text"], kidx)
            unit = pick_unit(e["text"], known + other, kidx)
            role = find_role(e["text"], known + other + [a for a, c in kidx.items() if c in known])
            posting = bool(unit) and bool(role or MOVE.search(e["text"]))
            r = _row(e)
            r.update({"取否": "", "人物": subject, "单位": unit if posting else "",
                      "职务": role if posting else "",
                      "名录内": ("是" if unit in known else "否") if posting else "",
                      "提到的单位": "、".join(known + other)})
            e["unit"], e["role"] = r["单位"], r["职务"]
            out["people"].append(r)
        return out

    # ---- 单位
    found = next((e for e in res["entries"] if FOUND.search(e["text"])), None)
    closed = next((e for e in res["entries"] if CLOSE.search(e["text"])
                   and (not found or e["date"] >= found["date"])), None)
    if subject not in kidx:
        r = {"取否": "", "Unit": subject,
             "Start Date": found["date"] if found else "",
             "End Date": closed["date"] if closed else "",
             "Founder": found["text"] if found else "",
             "City": city or EX.city_of(subject, ""), "Source": book,
             "原文": ((found["raw"] + " " + found["text"]) if found else ""), "来自": name}
        out["units"].append(r)
    elif found and start_of is not None:
        had = str(start_of.get(canon) or "").strip()
        if had and had[:4] != found["date"][:4]:
            out["compare"].append({"来自": name, "单位": canon, "项": "始建",
                                   "名录": cndate.fmt(had), "年表": cndate.fmt(found["date"]),
                                   "出处": source_of(book, found["page"]),
                                   "原文": found["raw"] + " " + found["text"]})

    for e in res["entries"]:
        nm = _new_name(e["text"])
        if nm and nm != canon:
            out["names"].append({"取否": "", "Unit": canon, "Name": nm, "From": e["date"],
                                 "Remark": e["text"], "Source": source_of(book, e["page"]),
                                 "原文": (e["raw"] + " " + e["text"]).strip(), "来自": name})
        for rel, pat in LINEAGE:
            m = pat.search(e["text"])
            if not m:
                continue
            known, other = _units_in(e["text"], kidx)
            others = [u for u in known + other if u != canon and u != subject]
            after_k, after_o = _units_in(e["text"][m.end():], kidx)
            target = next((u for u in after_k + after_o if u != canon and u != subject), "")
            if rel == "划归" and not target:
                break        # 划归某部、某局 —— 不是单位之间的承继,只留在年表里
            into = bool(m.groupdict().get("into"))
            before_k, before_o = _units_in(e["text"][:m.start()], kidx)
            before = [u for u in before_k + before_o if u != canon and u != subject]
            # 「甲厂并入本厂」「乙所划归本所」—— 别家并进来,本单位是后继
            if into and before and (SELF_REF.match(e["text"][m.end():]) or not target):
                pre, post = "、".join(before), canon
            elif into:
                pre, post = canon, target
            else:
                pre, post = "、".join([canon] + [u for u in others if u != target]), target
            r = {"取否": "", "年月": e["date"], "关系": rel,
                 "前身": pre,
                 "后继": post,
                 "说明": e["text"], "出处": source_of(book, e["page"]),
                 "原文": (e["raw"] + " " + e["text"]).strip(), "来自": name}
            out["lineage"].append(r)
            break
        for who, role in people_in(e["text"]):
            r = _row(e)
            r.update({"取否": "", "人物": who, "单位": canon, "职务": role,
                      "名录内": "是" if subject in kidx else "否",
                      "提到的单位": canon, "注": "；".join(["据单位年表"] + e["notes"])})
            out["people"].append(r)
    return out


# ---------------------------------------------------------------- Word

KIND_ZH = {"person": "人物", "unit": "单位"}


def _fonts(doc):
    from docx.oxml.ns import qn
    from docx.shared import Pt
    for name, east, size in (("Normal", "宋体", 10.5), ("Title", "黑体", None),
                             ("Heading 1", "黑体", None), ("Heading 2", "黑体", None)):
        try:
            st = doc.styles[name]
        except KeyError:
            continue
        rf = st.element.get_or_add_rPr().get_or_add_rFonts()
        rf.set(qn("w:eastAsia"), east)
        if size:
            st.font.size = Pt(size)


def _shade(cell, fill):
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    cell._tc.get_or_add_tcPr().append(shd)


def _table(doc, head, rows, widths, flag=None):
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Cm
    t = doc.add_table(rows=1, cols=len(head))
    t.style = "Table Grid"
    hdr = t.rows[0]
    trPr = hdr._tr.get_or_add_trPr()          # 跨页时表头重印
    rep = OxmlElement("w:tblHeader")
    rep.set(qn("w:val"), "true")
    trPr.append(rep)
    for i, h in enumerate(head):
        c = hdr.cells[i]
        c.text = ""
        c.paragraphs[0].add_run(h).bold = True
        _shade(c, "D9E2F3")
    for k, r in enumerate(rows):
        cells = t.add_row().cells
        for i, v in enumerate(r):
            cells[i].text = str(v if v is not None else "")
        if flag and flag(k):
            for c in cells:
                _shade(c, "FFF2CC")
    # LibreOffice 认的是 tblGrid 里的列宽,Word 认的是格宽 —— 两处都写
    t.autofit = False
    for i, w in enumerate(widths):
        t.columns[i].width = Cm(w)
    for row in t.rows:
        for i, w in enumerate(widths):
            row.cells[i].width = Cm(w)
    return t


def _span(e):
    s = cndate.fmt(e.get("date") or e.get("年月"))
    end = e.get("end") or e.get("止")
    return s + ("–" + cndate.fmt(end) if end else "")


def add_to_docx(doc, a, first=True):
    """一份年表写进 doc。几份合成一本时,每份另起一页。"""
    if not first:
        doc.add_page_break()
    doc.add_heading(re.sub(r"^#+\s*", "", a["title"]).strip() or (a["subject"] + "年表"), 0)
    n_flag = sum(1 for e in a["entries"] if e["notes"])
    doc.add_paragraph(
        "主体:%s(%s,%s)\n来源:%s\n条目 %d 条,其中 %d 条带注;认不出的行 %d 处。生成于 %s。"
        % (a["subject"], KIND_ZH[a["kind"]], a["why"], a["name"], len(a["entries"]), n_flag,
           len(a["loose"]), _date.today().isoformat()))
    if a["preamble"]:
        for p in a["preamble"][:6]:
            doc.add_paragraph().add_run(p).italic = True

    doc.add_heading("年表", 1)
    ents = a["entries"]
    _table(doc, ["年月", "事件", "页", "注"],
           [(_span(e), e["text"], e["page"] or "", "；".join(e["notes"])) for e in ents],
           (2.4, 10.0, 1.0, 3.0), flag=lambda k: bool(ents[k]["notes"]))

    if a["kind"] == "person":
        posts = [r for r in a["people"] if r["单位"]]
        doc.add_heading("任职(据年表推定,待核)", 1)
        if posts:
            _table(doc, ["起", "单位", "职务", "名录内"],
                   [(_span(r), r["单位"], r["职务"], r["名录内"]) for r in posts],
                   (2.4, 7.6, 4.0, 2.4), flag=lambda k: posts[k]["名录内"] != "是")
        else:
            doc.add_paragraph("没认出写明单位的任职。")
    else:
        doc.add_heading("可入表的记载(待核)", 1)
        rows = []
        for r in a["units"]:
            rows.append(("新单位", r["Unit"], "始建 %s" % (cndate.fmt(r["Start Date"]) or "?")
                         + ("、终止 %s" % cndate.fmt(r["End Date"]) if r["End Date"] else "")))
        for r in a["compare"]:
            rows.append(("对不上", r["单位"], "名录写 %s,年表写 %s" % (r["名录"], r["年表"])))
        for r in a["names"]:
            rows.append(("名称沿革", cndate.fmt(r["From"]), "改称「%s」" % r["Name"]))
        for r in a["lineage"]:
            rows.append(("机构沿革", cndate.fmt(r["年月"]),
                         "%s:%s → %s" % (r["关系"], r["前身"], r["后继"] or "?")))
        for r in a["people"]:
            rows.append(("人物", cndate.fmt(r["年月"]), "%s 任 %s" % (r["人物"], r["职务"])))
        if rows:
            _table(doc, ["类", "年月 / 单位", "内容"], rows, (2.4, 4.6, 9.4))
        else:
            doc.add_paragraph("没认出可入表的记载。")

    if a["loose"]:
        doc.add_heading("认不出的行", 1)
        for l in a["loose"]:
            doc.add_paragraph("第 %d 行%s:%s —— %s"
                              % (l["line"], ("(p.%d)" % l["page"]) if l["page"] else "",
                                 l["text"], l["why"]))
    doc.add_paragraph(
        "本文件由 gaz chrono 据识别稿生成。日期折算、单位与职务都是推定,以原书为准;"
        "黄底的行带注,值得对一对原书。")


def new_docx():
    from docx import Document
    from docx.shared import Cm
    doc = Document()
    _fonts(doc)
    sec = doc.sections[0]                        # A4,版心 16.6 cm —— 表格照这个宽度排
    sec.page_width, sec.page_height = Cm(21), Cm(29.7)
    sec.left_margin = sec.right_margin = Cm(2.2)
    return doc


# ---------------------------------------------------------------- 待核工作簿

REVIEW_SHEETS = [
    ("人物", ["取否", "人物", "年月", "止", "单位", "职务", "事件", "出处", "名录内",
              "提到的单位", "注", "原文", "来自"], "people"),
    ("名称沿革", ["取否", "Unit", "Name", "From", "Remark", "Source", "原文", "来自"], "names"),
    ("机构沿革", ["取否", "年月", "前身", "关系", "后继", "说明", "出处", "原文", "来自"], "lineage"),
    ("厂所名录", ["取否", "Unit", "Start Date", "End Date", "Founder", "City", "Source", "原文",
                  "来自"], "units"),
]
ALL_COLS = ["来自", "主体", "类别", "年月", "止", "原写法", "事件", "页", "注"]
LOOSE_COLS = ["来自", "行", "页", "原文", "缘由"]
COMPARE_COLS = ["来自", "单位", "项", "名录", "年表", "出处", "原文"]
WIDTH = {"取否": 6, "人物": 9, "年月": 10, "止": 10, "单位": 24, "职务": 12, "事件": 50,
         "出处": 18, "名录内": 7, "提到的单位": 24, "注": 24, "原文": 50, "来自": 22,
         "Unit": 24, "Name": 24, "From": 10, "Remark": 40, "Source": 18,
         "前身": 24, "关系": 7, "后继": 24, "说明": 40, "Start Date": 11, "End Date": 11,
         "Founder": 40, "City": 10, "主体": 16, "类别": 6, "原写法": 14, "页": 5, "行": 6,
         "缘由": 30, "项": 6, "名录": 10, "年表": 10}

HOWTO = [
    "这本工作簿是 gaz chrono 从年表里抽出来的待核行,一张表一类。",
    "",
    "「人物」「名称沿革」「机构沿革」「厂所名录」四张:要的行「取否」写 y。",
    "格子里的字就是要写进 CN_Electronic_Industry.xlsx 的那一份 —— 认错的当场改。",
    "  · 人物:「单位」空着的是生平(出生、求学…),只在人物页上列;写了单位的是一段任职,",
    "    单位得跟名录里的名字(或别名)对得上,地图上那家的详情里才列得出这个人。",
    "    「止」不写也行:一段任职默认到此人下一段任职为止。",
    "  · 机构沿革:前身、后继都得是名录里的单位,几家用顿号隔开;关系只写合并/分立/划归/合资/更名。",
    "  · 日期写 1958、195803、1958年3月 都行,会折算成八位。",
    "",
    "「全部条目」「认不出」「对照」三张只是给你看的,读回来不读它们。",
    "黄底的行带注:日期承上条、年份倒退、OCR 疑误……值得对一对原书。",
    "",
    "核完:gaz chrono-xlsx <这本工作簿>",
]


def write_review(path, analyses):
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "说明"
    for i, line in enumerate(HOWTO, 1):
        ws.cell(row=i, column=1, value=line)
    ws.column_dimensions["A"].width = 100
    bold = Font(bold=True)
    head_fill = PatternFill("solid", fgColor="D9E2F3")
    note_fill = PatternFill("solid", fgColor="FFF2CC")
    wrap = Alignment(wrap_text=True, vertical="top")

    def sheet(title, cols, rows, freeze="C2"):
        w = wb.create_sheet(title)
        for c, h in enumerate(cols, 1):
            cell = w.cell(row=1, column=c, value=h)
            cell.font = bold
            cell.fill = head_fill
            w.column_dimensions[openpyxl.utils.get_column_letter(c)].width = WIDTH.get(h, 12)
        for r, row in enumerate(rows, 2):
            for c, h in enumerate(cols, 1):
                v = row.get(h, "")
                cell = w.cell(row=r, column=c, value="" if v is None else str(v))
                cell.alignment = wrap
                if row.get("注") and h in ("注", "年月"):
                    cell.fill = note_fill
        w.freeze_panes = freeze
        return w

    counts = {}
    for title, cols, key in REVIEW_SHEETS:
        rows = [r for a in analyses for r in a[key]]
        counts[key] = len(rows)
        sheet(title, cols, rows)
    sheet("全部条目", ALL_COLS, [
        {"来自": a["name"], "主体": a["subject"], "类别": KIND_ZH[a["kind"]],
         "年月": e["date"], "止": e["end"], "原写法": e["raw"], "事件": e["text"],
         "页": e["page"] or "", "注": "；".join(e["notes"])}
        for a in analyses for e in a["entries"]], freeze="D2")
    sheet("认不出", LOOSE_COLS, [
        {"来自": a["name"], "行": l["line"], "页": l["page"] or "", "原文": l["text"],
         "缘由": l["why"]} for a in analyses for l in a["loose"]], freeze="B2")
    sheet("对照", COMPARE_COLS, [r for a in analyses for r in a["compare"]], freeze="B2")
    wb.save(path)
    return counts


def read_review(path):
    """读回核过的工作簿:四张表里「取否」写了 y 的行。日期一律折算成八位。"""
    import openpyxl
    from .bookmd import KEEP_YES, date_cell
    wb = openpyxl.load_workbook(path, data_only=True)
    out = {"people": [], "names": [], "lineage": [], "units": []}
    seen = {}
    dates = {"年月", "止", "From", "Start Date", "End Date"}
    for title, cols, key in REVIEW_SHEETS:
        if title not in wb.sheetnames:
            continue
        ws = wb[title]
        head = [("" if c.value is None else str(c.value).strip()) for c in ws[1]]
        n = 0
        for row in ws.iter_rows(min_row=2, values_only=True):
            if all(v is None or str(v).strip() == "" for v in row):
                continue
            n += 1
            rec = {}
            for h, v in zip(head, row):
                if not h:
                    continue
                rec[h] = date_cell(v) if h in dates else ("" if v is None else str(v).strip())
            if str(rec.get("取否", "")).strip().lower() in KEEP_YES:
                out[key].append(rec)
        seen[key] = n
    return out, seen
