"""Logika CPM, PERT, validasi, dan simulasi (tanpa dependensi UI)."""
import math
from collections import defaultdict, deque
import pandas as pd

TOL = 1e-9

def parse_pred(s):
    if s is None or (isinstance(s, float) and math.isnan(s)):
        return []
    if isinstance(s, (list, tuple)):
        s = ",".join(s)
    return [x.strip().upper() for x in str(s).replace(";", ",").split(",")
            if x.strip() and x.strip() not in {"-", "—"}]

def _graph(df):
    preds = {r.id: parse_pred(r.pred) for r in df.itertuples()}
    succs = defaultdict(list)
    for k, ps in preds.items():
        for p in ps:
            succs[p].append(k)
    return preds, succs

def topo_order(df):
    preds, succs = _graph(df)
    indeg = {k: len(v) for k, v in preds.items()}
    q, order = deque(k for k, d in indeg.items() if d == 0), []
    while q:
        n = q.popleft(); order.append(n)
        for s in succs[n]:
            indeg[s] -= 1
            if indeg[s] == 0:
                q.append(s)
    return order  # panjang < jumlah aktivitas => ada siklus

def validate(df):
    """Mengembalikan daftar pesan error (kosong = valid)."""
    err, ids = [], [str(i).strip().upper() for i in df["id"]]
    if len(df) == 0: return ["Belum ada aktivitas."]
    if len(set(ids)) != len(ids): err.append("ID aktivitas harus unik.")
    if any(not i for i in ids): err.append("ID aktivitas tidak boleh kosong.")
    for r in df.itertuples():
        if r.dur is None or pd.isna(r.dur) or r.dur <= 0:
            err.append(f"{r.id}: durasi CPM harus > 0 (tidak boleh negatif/nol).")
        if any(pd.isna(x) or x < 0 for x in (r.a, r.m, r.b)):
            err.append(f"{r.id}: estimasi a, m, b tidak boleh negatif/kosong.")
        elif not (r.a <= r.m <= r.b):
            err.append(f"{r.id}: harus berlaku a ≤ m ≤ b.")
        for p in parse_pred(r.pred):
            if p not in ids: err.append(f"{r.id}: predecessor '{p}' tidak ditemukan.")
            if p == r.id: err.append(f"{r.id}: tidak boleh menjadi predecessor dirinya sendiri.")
    if not err and len(topo_order(df)) != len(df):
        err.append("Terdeteksi hubungan siklus (circular dependency).")
    return err

def cpm(df, col="dur"):
    """Forward/backward pass. Return (tabel hasil, durasi proyek, daftar jalur kritis)."""
    df = df.copy(); df["id"] = df["id"].str.upper()
    preds, succs = _graph(df)
    D = dict(zip(df.id, df[col].astype(float)))
    delay = {}                                        # penundaan mulai (opsional): aktivitas tidak boleh mulai sebelum waktu ini
    if "tunda" in df.columns:
        delay = {k: float(v) for k, v in zip(df.id, df["tunda"]) if not pd.isna(v)}
    lead = {}                                         # percepatan jadwal (opsional): aktivitas boleh mulai n hari sebelum predecessor selesai
    if "maju" in df.columns:
        lead = {k: float(v) for k, v in zip(df.id, df["maju"]) if not pd.isna(v)}
    order = topo_order(df)
    ES, EF, LS, LF = {}, {}, {}, {}
    for n in order:                                   # forward pass
        ES[n] = max(max((EF[p] for p in preds[n]), default=0.0) - lead.get(n, 0.0), delay.get(n, 0.0), 0.0)
        EF[n] = ES[n] + D[n]
    T = max(EF.values())
    for n in reversed(order):                         # backward pass
        LF[n] = min((LS[s] + lead.get(s, 0.0) for s in succs[n]), default=T)
        LS[n] = LF[n] - D[n]
    rows = []
    for r in df.itertuples():
        n = r.id; sl = round(LS[n] - ES[n], 9)
        rows.append(dict(ID=n, Aktivitas=r.nama, Predecessor=", ".join(preds[n]) or "-",
                         Durasi=D[n], ES=ES[n], EF=EF[n], LS=LS[n], LF=LF[n],
                         Slack=sl, Kritis=abs(sl) < TOL))
    res = pd.DataFrame(rows)
    crit = {x.ID for x in res.itertuples() if x.Kritis}
    paths = []
    def dfs(n, path):
        nxt = [s for s in succs[n] if s in crit and abs(EF[n] - lead.get(s, 0.0) - ES[s]) < TOL]
        if not nxt:
            if abs(EF[n] - T) < TOL: paths.append(path)
            return
        for s in nxt: dfs(s, path + [s])
    for n in order:      # awal jalur kritis: tidak ada predecessor kritis yang rapat (ES = 0 atau mulai ditunda)
        if n in crit and not any(p in crit and abs(EF[p] - lead.get(n, 0.0) - ES[n]) < TOL for p in preds[n]): dfs(n, [n])
    return res, T, paths

def pert(df, target):
    """PERT: TE, SD, Var; jalur kritis berdasar TE; Z & probabilitas (aproksimasi normal)."""
    d = df.copy(); d["id"] = d["id"].str.upper()
    d["TE"] = (d.a + 4 * d.m + d.b) / 6
    d["SD"] = (d.b - d.a) / 6
    d["Var"] = d.SD ** 2
    res, TEp, paths = cpm(d, "TE")
    res["a"], res["m"], res["b"] = d.a.values, d.m.values, d.b.values
    res["TE"], res["SD"], res["Var"] = d.TE.values, d.SD.values, d.Var.values
    var_of = dict(zip(d.id, d.Var))
    # bila ada >1 jalur kritis, dipakai jalur dengan varians terbesar (konservatif)
    var_paths = [sum(var_of[x] for x in p) for p in paths]
    best = max(range(len(paths)), key=lambda i: var_paths[i])
    varp = var_paths[best]; sdp = math.sqrt(varp)
    z = (target - TEp) / sdp if sdp > 0 else (math.inf if target >= TEp else -math.inf)
    prob = 0.5 * (1 + math.erf(z / math.sqrt(2))) if math.isfinite(z) else float(z > 0)
    return dict(table=res, TE_proyek=TEp, var=varp, sd=sdp, z=z, prob=prob,
                paths=paths, path_used=paths[best])

def apply_changes(df, changes):
    """changes: {id: delta_durasi}. Durasi CPM dan a,m,b digeser sama besar (min. 0,1)."""
    d = df.copy()
    for c in ("dur", "a", "m", "b"): d[c] = d[c].astype(float)
    for k, delta in changes.items():
        i = d.index[d.id == k]
        for c in ("dur", "a", "m", "b"):
            d.loc[i, c] = (d.loc[i, c] + delta).clip(lower=0.1)
    return d

def apply_delays(df, delays):
    """delays: {id: waktu paling awal aktivitas boleh mulai}. Durasi TIDAK berubah; hanya waktu mulai yang ditunda."""
    d = df.copy(); d["id"] = d["id"].str.upper()
    if "tunda" not in d.columns: d["tunda"] = float("nan")
    d["tunda"] = d["tunda"].astype(float)
    for k, t in delays.items(): d.loc[d["id"] == str(k).upper(), "tunda"] = float(t)
    return d

def apply_leads(df, leads):
    """leads: {id: n hari}. Aktivitas dimulai n hari LEBIH AWAL dari saat predecessor selesai (tumpang tindih / fast tracking).
    Durasi TIDAK berubah; hanya waktu mulai yang dimajukan."""
    d = df.copy(); d["id"] = d["id"].str.upper()
    if "maju" not in d.columns: d["maju"] = float("nan")
    d["maju"] = d["maju"].astype(float)
    for k, n in leads.items(): d.loc[d["id"] == str(k).upper(), "maju"] = float(n)
    return d

def max_lead(res, k):
    """Batas memajukan waktu mulai k: tidak boleh mulai sebelum predecessor-nya sendiri mulai (dan tidak sebelum hari ke-0)."""
    r = res.set_index("ID"); ps = [p.strip() for p in str(r.loc[k, "Predecessor"]).split(",") if p.strip() and p.strip() != "-"]
    return 0.0 if not ps else max(0.0, float(r.loc[k, "ES"]) - max(float(r.loc[p, "ES"]) for p in ps))

def compare(base, sim):
    (b, tb, pb), (s, ts, ps) = base, sim
    m = b[["ID", "Aktivitas", "ES", "EF", "LS", "LF", "Slack", "Kritis"]].merge(
        s[["ID", "Durasi", "ES", "EF", "LS", "LF", "Slack", "Kritis"]], on="ID", suffixes=(" awal", " simulasi"))
    m["Δ Mulai"] = m["ES simulasi"] - m["ES awal"]
    m["Δ Selesai"] = m["EF simulasi"] - m["EF awal"]
    m["Δ Slack"] = m["Slack simulasi"] - m["Slack awal"]
    m["Status"] = m.apply(lambda r: "Menjadi kritis" if (not r["Kritis awal"] and r["Kritis simulasi"])
                          else "Tidak lagi kritis" if (r["Kritis awal"] and not r["Kritis simulasi"]) else "-", axis=1)
    summ = {"Durasi proyek": (tb, ts, ts - tb),
            "Jumlah aktivitas kritis": (int(b.Kritis.sum()), int(s.Kritis.sum()), int(s.Kritis.sum() - b.Kritis.sum())),
            "Jalur kritis": (" | ".join("→".join(p) for p in pb), " | ".join("→".join(p) for p in ps), "")}
    return m, summ


# ------------------------------------------------------------------ CRUD aktivitas
COLS = ["id", "nama", "pred", "dur", "a", "m", "b"]

def _norm(rec):
    """Rapikan satu record aktivitas (ID huruf besar, predecessor 'B,C')."""
    r = dict(rec)
    r["id"] = str(r.get("id", "")).strip().upper()
    r["nama"] = str(r.get("nama", "")).strip()
    r["pred"] = ",".join(parse_pred(r.get("pred", "")))
    for c in ("dur", "a", "m", "b"):
        r[c] = float(r[c]) if r.get(c) is not None else float("nan")
    return {c: r[c] for c in COLS}

def dependents(df, act_id):
    """ID aktivitas lain yang memakai act_id sebagai predecessor."""
    act_id = str(act_id).upper()
    return [r.id for r in df.itertuples() if act_id in parse_pred(r.pred)]

def create_activity(df, rec):
    """CREATE. Return (df_baru, errors). Bila ada error, df asli dikembalikan."""
    r = _norm(rec)
    if not r["id"]: return df, ["ID aktivitas tidak boleh kosong."]
    if r["id"] in set(df["id"].str.upper()): return df, [f"ID '{r['id']}' sudah dipakai."]
    new = pd.concat([df, pd.DataFrame([r])], ignore_index=True)[COLS]
    err = validate(new)
    return (df, err) if err else (new, [])

def update_activity(df, old_id, rec):
    """UPDATE. Jika ID diganti, referensi di predecessor aktivitas lain ikut diperbarui."""
    old_id, r = str(old_id).upper(), _norm(rec)
    d = df.copy(); d["id"] = d["id"].str.upper()
    if old_id not in set(d["id"]): return df, [f"Aktivitas '{old_id}' tidak ditemukan."]
    if not r["id"]: return df, ["ID aktivitas tidak boleh kosong."]
    if r["id"] != old_id and r["id"] in set(d["id"]): return df, [f"ID '{r['id']}' sudah dipakai."]
    if r["id"] != old_id:
        d["pred"] = [",".join(r["id"] if p == old_id else p for p in parse_pred(x)) for x in d["pred"]]
    i = d.index[d["id"] == old_id][0]
    for c in COLS: d.at[i, c] = r[c]
    d = d[COLS].reset_index(drop=True)
    err = validate(d)
    return (df, err) if err else (d, [])

def delete_activity(df, act_id, cascade=False):
    """DELETE. Jika masih menjadi predecessor aktivitas lain, hanya boleh dengan cascade=True
    (ID tersebut dilepas dari predecessor aktivitas yang bergantung padanya)."""
    act_id = str(act_id).upper()
    d = df.copy(); d["id"] = d["id"].str.upper()
    if act_id not in set(d["id"]): return df, [f"Aktivitas '{act_id}' tidak ditemukan."]
    dep = dependents(d, act_id)
    if dep and not cascade:
        return df, [f"{act_id} masih menjadi predecessor dari: {', '.join(dep)}."]
    d["pred"] = [",".join(p for p in parse_pred(x) if p != act_id) for x in d["pred"]]
    d = d[d["id"] != act_id][COLS].reset_index(drop=True)
    if len(d) == 0: return df, ["Proyek harus memiliki minimal 1 aktivitas."]
    err = validate(d)
    return (df, err) if err else (d, [])


# ------------------------------------------------------------------ Slack per jalur
def slack_paths(res, T, max_paths=2000):
    """Semua jalur (aktivitas awal -> aktivitas akhir) beserta durasi & slack jalur.

    Slack jalur = Durasi proyek - Durasi jalur. Jalur kritis => slack 0.
    Sifat penting: slack sebuah aktivitas = slack terkecil dari semua jalur yang melewatinya.
    res = tabel hasil cpm()."""
    dur = dict(zip(res.ID, res.Durasi))
    succs, starts = defaultdict(list), []
    for r in res.itertuples():
        ps = [p.strip() for p in str(r.Predecessor).split(",") if p.strip() and p.strip() != "-"]
        if not ps: starts.append(r.ID)
        for p in ps: succs[p].append(r.ID)
    found = []
    def dfs(n, path):
        if len(found) >= max_paths: return
        if not succs[n]: found.append(path); return
        for s in succs[n]: dfs(s, path + [s])
    for s in starts: dfs(s, [s])
    rows = [dict(Path=p, Jalur=" → ".join(p), Durasi=sum(dur[x] for x in p),
                 SlackJalur=round(T - sum(dur[x] for x in p), 9)) for p in found]
    out = pd.DataFrame(rows, columns=["Path", "Jalur", "Durasi", "SlackJalur"])
    out["Kritis"] = out.SlackJalur.abs() < TOL
    return out.sort_values(["Durasi", "Jalur"], ascending=[False, True]).reset_index(drop=True)

def slack_steps(res):
    """Teks langkah hitung slack per aktivitas, mis. 'LS − ES = 4 − 3 = 1'."""
    f = lambda x: f"{x:.2f}".rstrip("0").rstrip(".") if abs(x - round(x)) > 1e-9 else str(int(round(x)))
    return [f"LS − ES = {f(r.LS)} − {f(r.ES)} = {f(r.Slack)}" for r in res.itertuples()]


def explain(base, sim, delays, unit="hari", durs=None, leads=None):
    """Penjelasan sederhana mengapa durasi proyek berubah / tidak berubah.
    base, sim = hasil cpm() (res, T, paths); delays = {id: waktu mulai baru};
    durs = {id: durasi baru} untuk percepatan (pengurangan durasi) aktivitas."""
    (b, T0, p0), (s, T1, p1) = base, sim
    b, s = b.set_index("ID"), s.set_index("ID")
    f = lambda x: f"{x:.2f}".rstrip("0").rstrip(".") if abs(x - round(x)) > 1e-9 else str(int(round(x)))
    out = []
    for k, t in delays.items():
        k = k.upper(); sl, es0 = b.loc[k, "Slack"], b.loc[k, "ES"]
        tipe = "kritis" if b.loc[k, "Kritis"] else "non-kritis"
        geser = t - es0
        if geser <= TOL:
            out.append(f"Aktivitas {k} tetap mulai paling awal pada hari ke-{f(es0)}, sehingga tidak ada yang bergeser."); continue
        out.append(f"Aktivitas {k} ({tipe}, slack {f(sl)} {unit}) ditunda: mulai dari hari ke-{f(es0)} menjadi hari ke-{f(t)}, "
                   f"yaitu mundur {f(geser)} {unit}. Durasi {k} tetap {f(b.loc[k, 'Durasi'])} {unit}.")
        if sl <= TOL:
            out.append(f"Karena {k} kritis (slack 0), tidak ada cadangan waktu. Setiap hari penundaan langsung menggeser seluruh aktivitas "
                       f"sesudahnya sehingga durasi proyek {f(T0)} → {f(T1)} {unit}.")
        elif geser <= sl + TOL:
            out.append(f"Penundaan {f(geser)} {unit} masih di dalam slack {f(sl)} {unit}, jadi hanya memakai cadangan waktu. "
                       f"Slack {k} tinggal {f(s.loc[k, 'Slack'])} {unit} dan durasi proyek tetap {f(T1)} {unit}.")
        else:
            out.append(f"Penundaan {f(geser)} {unit} melebihi slack {f(sl)} {unit} (kelebihan {f(geser - sl)} {unit}). Cadangan waktu habis dan "
                       f"kelebihannya mendorong aktivitas sesudahnya, sehingga durasi proyek {f(T0)} → {f(T1)} {unit}.")
    for k, n in (leads or {}).items():
        k = k.upper(); es0 = b.loc[k, "ES"]; sl = b.loc[k, "Slack"]
        tipe = "kritis" if b.loc[k, "Kritis"] else "non-kritis"
        out.append(f"Aktivitas {k} ({tipe}) dipercepat: waktu mulai dimajukan {f(n)} {unit} (tumpang tindih dengan predecessor), dari hari ke-{f(es0)} "
                   f"menjadi hari ke-{f(s.loc[k, 'ES'])}. Durasi {k} tetap {f(b.loc[k, 'Durasi'])} {unit}.")
        if sl > TOL:
            out.append(f"{k} non-kritis (slack {f(sl)} {unit}), sehingga memajukannya tidak memperpendek jalur kritis.")
        elif T0 - T1 >= n - TOL:
            out.append(f"{k} kritis (slack 0): memajukan waktu mulainya memperpendek jalur kritis sebesar {f(n)} {unit}, durasi proyek {f(T0)} → {f(T1)} {unit}.")
        else:
            out.append(f"{k} kritis, tetapi durasi proyek hanya turun {f(T0 - T1)} {unit} (bukan {f(n)} {unit}) karena jalur lain menjadi penentu: "
                       f"setelah {k} dimajukan, jalur lain yang lebih panjang ikut menjadi kritis dan tidak dipersingkat oleh {k}.")
    for k, dn in (durs or {}).items():
        k = k.upper(); d0, sl = b.loc[k, "Durasi"], b.loc[k, "Slack"]; r = d0 - dn
        tipe = "kritis" if b.loc[k, "Kritis"] else "non-kritis"
        out.append(f"Aktivitas {k} ({tipe}) dipercepat: durasi {f(d0)} → {f(dn)} {unit} (berkurang {f(r)} {unit}).")
        if sl > TOL:
            out.append(f"{k} non-kritis (slack {f(sl)} {unit}), sehingga mempercepatnya tidak memperpendek jalur kritis.")
        elif T0 - T1 >= r - TOL:
            out.append(f"{k} kritis (slack 0): pengurangan durasi langsung memperpendek jalur kritis sebesar {f(r)} {unit}, durasi proyek {f(T0)} → {f(T1)} {unit}.")
        else:
            out.append(f"{k} kritis, tetapi durasi proyek hanya turun {f(T0 - T1)} {unit} (bukan {f(r)} {unit}) karena jalur lain yang lebih panjang "
                       f"menjadi penentu: setelah {k} dipercepat, jalur tersebut ikut menjadi kritis dan tidak bisa dipersingkat oleh {k}.")
    if abs(T1 - T0) < TOL:
        out.append("Kesimpulan: waktu penyelesaian proyek TIDAK berubah karena aktivitas yang ditunda masih punya cadangan waktu (slack) yang cukup.")
    elif T1 > T0:
        out.append(f"Kesimpulan: waktu penyelesaian proyek menjadi lebih panjang {f(T1 - T0)} {unit} karena penundaan terjadi pada jalur yang tidak punya cadangan waktu (atau melebihinya).")
    else:
        out.append(f"Kesimpulan: proyek lebih cepat {f(T0 - T1)} {unit}.")
    j0, j1 = {"→".join(p) for p in p0}, {"→".join(p) for p in p1}
    out.append("Jalur kritis tidak berubah: " + "; ".join(sorted(j1)) + "." if j0 == j1 else
               "Jalur kritis berubah dari " + "; ".join(sorted(j0)) + " menjadi " + "; ".join(sorted(j1)) + ".")
    new = [k for k in s.index if s.loc[k, "Kritis"] and not b.loc[k, "Kritis"]]
    if new: out.append("Aktivitas yang menjadi kritis: " + ", ".join(new) + ".")
    return out
