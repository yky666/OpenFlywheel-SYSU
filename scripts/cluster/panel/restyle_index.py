# ruff: noqa: E501
"""Give the GPU server panel's templates/index.html the BanzhiFlywheel look shared with /slurm (bzf.css, bzf.js).

The panel page is not in this repo, so this patches it in place on the panel host (Python 3.6):
    python3 restyle_index.py /root/dsw-management-panel/templates/index.html [BASE]
BASE (default: the file itself) is the page before any restyle, e.g. index.html.bak.before-theme-*; the current file is
backed up as index.html.bak.before-bzf-<time> first. Element ids the page's script uses (panel-title, sync, sync-text,
refresh-btn, data-icon) are kept.
"""

import re
import shutil
import sys
import time

HEAD = """<meta name="color-scheme" content="light dark">
<script>document.documentElement.dataset.theme = localStorage.getItem("panel_theme") || "system";</script>
<link rel="stylesheet" href="/slurm/bzf.css?v=3">
<script src="/slurm/bzf.js?v=3" defer></script>"""

THEME = """<div class="theme" role="group" aria-label="主题">
                <button type="button" data-theme-set="light" title="日间" aria-label="日间"><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/></svg></button>
                <button type="button" data-theme-set="dark" title="夜间" aria-label="夜间"><svg viewBox="0 0 24 24"><path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9z"/></svg></button>
                <button type="button" data-theme-set="system" title="跟随系统" aria-label="跟随系统"><svg viewBox="0 0 24 24"><rect width="20" height="14" x="2" y="3" rx="2"/><path d="M8 21h8M12 17v4"/></svg></button>
            </div>"""

HEADER = f"""<header class="gbar">
    <a class="brand" href="/" aria-label="计算平台首页"><span class="wordmark" aria-hidden="true">Banzhi<em>Flywheel</em></span></a>
    <nav class="products" aria-label="产品"><a class="product" href="http://123.56.183.38:10081/#overview">仿真平台</a><a class="product" href="http://123.56.183.38:10081/#datasets">数据平台</a><a class="product" href="/" aria-current="page">计算平台</a></nav>
    <div class="gbar-end">
        <div class="sync" id="sync" data-state="loading" role="status" aria-live="polite">
            <span class="sync-dot" aria-hidden="true"></span>
            <span id="sync-text">正在加载…</span>
        </div>
        <button class="btn btn-ghost icon-btn" id="refresh-btn" type="button" aria-label="立即刷新" title="立即刷新" data-icon="refresh"></button>
        <a class="btn" href="/admin" data-icon="settings">管理面板</a>
        {THEME}
    </div>
</header>
<nav class="pages" aria-label="计算平台的页面"><a class="nav-item" href="/" aria-current="page">服务器监控</a><a class="nav-item" href="/slurm">Slurm 集群</a><a class="nav-item" href="/dlc">PAI-DLC</a></nav>
<div class="ph">
    <h1 id="panel-title">服务器监控</h1>
    <p>各 GPU 服务器的显卡利用率、显存、磁盘与占卡用户，每 30 秒采集一次。</p>
</div>"""

STYLE = """<style>
/* BanzhiFlywheel look over the panel's own rules (colours come from bzf.css) */
:root { --page-w: 1920px; }
.ph, .toolbar, .summary, main { max-width: none; margin: 0; padding-left: var(--gutter); padding-right: var(--gutter); }
.ph { padding-top: 32px; }
.ph h1 { margin: 0; font-size: 28px; font-weight: 700; line-height: 1.2; }
.ph p { margin: 8px 0 0; color: var(--muted); }
.toolbar { padding-top: 20px; }
.summary { padding-top: 16px; gap: 16px; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); }
main { padding-top: 20px; padding-bottom: 72px; }
.btn { min-height: 36px; padding: 0 14px; border-radius: 999px; background: var(--surface); font-size: 14px; }
.btn:hover { background: var(--surface-2); border-color: var(--faint); }
.btn-primary { background: var(--primary); border-color: var(--primary); color: var(--on-primary); }
.btn-primary:hover { background: var(--primary-hover); border-color: var(--primary-hover); }
.btn-ghost { background: transparent; border-color: transparent; }
.btn-sm { min-height: 28px; padding: 0 10px; font-size: 12px; }
.icon-btn { width: 36px; padding: 0; }
.search input { height: 38px; border-radius: 999px; background: var(--surface); }
.search .icon { left: 13px; }
.search input { padding-left: 36px; }
.search input::placeholder { color: var(--faint); }
.search input:focus, .field input:focus { border-color: var(--ring); box-shadow: 0 0 0 3px color-mix(in srgb, var(--ring) 14%, transparent); }
.segmented { padding: 3px; border: 0; border-radius: 999px; background: var(--surface-2); }
.segmented button { min-height: 30px; padding: 0 14px; border-radius: 999px; color: var(--text-2); font-weight: 500; }
.segmented button[aria-pressed="true"] { background: var(--primary); color: var(--on-primary); }
.segmented button[aria-pressed="true"] .seg-count { color: inherit; opacity: .7; }
.seg-count { font-family: var(--mono); }
.kpi { padding: 18px 20px 20px; border-radius: var(--radius); }
.kpi-label { font-size: 13px; font-weight: 500; }
.kpi-value { margin-top: 12px; font-size: 30px; font-weight: 700; line-height: 1.1; letter-spacing: -.03em; }
.kpi-value small { margin-left: 4px; font-size: 14px; letter-spacing: 0; }
.kpi-bar, .bar { background: var(--todo-bar); }
.kpi-bar { margin-top: 12px; }
.card { border-radius: var(--radius); }
.card:hover { border-color: var(--primary-line); }
.card.is-error { border-color: color-mix(in srgb, var(--bad) 45%, transparent); }
.card-head { padding: 14px 16px; }
.card-body { padding: 14px 16px 16px; }
.group-name { font-size: 16px; font-weight: 650; }
.notice, .issue, .result.error { border: 1px solid color-mix(in srgb, var(--bad) 30%, transparent); background: var(--bad-soft); color: var(--bad); }
.issue.warn { border-color: color-mix(in srgb, var(--accent) 30%, transparent); background: var(--accent-soft); color: var(--accent-text); }
.result.success { border: 1px solid color-mix(in srgb, var(--ok) 30%, transparent); background: var(--ok-soft); color: var(--ok); }
.pill { border-color: var(--border); }
.pill-ok { border-color: transparent; background: var(--ok-soft); color: var(--ok); }
.pill-warn { border-color: transparent; background: var(--accent-soft); color: var(--accent-text); }
.pill-danger { border-color: transparent; background: var(--bad-soft); color: var(--bad); }
.gpu-head { color: var(--faint); }
.gpu:nth-child(even) { background: light-dark(#FAFAFB, rgba(255, 255, 255, .02)); }
.gpu.is-idle { background: var(--ok-soft); }
.chip { border-radius: 999px; padding: 0 8px; background: var(--surface-2); }
.chip-idle { background: var(--ok-soft); color: var(--ok); }
.raw, .field-static, .cmd code, .field input { background: var(--surface-2); }
.modal-overlay { background: light-dark(rgba(17, 17, 19, .4), rgba(0, 0, 0, .6)); }
.modal { border-radius: var(--radius); box-shadow: var(--shadow-2); }
</style>"""


def restyle(html):
    html = re.sub(r'<meta name="color-scheme"[^>]*>', HEAD, html, count=1)
    html = re.sub(r"(<style>\s*):root\s*\{[^}]*\}", r"\1", html, count=1)
    html = html.replace("</style>\n</head>", "</style>\n" + STYLE + "\n</head>", 1)
    html = re.sub(r'<header class="topbar">.*?</header>', lambda m: HEADER, html, count=1, flags=re.S)
    html = html.replace("const PANEL_TITLE = 'DSW · RTX5090 服务器面板';", "const PANEL_TITLE = '服务器监控';", 1)
    html = html.replace(
        "document.title = PANEL_TITLE;", "document.title = 'BanzhiFlywheel · 计算平台 · ' + PANEL_TITLE;", 1
    )
    for part in (
        "bzf.css",
        'class="gbar"',
        'class="pages"',
        "BanzhiFlywheel look over",
        'id="panel-title"',
        'id="refresh-btn"',
        "计算平台 · ' + PANEL_TITLE",
    ):
        if part not in html:
            raise SystemExit(f"restyle_index: {part} missing after patching (page layout changed?)")
    return html


def main():
    path = sys.argv[1]
    base = sys.argv[2] if len(sys.argv) > 2 else path
    with open(base, encoding="utf-8") as f:
        html = restyle(f.read())
    shutil.copy2(path, path + ".bak.before-bzf-" + time.strftime("%Y%m%d-%H%M%S"))
    with open(path, "w", encoding="utf-8") as f:
        f.write(html)
    print("restyled", path, "from", base)


if __name__ == "__main__":
    main()
