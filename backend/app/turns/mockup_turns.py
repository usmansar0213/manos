"""Quick financial-dashboard HTML mockup generator (used for "buat mockup
kinerja keuangan"-style requests where the user just wants a plausible demo
dashboard, no real data wiring)."""

from pathlib import Path

from ..memory.conversation_store import update_working_context
from ..core.patterns import DEFAULT_SESSION_ID
from ..core.text_utils import _public_html_storage_path, _public_html_url_path


PROJECT_ROOT = Path(__file__).resolve().parents[3]


def _financial_dashboard_mockup_html() -> str:
        return """<!doctype html>
<html lang="id">
<head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>Dashboard Kinerja Keuangan</title>
    <style>
        :root {
            --bg: #f4f1ea;
            --ink: #17211c;
            --muted: #6d756f;
            --panel: #fffaf0;
            --line: #ded7c9;
            --green: #1f7a4d;
            --blue: #2364aa;
            --red: #b94735;
            --gold: #c58b22;
        }
        * { box-sizing: border-box; }
        body { margin: 0; background: var(--bg); color: var(--ink); font-family: Georgia, "Times New Roman", serif; }
        .shell { max-width: 1180px; margin: 0 auto; padding: 28px; }
        header { display: flex; justify-content: space-between; gap: 18px; align-items: flex-end; border-bottom: 1px solid var(--line); padding-bottom: 18px; }
        h1 { margin: 0; font-size: clamp(30px, 5vw, 58px); line-height: .95; font-weight: 700; }
        .subtitle { margin-top: 10px; color: var(--muted); max-width: 620px; }
        .period { text-align: right; color: var(--muted); font-size: 14px; }
        .grid { display: grid; gap: 16px; margin-top: 20px; }
        .cards { grid-template-columns: repeat(4, minmax(0, 1fr)); }
        .main { grid-template-columns: 1.55fr .95fr; align-items: stretch; }
        .card, .panel { background: var(--panel); border: 1px solid var(--line); border-radius: 8px; padding: 18px; box-shadow: 0 12px 30px rgba(44, 35, 20, .08); }
        .label { color: var(--muted); font-size: 12px; text-transform: uppercase; letter-spacing: .08em; }
        .value { margin-top: 10px; font-size: 28px; font-weight: 700; }
        .trend { margin-top: 8px; font-size: 13px; color: var(--green); }
        .trend.bad { color: var(--red); }
        .panel h2 { margin: 0 0 14px; font-size: 20px; }
        .bars { display: grid; gap: 13px; }
        .bar-row { display: grid; grid-template-columns: 74px 1fr 82px; gap: 10px; align-items: center; font-size: 13px; }
        .track { height: 13px; border-radius: 99px; background: #ebe3d5; overflow: hidden; }
        .fill { height: 100%; border-radius: inherit; background: var(--blue); }
        .fill.green { background: var(--green); }
        .fill.gold { background: var(--gold); }
        .split { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }
        table { width: 100%; border-collapse: collapse; font-size: 13px; }
        th, td { padding: 11px 8px; border-bottom: 1px solid var(--line); text-align: left; }
        th { color: var(--muted); font-size: 11px; text-transform: uppercase; letter-spacing: .06em; }
        td:last-child, th:last-child { text-align: right; }
        .note { color: var(--muted); line-height: 1.5; font-size: 14px; }
        .pill { display: inline-block; padding: 5px 9px; border-radius: 999px; background: #e5f1e8; color: var(--green); font-size: 12px; }
        @media (max-width: 860px) { .cards, .main, .split { grid-template-columns: 1fr; } header { display: block; } .period { text-align: left; margin-top: 12px; } }
    </style>
</head>
<body>
    <main class="shell">
        <header>
            <div>
                <h1>Kinerja Keuangan</h1>
                <p class="subtitle">Mockup eksekutif untuk memantau revenue, profitabilitas, kas, efisiensi biaya, dan risiko piutang per kuartal.</p>
            </div>
            <div class="period">PT Contoh Sejahtera<br />Periode: Q2 2026<br /><span class="pill">On Track</span></div>
        </header>

        <section class="grid cards">
            <div class="card"><div class="label">Revenue</div><div class="value">Rp 18,4 M</div><div class="trend">+14,2% vs Q1</div></div>
            <div class="card"><div class="label">Gross Profit</div><div class="value">Rp 7,1 M</div><div class="trend">Margin 38,6%</div></div>
            <div class="card"><div class="label">Operating Expense</div><div class="value">Rp 4,3 M</div><div class="trend bad">+6,8% di atas budget</div></div>
            <div class="card"><div class="label">Cash Runway</div><div class="value">9,5 bln</div><div class="trend">Kas tersedia Rp 12,2 M</div></div>
        </section>

        <section class="grid main">
            <div class="panel">
                <h2>Revenue vs Target</h2>
                <div class="bars">
                    <div class="bar-row"><span>Jan</span><div class="track"><div class="fill" style="width:74%"></div></div><b>Rp 4,1 M</b></div>
                    <div class="bar-row"><span>Feb</span><div class="track"><div class="fill" style="width:82%"></div></div><b>Rp 4,8 M</b></div>
                    <div class="bar-row"><span>Mar</span><div class="track"><div class="fill green" style="width:92%"></div></div><b>Rp 5,6 M</b></div>
                    <div class="bar-row"><span>Apr</span><div class="track"><div class="fill green" style="width:96%"></div></div><b>Rp 5,9 M</b></div>
                    <div class="bar-row"><span>Mei</span><div class="track"><div class="fill gold" style="width:88%"></div></div><b>Rp 5,3 M</b></div>
                    <div class="bar-row"><span>Jun</span><div class="track"><div class="fill green" style="width:101%"></div></div><b>Rp 6,2 M</b></div>
                </div>
            </div>
            <div class="panel">
                <h2>Insight Manajemen</h2>
                <p class="note">Pertumbuhan revenue sehat, tetapi kenaikan biaya operasional mulai menekan EBITDA. Fokus rekomendasi: audit biaya vendor, percepat penagihan piutang 30+ hari, dan prioritaskan segmen enterprise yang margin-nya 12 poin lebih tinggi.</p>
            </div>
        </section>

        <section class="grid split">
            <div class="panel">
                <h2>Budget vs Actual</h2>
                <table>
                    <thead><tr><th>Kategori</th><th>Budget</th><th>Actual</th><th>Var</th></tr></thead>
                    <tbody>
                        <tr><td>Marketing</td><td>1,2 M</td><td>1,4 M</td><td class="trend bad">+17%</td></tr>
                        <tr><td>Payroll</td><td>2,1 M</td><td>2,0 M</td><td class="trend">-5%</td></tr>
                        <tr><td>Cloud & Tools</td><td>620 jt</td><td>780 jt</td><td class="trend bad">+26%</td></tr>
                        <tr><td>Operations</td><td>900 jt</td><td>840 jt</td><td class="trend">-7%</td></tr>
                    </tbody>
                </table>
            </div>
            <div class="panel">
                <h2>Piutang Teratas</h2>
                <table>
                    <thead><tr><th>Customer</th><th>Umur</th><th>Nilai</th></tr></thead>
                    <tbody>
                        <tr><td>Andara Group</td><td>45 hari</td><td>Rp 820 jt</td></tr>
                        <tr><td>Nusantara Retail</td><td>31 hari</td><td>Rp 540 jt</td></tr>
                        <tr><td>Merah Putih Logistik</td><td>22 hari</td><td>Rp 390 jt</td></tr>
                        <tr><td>Prima Digital</td><td>14 hari</td><td>Rp 265 jt</td></tr>
                    </tbody>
                </table>
            </div>
        </section>
    </main>
</body>
</html>
"""


def _quick_financial_mockup_turn(session_id: str = DEFAULT_SESSION_ID) -> dict:
    file_path = "generated/dashboard-kinerja-keuangan.html"
    storage_file = _public_html_storage_path(file_path)
    public_file = _public_html_url_path(storage_file)
    try:
        target_path = PROJECT_ROOT / storage_file
        target_path.parent.mkdir(parents=True, exist_ok=True)
        target_path.write_text(_financial_dashboard_mockup_html(), encoding="utf-8")
        relative_file = public_file
        update_working_context(
            session_id,
            {
                "lastCreatedFile": relative_file,
                "lastHtmlFile": relative_file,
                "lastHtmlStorageFile": storage_file,
                "lastSkill": "vscode",
            },
        )
        result_text = (
            f"I created the financial performance dashboard HTML mockup at {relative_file}. "
            "Details use assumed data: revenue, gross profit, operating expense, cash runway, budget vs actual, and top receivables."
        )
    except OSError as exc:
        result_text = f"I could not create the financial dashboard HTML file yet: {exc}"

    return {
        "capability": "Automation",
        "department": "platform",
        "agent": "VS Code Agent",
        "objectives": ["Membuat mockup HTML dashboard kinerja keuangan"],
        "tasks": ["Generate HTML statis", "Simpan file lewat VS Code Bridge", "Buka file di VS Code"],
        "actionType": None,
        "resultText": result_text,
        "memoryProposal": None,
        "aiSource": "vscode",
    }
