# -*- coding: utf-8 -*-
"""
صندوق الشباب المقيمين – زاوية سيدي فاتح
تطبيق Streamlit لتسيير الصندوق: الرصيد، الغرامات، الأداءات، المصاريف، الرسوم البيانية.
التشغيل:  streamlit run app.py
"""
import json
import sqlite3
import hashlib
from datetime import date, datetime
from io import BytesIO
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

BASE = Path(__file__).parent
DB_PATH = BASE / "caisse.db"
CONFIG_PATH = BASE / "config.json"
LOGO_PATH = BASE / "logo.png"

GREEN, GOLD, RED, SOFT = "#0e4d3a", "#b8892b", "#b3261e", "#f1ead7"
KINDS = {
    "opening": "رصيد افتتاحي",
    "penalty": "غرامة",
    "payment": "أداء",
    "expense": "مصروف",
    "income": "مدخول",
}
MONTHS = ["يناير", "فبراير", "مارس", "أبريل", "ماي", "يونيو",
          "يوليوز", "غشت", "شتنبر", "أكتوبر", "نونبر", "دجنبر"]

# ------------------------------------------------------------------ config
DEFAULT_CONFIG = {
    "title": "صندوق الشباب المقيمين",
    "subtitle": "زاوية سيدي فاتح · الطريقة القادرية البودشيشية",
    "currency": "DH",
    "treasurer": "جمال الأشقر",
    # كلمة السر الافتراضية: zawiya2026  (غيّرها من صفحة الإعدادات)
    "admin_password_sha256": hashlib.sha256("zawiya2026".encode()).hexdigest(),
}


def load_config():
    if CONFIG_PATH.exists():
        cfg = {**DEFAULT_CONFIG, **json.loads(CONFIG_PATH.read_text(encoding="utf-8"))}
    else:
        cfg = dict(DEFAULT_CONFIG)
        save_config(cfg)
    return cfg


def save_config(cfg):
    CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")


# ------------------------------------------------------------------ database
def conn():
    c = sqlite3.connect(DB_PATH, check_same_thread=False)
    c.row_factory = sqlite3.Row
    return c


def init_db():
    c = conn()
    c.executescript("""
    CREATE TABLE IF NOT EXISTS members(
        id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
        grp TEXT DEFAULT '', ord INTEGER DEFAULT 99, active INTEGER DEFAULT 1);
    CREATE TABLE IF NOT EXISTS rules(
        id INTEGER PRIMARY KEY AUTOINCREMENT, label TEXT NOT NULL,
        amount REAL NOT NULL, active INTEGER DEFAULT 1);
    CREATE TABLE IF NOT EXISTS tx(
        id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL,
        member_id INTEGER, amount REAL NOT NULL, rule_id INTEGER,
        note TEXT DEFAULT '', date TEXT NOT NULL, created_at TEXT NOT NULL);
    """)
    if c.execute("SELECT COUNT(*) FROM members").fetchone()[0] == 0:
        seed(c)
    c.commit()
    c.close()


def seed(c):
    """البيانات الأولية (يوم 14 دجنبر 2026)."""
    members = [("المنصوري عبد الله", "المجموعة الأولى"), ("السبعي عبد الرحيم", "المجموعة الأولى"),
               ("برهيش عبد المجيد", "المجموعة الثانية"), ("لصماد عبد الله", "المجموعة الثانية"),
               ("منضور الحسان", "المجموعة الثالثة"), ("أشباني حمزة", "المجموعة الثالثة"),
               ("جمال الأشقر", "أمين الصندوق")]
    for i, (n, g) in enumerate(members, 1):
        c.execute("INSERT INTO members(name, grp, ord) VALUES(?,?,?)", (n, g, i))
    c.execute("INSERT INTO rules(label, amount) VALUES(?,?)", ("عدم الاستيقاظ لصلاة الفجر", 2))
    c.execute("INSERT INTO rules(label, amount) VALUES(?,?)", ("عدم القيام بالنظافة (على المجموعة)", 10))
    now = datetime.now().isoformat(timespec="seconds")
    d0 = "2026-12-14"
    ids = {r["name"]: r["id"] for r in c.execute("SELECT id, name FROM members")}
    c.execute("INSERT INTO tx(kind, member_id, amount, note, date, created_at) VALUES(?,?,?,?,?,?)",
              ("opening", None, 560, "رصيد الصندوق عند بداية التطبيق", d0, now))
    for name, amt in [("لصماد عبد الله", 2), ("المنصوري عبد الله", 5), ("برهيش عبد المجيد", 5.5)]:
        c.execute("INSERT INTO tx(kind, member_id, amount, note, date, created_at) VALUES(?,?,?,?,?,?)",
                  ("penalty", ids[name], amt, "غرامة متبقية", d0, now))


def q(sql, params=()):
    c = conn()
    df = pd.read_sql_query(sql, c, params=params)
    c.close()
    return df


def run(sql, params=()):
    c = conn()
    c.execute(sql, params)
    c.commit()
    c.close()


def add_tx(kind, amount, d, member_id=None, rule_id=None, note=""):
    run("INSERT INTO tx(kind, member_id, amount, rule_id, note, date, created_at) VALUES(?,?,?,?,?,?,?)",
        (kind, member_id, float(amount), rule_id, note, d.isoformat() if isinstance(d, date) else d,
         datetime.now().isoformat(timespec="seconds")))


# ------------------------------------------------------------------ calculations
def load_all():
    members = q("SELECT * FROM members ORDER BY ord, name")
    rules = q("SELECT * FROM rules ORDER BY id")
    tx = q("""SELECT tx.*, members.name AS member, rules.label AS rule
              FROM tx LEFT JOIN members ON members.id = tx.member_id
              LEFT JOIN rules ON rules.id = tx.rule_id
              ORDER BY date, id""")
    tx["date"] = pd.to_datetime(tx["date"])
    return members, rules, tx


def signed_cash(row):
    if row["kind"] in ("opening", "income", "payment"):
        return row["amount"]
    if row["kind"] == "expense":
        return -row["amount"]
    return 0.0


def balances(members, tx):
    pen = tx[tx.kind == "penalty"].groupby("member_id")["amount"].sum()
    pay = tx[(tx.kind == "payment") & tx.member_id.notna()].groupby("member_id")["amount"].sum()
    out = members[["id", "name", "grp", "active"]].copy()
    out["penalties"] = out["id"].map(pen).fillna(0.0)
    out["paid"] = out["id"].map(pay).fillna(0.0)
    out["owed"] = (out["penalties"] - out["paid"]).clip(lower=0).round(2)
    return out


def fmt(x):
    x = round(float(x), 2)
    return f"{int(x)}" if x == int(x) else f"{x:.2f}"


def fdate(d):
    d = pd.Timestamp(d)
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}"


# ------------------------------------------------------------------ page
st.set_page_config(page_title="صندوق الزاوية", page_icon="💰", layout="wide")
init_db()
cfg = load_config()
CUR = cfg["currency"]

st.markdown(f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Cairo:wght@500;700;800&family=Amiri:wght@700&display=swap');
html, body, [class*="css"], .stMarkdown, .stText, label, button, input, textarea, select {{
  font-family: 'Cairo', sans-serif !important; }}
.main .block-container {{ direction: rtl; text-align: right; padding-top: 1.2rem; }}
section[data-testid="stSidebar"] > div {{ direction: rtl; text-align: right; }}
h1, h2, h3 {{ color: {GREEN}; }}
.hdr {{ background: {GREEN}; color: #fff; border-radius: 18px; padding: 18px 22px; display:flex; gap:16px; align-items:center; }}
.hdr h1 {{ color:#fff; margin:0; font-family:'Amiri',serif; font-size: 2rem; }}
.hdr p {{ color:#e8d39b; margin:0; }}
[data-testid="stMetric"] {{ background:#fff; border:1.5px solid #e4dcc6; border-top:5px solid {GOLD};
  border-radius:16px; padding:14px 16px; }}
[data-testid="stMetricValue"] {{ color:{GREEN}; font-weight:800; font-size:1.7rem; direction:ltr; text-align:right; }}
.stTabs [data-baseweb="tab-list"] {{ direction: rtl; }}
[data-testid="stDataFrame"] {{ direction: rtl; }}
</style>
""", unsafe_allow_html=True)

# ---------- login (sidebar)
if "admin" not in st.session_state:
    st.session_state.admin = False
with st.sidebar:
    if LOGO_PATH.exists():
        st.image(str(LOGO_PATH), width=110)
    st.markdown(f"### {cfg['title']}")
    if st.session_state.admin:
        st.success("✅ أنت متصل كأمين الصندوق (admin)")
        if st.button("تسجيل الخروج"):
            st.session_state.admin = False
            st.rerun()
    else:
        st.info("👁️ وضع المشاهدة فقط")
        pw = st.text_input("كلمة سر أمين الصندوق", type="password")
        if st.button("دخول"):
            if hashlib.sha256(pw.encode()).hexdigest() == cfg["admin_password_sha256"]:
                st.session_state.admin = True
                st.rerun()
            else:
                st.error("كلمة السر غير صحيحة")
ADMIN = st.session_state.admin

members, rules, tx = load_all()
tx["cash"] = tx.apply(signed_cash, axis=1) if len(tx) else 0.0
bal = balances(members, tx)
cash = float(tx["cash"].sum()) if len(tx) else 0.0
owed = float(bal["owed"].sum())
active = members[members.active == 1]
member_names = dict(zip(active["name"], active["id"]))

st.markdown(f"""<div class="hdr"><div><h1>{cfg['title']}</h1><p>{cfg['subtitle']}</p></div></div>""",
            unsafe_allow_html=True)
st.write("")

c1, c2, c3, c4 = st.columns(4)
c1.metric("💰 الموجود في الصندوق", f"{fmt(cash)} {CUR}")
c2.metric("⏳ غرامات لم تُؤدَّ", f"{fmt(owed)} {CUR}")
c3.metric("🎯 المجموع بعد أداء الجميع", f"{fmt(cash + owed)} {CUR}")
month_start = pd.Timestamp(date.today().replace(day=1))
exp_month = tx[(tx.kind == "expense") & (tx.date >= month_start)]["amount"].sum() if len(tx) else 0
c4.metric("🧴 مصاريف هذا الشهر", f"{fmt(exp_month)} {CUR}")

tabs = ["📊 الرسوم البيانية", "👥 الأعضاء", "📜 السجل", "⚖️ القوانين"]
if ADMIN:
    tabs = ["➕ تسجيل عملية"] + tabs + ["⚙️ الإعدادات"]
T = dict(zip(tabs, st.tabs(tabs)))

# ---------- admin: operations
if ADMIN:
    with T["➕ تسجيل عملية"]:
        op = st.radio("نوع العملية", ["غرامة", "أداء", "مصروف", "مدخول / مساهمة"], horizontal=True)
        if op == "غرامة":
            with st.form("pen", clear_on_submit=True):
                rule_opts = {f"{r.label} — {fmt(r.amount)} {CUR}": r for r in rules[rules.active == 1].itertuples()}
                rule_key = st.selectbox("السبب", list(rule_opts) + ["أخرى (مبلغ يدوي)"])
                all_m = st.checkbox("الجميع")
                who = st.multiselect("الأعضاء المعنيّون", list(member_names), disabled=all_m)
                a, b = st.columns(2)
                default_amt = float(rule_opts[rule_key].amount) if rule_key in rule_opts else 0.0
                amt = a.number_input(f"المبلغ لكل عضو ({CUR})", min_value=0.0, step=0.5, value=default_amt,
                                     help="يُملأ تلقائياً من القانون؛ يمكنك تغييره")
                d = b.date_input("التاريخ", value=date.today())
                paid = st.checkbox("أدّوا المبلغ في الحين (يدخل الصندوق مباشرة)")
                note = st.text_input("ملاحظة", placeholder="مثال: الفجر يوم الأحد")
                if st.form_submit_button("حفظ الغرامة", type="primary"):
                    targets = list(member_names) if all_m else who
                    if not targets or amt <= 0:
                        st.error("اختر عضواً واحداً على الأقل وأدخل مبلغاً")
                    else:
                        r = rule_opts.get(rule_key)
                        label = note or (r.label if r else "غرامة")
                        for n in targets:
                            add_tx("penalty", amt, d, member_names[n], r.id if r else None, label)
                            if paid:
                                add_tx("payment", amt, d, member_names[n], None, "أداء الغرامة: " + label)
                        st.success(f"تم تسجيل الغرامة لـ {len(targets)} عضو")
                        st.rerun()
            st.caption("ملاحظة: عند تغيير السبب، اضغط Enter أو غيّر المبلغ يدوياً إن لزم.")
        elif op == "أداء":
            debtors = bal[(bal.owed > 0) & (bal.active == 1)]
            with st.form("pay", clear_on_submit=True):
                labels = {f"{r.name} — عليه {fmt(r.owed)} {CUR}": r for r in debtors.itertuples()}
                pick = st.selectbox("العضو", list(labels) or ["لا أحد عليه شيء"])
                r = labels.get(pick)
                a, b = st.columns(2)
                amt = a.number_input(f"المبلغ المؤدّى ({CUR})", min_value=0.0, step=0.5,
                                     value=float(r.owed) if r is not None else 0.0)
                d = b.date_input("التاريخ", value=date.today())
                if st.form_submit_button("حفظ الأداء", type="primary") and r is not None and amt > 0:
                    add_tx("payment", amt, d, int(r.id), None, "")
                    st.success("تم تسجيل الأداء")
                    st.rerun()
        else:
            kind = "expense" if op == "مصروف" else "income"
            with st.form("money", clear_on_submit=True):
                a, b = st.columns(2)
                amt = a.number_input(f"المبلغ ({CUR})", min_value=0.0, step=0.5)
                d = b.date_input("التاريخ", value=date.today())
                who = st.selectbox("العضو (اختياري)", ["—"] + list(member_names))
                note = st.text_input("البيان", placeholder="مثال: مواد التنظيف، صابون، ورق المرحاض")
                if st.form_submit_button("حفظ", type="primary"):
                    if amt <= 0 or not note:
                        st.error("أدخل المبلغ والبيان")
                    else:
                        add_tx(kind, amt, d, member_names.get(who), None, note)
                        st.success("تم الحفظ")
                        st.rerun()

# ---------- charts
with T["📊 الرسوم البيانية"]:
    if tx.empty:
        st.info("لا توجد عمليات بعد")
    else:
        layout = dict(font=dict(family="Cairo"), margin=dict(l=10, r=10, t=40, b=10),
                      plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)")
        # 1) evolution of the cash box
        daily = tx.groupby("date")["cash"].sum().cumsum().reset_index()
        fig = px.area(daily, x="date", y="cash", title="تطور رصيد الصندوق",
                      labels={"date": "التاريخ", "cash": f"الرصيد ({CUR})"})
        fig.update_traces(line_color=GREEN, fillcolor="rgba(14,77,58,.15)", mode="lines+markers")
        fig.update_layout(**layout)
        span = (daily.date.max() - daily.date.min()).days
        fig.update_xaxes(tickformat="%d/%m/%Y", dtick=86400000 if span < 15 else None,
                         range=[daily.date.min() - pd.Timedelta(days=1), daily.date.max() + pd.Timedelta(days=1)])
        st.plotly_chart(fig, use_container_width=True)

        a, b = st.columns(2)
        # 2) owed per member
        ow = bal[bal.owed > 0].sort_values("owed")
        fig = px.bar(ow, x="owed", y="name", orientation="h", title="المبالغ المتبقية على كل عضو",
                     labels={"owed": CUR, "name": ""}, text="owed")
        fig.update_traces(marker_color=RED, texttemplate="%{text} " + CUR)
        fig.update_layout(**layout)
        if ow.empty:
            a.success("✅ لا توجد مبالغ متبقية")
        else:
            a.plotly_chart(fig, use_container_width=True)
        # 3) penalties by rule
        pen = tx[tx.kind == "penalty"].copy()
        pen["سبب"] = pen["rule"].fillna("أخرى / متبقية")
        by_rule = pen.groupby("سبب")["amount"].sum().reset_index()
        fig = px.pie(by_rule, names="سبب", values="amount", hole=.55, title="الغرامات حسب السبب",
                     color_discrete_sequence=[GREEN, GOLD, RED, "#6b8f7f", "#d9b45a"])
        fig.update_layout(**layout)
        b.plotly_chart(fig, use_container_width=True)

        a, b = st.columns(2)
        # 4) total penalties per member (all time) – paid vs unpaid
        pm = bal[bal.penalties > 0].sort_values("penalties")
        fig = go.Figure([
            go.Bar(y=pm.name, x=pm.paid.clip(upper=pm.penalties), name="مؤدّاة", orientation="h", marker_color=GREEN),
            go.Bar(y=pm.name, x=pm.owed, name="متبقية", orientation="h", marker_color=RED),
        ])
        fig.update_layout(barmode="stack", title="مجموع الغرامات لكل عضو", **layout)
        a.plotly_chart(fig, use_container_width=True)
        # 5) monthly flows
        m = tx[tx.kind.isin(["penalty", "payment", "expense", "income"])].copy()
        m["الشهر"] = m.date.dt.month.map(lambda i: MONTHS[i - 1]) + " " + m.date.dt.year.astype(str)
        m["النوع"] = m.kind.map(KINDS)
        mm = m.groupby(["الشهر", "النوع"], sort=False)["amount"].sum().reset_index()
        fig = px.bar(mm, x="الشهر", y="amount", color="النوع", barmode="group", title="الحركة الشهرية",
                     labels={"amount": CUR},
                     color_discrete_map={"غرامة": RED, "أداء": GREEN, "مصروف": GOLD, "مدخول": "#6b8f7f"})
        fig.update_layout(**layout)
        b.plotly_chart(fig, use_container_width=True)

# ---------- members
with T["👥 الأعضاء"]:
    view = bal[bal.active == 1][["name", "grp", "penalties", "paid", "owed"]].rename(columns={
        "name": "العضو", "grp": "المجموعة", "penalties": f"مجموع الغرامات ({CUR})",
        "paid": f"المؤدّى ({CUR})", "owed": f"المتبقي ({CUR})"})
    st.dataframe(view, hide_index=True, use_container_width=True)
    if ADMIN:
        st.markdown("#### تعديل الأعضاء")
        edited = st.data_editor(
            members[["id", "name", "grp", "ord", "active"]],
            column_config={"id": None, "name": "الاسم", "grp": "المجموعة", "ord": "الترتيب",
                           "active": st.column_config.CheckboxColumn("نشط")},
            num_rows="dynamic", hide_index=True, use_container_width=True, key="med")
        if st.button("حفظ تعديلات الأعضاء"):
            c = conn()
            for r in edited.itertuples():
                if not isinstance(r.name, str) or not r.name.strip():
                    continue
                if pd.isna(r.id):
                    c.execute("INSERT INTO members(name, grp, ord, active) VALUES(?,?,?,?)",
                              (r.name.strip(), r.grp or "", int(r.ord or 99), int(bool(r.active))))
                else:
                    c.execute("UPDATE members SET name=?, grp=?, ord=?, active=? WHERE id=?",
                              (r.name.strip(), r.grp or "", int(r.ord or 99), int(bool(r.active)), int(r.id)))
            c.commit()
            c.close()
            st.success("تم الحفظ")
            st.rerun()
        st.caption("لا تحذف عضواً له عمليات: أزل علامة «نشط» فقط.")

# ---------- log
with T["📜 السجل"]:
    a, b, c = st.columns(3)
    fm = a.selectbox("العضو", ["الكل"] + list(members.name))
    fk = b.selectbox("النوع", ["الكل"] + list(KINDS.values()))
    rng = c.date_input("الفترة", value=(tx.date.min().date(), date.today()) if len(tx) else (date.today(), date.today()))
    log = tx.copy()
    if fm != "الكل":
        log = log[log.member == fm]
    if fk != "الكل":
        log = log[log.kind.map(KINDS) == fk]
    if isinstance(rng, tuple) and len(rng) == 2:
        log = log[(log.date >= pd.Timestamp(rng[0])) & (log.date <= pd.Timestamp(rng[1]))]
    show = log.sort_values(["date", "id"], ascending=False).assign(
        التاريخ=lambda d: d.date.map(fdate), النوع=lambda d: d.kind.map(KINDS),
        العضو=lambda d: d.member.fillna("—"), المبلغ=lambda d: d.amount.map(fmt) + f" {CUR}",
        البيان=lambda d: d.note.fillna(""))
    st.dataframe(show[["id", "التاريخ", "النوع", "العضو", "المبلغ", "البيان"]],
                 hide_index=True, use_container_width=True, column_config={"id": "رقم"})

    out = log[["date", "kind", "member", "amount", "rule", "note"]].copy()
    out["kind"] = out["kind"].map(KINDS)
    out.columns = ["التاريخ", "النوع", "العضو", "المبلغ", "القانون", "البيان"]
    buf = BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        out.to_excel(w, sheet_name="السجل", index=False)
        bal[["name", "penalties", "paid", "owed"]].rename(columns={
            "name": "العضو", "penalties": "الغرامات", "paid": "المؤدّى", "owed": "المتبقي"}).to_excel(
            w, sheet_name="الأعضاء", index=False)
    st.download_button("⬇️ تحميل السجل (Excel)", buf.getvalue(), f"caisse_{date.today()}.xlsx")

    if ADMIN and len(tx):
        with st.expander("🗑️ حذف عملية خاطئة"):
            tid = st.number_input("رقم العملية (العمود «رقم»)", min_value=1, step=1)
            if st.button("حذف نهائي", type="secondary"):
                run("DELETE FROM tx WHERE id=?", (int(tid),))
                st.success(f"تم حذف العملية رقم {int(tid)}")
                st.rerun()

    lines = [f"💰 {cfg['title']}", f"📅 {fdate(date.today())}", "",
             f"الموجود في الصندوق: {fmt(cash)} {CUR}", f"غرامات لم تُؤدَّ: {fmt(owed)} {CUR}",
             f"المجموع بعد الأداء: {fmt(cash + owed)} {CUR}", ""]
    debt = bal[bal.owed > 0]
    lines += (["المبالغ المتبقية:"] + [f"▪️ {r.name} : {fmt(r.owed)} {CUR}" for r in debt.itertuples()]
              if len(debt) else ["لا توجد مبالغ متبقية ✅"])
    with st.expander("📋 ملخص جاهز للصق في واتساب"):
        st.code("\n".join(lines), language=None)

# ---------- rules
with T["⚖️ القوانين"]:
    for r in rules[rules.active == 1].itertuples():
        st.markdown(f"- **{r.label}** : `{fmt(r.amount)} {CUR}`")
    if ADMIN:
        st.markdown("#### تعديل القوانين")
        er = st.data_editor(rules[["id", "label", "amount", "active"]],
                            column_config={"id": None, "label": "القانون", "amount": f"الغرامة ({CUR})",
                                           "active": st.column_config.CheckboxColumn("مفعّل")},
                            num_rows="dynamic", hide_index=True, use_container_width=True, key="red")
        if st.button("حفظ القوانين"):
            c = conn()
            for r in er.itertuples():
                if not isinstance(r.label, str) or not r.label.strip():
                    continue
                if pd.isna(r.id):
                    c.execute("INSERT INTO rules(label, amount, active) VALUES(?,?,?)",
                              (r.label.strip(), float(r.amount or 0), int(bool(r.active) if not pd.isna(r.active) else 1)))
                else:
                    c.execute("UPDATE rules SET label=?, amount=?, active=? WHERE id=?",
                              (r.label.strip(), float(r.amount or 0), int(bool(r.active)), int(r.id)))
            c.commit()
            c.close()
            st.success("تم الحفظ")
            st.rerun()

# ---------- settings
if ADMIN:
    with T["⚙️ الإعدادات"]:
        with st.form("cfg"):
            t = st.text_input("عنوان التطبيق", cfg["title"])
            s = st.text_input("العنوان الفرعي", cfg["subtitle"])
            cur = st.text_input("العملة", cfg["currency"])
            tr = st.text_input("أمين الصندوق", cfg["treasurer"])
            npw = st.text_input("كلمة سر جديدة (اتركها فارغة إن لم تُرد تغييرها)", type="password")
            if st.form_submit_button("حفظ الإعدادات", type="primary"):
                cfg.update(title=t, subtitle=s, currency=cur, treasurer=tr)
                if npw:
                    cfg["admin_password_sha256"] = hashlib.sha256(npw.encode()).hexdigest()
                save_config(cfg)
                st.success("تم الحفظ")
                st.rerun()
        st.markdown("#### نسخة احتياطية")
        st.download_button("⬇️ تحميل قاعدة البيانات (caisse.db)", DB_PATH.read_bytes(), "caisse_backup.db")
        up = st.file_uploader("استرجاع نسخة احتياطية (.db)", type=["db"])
        if up and st.button("استرجاع (سيستبدل البيانات الحالية)"):
            DB_PATH.write_bytes(up.getvalue())
            st.success("تم الاسترجاع")
            st.rerun()

st.caption(f"أمين الصندوق: {cfg['treasurer']} · الأعضاء يشاهدون فقط، وأمين الصندوق وحده يسجّل العمليات")
