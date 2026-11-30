"""Aylık 'Pres Üretim Raporları' sunumunun HTML sürümü (tarayıcıda / linkle).

PowerPoint sürümüyle (sunum_uret.py) aynı hesapları ve aynı slayt sırasını
kullanır: sunum_uret kayıt modunda çalıştırılır, çizilecek her grafik ve
ÖZET kartı tarif olarak toplanır ve burada Chart.js ile sayfaya dökülür.
Rakamlar grafiğin altında tabloda, tonaj virgülden sonra 3 basamak.

Komut satırı:  python sunum_html.py 2026-11 [çıktı.html]
"""
from __future__ import annotations

import base64
import datetime as dt
import html
import inspect
import json
import sys
from pathlib import Path

import sunum_uret as su

LOGO = su.KLASOR / "gorsel" / "albond_logo_yatay.png"
CHARTJS = "https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.1/chart.umd.min.js"
CHARTJS_YEREL = su.KLASOR / "sablon" / "chart.umd.js"   # indirilen dosya internetsiz de açılsın
IMZA = {"sutun": inspect.signature(su._sutun_pptx), "cizgi": inspect.signature(su._cizgi_pptx),
        "kombo": inspect.signature(su._kombo_pptx), "kpi_kart": inspect.signature(su._kpi_kart_pptx)}


def _bicim(b):
    """Excel sayı biçimi → {bol: 1000'e böl, ondalik, yuzde, sifir_gizle}."""
    b = b or "#,##0"
    yuzde = "%" in b
    govde = b.split(";")[0].split("]")[-1].replace('"', "")
    bol = 1000 if govde.rstrip("%").endswith(",") else 1
    ondalik = len(govde.split(".")[1].rstrip(",%")) if "." in govde else 0
    return {"bol": bol, "ondalik": ondalik, "yuzde": yuzde, "sifir_gizle": ";;;" in b or '""' in b}


def _liste(degerler):
    return [su._sayi(v) for v in degerler]


def _tarif(kayit):
    a = IMZA[kayit["tur"]].bind(kayit["slayt"], *kayit["args"], **kayit["kwargs"])
    a.apply_defaults()
    p = a.arguments
    tur = kayit["tur"]
    if tur == "kpi_kart":
        return {"tur": tur, "kutu": p["kutu"], "baslik": p["baslik"],
                "satirlar": [{"etiket": e, "deger": d, "renk": r} for e, d, r in p["satirlar"]]}
    if tur == "sutun":
        return {"tur": tur, "kutu": p["kutu"], "baslik": p["baslik"],
                "kategoriler": [str(k) for k in p["kategoriler"]],
                "seriler": [{"ad": ad, "degerler": _liste(d), "renk": r}
                            for (ad, d), r in zip(p["seriler"], p["renkler"])],
                "bicim": _bicim(p["bicim"]), "eksen": _bicim(p["eksen_bicim"] or p["bicim"]),
                "yigin": bool(p["yigin"])}
    if tur == "cizgi":
        d = _liste(p["degerler"])
        seriler = [{"ad": p["ad"], "degerler": d, "renk": p["renk"]}]
        ort = su._ort(d)
        if p["ortalama"] and ort is not None:
            seriler.append({"ad": f"Ortalama ({su._tr(ort, 1 if ort < 100 else 0)})",
                            "degerler": [ort] * len(d), "renk": su.GRI1, "kesikli": True})
        return {"tur": tur, "kutu": p["kutu"], "baslik": p["baslik"],
                "kategoriler": [str(k) for k in p["kategoriler"]], "seriler": seriler,
                "bicim": _bicim(p["bicim"]), "eksen": _bicim(p["bicim"])}
    # kombo
    (ad1, d1), (ad2, d2) = p["sutun_ser"], p["cizgi_ser"]
    return {"tur": tur, "kutu": p["kutu"], "baslik": p["baslik"],
            "kategoriler": [str(k) for k in p["kategoriler"]],
            "seriler": [{"ad": ad1, "degerler": _liste(d1), "renk": su.KIRMIZI, "bicim": _bicim(p["sutun_bicim"])},
                        {"ad": ad2, "degerler": _liste(d2), "renk": su.KOYU, "bicim": _bicim(p["cizgi_bicim"]),
                         "sag": True}],
            "bicim": _bicim(p["sutun_bicim"]), "eksen": _bicim(p["sutun_bicim"])}


def _slayt_basligi(slayt):
    for sh in slayt.shapes:
        if sh.has_text_frame and sh.text_frame.text.strip():
            return sh.text_frame.text.strip()
    return ""


def sunum_verisi(veriler: dict, ay: dt.date) -> dict:
    """Slayt slayt grafik + ÖZET kartı tarifleri ve notlar."""
    su._KAYIT = []
    try:
        _, notlar = su.sunum_uret(veriler, ay)
        kayitlar = su._KAYIT
    finally:
        su._KAYIT = None
    slaytlar = {}
    for k in kayitlar:
        sid = k["slayt"].slide_id
        if sid not in slaytlar:
            sunum = k["slayt"].part.package.presentation_part.presentation
            no = [sl.slide_id for sl in sunum.slides].index(sid) + 1
            slaytlar[sid] = {"no": no, "baslik": _slayt_basligi(k["slayt"]), "bloklar": []}
        t = _tarif(k)
        bloklar = slaytlar[sid]["bloklar"]
        if t["tur"] == "kpi_kart":
            hedef = next((b for b in bloklar if tuple(b["grafik"]["kutu"]) == tuple(t["kutu"])), None)
            if hedef is not None:
                hedef["kpi"] = t
                continue
        bloklar.append({"grafik": t, "kpi": None})
    ay = dt.date(ay.year, ay.month, 1)
    return {"ay": f"{su.AY_ADI[ay.month - 1]} {ay.year}", "notlar": notlar,
            "slaytlar": sorted(slaytlar.values(), key=lambda x: x["no"])}


def sunum_html(veriler: dict, ay: dt.date, tam_sayfa: bool = True) -> tuple[str, list[str]]:
    """HTML metni ve notlar. tam_sayfa=False: <html>/<head>/<body> olmadan (yayın için)."""
    v = sunum_verisi(veriler, ay)
    logo = base64.b64encode(LOGO.read_bytes()).decode() if LOGO.exists() else ""
    if tam_sayfa and CHARTJS_YEREL.exists():
        js = CHARTJS_YEREL.read_text(encoding="utf-8").replace("</script", "<\\/script")
        chartjs = f"<script>{js}</script>"
    else:
        chartjs = f'<script src="{CHARTJS}"></script>'
    uyarilar = "".join(f"<li>{html.escape(n)}</li>" for n in v["notlar"])
    govde = SABLON.format(
        baslik=html.escape(f"Pres Üretim Raporları {v['ay']}"),
        ay=html.escape(v["ay"]), logo=logo, chartjs=chartjs,
        uyarilar=f'<ul class="notlar">{uyarilar}</ul>' if uyarilar else "",
        veri=json.dumps(v, ensure_ascii=False).replace("</", "<\\/"),
        uretildi=dt.datetime.now().strftime("%d.%m.%Y %H:%M"))
    if tam_sayfa:
        govde = ('<!doctype html><html lang="tr"><head><meta charset="utf-8">'
                 '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">'
                 f"</head><body>{govde}</body></html>")
    return govde, v["notlar"]


def dosya_adi(ay: dt.date) -> str:
    return su.dosya_adi(ay).replace(".pptx", ".html")


SABLON = """<title>{baslik}</title>
<meta name="claude:viewport-fit-sides" content="cover">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Barlow+Semi+Condensed:wght@500;600;700&family=Inter:wght@400;500;600&display=swap">
<style>
/* Düzen: her slayt bir bölüm; grafik + sağda ÖZET kartı, rakamlar grafiğin altında tablo */
:root {{
  --zemin: #f4f4f5; --kagit: #ffffff; --yazi: #2b2b2d; --soluk: #6f6f74; --cizgi: #e2e2e5;
  --kirmizi: #d2232a; --koyu: #3c3c3b; --gri1: #8c8c8c; --gri2: #bfbfbf; --gri3: #e4e4e4;
  --iyi: #2e8b57; --kotu: #d2232a; --bant: #ececee;
  --baslik: "Barlow Semi Condensed", "Arial Narrow", Arial, sans-serif;
  --govde: Inter, "Segoe UI", Arial, sans-serif;
}}
@media (prefers-color-scheme: dark) {{ :root:not([data-theme="light"]) {{
  --zemin: #151517; --kagit: #1f1f22; --yazi: #ececee; --soluk: #a1a1a8; --cizgi: #34343a;
  --koyu: #d9d9dc; --gri1: #9a9aa0; --gri2: #6d6d73; --gri3: #4a4a50; --iyi: #4cc38a; --kotu: #ff5a5f;
  --kirmizi: #e53a40; --bant: #26262a; color-scheme: dark; }} }}
:root[data-theme="dark"] {{
  --zemin: #151517; --kagit: #1f1f22; --yazi: #ececee; --soluk: #a1a1a8; --cizgi: #34343a;
  --koyu: #d9d9dc; --gri1: #9a9aa0; --gri2: #6d6d73; --gri3: #4a4a50; --iyi: #4cc38a; --kotu: #ff5a5f;
  --kirmizi: #e53a40; --bant: #26262a; color-scheme: dark; }}
* {{ box-sizing: border-box; }}
body {{ background: var(--zemin); color: var(--yazi); font-family: var(--govde); font-size: 14px; margin: 0; }}
.sarmal {{ max-width: 1180px; margin: 0 auto; padding-block: 20px 48px;
  padding-left: max(16px, env(safe-area-inset-left, 0px)); padding-right: max(16px, env(safe-area-inset-right, 0px));
  display: grid; gap: 22px; }}
.kapak {{ background: var(--kagit); border: 1px solid var(--cizgi); border-radius: 10px; padding: 28px;
  display: flex; flex-wrap: wrap; gap: 16px 32px; align-items: center; justify-content: space-between; }}
.kapak img {{ height: 46px; width: auto; background: #fff; border-radius: 6px; padding: 4px 8px; }}
.kapak h1 {{ font-family: var(--baslik); font-weight: 700; font-size: clamp(26px, 4vw, 38px); margin: 0;
  letter-spacing: .01em; text-wrap: balance; }}
.kapak h1 span {{ color: var(--kirmizi); }}
.kapak p {{ margin: 6px 0 0; color: var(--soluk); }}
.notlar {{ margin: 0; padding: 12px 16px 12px 32px; background: var(--bant); border-radius: 8px;
  color: var(--soluk); font-size: 13px; display: grid; gap: 4px; }}
.icindekiler {{ display: flex; flex-wrap: wrap; gap: 6px; }}
.icindekiler a {{ font-size: 12px; color: var(--yazi); text-decoration: none; padding: 4px 10px;
  border: 1px solid var(--cizgi); border-radius: 999px; background: var(--kagit); }}
.icindekiler a:hover, .icindekiler a:focus-visible {{ border-color: var(--kirmizi); color: var(--kirmizi); outline: none; }}
section.slayt {{ background: var(--kagit); border: 1px solid var(--cizgi); border-radius: 10px; overflow: hidden; }}
.slayt > header {{ display: flex; align-items: baseline; gap: 12px; padding: 14px 20px; background: var(--bant); }}
.slayt > header b {{ font-family: var(--baslik); font-size: 13px; color: var(--soluk); font-weight: 600;
  letter-spacing: .08em; }}
.slayt > header h2 {{ font-family: var(--baslik); font-size: 22px; margin: 0; color: var(--kirmizi); font-weight: 700; }}
.blok {{ display: grid; grid-template-columns: minmax(0, 1fr) 220px; gap: 16px; padding: 18px 20px;
  border-top: 1px solid var(--cizgi); }}
.blok:first-of-type {{ border-top: 0; }}
.grafik h3 {{ font-family: var(--baslik); font-weight: 600; font-size: 17px; margin: 0 0 8px; text-align: center; }}
.tuval {{ position: relative; height: 280px; }}
.tablo-kap {{ overflow-x: auto; margin-top: 10px; }}
table {{ border-collapse: collapse; width: 100%; font-size: 11.5px; font-variant-numeric: tabular-nums; }}
th, td {{ border: 1px solid var(--cizgi); padding: 4px 6px; text-align: right; white-space: nowrap; }}
thead th {{ background: var(--bant); font-weight: 600; text-align: center; }}
tbody th {{ text-align: left; font-weight: 600; }}
tbody th i {{ display: inline-block; width: 10px; height: 10px; border-radius: 2px; margin-right: 6px; vertical-align: -1px; }}
.kpi {{ background: var(--bant); border-radius: 10px; padding: 14px 16px; display: grid; gap: 12px; align-content: start; }}
.kpi .ust {{ font-family: var(--baslik); font-weight: 700; color: var(--kirmizi); letter-spacing: .12em; font-size: 13px; text-align: center; }}
.kpi div span {{ display: block; color: var(--soluk); font-size: 12px; }}
.kpi div strong {{ font-family: var(--baslik); font-size: 22px; font-weight: 700; font-variant-numeric: tabular-nums; }}
footer.alt {{ color: var(--soluk); font-size: 12px; text-align: center; }}
@media (max-width: 760px) {{ .blok {{ grid-template-columns: minmax(0, 1fr); }} .kpi {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
  .kpi .ust {{ grid-column: 1 / -1; }} .tuval {{ height: 240px; }} }}
@media (prefers-reduced-motion: reduce) {{ * {{ animation: none !important; transition: none !important; }} }}
</style>
<div class="sarmal">
  <div class="kapak">
    <div>
      <h1>Pres Üretim Raporları · <span>{ay}</span></h1>
      <p>ALBOND Profil İmalat · üst yönetim aylık raporu · {uretildi} itibarıyla</p>
    </div>
    <img src="data:image/png;base64,{logo}" alt="ALBOND">
  </div>
  {uyarilar}
  <nav class="icindekiler" id="icindekiler" aria-label="Slaytlar"></nav>
  <main id="slaytlar" style="display:grid;gap:22px"></main>
  <footer class="alt">Kaynak: ALBOND RAPORLAR Excel dosyaları (pres üretim, aylık üretim, enerji, toz boya).</footer>
</div>
{chartjs}
<script>
const VERI = {veri};
const kok = getComputedStyle(document.documentElement);
const tok = ad => kok.getPropertyValue(ad).trim();
const RENK = {{ "D2232A": "--kirmizi", "3C3C3B": "--koyu", "8C8C8C": "--gri1", "BFBFBF": "--gri2",
  "E4E4E4": "--gri3", "2E8B57": "--iyi", "E8A33D": null }};
const renk = h => (RENK[h] ? tok(RENK[h]) : "#" + h);
function yaz(v, b) {{
  if (v === null || v === undefined || Number.isNaN(v)) return "";
  if (b.sifir_gizle && Math.abs(v) < 1e-12) return "";
  const x = b.yuzde ? v * 100 : v / (b.bol || 1);
  const s = x.toLocaleString("tr-TR", {{ minimumFractionDigits: b.ondalik, maximumFractionDigits: b.ondalik }});
  return b.yuzde ? "%" + s : s;
}}
const esc = s => String(s).replace(/[&<>"]/g, c => ({{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}})[c]);
function tablo(g) {{
  let h = '<div class="tablo-kap"><table><thead><tr><th></th>' +
    g.kategoriler.map(k => `<th>${{esc(k)}}</th>`).join("") + "</tr></thead><tbody>";
  for (const s of g.seriler) {{
    const b = s.bicim || g.bicim;
    h += `<tr><th><i style="background:${{renk(s.renk)}}"></i>${{esc(s.ad)}}</th>` +
      s.degerler.map(v => `<td>${{yaz(v, b)}}</td>`).join("") + "</tr>";
  }}
  return h + "</tbody></table></div>";
}}
function kpi(k) {{
  if (!k) return "";
  return `<aside class="kpi"><div class="ust">${{esc(k.baslik)}}</div>` + k.satirlar.map(s =>
    `<div><span>${{esc(s.etiket)}}</span><strong style="color:${{renk(s.renk)}}">${{esc(s.deger)}}</strong></div>`).join("") + "</aside>";
}}
function grafikCiz(tuval, g) {{
  const yazi = tok("--soluk"), izgara = tok("--cizgi");
  const ds = g.seriler.map(s => {{
    const r = renk(s.renk);
    if (g.tur === "cizgi" || s.sag) return {{ type: "line", label: s.ad, data: s.degerler, borderColor: r,
      backgroundColor: s.kesikli ? r : tok("--kagit"), borderWidth: s.kesikli ? 1.5 : 2.5, borderDash: s.kesikli ? [6, 4] : [],
      pointRadius: s.kesikli ? 0 : 4, pointBorderWidth: 2, tension: 0, yAxisID: s.sag ? "y1" : "y", order: 0, spanGaps: false }};
    return {{ type: "bar", label: s.ad, data: s.degerler, backgroundColor: r, borderWidth: 0, yAxisID: "y", order: 1,
      categoryPercentage: 0.8, barPercentage: 0.92 }};
  }});
  const eksen = (b) => ({{ grid: {{ color: izgara }}, border: {{ display: false }},
    ticks: {{ color: yazi, font: {{ size: 11 }}, callback: v => yaz(v, {{ ...b, ondalik: b.yuzde ? 0 : (b.bol > 1 ? 0 : Math.min(b.ondalik, 1)), sifir_gizle: false }}) }} }});
  const olcek = {{ x: {{ stacked: g.yigin, grid: {{ display: false }}, ticks: {{ color: yazi, font: {{ size: 11 }} }} }},
    y: {{ ...eksen(g.eksen), stacked: g.yigin, beginAtZero: true }} }};
  const sag = g.seriler.find(s => s.sag);
  if (sag) olcek.y1 = {{ ...eksen(sag.bicim), position: "right", beginAtZero: true, grid: {{ display: false }} }};
  new Chart(tuval, {{ type: "bar", data: {{ labels: g.kategoriler, datasets: ds }}, options: {{
    responsive: true, maintainAspectRatio: false, animation: false, interaction: {{ mode: "index", intersect: false }},
    plugins: {{ legend: {{ display: false }}, tooltip: {{ callbacks: {{ label: c => {{
      const s = g.seriler[c.datasetIndex]; return ` ${{s.ad}}: ${{yaz(c.raw, s.bicim || g.bicim)}}`; }} }} }} }},
    scales: olcek }} }});
}}
const kap = document.getElementById("slaytlar"), nav = document.getElementById("icindekiler");
VERI.slaytlar.forEach((sl, i) => {{
  const no = sl.no, kimlik = "slayt-" + no;
  const ad = sl.baslik || sl.bloklar[0].grafik.baslik;
  const bolum = document.createElement("section");
  bolum.className = "slayt"; bolum.id = kimlik;
  bolum.innerHTML = `<header><b>SLAYT ${{no}}</b><h2>${{esc(ad)}}</h2></header>` + sl.bloklar.map((b, j) =>
    `<div class="blok"><div class="grafik">${{b.grafik.baslik === ad ? "" : `<h3>${{esc(b.grafik.baslik)}}</h3>`}}<div class="tuval"><canvas id="g${{i}}_${{j}}" role="img" aria-label="${{esc(b.grafik.baslik)}}"></canvas></div>${{tablo(b.grafik)}}</div>${{kpi(b.kpi)}}</div>`).join("");
  kap.appendChild(bolum);
  const a = document.createElement("a"); a.href = "#" + kimlik; a.textContent = no + " · " + ad; nav.appendChild(a);
}});
function hepsiniCiz() {{
  if (!window.Chart) return;
  Chart.defaults.font.family = tok("--govde");
  VERI.slaytlar.forEach((sl, i) => sl.bloklar.forEach((b, j) => grafikCiz(document.getElementById(`g${{i}}_${{j}}`), b.grafik)));
}}
hepsiniCiz();
</script>
"""


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("Kullanım: python sunum_html.py YYYY-AA [çıktı.html]")
    yil, ay_no = map(int, sys.argv[1].split("-"))
    hedef = dt.date(yil, ay_no, 1)
    metin, notlar = sunum_html(su.parquetten_veriler(), hedef, tam_sayfa="--parca" not in sys.argv)
    yol = Path(next((a for a in sys.argv[2:] if not a.startswith("--")), dosya_adi(hedef)))
    yol.write_text(metin, encoding="utf-8")
    print(yol)
    for n in notlar:
        print("-", n)
