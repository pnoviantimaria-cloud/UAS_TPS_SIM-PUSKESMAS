"""Pembuat laporan: SEMUA isi diambil dari hasil analisis yang sedang aktif (cp, T, paths, PR, skenario), tidak ada angka yang diketik ulang.
Keluaran: struktur bagian laporan (dict), ekspor Excel, CSV, Markdown, dan PDF (reportlab + gambar Gantt matplotlib)."""
import io, os, math
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

CRIT, SOFT, INK = "#db2777", "#f9a8d4", "#4a1d33"
TOL = 1e-9

def f(x):
    """Angka tanpa nol berlebih (3.0 -> 3, 4.333 -> 4.33)."""
    x = float(x)
    return f"{x:.2f}".rstrip("0").rstrip(".") if abs(x - round(x)) > 1e-9 else str(int(round(x)))

def path_txt(paths): return "; ".join(" → ".join(p) for p in paths)

# ------------------------------------------------------------------ isi laporan
def kesimpulan_rekomendasi(P, T, paths, cp, PR, scs):
    """Kesimpulan & rekomendasi yang dihitung dari data aktif."""
    unit = P["satuan"]; target = float(P["target"])
    ncrit = int(cp.Kritis.sum()); crit_ids = list(cp[cp.Kritis].ID)
    nonc = cp[~cp.Kritis].sort_values("Slack", ascending=False)
    kes = [f"Proyek \"{P['nama']}\" diperkirakan selesai dalam {f(T)} {unit} menurut CPM, dengan jalur kritis {path_txt(paths)}. "
           f"Terdapat {ncrit} aktivitas kritis ({', '.join(crit_ids)}) dari {len(cp)} aktivitas; aktivitas ini tidak punya slack sehingga keterlambatan sekecil apa pun langsung memundurkan proyek."]
    kes.append(f"Menurut PERT, waktu harapan proyek TE = {PR['TE_proyek']:.2f} {unit} dengan simpangan baku {PR['sd']:.3f}. "
               f"Peluang selesai dalam target {f(target)} {unit} adalah {PR['prob']*100:.1f}% (Z = {PR['z']:.3f}); "
               + ("peluang ini tergolong tinggi tetapi masih ada risiko terlambat." if PR["prob"] >= .8 else
                  "peluang ini belum aman sehingga target berisiko tidak tercapai." if PR["prob"] < .5 else "peluang ini sedang."))
    for sc in scs:
        sT = sc["sim"][1]; d = sT - T
        if abs(d) < TOL: hasil = f"durasi proyek tetap {f(T)} {unit} (penundaan masih diserap slack)"
        else: hasil = f"durasi proyek menjadi {f(sT)} {unit} ({d:+g} {unit}); P(selesai ≤ {f(target)}) menjadi {sc['pert']['prob']*100:.1f}%"
        kes.append(f"{sc['nama']}: {sc['deskripsi']} → {hasil}.")
    rek = []
    var = cp[cp.Kritis].merge(PR["table"][["ID", "Var"]], on="ID") if "Var" in PR["table"].columns else None
    risk = ""
    if var is not None and len(var):
        r = var.sort_values("Var", ascending=False).iloc[0]; risk = f" Aktivitas kritis dengan ketidakpastian terbesar adalah {r.ID} ({r.Aktivitas}, varians {r.Var:.2f}); beri perhatian khusus."
    rek.append(f"Prioritaskan pengawasan dan sumber daya pada aktivitas kritis ({', '.join(crit_ids)}); jangan menunda aktivitas ini.{risk}")
    if len(nonc):
        top = ", ".join(f"{r.ID} (slack {f(r.Slack)})" for r in nonc.head(4).itertuples())
        rek.append(f"Aktivitas non-kritis boleh dijadwal fleksibel untuk meratakan beban sumber daya, tetapi penundaan tidak boleh melebihi slack-nya: {top}. "
                   "Bila slack terlampaui, aktivitas tersebut dan jalur sesudahnya dapat menjadi kritis (lihat skenario penundaan melebihi slack).")
    worst = max(scs, key=lambda s: s["sim"][1]) if scs else None
    if worst is not None and worst["sim"][1] > T:
        rek.append(f"Waspadai risiko terbesar dari simulasi: {worst['nama'].split(' – ')[0]} menambah {f(worst['sim'][1] - T)} {unit}. "
                   "Siapkan rencana mitigasi, misalnya penambahan tenaga kerja atau tumpang tindih (fast tracking) pada aktivitas kritis sesudahnya.")
    if PR["prob"] < .8:
        rek.append(f"Karena peluang tepat waktu hanya {PR['prob']*100:.1f}%, pertimbangkan menambah cadangan waktu (buffer) atau mempercepat aktivitas kritis agar target {f(target)} {unit} lebih aman.")
    else:
        rek.append(f"Peluang tepat waktu sudah {PR['prob']*100:.1f}%; pertahankan dengan memantau progres aktivitas kritis dan menghitung ulang CPM/PERT setiap ada keterlambatan.")
    return kes, rek

def build_report(P, acts, cp, T, paths, PR, scs):
    """Kumpulkan seluruh bagian laporan dari hasil analisis aktif."""
    R = {"P": P, "T": T, "paths": paths}
    R["info"] = pd.DataFrame({"Item": ["ID proyek", "Nama proyek", "Deskripsi", "Tanggal mulai", "Target waktu", "Satuan waktu", "Jumlah aktivitas"],
                              "Nilai": [P.get("id", "-"), P["nama"], P.get("deskripsi", "-"), P["mulai"], f"{f(P['target'])} {P['satuan']}", P["satuan"], str(len(cp))]})
    R["aktivitas"] = cp[["ID", "Aktivitas", "Predecessor", "Durasi"]].copy()
    R["cpm"] = cp[["ID", "Aktivitas", "Predecessor", "Durasi", "ES", "EF", "LS", "LF", "Slack", "Kritis"]].copy()
    R["pert"] = PR["table"][["ID", "Aktivitas", "a", "m", "b", "TE", "SD", "Var"]].copy()
    R["pert_ringkas"] = pd.DataFrame({"Ukuran": ["TE proyek", "Varians jalur kritis", "Simpangan baku", f"Target ({P['satuan']})", "Z", "Peluang selesai ≤ target"],
                                      "Nilai": [f"{PR['TE_proyek']:.2f}", f"{PR['var']:.3f}", f"{PR['sd']:.3f}", f(P["target"]), f"{PR['z']:.3f}", f"{PR['prob']*100:.1f}%"]})
    R["jalur"] = pd.DataFrame({"Jalur kritis": [" → ".join(p) for p in paths], f"Durasi ({P['satuan']})": [f(T)] * len(paths)})
    R["scs"] = scs
    ring, bandingkan = [], cp[["ID", "Aktivitas", "ES", "EF", "Slack"]].rename(columns={"ES": "ES awal", "EF": "EF awal", "Slack": "Slack awal"})
    for i, sc in enumerate(scs, 1):
        sres, sT, sp = sc["sim"]; mm = sc["cmp"][0]
        ring.append({"Skenario": sc["nama"], "Perubahan": sc["deskripsi"], f"Durasi awal ({P['satuan']})": f(T), f"Durasi baru ({P['satuan']})": f(sT),
                     "Selisih": f"{sT - T:+g}", "Jalur kritis baru": path_txt(sp), "P(selesai ≤ target)": f"{sc['pert']['prob']*100:.1f}%"})
        m = mm[["ID", "ES simulasi", "EF simulasi", "Slack simulasi", "Δ Mulai", "Δ Selesai"]].rename(
            columns={c: f"{c} S{i}" for c in ("ES simulasi", "EF simulasi", "Slack simulasi", "Δ Mulai", "Δ Selesai")})
        bandingkan = bandingkan.merge(m, on="ID")
    R["sim_ringkas"] = pd.DataFrame(ring); R["banding"] = bandingkan
    R["kesimpulan"], R["rekomendasi"] = kesimpulan_rekomendasi(P, T, paths, cp, PR, scs)
    return R

# ------------------------------------------------------------------ Gantt (matplotlib) untuk PDF
def gantt_png(res, title, ref=None, unit="hari"):
    r = res.iloc[::-1]
    fig, ax = plt.subplots(figsize=(8.6, 0.34 * len(r) + 1.5), dpi=160)
    for i, x in enumerate(r.itertuples()):
        ax.barh(i, x.Durasi, left=x.ES, color=CRIT if x.Kritis else SOFT, height=.62, edgecolor="white")
        ax.text(x.ES + x.Durasi / 2, i, f"{f(x.Durasi)}", ha="center", va="center", fontsize=7, color="white" if x.Kritis else INK)
        if x.Slack > TOL: ax.barh(i, x.Slack, left=x.EF, color="none", edgecolor=CRIT, hatch="////", height=.4, linewidth=.4, alpha=.5)
    if ref is not None:
        rr = ref.set_index("ID").loc[r.ID]
        ax.scatter(rr.EF.values, range(len(r)), marker="|", s=90, color="black", linewidths=1.4, zorder=5)
    ax.set_yticks(range(len(r))); ax.set_yticklabels([f"{a} · {b}" for a, b in zip(r.ID, r.Aktivitas)], fontsize=7)
    xmax = max(float(res.EF.max()), float(ref.EF.max()) if ref is not None else 0)
    ax.set_xlim(0, math.ceil(xmax) + 1); ax.set_xticks(range(0, math.ceil(xmax) + 2, max(1, math.ceil(xmax / 30))))
    ax.xaxis.tick_top(); ax.xaxis.set_label_position("top"); ax.tick_params(axis="x", labelsize=7)
    ax.set_xlabel(f"{unit.capitalize()} ke-", fontsize=8); ax.grid(axis="x", color="#e5e7eb", linewidth=.6); ax.set_axisbelow(True)
    for s in ("right", "bottom"): ax.spines[s].set_visible(False)
    from matplotlib.patches import Patch
    h = [Patch(color=CRIT, label="Jalur kritis"), Patch(color=SOFT, label="Non-kritis"), Patch(facecolor="none", edgecolor=CRIT, hatch="////", label="Slack")]
    if ref is not None: h.append(plt.Line2D([], [], marker="|", color="black", linestyle="", markersize=9, label="Selesai (jadwal awal)"))
    ax.legend(handles=h, loc="upper center", bbox_to_anchor=(.5, -.02), ncol=4, fontsize=7, frameon=False)
    fig.suptitle(title, fontsize=10, color="#9d174d", fontweight="bold", x=.02, ha="left")
    fig.tight_layout(rect=(0, 0, 1, .96))
    b = io.BytesIO(); fig.savefig(b, format="png"); plt.close(fig); return b.getvalue()

# ------------------------------------------------------------------ ekspor
def sheets_dict(R, acts):
    s = {"Info Proyek": R["info"], "Aktivitas": acts, "CPM": R["cpm"], "PERT": R["pert"], "Ringkasan PERT": R["pert_ringkas"], "Jalur Kritis": R["jalur"],
         "Simulasi-Ringkasan": R["sim_ringkas"], "Perbandingan Jadwal": R["banding"]}
    for i, sc in enumerate(R["scs"], 1):
        mm = sc["cmp"][0]; s[f"Simulasi-{i}-Detail"] = mm
        s[f"Simulasi-{i}-Penjelasan"] = pd.DataFrame({"Penjelasan": sc["alasan"]})
    s["Kesimpulan-Rekomendasi"] = pd.DataFrame({"Jenis": ["Kesimpulan"] * len(R["kesimpulan"]) + ["Rekomendasi"] * len(R["rekomendasi"]),
                                                "Isi": R["kesimpulan"] + R["rekomendasi"]})
    return s

def to_excel(sheets):
    b = io.BytesIO()
    with pd.ExcelWriter(b, engine="openpyxl") as w:
        for n, d in sheets.items():
            d.to_excel(w, sheet_name=n[:31], index=False)
            ws = w.sheets[n[:31]]
            for col in ws.columns:
                ws.column_dimensions[col[0].column_letter].width = min(60, max(10, max(len(str(c.value or "")) for c in col) + 2))
    return b.getvalue()

def to_csv_all(R):
    """CSV gabungan semua bagian laporan dalam satu file (tiap bagian diberi judul)."""
    out = io.StringIO()
    parts = [("1. Informasi proyek", R["info"]), ("2. Daftar aktivitas dan predecessor", R["aktivitas"]), ("3. Hasil CPM", R["cpm"]),
             ("4. Hasil PERT", R["pert"]), ("4b. Ringkasan PERT", R["pert_ringkas"]), ("5. Jalur kritis", R["jalur"]),
             ("7. Hasil simulasi", R["sim_ringkas"]), ("8. Perbandingan jadwal", R["banding"]),
             ("9. Kesimpulan dan rekomendasi", pd.DataFrame({"Jenis": ["Kesimpulan"] * len(R["kesimpulan"]) + ["Rekomendasi"] * len(R["rekomendasi"]), "Isi": R["kesimpulan"] + R["rekomendasi"]}))]
    for t, d in parts:
        out.write(f"# {t}\n"); d.to_csv(out, index=False); out.write("\n")
    return out.getvalue().encode("utf-8-sig")

def to_markdown(R):
    P = R["P"]; u = P["satuan"]
    md = [f"# Laporan Proyek: {P['nama']}\n", "## 1. Informasi proyek\n", R["info"].to_markdown(index=False) if _has_tab() else R["info"].to_string(index=False),
          "\n## 5. Jalur kritis\n", path_txt(R["paths"]) + f" (durasi {f(R['T'])} {u})\n", "## 7. Hasil simulasi dan penjelasan\n"]
    for sc in R["scs"]:
        md.append(f"### {sc['nama']}\n\n- {sc['deskripsi']}\n- Durasi: {f(R['T'])} → {f(sc['sim'][1])} {u}\n" + "".join(f"- {a}\n" for a in sc["alasan"]))
    md += ["\n## 9. Kesimpulan\n"] + [f"- {k}" for k in R["kesimpulan"]] + ["\n## Rekomendasi\n"] + [f"{i}. {k}" for i, k in enumerate(R["rekomendasi"], 1)]
    return "\n".join(md)

def _has_tab():
    try: import tabulate; return True
    except Exception: return False

# ------------------------------------------------------------------ PDF
def make_pdf(R, cp):
    from reportlab.lib.pagesizes import A4
    from reportlab.lib import colors
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image, PageBreak, KeepTogether
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    d = os.path.join(os.path.dirname(matplotlib.__file__), "mpl-data", "fonts", "ttf")
    for n, fn in (("DV", "DejaVuSans.ttf"), ("DV-B", "DejaVuSans-Bold.ttf")):
        if n not in pdfmetrics.getRegisteredFontNames(): pdfmetrics.registerFont(TTFont(n, os.path.join(d, fn)))
    from reportlab.pdfbase.pdfmetrics import registerFontFamily
    registerFontFamily("DV", normal="DV", bold="DV-B", italic="DV", boldItalic="DV-B")
    P_, u, T = R["P"], R["P"]["satuan"], R["T"]
    pink, dark = colors.HexColor("#be185d"), colors.HexColor("#4a1d33")
    H1 = ParagraphStyle("h1", fontName="DV-B", fontSize=17, textColor=pink, spaceAfter=4)
    H2 = ParagraphStyle("h2", fontName="DV-B", fontSize=12, textColor=pink, spaceBefore=10, spaceAfter=5)
    H3 = ParagraphStyle("h3", fontName="DV-B", fontSize=9.5, textColor=dark, spaceBefore=6, spaceAfter=3)
    B = ParagraphStyle("b", fontName="DV", fontSize=8.5, leading=12, textColor=dark)
    C = ParagraphStyle("c", fontName="DV", fontSize=7, leading=9, textColor=dark)
    CB = ParagraphStyle("cb", parent=C, fontName="DV-B", textColor=colors.white)
    esc = lambda s: str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    def tbl(df, widths=None, fmt=None, crit_col=None):
        fmt = fmt or {}
        rows = [[Paragraph(esc(c), CB) for c in df.columns]]
        for _, r in df.iterrows():
            rows.append([Paragraph(esc(fmt[c](r[c]) if c in fmt else (f(r[c]) if isinstance(r[c], (int, float)) and not isinstance(r[c], bool) else ("Ya" if r[c] is True else "Tidak" if r[c] is False else r[c]))), C) for c in df.columns])
        t = Table(rows, colWidths=widths, repeatRows=1)
        st = [("BACKGROUND", (0, 0), (-1, 0), pink), ("GRID", (0, 0), (-1, -1), .25, colors.HexColor("#f9a8d4")), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
              ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#fff1f7")]), ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]
        if crit_col:
            for i, v in enumerate(df[crit_col].tolist(), 1):
                if v: st.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor("#fbcfe8")))
        t.setStyle(TableStyle(st)); return t
    buf = io.BytesIO(); W = A4[0] - 3 * cm
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=1.5 * cm, rightMargin=1.5 * cm, topMargin=1.5 * cm, bottomMargin=1.5 * cm,
                            title=f"Laporan Proyek {P_['nama']}")
    S = [Paragraph("Laporan Analisis PERT–CPM", H1), Paragraph(esc(P_["nama"]), ParagraphStyle("sub", parent=B, fontSize=10, spaceAfter=6))]
    S += [Paragraph("1. Informasi proyek", H2), tbl(R["info"], [4 * cm, W - 4 * cm])]
    S += [Paragraph("2. Daftar aktivitas dan predecessor", H2), tbl(R["aktivitas"], [1.2 * cm, W - 6.4 * cm, 3 * cm, 2.2 * cm])]
    S += [Paragraph("3. Hasil CPM", H2), tbl(R["cpm"], [1.0 * cm, W - 12.9 * cm, 2.2 * cm, 1.4 * cm, 1.1 * cm, 1.1 * cm, 1.1 * cm, 1.1 * cm, 1.3 * cm, 1.6 * cm], crit_col="Kritis"),
          Paragraph("Baris berwarna pink tua = aktivitas kritis (slack 0).", C)]
    S += [Paragraph("4. Hasil PERT", H2), tbl(R["pert"], [1.0 * cm, W - 10.6 * cm, 1.4 * cm, 1.4 * cm, 1.4 * cm, 1.8 * cm, 1.8 * cm, 1.8 * cm],
                                             fmt={k: (lambda v: f"{v:.2f}") for k in ("TE", "SD", "Var")}), Spacer(1, 4), tbl(R["pert_ringkas"], [6 * cm, 4 * cm])]
    S += [Paragraph("5. Jalur kritis", H2), Paragraph(f"Durasi proyek (CPM): <b>{f(T)} {u}</b>.", B)]
    for p in R["paths"]: S.append(Paragraph("• " + " → ".join(p), B))
    S += [PageBreak(), Paragraph("6. Gantt Chart (jadwal awal, ES–EF)", H2),
          Image(io.BytesIO(gantt_png(cp, "Gantt Chart jadwal awal", unit=u)), width=W, height=W * (0.34 * len(cp) + 1.5) / 8.6),
          Paragraph("Batang pink tua = aktivitas kritis, pink muda = non-kritis, arsir = slack.", C)]
    S += [PageBreak(), Paragraph("7. Hasil simulasi", H2), Paragraph("Setiap skenario hanya menunda waktu mulai satu aktivitas; durasi aktivitas tidak diubah.", B), Spacer(1, 4)]
    S.append(tbl(R["sim_ringkas"].drop(columns=["Perubahan"]), [W - 12.6 * cm, 2.1 * cm, 2.1 * cm, 1.4 * cm, 4.8 * cm, 2.2 * cm]))
    for i, sc in enumerate(R["scs"], 1):
        sres, sT, sp = sc["sim"]
        blk = [Paragraph(esc(sc["nama"]), H3), Paragraph(esc(sc["deskripsi"]) + f". Durasi proyek {f(T)} → {f(sT)} {u}.", B)]
        blk += [Paragraph("• " + esc(a), B) for a in sc["alasan"]]
        S += blk
        S.append(Image(io.BytesIO(gantt_png(sres, f"Gantt hasil simulasi – {sc['nama'].split(' – ')[0]}", ref=cp, unit=u)), width=W, height=W * (0.34 * len(cp) + 1.5) / 8.6))
    S += [PageBreak(), Paragraph("8. Perbandingan jadwal (awal vs simulasi)", H2)]
    bd = R["banding"]; cmpdf = pd.DataFrame({"ID": bd.ID, "Aktivitas": bd.Aktivitas, "Awal (ES–EF)": [f"{f(a)}–{f(b)}" for a, b in zip(bd["ES awal"], bd["EF awal"])]})
    for i in range(1, len(R["scs"]) + 1):
        cmpdf[f"S{i} (ES–EF)"] = [f"{f(a)}–{f(b)}" + (f" ({f(d)})" if abs(d) > 1e-9 else "") for a, b, d in zip(bd[f"ES simulasi S{i}"], bd[f"EF simulasi S{i}"], bd[f"Δ Selesai S{i}"])]
    n = len(cmpdf.columns) - 2; S.append(tbl(cmpdf, [1.0 * cm, W - 1.0 * cm - 3.0 * cm * (n + 0) - 0.0 * cm] + [3.0 * cm] * n))
    S.append(Paragraph("Angka dalam kurung = pergeseran waktu selesai (EF) dibanding jadwal awal; tanpa kurung = jadwal tidak berubah.", C))
    S += [Paragraph("9. Kesimpulan dan rekomendasi", H2), Paragraph("Kesimpulan", H3)] + [Paragraph("• " + esc(k), B) for k in R["kesimpulan"]]
    S += [Paragraph("Rekomendasi", H3)] + [Paragraph(f"{i}. " + esc(k), B) for i, k in enumerate(R["rekomendasi"], 1)]
    def foot(c, d_):
        c.saveState(); c.setFont("DV", 7); c.setFillColor(colors.grey); c.drawString(1.5 * cm, .9 * cm, f"Laporan PERT–CPM – {P_['nama']}"); c.drawRightString(A4[0] - 1.5 * cm, .9 * cm, f"Halaman {d_.page}"); c.restoreState()
    doc.build(S, onFirstPage=foot, onLaterPages=foot); return buf.getvalue()
