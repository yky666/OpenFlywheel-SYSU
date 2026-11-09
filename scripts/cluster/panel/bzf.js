/* Theme buttons ([data-theme-set]) of the server panel and the /slurm board; the page sets <html data-theme> from the same
   localStorage key before first paint, and bzf.css follows it through color-scheme ("system" = the OS setting). */
(function () {
    var KEY = "panel_theme";
    function sync() {
        var t = document.documentElement.dataset.theme || "system";
        document.querySelectorAll("[data-theme-set]").forEach(function (b) { b.setAttribute("aria-pressed", String(b.dataset.themeSet === t)); });
    }
    document.addEventListener("click", function (e) {
        var b = e.target.closest && e.target.closest("[data-theme-set]");
        if (!b) return;
        document.documentElement.dataset.theme = b.dataset.themeSet;
        localStorage.setItem(KEY, b.dataset.themeSet);
        sync();
    });
    window.addEventListener("storage", function (e) {
        if (e.key === KEY) { document.documentElement.dataset.theme = e.newValue || "system"; sync(); }
    });
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", sync); else sync();
})();

/* Colours the shell commands in code.block, and JSON in code.block.json. */
function bzfHighlight(el) {
    el.innerHTML = el.textContent.split("\n").map((line) => {
        const ci = line.search(/(^|\s)#\s/);
        const code = ci >= 0 ? line.slice(0, ci) : line, com = ci >= 0 ? line.slice(ci) : "";
        let first = true;
        const out = code.replace(/(\s+)|(<[^>\s]+>)|(\$\{?\w+\}?)|(--?[A-Za-z][\w-]*)|((?:obs|https?):\/\/\S+|~?\/[^\s;]*|~\S*)|(\S+)/g, (t, sp, ph, v, fl, path, word) => {
            if (sp) return sp;
            const cls = ph ? "ph" : v ? "var" : fl ? "flag" : path ? "path" : first && !/^[\\&|;]/.test(word) ? "cmd" : /^\d[\d:.-]*$/.test(word) ? "num" : "";
            first = /^(&&|\|\||\||;|do|then)$/.test(word || "");
            return cls ? '<span class="hl-' + cls + '">' + bzfEsc(t) + "</span>" : bzfEsc(t);
        });
        return out + (com ? '<span class="hl-com">' + bzfEsc(com) + "</span>" : "");
    }).join("\n");
}
function bzfEsc(s) {
    return String(s).replace(/[&<>"']/g, function (c) { return {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]; });
}
function bzfJson(el) {
    el.innerHTML = bzfEsc(el.textContent).replace(/(&quot;(?:[^&]|&(?!quot;))*?&quot;)(\s*:)?|\b(true|false|null)\b|(-?\d+(?:\.\d+)?)/g, function (t, str, colon, lit, num) {
        if (str) return '<span class="hl-' + (colon ? "cmd" : "path") + '">' + str + "</span>" + (colon || "");
        return '<span class="hl-' + (lit ? "flag" : "num") + '">' + t + "</span>";
    });
}
document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll("code.block").forEach(function (el) { (el.classList.contains("json") ? bzfJson : bzfHighlight)(el); });
});
