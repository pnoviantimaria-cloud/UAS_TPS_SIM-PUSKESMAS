import io, json, pathlib
from datetime import date, timedelta
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import streamlit.components.v1 as components
from netviz import network_svg, num
from core import (cpm, pert, validate, apply_changes, apply_delays, apply_leads, max_lead, explain, compare, parse_pred,
                  create_activity, update_activity, delete_activity, dependents,
                  slack_paths, slack_steps)

st.set_page_config(page_title="SIM Proyek PERT-CPM", layout="wide", page_icon="📊")

st.markdown("""<style>
@import url('https://fonts.googleapis.com/css2?family=Poppins:wght@400;500;600;700&display=swap');
html, body, [class*="css"] { font-family: 'Poppins', sans-serif; }
.stApp { background: linear-gradient(180deg,#fff6fa 0%,#ffeaf3 100%); }
[data-testid="stSidebar"] { background: linear-gradient(180deg,#be185d 0%,#ec4899 60%,#f9a8d4 100%); }
[data-testid="stSidebar"] * { color: #fff !important; }
[data-testid="stSidebar"] [role="radiogroup"] label { background: rgba(255,255,255,.14); border-radius: 12px; padding: 8px 12px; margin-bottom: 6px; transition: .2s; }
[data-testid="stSidebar"] [role="radiogroup"] label:hover { background: rgba(255,255,255,.3); transform: translateX(4px); }
h1 { background: linear-gradient(90deg,#be185d,#ec4899,#f472b6); -webkit-background-clip: text; -webkit-text-fill-color: transparent; font-weight: 700 !important; }
h2, h3 { color: #9d174d !important; }
[data-testid="stMetric"] { background: #fff; border: 1px solid #fbcfe8; border-left: 6px solid #ec4899; border-radius: 16px; padding: 14px 18px; box-shadow: 0 6px 18px rgba(236,72,153,.15); }
[data-testid="stMetricValue"] { color: #be185d; font-weight: 700; font-size: clamp(1.4rem, 2.2vw, 2.25rem); }
[data-testid="stMetricValue"] > div, [data-testid="stMetricLabel"] > div, [data-testid="stMetricLabel"] p { overflow: visible !important; text-overflow: clip !important; white-space: normal !important; word-break: break-word; }
.stButton > button, .stDownloadButton > button { background: linear-gradient(90deg,#ec4899,#f472b6); color: #fff; border: 0; border-radius: 999px; padding: .5rem 1.4rem; font-weight: 600; box-shadow: 0 4px 12px rgba(236,72,153,.35); transition: .2s; }
.stButton > button:hover, .stDownloadButton > button:hover { transform: translateY(-2px); box-shadow: 0 8px 20px rgba(236,72,153,.45); color: #fff; }
[data-testid="stDataFrame"], .stPlotlyChart { background: #fff; border-radius: 16px; padding: 6px; box-shadow: 0 6px 18px rgba(236,72,153,.12); }
[data-testid="stExpander"] { background: #fff; border: 1px solid #fbcfe8; border-radius: 14px; }
[data-testid="stAlert"] { border-radius: 14px; }
.hero { background: linear-gradient(120deg,#be185d,#ec4899 55%,#f9a8d4); color: #fff; padding: 26px 32px; border-radius: 22px; margin-bottom: 18px; box-shadow: 0 10px 28px rgba(190,24,93,.3); }
.hero h2 { color: #fff !important; margin: 0; } .hero p { margin: 6px 0 0; opacity: .92; }
.badge { display:inline-block; background: rgba(255,255,255,.22); border-radius: 999px; padding: 3px 14px; margin: 10px 6px 0 0; font-size: .85rem; }
</style>""", unsafe_allow_html=True)
DATA = pathlib.Path(__file__).parent / "data"
CRIT, SOFT, INK = "#db2777", "#f9a8d4", "#4a1d33"   # kritis = pink sedang (teks putih terbaca), nonkritis = pink muda (teks gelap)
CRIT_TXT, SOFT_TXT = "#ffffff", "#4a1d33"
def txt_color(is_crit): return CRIT_TXT if is_crit else SOFT_TXT
COLS = ["id", "nama", "pred", "dur", "a", "m", "b"]
SIM_SCEN = {"Skenario 1 – Tunda aktivitas non-kritis (masih dalam slack)": dict(no="1", pref="G", kind="tunda", n=2),
            "Skenario 2 – Tunda aktivitas non-kritis (melebihi slack)": dict(no="2", pref="G", kind="tunda", n=5),
            "Skenario 3 – Tunda aktivitas kritis": dict(no="3", pref="I", kind="tunda", n=3)}

def run_sim(acts, base, kind, k, n):
    """Satu simulasi; DURASI aktivitas tidak pernah diubah, hanya waktu mulai.
    kind='tunda': mulai aktivitas k ditunda n hari. kind='majukan': mulai aktivitas k dimajukan n hari (tumpang tindih dengan predecessor)."""
    b = base[0].set_index("ID"); k = k.upper(); es0, d0 = float(b.loc[k, "ES"]), num(b.loc[k, "Durasi"])
    if kind == "tunda":
        delays, leads = {k: es0 + n}, {}; sdf = apply_delays(acts, delays)
        desk = f"{k} ditunda {num(n)} hari: mulai hari ke-{num(es0)} → {num(es0 + n)} (durasi tetap {d0})"
    else:
        delays, leads = {}, {k: n}; sdf = apply_leads(acts, leads)
        desk = f"{k} dipercepat {num(n)} hari: mulai hari ke-{num(es0)} → {num(es0 - n)} (durasi tetap {d0})"
    sim = cpm(sdf)
    return dict(delays=delays, leads=leads, sdf=sdf, sim=sim, cmp=compare(base, sim), deskripsi=desk,
                alasan=explain(base, sim, delays, P["satuan"], None, leads), pert=pert(sdf, P["target"]))

def sim_pool(base_res, no):
    """S1: non-kritis, slack >= 1 (bisa ditunda tanpa melebihi slack); S2: non-kritis ber-slack (ditunda melebihi slack); S3: aktivitas kritis."""
    b = base_res.set_index("ID")
    if no == "1": return [k for k in b.index if not b.loc[k, "Kritis"] and b.loc[k, "Slack"] >= 1]
    if no == "2": return [k for k in b.index if not b.loc[k, "Kritis"] and b.loc[k, "Slack"] > 0]
    return [k for k in b.index if b.loc[k, "Kritis"]]

def sim_n_range(sl, no):
    """Rentang jumlah hari tunda yang valid: S1 <= slack, S2 > slack, S3 bebas (slack 0)."""
    import math
    if no == "1": return 1.0, float(math.floor(sl + 1e-9))
    if no == "2": return float(math.floor(sl + 1e-9) + 1), None
    return 1.0, None

def ringkas_perubahan(base, R):
    """Daftar 'yang berubah' dan 'yang tidak berubah' untuk satu skenario (untuk Simulasi dan Laporan)."""
    (b, T, p0) = base; (sres, sT, p1) = R["sim"]; mm = R["cmp"][0]
    k = list(R["delays"])[0]
    f = lambda x: f"{x:.2f}".rstrip("0").rstrip(".") if abs(x - round(x)) > 1e-9 else str(int(round(x)))
    geser = mm[(mm["Δ Mulai"].abs() > 1e-9) | (mm["Δ Selesai"].abs() > 1e-9)]
    tetap = mm[~mm.ID.isin(geser.ID)]
    j0, j1 = {"→".join(p) for p in p0}, {"→".join(p) for p in p1}
    ubah, tdk = [], []
    (ubah if abs(sT - T) > 1e-9 else tdk).append(f"Durasi proyek {f(T)} → {f(sT)} {P['satuan']}" + (f" ({sT - T:+g})." if abs(sT - T) > 1e-9 else " (tetap)."))
    (tdk if j0 == j1 else ubah).append("Jalur kritis " + ("tetap: " if j0 == j1 else "berubah: ") + "; ".join(sorted(j0)) + ("." if j0 == j1 else " → " + "; ".join(sorted(j1)) + "."))
    if len(geser): ubah.append(f"Jadwal bergeser pada {len(geser)} aktivitas: " + ", ".join(geser.ID) + ".")
    if len(tetap): tdk.append(f"Jadwal tidak berubah pada {len(tetap)} aktivitas: " + ", ".join(tetap.ID) + ".")
    dsl = mm[mm["Δ Slack"].abs() > 1e-9]
    if len(dsl): ubah.append("Slack berubah pada: " + ", ".join(f"{r.ID} ({f(r['Slack awal'])} → {f(r['Slack simulasi'])})" for _, r in dsl.iterrows()) + ".")
    else: tdk.append("Slack seluruh aktivitas tidak berubah.")
    st_ = mm[mm.Status != "-"]
    if len(st_): ubah.append("Status kritis berubah: " + ", ".join(f"{r.ID} ({r.Status.lower()})" for _, r in st_.iterrows()) + ".")
    else: tdk.append("Tidak ada aktivitas yang berganti status kritis/non-kritis.")
    tdk.append(f"Durasi setiap aktivitas (termasuk {k}) tetap; yang digeser hanya waktu mulai {k}.")
    return ubah, tdk

def run_scenarios(acts, base, saved):
    """Jalankan 3 skenario baku (atau parameter yang disimpan pengguna) untuk laporan."""
    out = []
    for name, sp in SIM_SCEN.items():
        pool = sim_pool(base[0], sp["no"])
        if not pool: continue
        sv = saved.get(sp["no"]) or {}
        k = sv.get("act") if sv.get("act") in pool else (sp["pref"] if sp["pref"] in pool else pool[0])
        sl = float(base[0].set_index("ID").loc[k, "Slack"]); lo, hi = sim_n_range(sl, sp["no"])
        n = sv.get("n", sp["n"]) if sv.get("act") == k else sp["n"]
        n = max(lo, min(n, hi)) if hi else max(lo, n)
        r = run_sim(acts, base, sp["kind"], k, n); r["nama"] = name; r["no"] = sp["no"]; out.append(r)
    return out

def load(path_or_obj):
    j = path_or_obj if isinstance(path_or_obj, dict) else json.load(open(path_or_obj, encoding="utf-8"))
    st.session_state.proj = j["project"]
    st.session_state.acts = pd.DataFrame(j["activities"])[COLS]

if "proj" not in st.session_state:
    load(DATA / "sample_project.json")
P, ACTS = st.session_state.proj, st.session_state.acts
unit = P["satuan"]

def start_date(x): return date.fromisoformat(P["mulai"]) + timedelta(days=int(x) * (7 if unit == "minggu" else 1))

def analyze(df):
    base = cpm(df); pr = pert(df, P["target"]); return base, pr

def theme(fig):
    fig.update_layout(font=dict(family="Poppins, sans-serif", color=INK), paper_bgcolor="rgba(0,0,0,0)",
                      plot_bgcolor="#fff", margin=dict(l=10, r=10, t=50, b=10), title_font=dict(size=16, color="#9d174d"))
    fig.update_xaxes(gridcolor="#fce7f3"); fig.update_yaxes(gridcolor="#fce7f3")
    return fig

LATE, LATE_SOFT = "#6d28d9", "#c4b5fd"      # Gantt LS-LF: ungu (kritis) / ungu muda (nonkritis)

UNIT_ABBR = {"minggu": "mgg", "hari": "hr", "bulan": "bln"}

def gantt(res, title, ref=None, kind="ES-EF"):
    """Gantt Chart bergaya diagram batang datar: sumbu waktu di atas, garis grid tiap satuan,
    label durasi di dalam batang, legenda di bawah. kind='ES-EF' (tercepat) atau 'LS-LF' (terlambat)."""
    import math
    s_col, e_col = kind.split("-")
    c_crit, c_soft = (CRIT, SOFT) if kind == "ES-EF" else (LATE, LATE_SOFT)
    r = res.iloc[::-1]
    lab = (r.ID + " · " + r.Aktivitas).tolist()
    abbr = UNIT_ABBR.get(unit, unit)
    fig = go.Figure()
    for is_crit, name, color in ((True, "Jalur kritis", c_crit), (False, "Non-kritis", c_soft)):
        d = r[r.Kritis.astype(bool) == is_crit]
        if d.empty:
            fig.add_bar(y=[None], x=[None], name=name, marker_color=color, orientation="h")  # tetap muncul di legenda
            continue
        fig.add_bar(y=(d.ID + " · " + d.Aktivitas), x=d.Durasi, base=d[s_col], orientation="h", name=name, marker_color=color,
                    text=[f"{x:g} {abbr}" for x in d.Durasi], textposition="inside", insidetextanchor="middle",
                    textfont=dict(color=txt_color(is_crit), size=12, family="Poppins, sans-serif"),
                    customdata=list(zip(d[s_col], d[e_col], d.Durasi, d.Slack)),
                    hovertemplate=f"%{{y}}<br>{s_col} %{{customdata[0]}} | {e_col} %{{customdata[1]}} | Durasi %{{customdata[2]}} | Slack %{{customdata[3]}}<extra></extra>")
    if ref is not None:  # jadwal awal sebagai garis penanda
        rr = ref.set_index("ID").loc[r.ID]
        fig.add_scatter(y=lab, x=rr[e_col], mode="markers", name="Selesai (awal)",
                        marker=dict(symbol="line-ns", size=16, color="black", line_width=2))
    T_ = float(max(res[e_col].max(), ref[e_col].max() if ref is not None else 0))
    fig.update_layout(title=dict(text=title, y=0.98, yanchor="top"), height=150 + 40 * len(r), barmode="overlay", bargap=.3,
                      showlegend=True, legend=dict(orientation="h", x=0, y=-0.02, yanchor="top", itemsizing="constant"))
    theme(fig)
    fig.update_layout(margin=dict(l=10, r=20, t=100, b=60))
    fig.update_xaxes(side="top", title=dict(text=f"{unit.capitalize()} ke-", standoff=6), range=[0, math.ceil(T_) + 2],
                     tick0=0, dtick=1 if T_ <= 36 else math.ceil(T_ / 36), showgrid=True, gridcolor="#e5e7eb",
                     showline=True, linecolor="#4a1d33", ticks="outside", zeroline=False)
    fig.update_yaxes(categoryorder="array", categoryarray=lab, showgrid=False, showline=True, linecolor="#4a1d33", ticks="outside", automargin=True)
    return fig

def gantt_both(res, title):
    """Gantt gabungan: tiap aktivitas punya 2 batang (ES-EF dan LS-LF) agar rentang slack terlihat."""
    r = res.iloc[::-1]; lab = r.ID + " · " + r.Aktivitas
    fig = go.Figure()
    fig.add_bar(y=lab, x=r.Durasi, base=r.LS, orientation="h", name="LS–LF (terlambat)", marker_color=[LATE if k else LATE_SOFT for k in r.Kritis],
                text=[f"{a:g}→{b:g}" for a, b in zip(r.LS, r.LF)], textposition="inside", insidetextanchor="middle",
                textfont=dict(color=[txt_color(k) for k in r.Kritis], size=11), hovertemplate="%{y}<br>LS→LF %{text}<extra></extra>")
    fig.add_bar(y=lab, x=r.Durasi, base=r.ES, orientation="h", name="ES–EF (tercepat)", marker_color=[CRIT if k else SOFT for k in r.Kritis],
                text=[f"{a:g}→{b:g}" for a, b in zip(r.ES, r.EF)], textposition="inside", insidetextanchor="middle",
                textfont=dict(color=[txt_color(k) for k in r.Kritis], size=11), hovertemplate="%{y}<br>ES→EF %{text}<extra></extra>")
    fig.update_layout(title=title, barmode="group", height=120 + 52 * len(r), bargap=.2,
                      xaxis_title=f"Waktu ({unit}) sejak mulai {P['mulai']}", legend=dict(orientation="h", y=1.08))
    return theme(fig)

def slack_path_fig(sp, T):
    """Diagram jalur slack: tiap baris = 1 jalur. Batang penuh = aktivitas berurutan pada jalur itu,
    batang arsir di ujung kanan = slack jalur (T - durasi jalur)."""
    fig = go.Figure(); n = len(sp)
    for i, r in enumerate(sp.itertuples()):
        y = f"Jalur {i + 1}" + ("  ★ kritis" if r.Kritis else f"  (slack {r.SlackJalur:g})")
        t = 0.0
        for a in r.Path:
            d = float(cp.set_index("ID").Durasi[a]); k = bool(cp.set_index("ID").Kritis[a])
            fig.add_bar(y=[y], x=[d], base=[t], orientation="h", showlegend=False, text=[a], textposition="inside", insidetextanchor="middle",
                        marker=dict(color=CRIT if r.Kritis else SOFT, line=dict(color="#fff", width=2)),
                        textfont=dict(color=txt_color(r.Kritis), size=12),
                        hovertemplate=f"{a}: durasi {d:g}<br>mulai {t:g} → selesai {t + d:g} (dalam jalur ini)<extra></extra>")
            t += d
        if r.SlackJalur > 1e-9:
            fig.add_bar(y=[y], x=[r.SlackJalur], base=[t], orientation="h", showlegend=False, text=[f"slack {r.SlackJalur:g}"], textposition="inside",
                        insidetextanchor="middle", textfont=dict(color=INK, size=11),
                        marker=dict(color="#fff", line=dict(color=CRIT, width=1.5), pattern=dict(shape="/", fgcolor="#f9a8d4", bgcolor="#fff")),
                        hovertemplate=f"Slack jalur = {T:g} − {t:g} = {r.SlackJalur:g}<extra></extra>")
    fig.add_vline(x=T, line_dash="dash", line_color=CRIT, annotation_text=f"Durasi proyek = {T:g}", annotation_position="top")
    fig.update_layout(title="Diagram Jalur Slack (batang arsir = slack jalur)", barmode="overlay", bargap=.3,
                      height=140 + 34 * n, xaxis_title=f"Waktu ({unit})", xaxis_range=[0, T * 1.04],
                      yaxis=dict(autorange="reversed"))
    return theme(fig)

def slack_activity_fig(res, T):
    """Slack per aktivitas: batang penuh = ES→EF, batang arsir = slack (EF→LF), garis = durasi proyek."""
    r = res.sort_values(["ES", "ID"]).iloc[::-1]; lab = r.ID + " · " + r.Aktivitas
    fig = go.Figure()
    fig.add_bar(y=lab, x=r.Durasi, base=r.ES, orientation="h", name="Durasi aktivitas (ES→EF)",
                marker_color=[CRIT if k else SOFT for k in r.Kritis], text=r.ID, textposition="inside", insidetextanchor="middle",
                textfont=dict(color=[txt_color(k) for k in r.Kritis], size=12),
                hovertemplate="%{y}<br>ES→EF = %{base} → %{customdata}<extra></extra>", customdata=r.EF)
    fig.add_bar(y=lab, x=r.Slack, base=r.EF, orientation="h", name="Slack (EF→LF)", text=[f"slack {x:g}" if x > 1e-9 else "" for x in r.Slack],
                textposition="inside", insidetextanchor="middle", textfont=dict(color=INK, size=11),
                marker=dict(color="#fff", line=dict(color=CRIT, width=1), pattern=dict(shape="/", fgcolor="#f9a8d4", bgcolor="#fff")),
                hovertemplate="%{y}<br>Boleh bergeser sampai LF = %{customdata}<extra></extra>", customdata=r.LF)
    fig.add_vline(x=T, line_dash="dash", line_color=CRIT)
    fig.update_layout(title="Rentang slack per aktivitas", barmode="overlay", height=80 + 34 * len(r), bargap=.25,
                      xaxis_title=f"Waktu ({unit})", xaxis_range=[0, T * 1.04], legend=dict(orientation="h", y=1.08))
    return theme(fig)

def to_excel(sheets):
    b = io.BytesIO()
    with pd.ExcelWriter(b, engine="openpyxl") as w:
        for n, d in sheets.items(): d.to_excel(w, sheet_name=n[:31], index=False)
    return b.getvalue()

errs = validate(ACTS)
menu = ["Dashboard", "Manajemen Proyek", "Data Aktivitas", "Jaringan Proyek", "Analisis CPM", "Analisis Slack",
        "Analisis PERT", "Gantt Chart", "Simulasi", "Laporan"]
st.sidebar.markdown("## 🌸 PERT·CPM Studio")
page = st.sidebar.radio("Menu", menu, label_visibility="collapsed")
st.sidebar.caption(f"Proyek: **{P['nama']}**\n\n{len(ACTS)} aktivitas")
if errs and page not in ("Manajemen Proyek", "Data Aktivitas"):
    st.error("Data aktivitas belum valid, perbaiki dulu di menu *Data Aktivitas*:")
    for e in errs: st.write("•", e)
    st.stop()
if not errs: (cp, T, paths), PR = analyze(ACTS)

# ---------------------------------------------------------------- Dashboard
if page == "Dashboard":
    st.markdown(f"<div class='hero'><h2>📊 {P['nama']}</h2><p>{P['deskripsi']}</p>"
                f"<span class='badge'>🗓️ Mulai {P['mulai']}</span><span class='badge'>🎯 Target {P['target']:g} {unit}</span>"
                f"<span class='badge'>🏁 Selesai (CPM) {start_date(cp.EF.max())}</span></div>", unsafe_allow_html=True)
    c = st.columns(5)
    c[0].metric("Jumlah aktivitas", len(ACTS)); c[1].metric(f"Durasi CPM ({unit})", f"{T:g}")
    c[2].metric("Aktivitas kritis", int(cp.Kritis.sum())); c[3].metric(f"Target ({unit})", P["target"])
    c[4].metric("P(selesai ≤ target)", f"{PR['prob']*100:.1f}%")
    st.markdown(f"**Mulai:** {P['mulai']} · **Perkiraan selesai (CPM):** {start_date(T)}")
    st.markdown("**Jalur kritis CPM:** " + " | ".join(" → ".join(p) for p in paths))
    st.markdown(f"**PERT:** TE proyek = {PR['TE_proyek']:.2f}, σ = {PR['sd']:.3f}, Z = {PR['z']:.2f}")
    st.plotly_chart(gantt(cp, "Gantt Chart (ringkas)"), use_container_width=True)

# ---------------------------------------------------------------- Proyek
elif page == "Manajemen Proyek":
    st.title("🗂️ Manajemen Proyek")
    with st.form("proj"):
        c1, c2 = st.columns(2)
        pid = c1.text_input("ID Proyek", P["id"]); nm = c2.text_input("Nama Proyek", P["nama"])
        ds = st.text_area("Deskripsi", P["deskripsi"])
        c3, c4, c5 = st.columns(3)
        mulai = c3.date_input("Tanggal mulai", date.fromisoformat(P["mulai"]))
        target = c4.number_input("Target penyelesaian (satuan waktu)", 1.0, 10000.0, float(P["target"]))
        sat = c5.selectbox("Satuan waktu", ["hari", "minggu"], index=0 if unit == "hari" else 1)
        if st.form_submit_button("💾 Simpan"):
            if not pid.strip() or not nm.strip(): st.error("ID dan nama proyek wajib diisi.")
            else:
                st.session_state.proj = dict(id=pid.strip(), nama=nm.strip(), deskripsi=ds, mulai=str(mulai), target=target, satuan=sat)
                st.success("Tersimpan."); st.rerun()
    st.subheader("Simpan / Muat data")
    obj = {"project": P, "activities": ACTS.to_dict("records")}
    c1, c2, c3 = st.columns(3)
    c1.download_button("⬇️ Unduh JSON", json.dumps(obj, indent=1, ensure_ascii=False), f"{P['id']}.json", "application/json")
    if c2.button("💽 Simpan ke data/project_saved.json"):
        json.dump(obj, open(DATA / "project_saved.json", "w", encoding="utf-8"), indent=1, ensure_ascii=False); st.success("Tersimpan.")
    up = c3.file_uploader("Muat JSON", type="json")
    if up and st.button("Muat file ini"): load(json.load(up)); st.rerun()
    if st.button("↩️ Reset ke data contoh"): load(DATA / "sample_project.json"); st.rerun()

# ---------------------------------------------------------------- Aktivitas
elif page == "Data Aktivitas":
    st.title("📝 Data Aktivitas")
    if "flash" in st.session_state:
        kind, msg = st.session_state.pop("flash"); getattr(st, kind)(msg)
    if errs:
        st.error("Data aktivitas saat ini belum valid:"); [st.write("•", x) for x in errs]

    def commit(new, msg):
        st.session_state.acts = new; st.session_state.ver = st.session_state.get("ver", 0) + 1
        st.session_state.flash = ("success", msg); st.rerun()

    def pred_options(exclude=None): return [i for i in ACTS.id if i != exclude]

    mode = st.radio("Operasi", ["📖 Read", "➕ Create", "✏️ Update", "🗑️ Delete", "🧮 Edit massal"], horizontal=True, label_visibility="collapsed")

    # ---------------- READ
    if mode.endswith("Read"):
        q = st.text_input("🔍 Cari (ID / nama / predecessor)", "")
        v = ACTS.copy()
        v["Successor"] = [", ".join(dependents(ACTS, i)) or "-" for i in v.id]
        if q.strip():
            m = v.apply(lambda r: q.strip().lower() in f"{r.id} {r.nama} {r.pred}".lower(), axis=1); v = v[m]
        v = v.rename(columns={"id": "ID", "nama": "Aktivitas", "pred": "Predecessor", "dur": "Durasi CPM",
                              "a": "a (optimis)", "m": "m (paling mungkin)", "b": "b (pesimis)"})
        v = v[["ID", "Aktivitas", "Predecessor", "Successor", "Durasi CPM", "a (optimis)", "m (paling mungkin)", "b (pesimis)"]]
        fmt = {c: num for c in ["Durasi CPM", "a (optimis)", "m (paling mungkin)", "b (pesimis)"]}
        st.dataframe(v.style.format(fmt), use_container_width=True, hide_index=True)
        st.caption(f"Menampilkan {len(v)} dari {len(ACTS)} aktivitas.")
        st.download_button("⬇️ Unduh data aktivitas (CSV)", ACTS.to_csv(index=False), "aktivitas.csv", "text/csv")

    # ---------------- CREATE
    elif mode.endswith("Create"):
        st.subheader("Tambah aktivitas baru")
        with st.form("create", clear_on_submit=False):
            c1, c2 = st.columns([1, 3])
            nid = c1.text_input("ID", max_chars=5, placeholder="mis. O"); nnm = c2.text_input("Nama aktivitas")
            npred = st.multiselect("Predecessor (aktivitas yang harus selesai dulu)", pred_options())
            c = st.columns(4)
            ndur = c[0].number_input("Durasi CPM", 0.0, 10000.0, 1.0, 0.5, format="%g"); na = c[1].number_input("a (optimis)", 0.0, 10000.0, 1.0, 0.5, format="%g")
            nm_ = c[2].number_input("m (mungkin)", 0.0, 10000.0, 1.0, 0.5, format="%g"); nb = c[3].number_input("b (pesimis)", 0.0, 10000.0, 1.0, 0.5, format="%g")
            if st.form_submit_button("➕ Tambah"):
                if not nnm.strip(): st.error("Nama aktivitas wajib diisi.")
                else:
                    new, e = create_activity(ACTS, dict(id=nid, nama=nnm, pred=npred, dur=ndur, a=na, m=nm_, b=nb))
                    if e: st.error("Gagal menambah:"); [st.write("•", x) for x in e]
                    else: commit(new, f"Aktivitas {nid.strip().upper()} berhasil ditambahkan.")

    # ---------------- UPDATE
    elif mode.endswith("Update"):
        st.subheader("Ubah aktivitas")
        if len(ACTS) == 0: st.info("Belum ada aktivitas."); st.stop()
        sel = st.selectbox("Pilih aktivitas", list(ACTS.id), format_func=lambda i: f"{i} · {ACTS.set_index('id').nama[i]}")
        row = ACTS[ACTS.id == sel].iloc[0]
        with st.form(f"update_{sel}_{st.session_state.get('ver', 0)}"):
            c1, c2 = st.columns([1, 3])
            uid = c1.text_input("ID", row.id, max_chars=5); unm = c2.text_input("Nama aktivitas", row.nama)
            upred = st.multiselect("Predecessor", pred_options(sel), default=[p for p in parse_pred(row.pred) if p in pred_options(sel)])
            c = st.columns(4)
            udur = c[0].number_input("Durasi CPM", 0.0, 10000.0, float(row.dur), 0.5, format="%g"); ua = c[1].number_input("a (optimis)", 0.0, 10000.0, float(row.a), 0.5, format="%g")
            um = c[2].number_input("m (mungkin)", 0.0, 10000.0, float(row.m), 0.5, format="%g"); ub = c[3].number_input("b (pesimis)", 0.0, 10000.0, float(row.b), 0.5, format="%g")
            st.caption("Jika ID diganti, referensi pada predecessor aktivitas lain ikut diperbarui otomatis.")
            if st.form_submit_button("💾 Simpan perubahan"):
                if not unm.strip(): st.error("Nama aktivitas wajib diisi.")
                else:
                    new, e = update_activity(ACTS, sel, dict(id=uid, nama=unm, pred=upred, dur=udur, a=ua, m=um, b=ub))
                    if e: st.error("Gagal menyimpan:"); [st.write("•", x) for x in e]
                    else: commit(new, f"Aktivitas {sel} berhasil diperbarui.")

    # ---------------- DELETE
    elif mode.endswith("Delete"):
        st.subheader("Hapus aktivitas")
        sel = st.selectbox("Pilih aktivitas", list(ACTS.id), format_func=lambda i: f"{i} · {ACTS.set_index('id').nama[i]}", key="del_sel")
        dep = dependents(ACTS, sel)
        casc = False
        if dep:
            st.warning(f"{sel} adalah predecessor dari: **{', '.join(dep)}**. "
                       "Menghapusnya akan melepas keterkaitan tersebut (aktivitas itu bisa menjadi aktivitas awal).")
            casc = st.checkbox("Saya mengerti, hapus dan lepas dari predecessor aktivitas tersebut")
        sure = st.checkbox(f"Ya, hapus aktivitas {sel}")
        if st.button("🗑️ Hapus", disabled=not sure or (bool(dep) and not casc)):
            new, e = delete_activity(ACTS, sel, cascade=casc)
            if e: st.error("Gagal menghapus:"); [st.write("•", x) for x in e]
            else: commit(new, f"Aktivitas {sel} berhasil dihapus.")

    # ---------------- EDIT MASSAL
    else:
        st.caption("Edit seperti spreadsheet. Predecessor dipisah koma (mis. `B,C`), kosongkan untuk aktivitas awal. Baris baru bisa ditambah di baris paling bawah.")
        ed = st.data_editor(ACTS, num_rows="dynamic", use_container_width=True, key=f"ed{st.session_state.get('ver', 0)}",
                            column_config={"id": "ID", "nama": "Nama aktivitas", "pred": "Predecessor",
                                           "dur": st.column_config.NumberColumn("Durasi CPM", format="%g"),
                                           "a": st.column_config.NumberColumn("a (optimis)", format="%g"),
                                           "m": st.column_config.NumberColumn("m (mungkin)", format="%g"),
                                           "b": st.column_config.NumberColumn("b (pesimis)", format="%g")})
        ed = ed.fillna({"pred": "", "nama": ""}); ed["id"] = ed["id"].astype(str).str.strip().str.upper()
        e = validate(ed)
        if e:
            st.error("Data tidak valid, perubahan belum diterapkan:"); [st.write("•", x) for x in e]
        else:
            st.session_state.acts = ed[COLS].reset_index(drop=True)
            st.success("Data valid ✔ — seluruh hasil otomatis diperbarui.")
            succ = {x for p in ed.pred for x in parse_pred(p)}
            st.write("**Aktivitas awal:**", ", ".join(ed[ed.pred.map(parse_pred).map(len) == 0].id),
                     "· **Aktivitas akhir:**", ", ".join(i for i in ed.id if i not in succ))

# ---------------------------------------------------------------- CPM
elif page == "Analisis CPM":
    st.title("⏱️ Analisis CPM"); st.write("Forward pass: ES = max EF predecessor, EF = ES + D. Backward pass: LF = min LS successor, LS = LF − D. Slack = LS − ES.")
    show = cp[["ID", "Aktivitas", "Predecessor", "Durasi", "ES", "EF", "LS", "LF", "Slack"]].copy()
    show["Jalur Kritis"] = ["Yes" if k else "No" for k in cp.Kritis]
    is_crit = list(cp.Kritis)
    st.dataframe(show.style.format({c: num for c in ["Durasi", "ES", "EF", "LS", "LF", "Slack"]})
                 .apply(lambda r: ["background-color:#fbcfe8" if is_crit[r.name] else "" for _ in r], axis=1),
                 use_container_width=True, hide_index=True)
    st.metric(f"Durasi proyek ({unit})", f"{T:g}")
    for i, p in enumerate(paths, 1):
        d = cp.set_index("ID").loc[p, "Durasi"].sum()
        st.write(f"**Jalur kritis {i}:** {' → '.join(p)} — durasi {d:g}", "✅ sama dengan durasi proyek" if abs(d - T) < 1e-9 else "❌ TIDAK sama")

    st.subheader("Jaringan proyek – perhitungan maju (ES–EF)")
    st.caption("Forward pass dari Start ke akhir: ES = EF terbesar dari predecessor (Start = 0), EF = ES + durasi. "
               f"Hasil akhir EF terbesar = durasi proyek ({T:g} {unit}). Kuadran LS dan LF belum dihitung (pucat).")
    svg_f, _, h_f = network_svg(cp, mode="forward")
    components.html(f"<div style='overflow:auto;border-radius:14px'>{svg_f}</div>", height=min(h_f, 900) + 24, scrolling=True)
    st.download_button("⬇️ Unduh diagram ES–EF (SVG)", svg_f, "jaringan_es_ef.svg", "image/svg+xml", key="dl_f")

    st.subheader("Jaringan proyek – perhitungan mundur (LS–LF)")
    st.caption(f"Backward pass dari akhir ke Start: LF aktivitas akhir = durasi proyek ({T:g}), LF = LS terkecil dari successor, LS = LF − durasi. "
               "Kuadran ES dan EF ditampilkan pucat (sudah dihitung pada diagram sebelumnya). Simpul merah = jalur kritis, yaitu LS = ES (slack 0).")
    svg_b, _, h_b = network_svg(cp, mode="backward")
    components.html(f"<div style='overflow:auto;border-radius:14px'>{svg_b}</div>", height=min(h_b, 900) + 24, scrolling=True)
    st.download_button("⬇️ Unduh diagram LS–LF (SVG)", svg_b, "jaringan_ls_lf.svg", "image/svg+xml", key="dl_b")

# ---------------------------------------------------------------- Slack
elif page == "Analisis Slack":
    st.title("🪢 Analisis Slack")
    st.write("Slack = lama sebuah aktivitas boleh ditunda tanpa memperlambat durasi proyek. "
             "Slack = LS − ES (atau LF − EF). Aktivitas dengan slack 0 adalah aktivitas kritis.")
    show = cp[["ID", "Aktivitas", "Durasi", "ES", "EF", "LS", "LF", "Slack"]].copy()
    show = show.rename(columns={"Slack": "Slack (LS − ES)"})
    show["Dalam Jalur Kritis"] = ["Yes" if k else "No" for k in cp.Kritis]
    is_crit = list(cp.Kritis)
    st.dataframe(show.style.format({c: num for c in ["Durasi", "ES", "EF", "LS", "LF", "Slack (LS − ES)"]})
                 .apply(lambda r: ["background-color:#fbcfe8" if is_crit[r.name] else "" for _ in r], axis=1),
                 use_container_width=True, hide_index=True)
    ok = bool(((cp.LS - cp.ES) - (cp.LF - cp.EF)).abs().max() < 1e-9)
    st.caption("Pemeriksaan: LS − ES = LF − EF untuk semua aktivitas ✅" if ok else "Peringatan: LS − ES ≠ LF − EF ❌")
    c = st.columns(4)
    c[0].metric(f"Durasi proyek ({unit})", f"{T:g}"); c[1].metric("Aktivitas kritis", int(cp.Kritis.sum()))
    c[2].metric("Aktivitas non-kritis", int((~cp.Kritis).sum())); c[3].metric(f"Slack terbesar ({unit})", f"{cp.Slack.max():g}")

    with st.expander("Langkah hitung slack per aktivitas"):
        st.dataframe(pd.DataFrame({"ID": cp.ID, "Slack = LS − ES": slack_steps(cp),
                                   "Slack = LF − EF": [f"{num(r.LF)} − {num(r.EF)} = {num(r.LF - r.EF)}" for r in cp.itertuples()]}),
                     use_container_width=True, hide_index=True)

    st.subheader("Jaringan proyek dengan slack")
    st.caption("Setiap simpul: kiri-atas = ES, kanan-atas = EF, kiri-bawah = LS, kanan-bawah = LF, tengah = ID (atas) dan durasi (bawah). "
               "Tulisan di bawah simpul = slack. Simpul & panah merah = jalur kritis (slack = 0).")
    svg, w_, h_ = network_svg(cp, show_slack=True)
    components.html(f"<div style='overflow:auto;border-radius:14px'>{svg}</div>", height=min(h_, 900) + 24, scrolling=True)
    for i, p in enumerate(paths, 1):
        d = cp.set_index("ID").loc[p, "Durasi"].sum()
        st.write(f"**Jalur kritis {i}:** {' → '.join(p)} — durasi {d:g}", "✅ sama dengan durasi proyek" if abs(d - T) < 1e-9 else "❌ TIDAK sama")
    st.download_button("⬇️ Unduh diagram (SVG)", svg, "jaringan_slack.svg", "image/svg+xml")

    nk = cp[~cp.Kritis]
    st.subheader("Interpretasi")
    if len(nk) == 0: st.info("Semua aktivitas kritis; tidak ada aktivitas yang boleh ditunda.")
    for r in nk.sort_values("Slack", ascending=False).itertuples():
        st.write(f"• **{r.ID} – {r.Aktivitas}**: boleh mulai paling cepat {num(r.ES)} dan paling lambat {num(r.LS)} "
                 f"(boleh tertunda hingga **{num(r.Slack)} {unit}** tanpa mengubah durasi proyek {T:g} {unit}).")
    st.warning("Slack dibagi bersama oleh aktivitas non-kritis pada jalur yang sama: bila satu aktivitas memakai seluruh slack-nya, "
               "slack aktivitas lain di jalur itu ikut berkurang (lihat slack jalur di bawah).")

    sp = slack_paths(cp, T)
    with st.expander("Diagram tambahan: slack per jalur & rentang slack per aktivitas"):
        st.caption("Tiap baris = satu jalur. Batang arsir = slack jalur = durasi proyek − durasi jalur.")
        st.plotly_chart(slack_path_fig(sp, T), use_container_width=True)
        tp = sp[["Jalur", "Durasi", "SlackJalur", "Kritis"]].rename(columns={"SlackJalur": "Slack jalur", "Kritis": "Jalur kritis"})
        tp["Perhitungan"] = [f"{T:g} − {d:g} = {x:g}" for d, x in zip(tp.Durasi, tp["Slack jalur"])]
        st.dataframe(tp, use_container_width=True, hide_index=True)
        st.plotly_chart(slack_activity_fig(cp, T), use_container_width=True)
    d = cp[["ID", "Aktivitas", "ES", "EF", "LS", "LF", "Slack"]].copy(); d["Dalam Jalur Kritis"] = ["Yes" if k else "No" for k in cp.Kritis]
    st.download_button("⬇️ Unduh tabel slack (CSV)", d.to_csv(index=False), "slack.csv", "text/csv")

# ---------------------------------------------------------------- PERT
elif page == "Analisis PERT":
    st.title("🎲 Analisis PERT")
    st.write("TE = (a + 4m + b)/6 · SD = (b − a)/6 · Var = SD² · Z = (T − TEp)/σp")
    t = PR["table"]; st.dataframe(t[["ID", "Aktivitas", "a", "m", "b", "TE", "SD", "Var", "ES", "EF", "LS", "LF", "Slack", "Kritis"]].round(3), use_container_width=True)
    tgt = st.number_input(f"Target waktu T ({unit})", 1.0, 10000.0, float(P["target"]))
    pr = pert(ACTS, tgt)
    c = st.columns(5); c[0].metric("TE proyek", f"{pr['TE_proyek']:.2f}"); c[1].metric("Varians", f"{pr['var']:.3f}")
    c[2].metric("σ proyek", f"{pr['sd']:.3f}"); c[3].metric("Z", f"{pr['z']:.3f}"); c[4].metric("P(T selesai)", f"{pr['prob']*100:.2f}%")
    st.write("**Jalur kritis PERT (berdasar TE):** " + " | ".join("→".join(p) for p in pr["paths"]))
    same = sorted(map(tuple, pr["paths"])) == sorted(map(tuple, paths))
    st.info("Jalur kritis PERT **sama** dengan CPM." if same else
            f"Jalur kritis PERT **berbeda** dari CPM (CPM: {paths}). Penyebab: TE ≠ durasi tetap CPM karena distribusi a-m-b tidak simetris.")
    st.info(f"Interpretasi: peluang proyek selesai ≤ {tgt:g} {unit} sekitar **{pr['prob']*100:.1f}%**.")
    with st.expander("Asumsi & keterbatasan"):
        st.markdown("- Durasi aktivitas independen dan mengikuti distribusi Beta; total jalur kritis diaproksimasi **normal** (Central Limit Theorem).\n"
                    "- Hanya varians jalur kritis dihitung; jalur hampir-kritis dengan varians besar dapat menjadi kritis sehingga peluang cenderung **overestimasi**.\n"
                    "- Jika ada beberapa jalur kritis, dipakai jalur dengan varians terbesar (konservatif).\n- Estimasi a, m, b bersifat subjektif.")

# ---------------------------------------------------------------- Jaringan
elif page == "Jaringan Proyek":
    st.title("🕸️ Jaringan Proyek (AON)")
    st.caption("Setiap simpul: kiri-atas = ES, kanan-atas = EF, kiri-bawah = LS, kanan-bawah = LF, tengah = ID aktivitas (atas) dan durasi (bawah). "
               "Simpul & panah merah = jalur kritis (slack = 0).")
    svg, w_, h_ = network_svg(cp)
    components.html(f"<div style='overflow:auto;border-radius:14px'>{svg}</div>", height=min(h_, 900) + 24, scrolling=True)
    st.download_button("⬇️ Unduh diagram jaringan (SVG)", svg, "jaringan_proyek.svg", "image/svg+xml")

# ---------------------------------------------------------------- Gantt
elif page == "Gantt Chart":
    st.title("📅 Gantt Chart (ES–EF dan LS–LF)")
    st.caption("Ada dua Gantt Chart dari hasil CPM: (1) ES–EF = jadwal tercepat, batang berawal di ES dan berakhir di EF; "
               "(2) LS–LF = jadwal terlambat, batang berawal di LS dan berakhir di LF. Selisih keduanya adalah slack. "
               "Angka di dalam batang = durasi aktivitas.")
    f_ef = gantt(cp, "Gantt Chart ES–EF (jadwal tercepat)", kind="ES-EF")
    f_lf = gantt(cp, "Gantt Chart LS–LF (jadwal terlambat)", kind="LS-LF")
    f_lf.update_xaxes(range=f_ef.layout.xaxis.range)   # skala sama agar kedua chart mudah dibandingkan
    st.subheader("1. Gantt Chart ES–EF (jadwal tercepat)")
    st.caption("Pink = aktivitas kritis, pink muda = non-kritis.")
    st.plotly_chart(f_ef, use_container_width=True)
    st.subheader("2. Gantt Chart LS–LF (jadwal terlambat)")
    st.caption("Ungu = aktivitas kritis, ungu muda = non-kritis. Aktivitas kritis sama persis dengan ES–EF karena slack-nya 0.")
    st.plotly_chart(f_lf, use_container_width=True)
    g = cp[["ID", "Aktivitas", "Durasi", "ES", "EF", "LS", "LF", "Slack", "Kritis"]].rename(
        columns={"ES": "Mulai tercepat (ES)", "EF": "Selesai tercepat (EF)", "LS": "Mulai terlambat (LS)", "LF": "Selesai terlambat (LF)"})
    g["Tanggal mulai (ES)"] = [start_date(x) for x in cp.ES]; g["Tanggal selesai (EF)"] = [start_date(x) for x in cp.EF]
    g["Tanggal mulai (LS)"] = [start_date(x) for x in cp.LS]; g["Tanggal selesai (LF)"] = [start_date(x) for x in cp.LF]
    st.dataframe(g, use_container_width=True, hide_index=True)
    c1, c2, c3 = st.columns(3)
    c1.download_button("⬇️ Ekspor jadwal (CSV)", g.to_csv(index=False), "gantt.csv", "text/csv")
    c2.download_button("⬇️ Gantt ES–EF (HTML)", f_ef.to_html(), "gantt_es_ef.html", "text/html")
    c3.download_button("⬇️ Gantt LS–LF (HTML)", f_lf.to_html(), "gantt_ls_lf.html", "text/html")

# ---------------------------------------------------------------- Simulasi
elif page == "Simulasi":
    st.title("🧪 Simulasi Perubahan Durasi")
    st.caption("Durasi setiap aktivitas TETAP sama. Yang diubah hanya WAKTU MULAI aktivitas (ditunda atau dimajukan). "
               "Setiap perubahan memicu perhitungan ulang ES, EF, LS, LF, slack, jalur kritis, durasi proyek, Gantt Chart, dan PERT, "
               "lalu sistem menjelaskan mengapa waktu penyelesaian proyek berubah atau tidak.")
    ci = cp.set_index("ID")
    jenis = st.selectbox("Skenario", list(SIM_SCEN)); sp = SIM_SCEN[jenis]; no, kind = sp["no"], sp["kind"]
    pool = sim_pool(cp, no)
    if not pool: st.warning("Tidak ada aktivitas yang sesuai untuk skenario ini."); st.stop()
    fmt_act = lambda x: (f"{x} · {ci.loc[x, 'Aktivitas']} (mulai paling awal hari ke-{num(ci.loc[x, 'ES'])}, durasi {num(ci.loc[x, 'Durasi'])}, slack {num(ci.loc[x, 'Slack'])})")
    k = st.selectbox("Aktivitas yang diubah (" + ("kritis" if no == "3" else "non-kritis") + " saja)", pool,
                     index=pool.index(sp["pref"]) if sp["pref"] in pool else 0, format_func=fmt_act, key=f"pool_{no}")
    es0, sl, d0 = ci.loc[k, "ES"], ci.loc[k, "Slack"], ci.loc[k, "Durasi"]
    if kind == "tunda":
        lo, hi = sim_n_range(sl, no)
        if no == "1": st.info(f"{k} non-kritis, slack {num(sl)} hari: tundalah sebanyak 1 sampai {num(hi)} hari (masih dalam slack, proyek tidak ikut mundur).")
        elif no == "2": st.info(f"{k} non-kritis, slack {num(sl)} hari: tundalah LEBIH dari {num(sl)} hari (minimal {num(lo)} hari) agar cadangan waktu habis dan proyek ikut terdorong.")
        else: st.info(f"{k} kritis (slack 0): setiap hari penundaan langsung memperpanjang proyek. Isi dengan jumlah hari, mis. 1.")
        v0 = min(max(float(sp["n"]), lo), hi) if hi else max(float(sp["n"]), lo)
        n = st.number_input(f"Tunda waktu mulai {k} sebanyak (hari) — durasi {k} tetap {num(d0)}", min_value=lo, max_value=hi, value=v0, step=1.0, format="%g", key=f"n_{no}_{k}")
    else:
        ml = max_lead(cp, k)
        st.info(f"{k} kritis (slack 0). Waktu mulai {k} dimajukan sehingga tumpang tindih dengan predecessor-nya (maksimal {num(ml)} hari, yaitu sampai predecessor mulai). Isi dengan jumlah hari, mis. 1.")
        n = st.number_input(f"Majukan waktu mulai {k} sebanyak (hari) — durasi {k} tetap {num(d0)}", min_value=1.0, max_value=float(ml), value=float(min(sp["n"], ml)), step=1.0, format="%g", key=f"n_{no}_{k}")

    base = (cp, T, paths); R = run_sim(ACTS, base, kind, k, n); sres, sT, spaths = R["sim"]; mm = R["cmp"][0]; dT = sT - T
    st.markdown(f"**Perubahan:** {R['deskripsi']}.")
    c = st.columns(4)
    c[0].metric(f"Durasi awal ({unit})", num(T)); c[1].metric(f"Durasi baru ({unit})", num(sT), f"{dT:+g}", delta_color="inverse")
    c[2].metric("Aktivitas kritis", int(sres.Kritis.sum()), int(sres.Kritis.sum() - cp.Kritis.sum()), delta_color="off")
    c[3].metric("Aktivitas berubah jadwal", int(((mm["Δ Mulai"].abs() > 1e-9) | (mm["Δ Selesai"].abs() > 1e-9)).sum()))
    (st.success if abs(dT) < 1e-9 else st.warning)("Waktu penyelesaian proyek TIDAK berubah." if abs(dT) < 1e-9
        else f"Waktu penyelesaian proyek menjadi lebih panjang {num(dT)} {unit}." if dT > 0 else f"Waktu penyelesaian proyek menjadi lebih cepat {num(-dT)} {unit}.")
    st.markdown("**Mengapa waktu penyelesaian proyek berubah / tidak berubah?**")
    for a_ in R["alasan"]: st.markdown("- " + a_)
    ub, td = ringkas_perubahan(base, R)
    cu, ct = st.columns(2)
    with cu: st.markdown("**Yang BERUBAH**\n\n" + "\n".join("- " + x for x in ub))
    with ct: st.markdown("**Yang TIDAK berubah**\n\n" + "\n".join("- " + x for x in td))
    st.markdown("**Jalur kritis awal:** " + "; ".join(" → ".join(p) for p in paths))
    st.markdown("**Jalur kritis baru:** " + "; ".join(" → ".join(p) for p in spaths))

    st.subheader("Perubahan per aktivitas")
    ch = mm[(mm["Δ Mulai"].abs() > 1e-9) | (mm["Δ Selesai"].abs() > 1e-9) | (mm["Δ Slack"].abs() > 1e-9) | (mm.Status != "-")].copy()
    ch["Durasi awal"] = ch.ID.map(ci.Durasi); ch["Durasi baru"] = ch["Durasi"]
    cols = ["ID", "Aktivitas", "Durasi awal", "Durasi baru", "ES awal", "ES simulasi", "EF awal", "EF simulasi", "LS awal", "LS simulasi",
            "LF awal", "LF simulasi", "Slack awal", "Slack simulasi", "Status"]
    st.dataframe(ch[cols].style.format({c_: num for c_ in cols[2:14]}), use_container_width=True, hide_index=True)
    st.caption("Hanya aktivitas yang jadwal, slack, atau status kritisnya berubah yang ditampilkan.")

    xmax = max(T, sT) + 1
    st.subheader("Gantt Chart awal")
    f0 = gantt(cp, "Gantt Chart AWAL (sebelum simulasi)"); f0.update_xaxes(range=[0, xmax]); f0.update_layout(height=150 + 40 * len(cp))
    st.plotly_chart(f0, use_container_width=True)
    st.subheader("Gantt Chart hasil simulasi")
    f1 = gantt(sres, "Gantt Chart HASIL SIMULASI", ref=cp); f1.update_xaxes(range=[0, xmax]); f1.update_layout(height=150 + 40 * len(cp), showlegend=False)
    st.plotly_chart(f1, use_container_width=True)
    st.caption("Garis hitam pada batang hasil simulasi = waktu selesai (EF) pada jadwal awal.")
    ps = R["pert"]
    st.write(f"**PERT setelah simulasi:** TE proyek = {ps['TE_proyek']:.2f}, σ = {ps['sd']:.3f}, P(selesai ≤ {P['target']:g} {unit}) = {ps['prob']*100:.1f}% (awal {PR['prob']*100:.1f}%)")
    if st.button("📌 Simpan skenario ini ke laporan"):
        st.session_state.setdefault("sims", {})[no] = dict(act=k, n=float(n)); st.success(f"Skenario {no} disimpan dan masuk ke Laporan.")
    if st.session_state.get("sims"):
        st.divider(); st.markdown("**Skenario tersimpan untuk laporan:** " + ", ".join(f"Skenario {x}" for x in sorted(st.session_state.sims)))
        if st.button("Hapus skenario tersimpan"): st.session_state.sims = {}; st.rerun()

# ---------------------------------------------------------------- Laporan
elif page == "Laporan":
    import report as rpt
    st.title("📄 Laporan Hasil Proyek")
    st.caption("Seluruh isi laporan dihitung langsung dari hasil analisis yang sedang aktif (data aktivitas, CPM, PERT, simulasi), bukan diketik ulang. "
               "Ubah data di menu Data Aktivitas atau parameter di menu Simulasi, lalu laporan ikut berubah.")
    base = (cp, T, paths)
    scs = run_scenarios(ACTS, base, st.session_state.get("sims", {}))
    R = rpt.build_report(P, ACTS, cp, T, paths, PR, scs)
    sheets = rpt.sheets_dict(R, ACTS)
    fmt1 = lambda d: d.style.format({c: num for c in d.columns if pd.api.types.is_float_dtype(d[c])})

    c1, c2, c3, c4 = st.columns(4)
    with c1: st.download_button("⬇️ Unduh PDF", rpt.make_pdf(R, cp), "laporan_proyek.pdf", "application/pdf")
    with c2: st.download_button("⬇️ Unduh Excel", rpt.to_excel(sheets), "laporan_proyek.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    with c3: st.download_button("⬇️ Unduh CSV", rpt.to_csv_all(R), "laporan_proyek.csv", "text/csv")
    with c4: st.download_button("⬇️ Unduh Markdown", rpt.to_markdown(R), "laporan_proyek.md", "text/markdown")
    st.divider()

    st.header("1. Informasi proyek"); st.dataframe(R["info"], use_container_width=True, hide_index=True)
    st.header("2. Daftar aktivitas dan predecessor"); st.dataframe(fmt1(R["aktivitas"]), use_container_width=True, hide_index=True)
    st.header("3. Hasil CPM")
    m = st.columns(3); m[0].metric(f"Durasi proyek ({unit})", num(T)); m[1].metric("Aktivitas kritis", int(cp.Kritis.sum())); m[2].metric("Jumlah aktivitas", len(cp))
    st.dataframe(fmt1(R["cpm"]), use_container_width=True, hide_index=True)
    st.header("4. Hasil PERT")
    st.dataframe(R["pert"].style.format({c: (lambda v: f"{v:.2f}") for c in ("TE", "SD", "Var")} | {c: num for c in ("a", "m", "b")}), use_container_width=True, hide_index=True)
    st.dataframe(R["pert_ringkas"], use_container_width=True, hide_index=True)
    st.header("5. Jalur kritis")
    for p_ in paths: st.markdown("- **" + " → ".join(p_) + f"** (durasi {num(T)} {unit})")
    st.header("6. Gantt Chart (jadwal awal)")
    st.plotly_chart(gantt(cp, "Gantt Chart jadwal awal (ES–EF)"), use_container_width=True)
    st.header("7. Hasil simulasi")
    st.dataframe(R["sim_ringkas"], use_container_width=True, hide_index=True)
    ubah_td = {}
    for sc in scs:
        sT = sc["sim"][1]; ubah_td[sc["nama"]] = ringkas_perubahan(base, sc)
        st.subheader(sc["nama"])
        st.markdown(f"{sc['deskripsi']}. Durasi proyek **{num(T)} → {num(sT)} {unit}** ({sT - T:+g}).")
        for a_ in sc["alasan"]: st.markdown("- " + a_)
        ub, td = ubah_td[sc["nama"]]
        st.markdown("**Yang berubah:**\n\n" + "\n".join("- " + x for x in ub))
        st.markdown("**Yang tidak berubah:**\n\n" + "\n".join("- " + x for x in td))
        fg = gantt(sc["sim"][0], f"Gantt hasil simulasi – {sc['nama'].split(' – ')[0]}", ref=cp); fg.update_layout(showlegend=False); fg.update_xaxes(range=[0, max(T, sT) + 2])
        st.plotly_chart(fg, use_container_width=True)
    st.header("8. Perbandingan jadwal (awal vs simulasi)")
    st.dataframe(fmt1(R["banding"]), use_container_width=True, hide_index=True)
    st.caption("S1, S2, S3 = Skenario 1, 2, 3. Δ Mulai / Δ Selesai = pergeseran ES / EF dibanding jadwal awal.")
    st.header("9. Kesimpulan dan rekomendasi")
    st.markdown("**Kesimpulan**\n\n" + "\n".join("- " + k for k in R["kesimpulan"]))
    st.markdown("**Rekomendasi**\n\n" + "\n".join(f"{i}. {k}" for i, k in enumerate(R["rekomendasi"], 1)))
    with st.expander("Semua tabel yang diekspor ke Excel"):
        for n_, d_ in sheets.items(): st.markdown(f"**{n_}**"); st.dataframe(d_, use_container_width=True, hide_index=True)
