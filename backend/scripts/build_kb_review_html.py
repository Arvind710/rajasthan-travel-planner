"""Build a single self-contained HTML KB review tool from the live Postgres DB.

Same column selection as export_kb_review.py (drops embeddings/media/provenance/
etc, puts id/name/slug/description first) but emits one kb_review.html with an
embedded data grid: sidebar table nav, search, sortable columns, pagination,
and a per-row feedback/status column persisted to the browser's localStorage,
exportable as JSON via a button (no server involved).

Usage:
    cd backend && set -a && source ../.env && set +a && .venv/bin/python3 scripts/build_kb_review_html.py
"""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path

import asyncpg

KB_GROUPS = [
    ("Geography", ["regions", "cities", "climate_monthly"]),
    ("Stay & Food", ["stays", "restaurants", "dishes"]),
    ("See & Do", ["attractions", "experiences", "wildlife_parks", "park_zones", "royal_experiences", "viewpoints"]),
    ("Culture & Events", ["events", "event_dates", "stories", "culture_elements", "film_locations"]),
    ("Getting Around", ["transport_legs", "road_matrix", "scenic_routes", "mode_rules", "rentals"]),
    ("Shopping & Safety", ["markets", "offbeat_sites", "practical_intel", "scam_patterns"]),
    ("Tags", ["tag_vocab", "taste_tags"]),
]
KB_TABLES = [t for _, tables in KB_GROUPS for t in tables]

DROP_COLS = {
    "embedding", "media", "provenance", "search_text", "embedding_version",
    "geo_lat", "geo_lon", "source_tier", "fetched_at", "verified_at",
}
PRIORITY = ["id", "name", "slug", "description"]

OUT_PATH = Path(__file__).resolve().parents[2] / "kb_review" / "kb_review.html"


async def fetch_table(conn: asyncpg.Connection, table: str) -> dict:
    cols_rows = await conn.fetch(
        """
        SELECT column_name, data_type
        FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = $1
        ORDER BY ordinal_position
        """,
        table,
    )
    cols = [
        r["column_name"]
        for r in cols_rows
        if r["data_type"] != "USER-DEFINED" and r["column_name"] not in DROP_COLS
    ]
    ordered = [c for c in PRIORITY if c in cols] + [c for c in cols if c not in PRIORITY]
    if not ordered:
        return {"columns": [], "rows": []}

    order_by = "name" if "name" in ordered else ("id" if "id" in ordered else ordered[0])
    quoted = ", ".join(f'"{c}"' for c in ordered)
    rows = await conn.fetch(f'SELECT {quoted} FROM "{table}" ORDER BY "{order_by}"')
    return {
        "columns": ordered,
        "rows": [[r[c] for c in ordered] for r in rows],
    }


async def build_data() -> dict:
    dsn = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql://")
    conn = await asyncpg.connect(dsn)
    try:
        data = {}
        for table in KB_TABLES:
            data[table] = await fetch_table(conn, table)
    finally:
        await conn.close()
    return data


HTML_TEMPLATE = r"""<!doctype html>
<meta charset="utf-8">
<title>Rajasthan KB Review</title>
<style>
:root {
  --bg: #f1f2f5;
  --surface: #ffffff;
  --surface-2: #f7f8fa;
  --border: #dbdee4;
  --text: #1b2028;
  --text-muted: #5b6472;
  --accent: #2952a3;
  --accent-soft: #e4ebfb;
  --ok: #1f8a5f;
  --ok-soft: #e2f4ec;
  --warn: #b8790a;
  --warn-soft: #faedd8;
  --flag: #c23b3b;
  --flag-soft: #fbe5e5;
  --shadow: 0 1px 2px rgba(20,24,32,0.06);
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #11141a;
    --surface: #181c24;
    --surface-2: #1e232c;
    --border: #2a2f3a;
    --text: #e7e9ee;
    --text-muted: #939aa8;
    --accent: #7fa2e8;
    --accent-soft: #202c46;
    --ok: #3ecb8f;
    --ok-soft: #16302669;
    --warn: #e0a83a;
    --warn-soft: #3a2d1269;
    --flag: #e2685f;
    --flag-soft: #3a191769;
    --shadow: 0 1px 2px rgba(0,0,0,0.4);
  }
}
:root[data-theme="dark"] {
  --bg: #11141a; --surface: #181c24; --surface-2: #1e232c; --border: #2a2f3a;
  --text: #e7e9ee; --text-muted: #939aa8; --accent: #7fa2e8; --accent-soft: #202c46;
  --ok: #3ecb8f; --ok-soft: #16302669; --warn: #e0a83a; --warn-soft: #3a2d1269;
  --flag: #e2685f; --flag-soft: #3a191769; --shadow: 0 1px 2px rgba(0,0,0,0.4);
}
:root[data-theme="light"] {
  --bg: #f1f2f5; --surface: #ffffff; --surface-2: #f7f8fa; --border: #dbdee4;
  --text: #1b2028; --text-muted: #5b6472; --accent: #2952a3; --accent-soft: #e4ebfb;
  --ok: #1f8a5f; --ok-soft: #e2f4ec; --warn: #b8790a; --warn-soft: #faedd8;
  --flag: #c23b3b; --flag-soft: #fbe5e5; --shadow: 0 1px 2px rgba(20,24,32,0.06);
}
* { box-sizing: border-box; }
html, body {
  margin: 0; height: 100%; background: var(--bg); color: var(--text);
  font: 14px/1.5 -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
  -webkit-font-smoothing: antialiased;
}
.mono { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-variant-numeric: tabular-nums; }
button, input, textarea, select { font: inherit; color: inherit; }
a { color: var(--accent); }

#shell { display: grid; grid-template-columns: 240px 1fr; height: 100vh; overflow: hidden; }

#sidebar {
  background: var(--surface); border-right: 1px solid var(--border);
  overflow-y: auto; padding: 18px 10px 18px 18px;
}
#sidebar h1 {
  font-size: 15px; font-weight: 650; letter-spacing: 0.01em; margin: 0 8px 2px 0;
}
#sidebar .subtitle { font-size: 12px; color: var(--text-muted); margin: 0 8px 18px 0; }
.group-label {
  font-size: 11px; font-weight: 650; text-transform: uppercase; letter-spacing: 0.06em;
  color: var(--text-muted); margin: 16px 0 6px 8px;
}
.group-label:first-of-type { margin-top: 0; }
.nav-item {
  display: flex; align-items: center; justify-content: space-between; gap: 8px;
  width: 100%; text-align: left; padding: 6px 8px; border-radius: 6px;
  border: none; background: none; cursor: pointer; color: var(--text);
}
.nav-item:hover { background: var(--surface-2); }
.nav-item.active { background: var(--accent-soft); color: var(--accent); font-weight: 600; }
.nav-item .count { font-size: 11px; color: var(--text-muted); }
.nav-item.active .count { color: var(--accent); }

#main { display: flex; flex-direction: column; min-width: 0; }
#toolbar {
  display: flex; align-items: center; gap: 10px; padding: 12px 20px;
  border-bottom: 1px solid var(--border); background: var(--surface); flex-wrap: wrap;
}
#toolbar h2 { font-size: 16px; margin: 0 12px 0 0; white-space: nowrap; }
#search {
  flex: 1 1 220px; min-width: 160px; padding: 7px 10px; border-radius: 6px;
  border: 1px solid var(--border); background: var(--surface-2); color: var(--text);
}
#search:focus { outline: 2px solid var(--accent); outline-offset: -1px; }
.btn {
  padding: 7px 12px; border-radius: 6px; border: 1px solid var(--border);
  background: var(--surface-2); cursor: pointer; white-space: nowrap;
}
.btn:hover { background: var(--border); }
.btn.primary { background: var(--accent); border-color: var(--accent); color: #fff; }
.btn.primary:hover { filter: brightness(1.08); }
#stats { font-size: 12px; color: var(--text-muted); white-space: nowrap; }

#table-wrap { flex: 1; overflow: auto; padding: 0 20px 20px; }
table { border-collapse: collapse; width: 100%; background: var(--surface); box-shadow: var(--shadow); border-radius: 8px; overflow: hidden; }
thead th {
  position: sticky; top: 0; background: var(--surface-2); z-index: 1;
  text-align: left; padding: 9px 12px; font-size: 12px; font-weight: 650;
  color: var(--text-muted); border-bottom: 1px solid var(--border); cursor: pointer;
  white-space: nowrap;
}
thead th:hover { color: var(--text); }
thead th.sorted { color: var(--accent); }
thead th .arrow { font-size: 10px; margin-left: 3px; }
tbody td {
  padding: 9px 12px; border-bottom: 1px solid var(--border); vertical-align: top;
  max-width: 340px; overflow: hidden; text-overflow: ellipsis;
}
tbody td.wrap { white-space: normal; }
tbody td.nowrap { white-space: nowrap; }
tbody tr:last-child td { border-bottom: none; }
tbody tr:hover { background: var(--surface-2); }
tbody tr.status-flagged { background: var(--flag-soft); }
tbody tr.status-ok { background: var(--ok-soft); }

.status-btn {
  border: 1px solid var(--border); border-radius: 999px; padding: 3px 9px;
  font-size: 11px; font-weight: 600; cursor: pointer; background: var(--surface-2);
  color: var(--text-muted); white-space: nowrap;
}
.status-btn[data-status="flagged"] { background: var(--flag-soft); color: var(--flag); border-color: var(--flag); }
.status-btn[data-status="ok"] { background: var(--ok-soft); color: var(--ok); border-color: var(--ok); }

.feedback-input {
  width: 220px; min-height: 32px; resize: vertical; padding: 5px 7px;
  border-radius: 5px; border: 1px solid var(--border); background: var(--surface);
}
.feedback-input:focus { outline: 2px solid var(--accent); outline-offset: -1px; }

#pager { display: flex; align-items: center; gap: 10px; padding: 12px 2px; font-size: 12px; color: var(--text-muted); }
#pager button:disabled { opacity: 0.4; cursor: default; }

.empty { padding: 40px; text-align: center; color: var(--text-muted); }
</style>

<div id="shell">
  <nav id="sidebar">
    <h1>Rajasthan KB</h1>
    <p class="subtitle">Review &amp; feedback</p>
    <div id="nav-list"></div>
  </nav>
  <div id="main">
    <div id="toolbar">
      <h2 id="table-title">—</h2>
      <input id="search" type="search" placeholder="Search this table…">
      <span id="stats"></span>
      <button class="btn" id="clear-status">Clear filters</button>
      <button class="btn primary" id="export-btn">Export feedback</button>
    </div>
    <div id="table-wrap"></div>
    <div id="pager"></div>
  </div>
</div>

<script id="kb-data" type="application/json">__KB_DATA_JSON__</script>
<script id="kb-groups" type="application/json">__KB_GROUPS_JSON__</script>
<script>
(function () {
  "use strict";
  var DATA = JSON.parse(document.getElementById("kb-data").textContent);
  var GROUPS = JSON.parse(document.getElementById("kb-groups").textContent);
  var PAGE_SIZE = 100;
  var STORE_KEY = "kbReviewFeedback.v1";

  var state = {
    table: GROUPS[0][1][0],
    search: "",
    sortCol: null,
    sortDir: 1,
    page: 0,
  };

  var feedback = {};
  try { feedback = JSON.parse(localStorage.getItem(STORE_KEY) || "{}"); } catch (e) { feedback = {}; }
  function saveFeedback() {
    try { localStorage.setItem(STORE_KEY, JSON.stringify(feedback)); } catch (e) {}
  }
  function fbKey(table, rowKey) { return table + "::" + rowKey; }
  function rowKeyFor(table, row, idx) {
    var cols = DATA[table].columns;
    var idIdx = cols.indexOf("id");
    if (idIdx >= 0 && row[idIdx] != null && row[idIdx] !== "") return String(row[idIdx]);
    return String(idx);
  }

  var navList = document.getElementById("nav-list");
  var tableTitle = document.getElementById("table-title");
  var searchInput = document.getElementById("search");
  var statsEl = document.getElementById("stats");
  var tableWrap = document.getElementById("table-wrap");
  var pagerEl = document.getElementById("pager");

  function tableLabel(t) { return t.replace(/_/g, " "); }

  function renderNav() {
    var html = "";
    GROUPS.forEach(function (group) {
      var label = group[0], tables = group[1];
      html += '<div class="group-label">' + label + "</div>";
      tables.forEach(function (t) {
        var count = (DATA[t] && DATA[t].rows.length) || 0;
        var active = t === state.table ? " active" : "";
        html += '<button class="nav-item' + active + '" data-table="' + t + '">' +
          "<span>" + tableLabel(t) + "</span>" +
          '<span class="count mono">' + count + "</span></button>";
      });
    });
    navList.innerHTML = html;
    Array.prototype.forEach.call(navList.querySelectorAll(".nav-item"), function (btn) {
      btn.addEventListener("click", function () {
        state.table = btn.getAttribute("data-table");
        state.search = ""; state.page = 0; state.sortCol = null;
        searchInput.value = "";
        renderNav(); renderTable();
      });
    });
  }

  function filteredRows() {
    var t = DATA[state.table];
    var cols = t.columns;
    var rows = t.rows.map(function (row, idx) { return { row: row, idx: idx }; });
    if (state.search.trim()) {
      var q = state.search.trim().toLowerCase();
      rows = rows.filter(function (r) {
        return r.row.some(function (cell) { return cell != null && String(cell).toLowerCase().indexOf(q) !== -1; });
      });
    }
    if (state.sortCol != null) {
      var ci = cols.indexOf(state.sortCol);
      rows.sort(function (a, b) {
        var av = a.row[ci], bv = b.row[ci];
        if (av == null && bv == null) return 0;
        if (av == null) return 1;
        if (bv == null) return -1;
        if (typeof av === "number" && typeof bv === "number") return (av - bv) * state.sortDir;
        return String(av).localeCompare(String(bv)) * state.sortDir;
      });
    }
    return rows;
  }

  function statusOf(key) {
    return (feedback[key] && feedback[key].status) || "unreviewed";
  }
  function nextStatus(s) {
    return s === "unreviewed" ? "flagged" : s === "flagged" ? "ok" : "unreviewed";
  }

  function renderTable() {
    var t = DATA[state.table];
    if (!t || !t.columns.length) {
      tableTitle.textContent = tableLabel(state.table);
      tableWrap.innerHTML = '<div class="empty">No reviewable columns for this table.</div>';
      pagerEl.innerHTML = "";
      statsEl.textContent = "";
      return;
    }
    tableTitle.textContent = tableLabel(state.table);
    var all = filteredRows();
    var totalPages = Math.max(1, Math.ceil(all.length / PAGE_SIZE));
    if (state.page >= totalPages) state.page = totalPages - 1;
    var pageRows = all.slice(state.page * PAGE_SIZE, state.page * PAGE_SIZE + PAGE_SIZE);

    var flaggedCount = 0, okCount = 0, notedCount = 0;
    t.rows.forEach(function (row, idx) {
      var key = fbKey(state.table, rowKeyFor(state.table, row, idx));
      var st = statusOf(key);
      if (st === "flagged") flaggedCount++;
      if (st === "ok") okCount++;
      if (feedback[key] && feedback[key].note) notedCount++;
    });
    statsEl.textContent = all.length + " / " + t.rows.length + " rows · " +
      flaggedCount + " flagged · " + okCount + " ok · " + notedCount + " noted";

    var cols = t.columns;
    var thead = "<tr>" + cols.map(function (c) {
      var sorted = state.sortCol === c;
      var arrow = sorted ? (state.sortDir === 1 ? "▲" : "▼") : "";
      return '<th class="' + (sorted ? "sorted" : "") + '" data-col="' + c + '">' + c +
        '<span class="arrow">' + arrow + "</span></th>";
    }).join("") + '<th>status</th><th>feedback</th></tr>';

    var isLongCol = {};
    cols.forEach(function (c) { isLongCol[c] = /description|note|reasoning|access_rules|amenities|kind_data/.test(c); });

    var tbody = pageRows.map(function (r) {
      var key = fbKey(state.table, rowKeyFor(state.table, r.row, r.idx));
      var st = statusOf(key);
      var note = (feedback[key] && feedback[key].note) || "";
      var cells = cols.map(function (c, ci) {
        var v = r.row[ci];
        var cls = isLongCol[c] ? "wrap" : "nowrap";
        var display = v == null ? "" : String(v);
        var esc = display.replace(/&/g, "&amp;").replace(/</g, "&lt;");
        return '<td class="' + cls + '" title="' + esc.replace(/"/g, "&quot;") + '">' + esc + "</td>";
      }).join("");
      return '<tr class="status-' + st + '" data-key="' + key + '">' + cells +
        '<td class="nowrap"><button class="status-btn" data-status="' + st + '" data-key="' + key + '">' + st + '</button></td>' +
        '<td><textarea class="feedback-input" data-key="' + key + '" placeholder="Add feedback…">' + note.replace(/</g, "&lt;") + '</textarea></td>' +
        "</tr>";
    }).join("");

    tableWrap.innerHTML = "<table><thead>" + thead + "</thead><tbody>" + (tbody || "") + "</tbody></table>";
    if (!pageRows.length) {
      tableWrap.innerHTML += '<div class="empty">No rows match.</div>';
    }

    Array.prototype.forEach.call(tableWrap.querySelectorAll("thead th[data-col]"), function (th) {
      th.addEventListener("click", function () {
        var col = th.getAttribute("data-col");
        if (state.sortCol === col) { state.sortDir *= -1; } else { state.sortCol = col; state.sortDir = 1; }
        renderTable();
      });
    });
    Array.prototype.forEach.call(tableWrap.querySelectorAll(".status-btn"), function (btn) {
      btn.addEventListener("click", function () {
        var key = btn.getAttribute("data-key");
        var cur = statusOf(key);
        var nxt = nextStatus(cur);
        feedback[key] = feedback[key] || {};
        feedback[key].status = nxt;
        feedback[key].table = state.table;
        saveFeedback();
        renderTable();
      });
    });
    Array.prototype.forEach.call(tableWrap.querySelectorAll(".feedback-input"), function (ta) {
      ta.addEventListener("input", function () {
        var key = ta.getAttribute("data-key");
        feedback[key] = feedback[key] || {};
        feedback[key].note = ta.value;
        feedback[key].table = state.table;
        saveFeedback();
      });
    });

    pagerEl.innerHTML =
      '<button class="btn" id="prev-page" ' + (state.page === 0 ? "disabled" : "") + '>← Prev</button>' +
      '<span class="mono">Page ' + (state.page + 1) + " / " + totalPages + "</span>" +
      '<button class="btn" id="next-page" ' + (state.page >= totalPages - 1 ? "disabled" : "") + '>Next →</button>';
    var prevBtn = document.getElementById("prev-page");
    var nextBtn = document.getElementById("next-page");
    if (prevBtn) prevBtn.addEventListener("click", function () { state.page--; renderTable(); });
    if (nextBtn) nextBtn.addEventListener("click", function () { state.page++; renderTable(); });
  }

  searchInput.addEventListener("input", function () {
    state.search = searchInput.value; state.page = 0; renderTable();
  });
  document.getElementById("clear-status").addEventListener("click", function () {
    state.search = ""; searchInput.value = ""; state.page = 0; state.sortCol = null; renderTable();
  });
  document.getElementById("export-btn").addEventListener("click", function () {
    var out = [];
    Object.keys(feedback).forEach(function (key) {
      var f = feedback[key];
      if (!f || (f.status === "unreviewed" && !f.note)) return;
      var rowId = key.split("::").slice(1).join("::");
      out.push({ table: f.table, row_id: rowId, status: f.status || "unreviewed", note: f.note || "" });
    });
    var blob = new Blob([JSON.stringify(out, null, 2)], { type: "application/json" });
    var url = URL.createObjectURL(blob);
    var a = document.createElement("a");
    a.href = url; a.download = "kb_feedback_export.json";
    document.body.appendChild(a); a.click(); document.body.removeChild(a);
    URL.revokeObjectURL(url);
  });

  renderNav();
  renderTable();
})();
</script>
"""


def main() -> None:
    data = asyncio.run(build_data())
    OUT_PATH.parent.mkdir(exist_ok=True)
    html = HTML_TEMPLATE.replace("__KB_DATA_JSON__", json.dumps(data, default=str))
    html = html.replace("__KB_GROUPS_JSON__", json.dumps(KB_GROUPS))
    OUT_PATH.write_text(html, encoding="utf-8")
    total_rows = sum(len(v["rows"]) for v in data.values())
    print(f"Wrote {OUT_PATH} ({len(data)} tables, {total_rows} rows)")


if __name__ == "__main__":
    main()
