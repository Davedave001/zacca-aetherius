/*!
 * Zacca embeddable evidence widget (Build Phase 6f, docs/agentic-tool-platform-plan.md
 * §5.2) — "the existing flag-card and connectivity-graph components, packaged as a
 * standalone panel a lender's IT team can drop into their own LOS with one script
 * tag, backed by the same /v1/console/data-style API."
 *
 * Usage (auto-mount, the "one script tag" case the plan describes):
 *   <div id="zacca-panel"></div>
 *   <script src="https://<zacca-host>/widget/zacca-widget.js" data-target="zacca-panel"></script>
 *
 * Usage (manual mount, for a page that wants more control — e.g. several panels, or
 * mounting after some other async setup):
 *   <script src="https://<zacca-host>/widget/zacca-widget.js"></script>
 *   <script>ZaccaWidget.mount("zacca-panel", { apiBase: "https://<zacca-host>" });</script>
 *
 * `data-api-base`/`options.apiBase` defaults to "" (same origin as the page loading
 * this script) — set it explicitly when embedding on a lender's own domain, since the
 * widget then calls a DIFFERENT origin's API (hence app.py's CORS middleware, added
 * alongside this file).
 *
 * Self-contained by design: no external stylesheet, font, or script dependency — the
 * "one script tag" promise would break the moment a second include was required. All
 * CSS is scoped under a `.zacca-widget` root with its OWN custom properties (never the
 * host page's), since an embedded widget cannot assume anything about the host page's
 * styles.
 *
 * CLEANROOM.md §3 applies here exactly as it does everywhere else in this codebase:
 * this widget renders flags, a graph, and descriptive statistics — never a score or an
 * approve/deny decision. The "Zacca's evidence, not a decision" line in the header is
 * the same human-in-the-loop boundary the plan's §5 design principles call for on
 * every surface, not a decoration.
 *
 * Honest scope note: the connectivity graph below is a DELIBERATELY simplified
 * rendering (a fixed circular layout) — not a byte-for-byte port of the console's own
 * force-directed layout (Aetherius/web/index.html's renderConnectivityGraph), which
 * depends on several console-only helper functions this standalone file does not
 * duplicate. Same nodes, edges, and ring severity colouring; a plainer layout.
 */
(function () {
  "use strict";

  var STYLE_ID = "zacca-widget-style";
  var RING_COLOR = { high: "#ef4444", elevated: "#f5a524", watch: "#e3b23c" };
  var UNCLUSTERED_COLOR = "#4fd1c5";
  var EDGE_COLOR = "rgba(79, 209, 197, 0.35)";

  var CSS_TEXT =
    ".zacca-widget{--zw-bg:#ffffff;--zw-surface:#f8fafc;--zw-border:#e2e8f0;--zw-text:#0f172a;--zw-text-dim:#64748b;" +
    "--zw-danger:#ef4444;--zw-danger-dim:#fef2f2;--zw-warning:#f5a524;--zw-warning-dim:#fffbeb;" +
    "--zw-success:#22c55e;--zw-success-dim:#f0fdf4;--zw-accent:#4fd1c5;" +
    "font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;" +
    "background:var(--zw-bg);color:var(--zw-text);border:1px solid var(--zw-border);border-radius:10px;" +
    "padding:16px;box-sizing:border-box;font-size:13px;line-height:1.45;}" +
    "@media (prefers-color-scheme: dark){.zacca-widget{--zw-bg:#0f172a;--zw-surface:#1e293b;--zw-border:#334155;" +
    "--zw-text:#f1f5f9;--zw-text-dim:#94a3b8;--zw-danger-dim:rgba(239,68,68,0.12);" +
    "--zw-warning-dim:rgba(245,165,36,0.12);--zw-success-dim:rgba(34,197,94,0.12);}}" +
    ".zacca-widget *{box-sizing:border-box;}" +
    ".zw-header{display:flex;align-items:baseline;justify-content:space-between;gap:8px;margin-bottom:10px;}" +
    ".zw-title{font-weight:700;font-size:14px;}" +
    ".zw-disclaimer{color:var(--zw-text-dim);font-size:11px;margin:0 0 12px;}" +
    ".zw-section-label{font-weight:600;font-size:12px;text-transform:uppercase;letter-spacing:0.04em;" +
    "color:var(--zw-text-dim);margin:14px 0 8px;}" +
    ".zw-section-label:first-of-type{margin-top:0;}" +
    ".zw-flag-list{display:flex;flex-direction:column;gap:8px;}" +
    ".zw-flag{position:relative;border:1px solid var(--zw-border);border-radius:6px;padding:10px 10px 10px 14px;}" +
    ".zw-flag::before{content:'';position:absolute;left:0;top:0;bottom:0;width:4px;border-radius:4px 0 0 4px;}" +
    ".zw-flag.zw-tone-danger{background:var(--zw-danger-dim);}" +
    ".zw-flag.zw-tone-danger::before{background:var(--zw-danger);}" +
    ".zw-flag.zw-tone-warning{background:var(--zw-warning-dim);}" +
    ".zw-flag.zw-tone-warning::before{background:var(--zw-warning);}" +
    ".zw-flag.zw-tone-success{background:var(--zw-success-dim);}" +
    ".zw-flag.zw-tone-success::before{background:var(--zw-success);}" +
    ".zw-flag-status{display:flex;align-items:center;gap:6px;font-size:11px;font-weight:700;letter-spacing:0.03em;}" +
    ".zw-tone-danger .zw-flag-status{color:var(--zw-danger);}" +
    ".zw-tone-warning .zw-flag-status{color:var(--zw-warning);}" +
    ".zw-tone-success .zw-flag-status{color:var(--zw-success);}" +
    ".zw-dot{width:6px;height:6px;border-radius:50%;flex:none;background:currentColor;}" +
    ".zw-flag-desc{margin:4px 0 0;color:var(--zw-text-dim);}" +
    ".zw-empty{color:var(--zw-text-dim);margin:0;}" +
    ".zw-graph-wrap{border:1px solid var(--zw-border);border-radius:6px;background:var(--zw-surface);padding:6px;}" +
    ".zw-graph-wrap canvas{display:block;width:100%;height:auto;}" +
    ".zw-loading,.zw-error{color:var(--zw-text-dim);margin:0;}" +
    ".zw-error{color:var(--zw-danger);}" +
    ".zw-footer{margin-top:12px;padding-top:8px;border-top:1px solid var(--zw-border);font-size:11px;" +
    "color:var(--zw-text-dim);}";

  function injectStyles() {
    if (document.getElementById(STYLE_ID)) return;
    var style = document.createElement("style");
    style.id = STYLE_ID;
    style.textContent = CSS_TEXT;
    document.head.appendChild(style);
  }

  function escapeHtml(value) {
    return String(value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  // Same severity -> tone mapping as the console's own severityTone() (index.html) —
  // "watch" (and anything else unrecognised) reads as the calm/success tone, since
  // only "high"/"elevated" call for visual escalation.
  function severityTone(sev) {
    if (sev === "high") return { tone: "danger", label: "HUMAN REVIEW" };
    if (sev === "elevated") return { tone: "warning", label: "TIGHTEN" };
    return { tone: "success", label: "PROCEED" };
  }

  function flagsHtml(contradiction) {
    var flags = (contradiction && contradiction.flags) || [];
    if (!flags.length) {
      return '<p class="zw-empty">No contradictions — stated and observed are consistent for this application.</p>';
    }
    return (
      '<div class="zw-flag-list">' +
      flags
        .map(function (f) {
          var tone = severityTone(f.severity).tone;
          return (
            '<article class="zw-flag zw-tone-' +
            tone +
            '"><div class="zw-flag-status"><span class="zw-dot"></span>' +
            escapeHtml(f.reason_code) +
            " · " +
            escapeHtml(String(f.severity).toUpperCase()) +
            '</div><p class="zw-flag-desc">' +
            escapeHtml(f.detail) +
            "</p></article>"
          );
        })
        .join("") +
      "</div>"
    );
  }

  // A deliberately simple, fixed circular layout — not the console's own
  // force-directed one (see the file header's honest-scope note). Nodes on rings are
  // coloured by that ring's worst severity; everything else uses the neutral colour.
  function drawGraph(canvas, fraudRing) {
    var ctx = canvas.getContext && canvas.getContext("2d");
    if (!ctx) return;
    var nodes = (fraudRing && fraudRing.nodes) || [];
    var edges = (fraudRing && fraudRing.edges) || [];
    var rings = (fraudRing && fraudRing.rings) || [];
    var width = canvas.width;
    var height = canvas.height;

    ctx.clearRect(0, 0, width, height);

    if (!nodes.length) {
      ctx.fillStyle = "#94a3b8";
      ctx.font = "12px sans-serif";
      ctx.fillText("No applications to visualize in the current case.", 10, height / 2);
      return;
    }

    var severityByNode = {};
    rings.forEach(function (ring) {
      (ring.member_application_ids || []).forEach(function (id) {
        var current = severityByNode[id];
        // "high" beats "elevated" beats "watch" if a node somehow appears in more
        // than one ring — worst-severity wins, the same precedence rings themselves
        // arrive pre-sorted by on the backend.
        if (!current || rank(ring.severity) > rank(current)) severityByNode[id] = ring.severity;
      });
    });

    var cx = width / 2;
    var cy = height / 2;
    var radius = Math.min(width, height) / 2 - 20;
    var positions = {};
    nodes.forEach(function (id, i) {
      var angle = (2 * Math.PI * i) / nodes.length - Math.PI / 2;
      positions[id] = { x: cx + radius * Math.cos(angle), y: cy + radius * Math.sin(angle) };
    });

    ctx.strokeStyle = EDGE_COLOR;
    ctx.lineWidth = 1;
    edges.forEach(function (edge) {
      var a = positions[edge[0]];
      var b = positions[edge[1]];
      if (!a || !b) return;
      ctx.beginPath();
      ctx.moveTo(a.x, a.y);
      ctx.lineTo(b.x, b.y);
      ctx.stroke();
    });

    nodes.forEach(function (id) {
      var p = positions[id];
      var sev = severityByNode[id];
      ctx.beginPath();
      ctx.fillStyle = sev ? RING_COLOR[sev] || UNCLUSTERED_COLOR : UNCLUSTERED_COLOR;
      ctx.arc(p.x, p.y, sev ? 6 : 3.5, 0, Math.PI * 2);
      ctx.fill();
    });
  }

  function rank(sev) {
    return sev === "high" ? 2 : sev === "elevated" ? 1 : 0;
  }

  function render(root, data) {
    var isExample = !!data.is_example_data;
    var fraudRing = data.fraud_ring || {};
    var contradiction = data.contradiction || {};

    root.innerHTML =
      '<div class="zw-header"><span class="zw-title">Zacca Evidence Panel</span>' +
      '<span class="zw-empty">' +
      (isExample ? "sample case" : "live case") +
      "</span></div>" +
      '<p class="zw-disclaimer">Flags and graph below are Zacca’s evidence, not a decision — the lender remains the decision-maker of record.</p>' +
      '<div class="zw-section-label">Connectivity (' +
      (fraudRing.n_applications || 0) +
      " application(s))</div>" +
      '<div class="zw-graph-wrap"><canvas width="280" height="200"></canvas></div>' +
      '<div class="zw-section-label">Contradiction flags (' +
      ((contradiction.flags && contradiction.flags.length) || 0) +
      ")</div>" +
      flagsHtml(contradiction) +
      '<div class="zw-footer">Powered by Zacca — signal, not verdict.</div>';

    var canvas = root.querySelector(".zw-graph-wrap canvas");
    if (canvas) drawGraph(canvas, fraudRing);
  }

  function mount(target, options) {
    options = options || {};
    var root = typeof target === "string" ? document.getElementById(target) : target;
    if (!root) {
      throw new Error("ZaccaWidget.mount: target element not found: " + target);
    }
    injectStyles();
    root.classList.add("zacca-widget");
    root.innerHTML = '<p class="zw-loading">Loading Zacca evidence…</p>';

    var apiBase = options.apiBase || "";
    fetch(apiBase + "/v1/console/data")
      .then(function (response) {
        if (!response.ok) throw new Error("HTTP " + response.status);
        return response.json();
      })
      .then(function (data) {
        render(root, data);
      })
      .catch(function (err) {
        root.innerHTML = '<p class="zw-error">Zacca evidence unavailable: ' + escapeHtml(err && err.message ? err.message : err) + "</p>";
      });
  }

  function autoMount() {
    var script = document.currentScript;
    if (!script) return; // e.g. loaded as a module or after the fact — caller mounts manually
    var target = script.getAttribute("data-target");
    if (!target) return; // no data-target -> caller wants manual ZaccaWidget.mount() control
    mount(target, { apiBase: script.getAttribute("data-api-base") || "" });
  }

  window.ZaccaWidget = { mount: mount };
  autoMount();
})();
