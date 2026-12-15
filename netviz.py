"""Diagram jaringan AON dengan simpul 4 kuadran (ES, EF, LS, LF) seperti contoh di materi.

Tanpa dependensi UI: menghasilkan string SVG yang bisa ditampilkan Streamlit
(components.html) maupun diunduh sebagai file .svg.

Tata letak simpul (sama dengan slide materi):
    +---------+------+---------+
    |   ES    |  ID  |   EF    |
    +---------+      +---------+
    |   LS    | durasi|   LF    |
    +---------+------+---------+

Tata letak: kolom = level terpanjang dari Start; urutan baris diatur agar panah sesedikit mungkin
bersilangan; posisi vertikal diseimbangkan (mendekati rata-rata tetangga) sehingga panah lurus dan rapi.
Panah yang melompati kolom dilewatkan lewat titik bantu agar tidak menembus simpul lain.
"""
import math
import random
from functools import lru_cache
from html import escape

R, STRIP = 46, 36                 # radius simpul & lebar strip tengah
DX = 205                          # jarak antar kolom
MX, MY_TOP = 70, 70               # margin kiri, ruang legenda di atas
LABEL_PAD = 22                    # ruang label "Slack = n" di bawah simpul
C_ES, C_EF, C_LS, C_LF, C_ID = "#5BBDE4", "#C98A00", "#BFBFBF", "#4AD4B0", "#FFD980"
INK, CRIT_COLOR, EDGE = "#1f2937", "#dc2626", "#6b7280"


def num(x):
    """Angka biasa: 3.0 -> '3', 2.5 -> '2.5', 4.3333 -> '4.33' (tanpa nol di belakang)."""
    x = float(x)
    if abs(x - round(x)) < 1e-9:
        return str(int(round(x)))
    return f"{x:.2f}".rstrip("0").rstrip(".")


# ------------------------------------------------------------------ tata letak
def _separate(d, gaps):
    """Posisi y terdekat dengan keinginan d (kuadrat terkecil) dengan y[i+1]-y[i] >= gaps[i] (PAV)."""
    cum = [0.0]
    for g in gaps: cum.append(cum[-1] + g)
    blocks = []                                           # [jumlah z, banyak, indeks awal]
    for i, di in enumerate(d):
        blocks.append([di - cum[i], 1, i])
        while len(blocks) > 1 and blocks[-2][0] / blocks[-2][1] > blocks[-1][0] / blocks[-1][1]:
            b = blocks.pop(); blocks[-1][0] += b[0]; blocks[-1][1] += b[1]
    y = [0.0] * len(d)
    for s, n, i0 in blocks:
        for i in range(i0, i0 + n): y[i] = s / n + cum[i]
    return y


def _crossings(order, gap_edges):
    pos = {n: i for o in order.values() for i, n in enumerate(o)}
    total = 0
    for edges in gap_edges.values():
        for i in range(len(edges)):
            a1, b1 = edges[i]
            for j in range(i + 1, len(edges)):
                a2, b2 = edges[j]
                if a1 != a2 and b1 != b2 and (pos[a1] - pos[a2]) * (pos[b1] - pos[b2]) < 0: total += 1
    return total


@lru_cache(maxsize=64)
def _layout_cached(preds_key, crit_key, show_slack):
    preds = {k: list(v) for k, v in preds_key}
    crit = set(crit_key)
    lvl = {"Start": 0}
    def get(n):
        if n not in lvl: lvl[n] = 1 + max((get(p) for p in preds[n]), default=0)
        return lvl[n]
    for n in preds: get(n)
    # --- simpul bantu untuk panah yang melompati kolom
    chains, edges, w, dinfo = {}, [], {}, {}
    for v, ps in preds.items():
        for u in ps:
            seq = [u] + [f"~{u}>{v}#{k}" for k in range(lvl[u] + 1, lvl[v])] + [v]
            for k, d in enumerate(seq[1:-1], start=lvl[u] + 1): lvl[d] = k
            chains[(u, v)] = seq
            for d_ in seq[1:-1]: dinfo[d_] = (u, v)
            for a, b in zip(seq, seq[1:]):
                edges.append((a, b))
                w[(a, b)] = 8.0 if (u in crit and v in crit and len(seq) == 2) else (2.0 if len(seq) > 2 else 1.0)
    cols = {}
    for n, l in lvl.items(): cols.setdefault(l, []).append(n)
    maxl = max(cols)
    gap_edges = {c: [(a, b) for a, b in edges if lvl[a] == c] for c in range(maxl)}
    nb = {n: [] for n in lvl}
    for a, b in edges: nb[a].append((b, w[(a, b)])); nb[b].append((a, w[(a, b)]))
    real = lambda n: not n.startswith("~")

    def sweep(order):
        def positions(): return {n: i for o in order.values() for i, n in enumerate(o)}
        pos = positions()
        for c in range(1, maxl + 1):
            cur = {n: i for i, n in enumerate(order[c])}
            key = {n: (sum(pos[a] for a, b in edges if b == n) / k if (k := sum(1 for a, b in edges if b == n)) else cur[n]) for n in order[c]}
            order[c].sort(key=lambda n: key[n])
            pos = positions()
        for c in range(maxl - 1, -1, -1):
            cur = {n: i for i, n in enumerate(order[c])}
            key = {n: (sum(pos[b] for a, b in edges if a == n) / k if (k := sum(1 for a, b in edges if a == n)) else cur[n]) for n in order[c]}
            order[c].sort(key=lambda n: key[n])
            pos = positions()

    def improve(order):
        best = _crossings(order, gap_edges)
        changed = True
        while changed and best > 0:
            changed = False
            for c in order:
                for i in range(len(order[c]) - 1):
                    order[c][i], order[c][i + 1] = order[c][i + 1], order[c][i]
                    cst = _crossings(order, gap_edges)
                    if cst < best: best, changed = cst, True
                    else: order[c][i], order[c][i + 1] = order[c][i + 1], order[c][i]
        return best

    pad = LABEL_PAD if show_slack else 0
    def place(order):
        # --- koordinat y: seimbangkan terhadap tetangga, jaga jarak minimum
        size = lambda n: (2 * R + 26 + pad) if real(n) else 14
        y = {}
        for c, o in order.items():
            for i, n in enumerate(o): y[n] = (i - (len(o) - 1) / 2) * 150.0
        for it in range(60):
            seq = range(1, maxl + 1) if it % 2 == 0 else range(maxl - 1, -1, -1)
            for c in list(seq) + [0]:
                o = order[c]
                want = [sum(wt * y[m] for m, wt in nb[n]) / sum(wt for _, wt in nb[n]) if nb[n] else y[n] for n in o]
                gaps = [(size(a) + size(b)) / 2 for a, b in zip(o, o[1:])]
                for n, v in zip(o, _separate(want, gaps)): y[n] = v
        # --- kunci ke baris sejajar: simpul asli di kelipatan U (baris genap), titik bantu di kelipatan U/2.
        #     Simpul kritis (satu per kolom) dikunci di baris Start sehingga jalur kritis lurus mendatar.
        U = 2 * R + 34 + pad
        h = U / 2
        def need(a, b): return 2 if (real(a) and real(b)) else 1        # jarak minimum (satuan setengah baris)
        r0 = 2 * round(y["Start"] / U)
        row = {}
        for c, o in order.items():
            cr = [i for i, n in enumerate(o) if real(n) and n in crit]
            anchor = cr[0] if len(cr) == 1 else None
            if anchor is not None:
                row[o[anchor]] = r0
                for i in range(anchor - 1, -1, -1):                      # ke atas dari simpul kritis
                    r_ = round(y[o[i]] / h)
                    if real(o[i]) and r_ % 2: r_ -= 1
                    r_ = min(r_, row[o[i + 1]] - need(o[i], o[i + 1]))
                    if real(o[i]) and r_ % 2: r_ -= 1
                    row[o[i]] = r_
                for i in range(anchor + 1, len(o)):                      # ke bawah
                    r_ = round(y[o[i]] / h)
                    if real(o[i]) and r_ % 2: r_ += 1
                    r_ = max(r_, row[o[i - 1]] + need(o[i], o[i - 1]))
                    if real(o[i]) and r_ % 2: r_ += 1
                    row[o[i]] = r_
            else:
                for i, n in enumerate(o):
                    r_ = round(y[n] / h)
                    if real(n) and r_ % 2: r_ += 1
                    if i: r_ = max(r_, row[o[i - 1]] + need(n, o[i - 1]))
                    if real(n) and r_ % 2: r_ += 1
                    row[n] = r_
        # luruskan titik bantu: sedekat mungkin dengan garis lurus antara simpul asal dan tujuan
        for c, o in order.items():
            i = 0
            while i < len(o):
                if real(o[i]): i += 1; continue
                j = i
                while j < len(o) and not real(o[j]): j += 1
                lo = row[o[i - 1]] if i > 0 else None
                hi = row[o[j]] if j < len(o) else None
                want = []
                for n in o[i:j]:
                    u_, v_ = dinfo[n]
                    f = (lvl[n] - lvl[u_]) / (lvl[v_] - lvl[u_])
                    want.append(round(row[u_] + (row[v_] - row[u_]) * f))
                new, prev = [], lo
                for r_ in want:
                    r_ = max(r_, prev + 1) if prev is not None else r_
                    r_ = max(r_, (new[-1] + 1) if new else r_)
                    new.append(r_)
                if hi is not None:
                    for k in range(len(new) - 1, -1, -1):
                        lim = hi - 1 - (len(new) - 1 - k)
                        new[k] = min(new[k], lim)
                    ok = lo is None or new[0] >= lo + 1
                else: ok = True
                if ok and len(set(new)) == len(new):
                    for n, r_ in zip(o[i:j], new): row[n] = r_
                i = j
        for n, r_ in row.items(): y[n] = r_ * h
        return y, U

    rng = random.Random(7)
    def score_of(od):
        yy, U_ = place(od)
        slope = sum(w[(a_, b_)] * abs(yy[a_] - yy[b_]) for a_, b_ in edges) / U_
        bend = 0.0                                         # kelokan panah panjang (selisih kemiringan berurutan)
        for seq in chains.values():
            for p, q, r_ in zip(seq, seq[1:], seq[2:]):
                bend += abs((yy[r_] - yy[q]) - (yy[q] - yy[p])) / U_
        return _crossings(od, gap_edges) * 1000 + slope + 1.5 * bend, yy
    best = None
    for trial in range(24):
        order = {c: sorted(cols[c], key=lambda n: (not real(n), n)) for c in cols}
        if trial:
            for c in order: rng.shuffle(order[c])
        for _ in range(4): sweep(order)
        improve(order)
        sc, yy = score_of(order)
        if best is None or sc < best[0] - 1e-9: best = (sc, yy, {c: list(o) for c, o in order.items()})
    # penyempurnaan: tukar dua simpul sekolom bila skor membaik (persilangan tidak boleh bertambah)
    order, score = best[2], best[0]
    for _ in range(6):
        moved = False
        for c in order:
            n_c = len(order[c])
            for i in range(n_c):
                for j in range(i + 1, n_c):
                    order[c][i], order[c][j] = order[c][j], order[c][i]
                    sc, yy = score_of(order)
                    if sc < score - 1e-9: score, best, moved = sc, (sc, yy, None), True
                    else: order[c][i], order[c][j] = order[c][j], order[c][i]
        if not moved: break
    y = best[1]
    return lvl, y, {k: tuple(v) for k, v in chains.items()}


def _layout(preds, crit, show_slack=False):
    key = tuple(sorted((k, tuple(v)) for k, v in preds.items()))
    return _layout_cached(key, tuple(sorted(crit)), bool(show_slack))


def _rounded(points, r=40):
    """Polyline -> path SVG dengan sudut membulat (untuk panah yang melewati titik bantu)."""
    pts = [points[0]]
    for p in points[1:]:
        if abs(p[0] - pts[-1][0]) > 1e-6 or abs(p[1] - pts[-1][1]) > 1e-6: pts.append(p)
    d = f"M{pts[0][0]:.1f},{pts[0][1]:.1f}"
    for i in range(1, len(pts) - 1):
        a, b, c = pts[i - 1], pts[i], pts[i + 1]
        la, lc = math.hypot(b[0] - a[0], b[1] - a[1]), math.hypot(c[0] - b[0], c[1] - b[1])
        rr = min(r, la / 2, lc / 2)
        p1 = (b[0] - (b[0] - a[0]) / la * rr, b[1] - (b[1] - a[1]) / la * rr)
        p2 = (b[0] + (c[0] - b[0]) / lc * rr, b[1] + (c[1] - b[1]) / lc * rr)
        d += f" L{p1[0]:.1f},{p1[1]:.1f} Q{b[0]:.1f},{b[1]:.1f} {p2[0]:.1f},{p2[1]:.1f}"
    return d + f" L{pts[-1][0]:.1f},{pts[-1][1]:.1f}"


def _edge_routes(lvl, y, chains, ymin_shift):
    """Titik-titik tiap panah: dari tepi simpul asal, lewat titik bantu, ke tepi simpul tujuan.
    Ruas lurus dipakai selama tidak menyerempet simpul lain; jika menyerempet (terlalu curam),
    ruas itu diberi tikungan pendek di celah antar kolom."""
    P = {n: (MX + lvl[n] * DX, y[n] + ymin_shift) for n in lvl}
    reals = [n for n in lvl if not n.startswith("~")]

    def hits(pa, pb, skip):
        dx, dy = pb[0] - pa[0], pb[1] - pa[1]; L = dx * dx + dy * dy
        for n in reals:
            if n in skip: continue
            x0, y0 = P[n]
            t = 0 if L == 0 else max(0, min(1, ((x0 - pa[0]) * dx + (y0 - pa[1]) * dy) / L))
            if math.hypot(pa[0] + t * dx - x0, pa[1] + t * dy - y0) < R + 8: return True
        return False

    def unit(a, b):
        L = math.hypot(b[0] - a[0], b[1] - a[1]) or 1
        return ((b[0] - a[0]) / L, (b[1] - a[1]) / L)

    routes = {}
    for (u, v), seq in chains.items():
        way = [P[seq[0]]]
        for a_, b_ in zip(seq, seq[1:]):
            pa, pb = P[a_], P[b_]
            if abs(pa[1] - pb[1]) > 1e-6 and hits(pa, pb, {a_, b_}):
                way += [(pa[0] + R + 24, pa[1]), (pb[0] - R - 24, pb[1])]
            way.append(pb)
        du, dv = unit(way[0], way[1]), unit(way[-2], way[-1])
        st = (way[0][0] + du[0] * R, way[0][1] + du[1] * R)
        en = (way[-1][0] - dv[0] * (R + 3), way[-1][1] - dv[1] * (R + 3))
        routes[(u, v)] = [st] + way[1:-1] + [en]
    return P, routes


def network_svg(res, show_slack=False, mode="full"):
    """show_slack=True: label 'Slack = n' di bawah simpul.
    mode: 'full' = semua nilai; 'forward' = hanya ES-EF terisi (hitung maju); 'backward' = hanya LS-LF terisi (hitung mundur).
    Kuadran yang belum dihitung digambar pucat tanpa angka.
    res = tabel hasil cpm() (kolom ID, Aktivitas, Predecessor, Durasi, ES, EF, LS, LF, Slack, Kritis)."""
    hidden = {"forward": {"LS", "LF"}, "backward": {"ES", "EF"}}.get(mode, set())
    rows = {r.ID: r for r in res.itertuples()}
    EC = CRIT_COLOR   # warna panah jalur kritis (sama dengan menu Jaringan Proyek)
    preds = {}
    for k, r in rows.items():
        ps = [p.strip() for p in str(r.Predecessor).split(",") if p.strip() and p.strip() != "-"]
        preds[k] = ps if ps else ["Start"]
    crit_nodes = {"Start"} | {k for k, r in rows.items() if bool(r.Kritis)}
    lvl_all, y, chains = _layout(preds, crit_nodes, show_slack)
    real_nodes = [n for n in lvl_all if not n.startswith("~")]
    lvl = {n: lvl_all[n] for n in real_nodes}
    pad = LABEL_PAD if show_slack else 0
    ytop = min(y[n] for n in real_nodes) - R
    shift = MY_TOP + 10 - ytop
    P_all, routes = _edge_routes(lvl_all, y, chains, shift)
    P = {n: P_all[n] for n in real_nodes}
    W = int(MX * 2 + max(lvl.values()) * DX)
    H = int(max(p[1] for p in P.values()) + R + pad + 30)

    def is_crit(n): return n == "Start" or bool(rows[n].Kritis)
    def edge_crit(u, v):
        if not rows[v].Kritis: return False
        if u == "Start": return abs(rows[v].ES) < 1e-9
        return bool(rows[u].Kritis) and abs(rows[u].EF - rows[v].ES) < 1e-9

    edges = list(chains)

    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
           f'font-family="Poppins, Arial, sans-serif">',
           f'<rect width="{W}" height="{H}" fill="#ffffff" rx="14"/>',
           '<defs>'
           f'<marker id="ah" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{EDGE}"/></marker>'
           f'<marker id="ahc" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{EC}"/></marker>']
    for n in lvl:
        x, yy = P[n]
        out.append(f'<clipPath id="clip_{escape(n)}"><circle cx="{x}" cy="{yy:.1f}" r="{R}"/></clipPath>')
    out.append('</defs>')

    # ---- legenda
    lx = 20
    for lab, col in (("ES", C_ES), ("EF", C_EF), ("LS", C_LS), ("LF", C_LF), ("ID / Durasi", C_ID)):
        out.append(f'<rect x="{lx}" y="16" width="16" height="16" rx="3" fill="{col}" stroke="#9ca3af" stroke-width=".6"/>'
                   f'<text x="{lx + 22}" y="29" font-size="12" fill="{INK}">{lab}</text>')
        lx += 22 + 8 * len(lab) + 18
    out.append(f'<circle cx="{lx + 8}" cy="24" r="8" fill="#fff" stroke="{CRIT_COLOR}" stroke-width="3"/>'
               f'<text x="{lx + 22}" y="29" font-size="12" fill="{INK}">Jalur kritis (slack = 0)</text>')

    # ---- panah (digambar dulu agar berada di bawah simpul; jalur kritis paling atas)
    for (u, v) in sorted(edges, key=lambda e: edge_crit(*e)):
        pts = routes[(u, v)]
        crit = edge_crit(u, v)
        out.append(f'<path d="{_rounded(pts)}" fill="none" stroke="{EC if crit else EDGE}" '
                   f'stroke-width="{3.6 if crit else 1.6}" stroke-linejoin="round" '
                   f'marker-end="url(#{"ahc" if crit else "ah"})"/>')

    # ---- simpul 4 kuadran
    half, side = STRIP / 2, R - STRIP / 2
    fade = lambda k: ' fill-opacity=".18"' if k in hidden else ''
    for n in lvl:
        x, y = P[n]
        if n == "Start":
            vals = dict(ES=0, EF=0, LS=0, LF=0, D=0, tip="Start")
            ident = "Start"
        else:
            r = rows[n]
            vals = dict(ES=r.ES, EF=r.EF, LS=r.LS, LF=r.LF, D=r.Durasi,
                        tip=f"{n}: {r.Aktivitas} | ES={num(r.ES)} EF={num(r.EF)} LS={num(r.LS)} LF={num(r.LF)} Slack={num(r.Slack)}")
            ident = n
        out.append(f'<g><title>{escape(vals["tip"])}</title>')
        out.append(f'<g clip-path="url(#clip_{escape(n)})">'
                   f'<rect x="{x - R}" y="{y - R}" width="{side}" height="{R}" fill="{C_ES}"{fade("ES")}/>'
                   f'<rect x="{x - R}" y="{y}" width="{side}" height="{R}" fill="{C_LS}"{fade("LS")}/>'
                   f'<rect x="{x + half}" y="{y - R}" width="{side}" height="{R}" fill="{C_EF}"{fade("EF")}/>'
                   f'<rect x="{x + half}" y="{y}" width="{side}" height="{R}" fill="{C_LF}"{fade("LF")}/>'
                   f'<rect x="{x - half}" y="{y - R}" width="{STRIP}" height="{2 * R}" fill="{C_ID}"/>'
                   f'<line x1="{x - R}" y1="{y}" x2="{x - half}" y2="{y}" stroke="#fff" stroke-width="2"/>'
                   f'<line x1="{x + half}" y1="{y}" x2="{x + R}" y2="{y}" stroke="#fff" stroke-width="2"/>'
                   f'<line x1="{x - half}" y1="{y - R}" x2="{x - half}" y2="{y + R}" stroke="#fff" stroke-width="2"/>'
                   f'<line x1="{x + half}" y1="{y - R}" x2="{x + half}" y2="{y + R}" stroke="#fff" stroke-width="2"/></g>')
        cx_l, cx_r = x - half - side / 2 + 1, x + half + side / 2 - 1
        for key, cx, cy in (("ES", cx_l, y - 13), ("LS", cx_l, y + 21), ("EF", cx_r, y - 13), ("LF", cx_r, y + 21)):
            if key in hidden: continue
            t = num(vals[key]); fs = 13 if len(t) <= 2 else 11 if len(t) == 3 else 9.5
            out.append(f'<text x="{cx:.1f}" y="{cy}" font-size="{fs}" font-weight="600" text-anchor="middle" fill="{INK}">{t}</text>')
        fs_id = 14 if len(ident) <= 1 else 9
        out.append(f'<text x="{x}" y="{y - 12}" font-size="{fs_id}" font-weight="700" text-anchor="middle" fill="{INK}">{escape(ident)}</text>')
        out.append(f'<text x="{x}" y="{y + 24}" font-size="13" font-weight="700" text-anchor="middle" fill="{INK}">{num(vals["D"])}</text>')
        out.append(f'<circle cx="{x}" cy="{y}" r="{R}" fill="none" stroke="{CRIT_COLOR if is_crit(n) else "#ffffff"}" '
                   f'stroke-width="{4 if is_crit(n) else 2}"/></g>')
    if show_slack:
        for n in lvl:
            if n == "Start": continue
            x, y = P[n]; sv = rows[n].Slack
            out.append(f'<text x="{x}" y="{y + R + 17}" font-size="13" font-weight="700" text-anchor="middle" '
                       f'fill="{CRIT_COLOR if rows[n].Kritis else INK}">Slack = {num(sv)}</text>')
    out.append('</svg>')
    return "\n".join(out), W, H
