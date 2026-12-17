import os
import sys
import json
import time
import tempfile
import urllib.request
from datetime import datetime, timedelta
import pandas as pd
from playwright.sync_api import sync_playwright

VERCEL_API_URL = os.getenv(
    "RECEPCION_API_URL",
    "https://recepcion-flores-ubate-flores-ubate.vercel.app/api/recepcion",
)
WF_URL = os.getenv("WF_URL", "https://webflowersub.azurewebsites.net/")
WF_USER = os.getenv("WF_USER", "daniel.espitia")
WF_PASS = os.getenv("WF_PASS", "De202611*")


def norm_block(val):
    s = str(val or "").strip().upper().replace(".0", "")
    return s.zfill(2) if s.isdigit() and len(s) == 1 else s


def parse_consolidated_excel(filepath, fallback_date):
    raw = pd.read_excel(filepath, header=None)
    header_idx = 0
    for i in range(min(15, len(raw))):
        row_vals = [str(x or "").strip().lower() for x in raw.iloc[i].tolist()]
        if any("bloque" in x for x in row_vals) and any("variedad" in x for x in row_vals):
            header_idx = i
            break

    # Detectar fila de semanas justo encima de los encabezados (ej: 202650, 202651)
    week_row = raw.iloc[header_idx - 1].tolist() if header_idx > 0 else []
    week_by_col = {}
    last_wk = ""
    for ci, val in enumerate(week_row):
        s = str(val or "").strip().replace(".0", "")
        if s.isdigit() and len(s) == 6 and s.startswith("20"):
            last_wk = s
        if last_wk:
            week_by_col[ci] = last_wk

    df = pd.read_excel(filepath, skiprows=header_idx)
    cols = [str(c).strip() for c in df.columns.tolist()]
    df.columns = cols

    col_flor = next((c for c in cols if "flor" in c.lower()), cols[0])
    col_bloque = next((c for c in cols if "bloque" in c.lower()), None)
    col_color = next((c for c in cols if "color" in c.lower()), None)
    col_var = next((c for c in cols if "variedad" in c.lower()), None)

    if col_flor in df.columns:
        df[col_flor] = df[col_flor].ffill()
    if col_bloque and col_bloque in df.columns:
        df[col_bloque] = df[col_bloque].ffill()
    if col_color and col_color in df.columns:
        df[col_color] = df[col_color].ffill()

    tallos_idxs = [i for i, c in enumerate(cols) if "tallo" in c.lower()]
    cajas_idxs = [i for i, c in enumerate(cols) if "caja" in c.lower()]
    date_cols = [c for c in cols if c[:4].isdigit() and ("/" in c or "-" in c)]

    iso_yr, iso_wk, _ = datetime.strptime(fallback_date, "%Y-%m-%d").isocalendar()
    default_week = f"{iso_yr}{iso_wk:02d}"

    rows = []
    for _, r in df.iterrows():
        variedad = str(r[col_var] if col_var else "").strip()
        if not variedad or variedad.lower() == "nan" or "total" in variedad.lower():
            continue
        flor = str(r[col_flor] if col_flor else "").strip()
        bloque = norm_block(r[col_bloque] if col_bloque else "")
        color = str(r[col_color] if col_color else "").strip()
        if color.lower() == "nan":
            color = ""
        if flor.lower() == "nan":
            flor = ""

        if date_cols:
            for dc in date_cols:
                val = pd.to_numeric(r[dc], errors="coerce")
                if pd.notna(val) and val > 0:
                    d_str = dc.replace("/", "-")[:10]
                    try:
                        y, w, _ = datetime.strptime(d_str, "%Y-%m-%d").isocalendar()
                        wk = f"{y}{w:02d}"
                    except Exception:
                        wk = default_week
                    rows.append({
                        "flor": flor,
                        "bloque": bloque,
                        "color": color,
                        "variedad": variedad,
                        "fecha": d_str,
                        "semana": wk,
                        "recepcion": float(val),
                        "cajas": 0,
                    })
        elif week_by_col and (tallos_idxs or cajas_idxs):
            by_wk = {}
            for ci in tallos_idxs:
                wk = week_by_col.get(ci)
                if not wk:
                    continue
                v = float(pd.to_numeric(r.iloc[ci], errors="coerce") or 0)
                by_wk.setdefault(wk, [0.0, 0.0])[0] += v
            for ci in cajas_idxs:
                wk = week_by_col.get(ci)
                if not wk:
                    continue
                v = float(pd.to_numeric(r.iloc[ci], errors="coerce") or 0)
                by_wk.setdefault(wk, [0.0, 0.0])[1] += v
            for wk, (t_sum, c_sum) in by_wk.items():
                if t_sum > 0 or c_sum > 0:
                    rows.append({
                        "flor": flor,
                        "bloque": bloque,
                        "color": color,
                        "variedad": variedad,
                        "fecha": fallback_date,
                        "semana": wk,
                        "recepcion": t_sum,
                        "cajas": c_sum,
                    })
        else:
            t_sum = sum(float(pd.to_numeric(r.iloc[ci], errors="coerce") or 0) for ci in tallos_idxs)
            c_sum = sum(float(pd.to_numeric(r.iloc[ci], errors="coerce") or 0) for ci in cajas_idxs)
            if t_sum > 0 or c_sum > 0:
                rows.append({
                    "flor": flor,
                    "bloque": bloque,
                    "color": color,
                    "variedad": variedad,
                    "fecha": fallback_date,
                    "semana": default_week,
                    "recepcion": t_sum,
                    "cajas": c_sum,
                })
    return rows


def fetch_from_webflowers(date_from=None, date_to=None):
    now = datetime.now()
    if not date_to:
        dt_to = now
    else:
        dt_to = datetime.strptime(date_to[:10], "%Y-%m-%d")
    if not date_from:
        dt_from = dt_to - timedelta(days=7)
    else:
        dt_from = datetime.strptime(date_from[:10], "%Y-%m-%d")

    str_from = dt_from.strftime("%m/%d/%Y")
    str_to = dt_to.strftime("%m/%d/%Y")
    print(f"[{datetime.now().strftime('%H:%M:%S')}] Descargando Consol Recepción ({str_from} -> {str_to})...", flush=True)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(accept_downloads=True)
        page = context.new_page()
        try:
            page.goto(WF_URL, timeout=60000)
            page.wait_for_load_state("networkidle")
            page.fill("#txtUserName", WF_USER)
            page.fill("#txtPassword", WF_PASS)
            page.click("#btnSigIn")
            page.wait_for_url("**/Main.aspx*", timeout=30000)

            base_session = page.url.split("Main.aspx")[0]
            report_url = (
                base_session
                + "Reports/PostHarvest/PostHarvestConsolidatedReceptionReport.aspx"
                + "?xapApplicationName=&menuId=REPORTS_POSTHARVEST_2&caption=Consol%20Recepci%C3%B3n"
            )
            page.goto(report_url, timeout=60000)
            page.wait_for_load_state("networkidle")
            time.sleep(2)

            # Dividir rangos largos en bloques de máximo 7 días para evitar que Web Flowers se caiga
            all_rows = []
            cur_start = dt_from
            while cur_start <= dt_to:
                cur_end = min(cur_start + timedelta(days=6), dt_to)
                c_from = cur_start.strftime("%m/%d/%Y")
                c_to = cur_end.strftime("%m/%d/%Y")
                print(f"  -> Consultando tramo {c_from} a {c_to}...", flush=True)

                page.fill("#txtDateFrom", c_from)
                page.fill("#txtDateTo", c_to)
                page.click("#btnSearch", no_wait_after=True)
                page.wait_for_selector("#PivotGrid", timeout=60000)
                time.sleep(2)

                with page.expect_download(timeout=45000) as dl_info:
                    page.click("#btnCreateExcelReport")
                download = dl_info.value
                tmp_path = os.path.join(tempfile.gettempdir(), f"consol_recepcion_{int(time.time())}.xls")
                download.save_as(tmp_path)
                chunk_rows = parse_consolidated_excel(tmp_path, cur_end.strftime("%Y-%m-%d"))
                all_rows.extend(chunk_rows)
                try:
                    os.remove(tmp_path)
                except Exception:
                    pass
                cur_start = cur_end + timedelta(days=1)

            return all_rows
        finally:
            browser.close()


def push_to_vercel(rows):
    payload = json.dumps({
        "action": "push_data",
        "source": "webflowers_auto",
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "rows": rows,
    }).encode("utf-8")
    req = urllib.request.Request(
        VERCEL_API_URL,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def check_refresh_request():
    req = urllib.request.Request(f"{VERCEL_API_URL}?action=refresh_status", method="GET")
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def run_once(date_from=None, date_to=None):
    rows = fetch_from_webflowers(date_from, date_to)
    print(f"Registros extraídos: {len(rows)}", flush=True)
    res = push_to_vercel(rows)
    print(f"Publicado en Vercel Blob: {res}", flush=True)


if __name__ == "__main__":
    if "--once" in sys.argv:
        run_once()
        sys.exit(0)

    print("=== Sincronizador Automático Web Flowers -> Vercel Iniciado ===", flush=True)
    print(f"API: {VERCEL_API_URL}", flush=True)
    try:
        run_once()
    except Exception as e:
        print(f"Error en sincronización inicial: {e}", flush=True)

    while True:
        try:
            st = check_refresh_request()
            if st.get("refresh_requested_at"):
                print(f"Solicitud de sincronización recibida ({st.get('refresh_area')})...", flush=True)
                run_once(st.get("refresh_date_from"), st.get("refresh_date_to"))
        except Exception as e:
            print(f"Error en ciclo de espera: {e}", flush=True)
        time.sleep(5)
