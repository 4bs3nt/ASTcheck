(() => {
  "use strict";

  const D = window.__ASTCHECK__;
  if (!D) return;
  const M = D.messages || {};
  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

  // Маркери повідомлень ядра, які згортаються в червоний банер виродженої задачі.
  const DEGENERATE_WARNING_MARKERS = ["занадто проста", "структурно ідентичні"];
  const isDegenerateWarning = (warning) =>
    DEGENERATE_WARNING_MARKERS.some((marker) => warning.includes(marker));

  const esc = (value) =>
    String(value).replace(/[&<>"']/g, (char) => ({
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;",
      "'": "&#39;",
    })[char]);

  const pct = (value) =>
    value === null || value === undefined ? M.dash : `${(value * 100).toFixed(1)}%`;

  const verdictClass = (verdict) =>
    verdict === "high" || verdict === "medium" || verdict === "low" ? verdict : "low";

  const verdictPill = (verdict) => {
    const kind = verdictClass(verdict);
    return `<span class="pill pill-${kind}">${esc(M[`verdict_${kind}`] || kind)}</span>`;
  };

  const pairUrl = (runId, a, b) =>
    `/run/${encodeURIComponent(runId)}/pair/${encodeURIComponent(a)}/${encodeURIComponent(b)}`;

  const rowsShown = (count) => String(M.rows_shown).replace("{count}", count);

  const errorText = (payload, fallback) => {
    if (!payload) return fallback;
    if (typeof payload.detail === "string") return payload.detail;
    if (Array.isArray(payload.detail)) {
      return payload.detail.map((item) => item.msg || String(item)).join("; ");
    }
    return fallback;
  };

  async function readJson(response) {
    let payload = null;
    try {
      payload = await response.json();
    } catch (_error) {
      payload = null;
    }
    if (!response.ok) {
      throw new Error(errorText(payload, M.upload_failed || response.statusText));
    }
    if (!payload) throw new Error(M.bad_response);
    return payload;
  }

  // Завантаження файлів.

  function initUpload() {
    const state = { files: [], refs: [] };
    const dropzone = $("#dropzone");
    const fileInput = $("#file-input");
    const dirInput = $("#dir-input");
    const refsInput = $("#refs-input");
    const filesList = $("#files-list");
    const refsList = $("#refs-list");
    const filesCount = $("#files-count");
    const errorBox = $("#error-box");
    const status = $("#status");
    const statusText = $("#status-text");
    const analyzeBtn = $("#analyze-btn");

    const supported = (file) => /\.(py|zip)$/i.test(file.name);

    function showError(message) {
      errorBox.textContent = message;
      errorBox.hidden = false;
    }

    function clearError() {
      errorBox.hidden = true;
      errorBox.textContent = "";
    }

    function renderList(target, items, kind) {
      if (!items.length) {
        target.innerHTML = `<li class="muted">${esc(M.no_files)}</li>`;
        return;
      }
      target.innerHTML = items
        .map(
          (file, index) => `
          <li>
            <span class="name" title="${esc(file.name)}">${esc(file.name)}</span>
            <button type="button" class="link-btn remove" data-kind="${kind}" data-index="${index}">
              ${esc(M.remove)}
            </button>
          </li>`
        )
        .join("");
    }

    function refresh() {
      renderList(filesList, state.files, "files");
      renderList(refsList, state.refs, "refs");
      filesCount.textContent = String(state.files.length);
    }

    function addFiles(incoming, target) {
      for (const file of incoming) {
        if (supported(file)) target.push(file);
      }
      refresh();
    }

    async function filesFromEntries(entries) {
      const result = [];
      async function readEntry(entry) {
        if (entry.isFile) {
          await new Promise((resolve) => entry.file((file) => { result.push(file); resolve(); }, resolve));
          return;
        }
        if (!entry.isDirectory) return;
        const reader = entry.createReader();
        const children = await new Promise((resolve) => {
          const collected = [];
          const readBatch = () => reader.readEntries((batch) => {
            if (!batch.length) { resolve(collected); return; }
            collected.push(...batch);
            readBatch();
          }, () => resolve(collected));
          readBatch();
        });
        for (const child of children) await readEntry(child);
      }
      for (const entry of entries) await readEntry(entry);
      return result;
    }

    async function handleDrop(event, target) {
      event.preventDefault();
      dropzone.classList.remove("dragover");
      const items = event.dataTransfer && event.dataTransfer.items;
      if (items && items.length && items[0].webkitGetAsEntry) {
        const entries = [];
        for (const item of items) {
          const entry = item.webkitGetAsEntry();
          if (entry) entries.push(entry);
        }
        addFiles(await filesFromEntries(entries), target);
        return;
      }
      if (event.dataTransfer) addFiles(Array.from(event.dataTransfer.files), target);
    }

    function collectParams() {
      const number = (selector, fallback) => {
        const value = parseFloat($(selector).value);
        return Number.isFinite(value) ? value : fallback;
      };
      return {
        k: Math.max(1, Math.round(number("#param-k", 3))),
        threshold: Math.min(1, Math.max(0, number("#param-threshold", 0.7))),
        use_weights: $("#param-weights").checked,
        baseline_delta: Math.max(0, number("#param-delta", 0.15)),
        min_nodes_warn: Math.max(1, Math.round(number("#param-min-nodes", 15))),
        text_top_n: Math.max(0, Math.round(number("#param-text-top", 300))),
      };
    }

    function setBusy(busy, message) {
      analyzeBtn.disabled = busy;
      status.hidden = !busy;
      statusText.textContent = message || "";
    }

    async function submit() {
      clearError();
      if (state.files.length < 2) {
        showError(M.err_no_files);
        return;
      }
      const form = new FormData();
      form.append("params", JSON.stringify(collectParams()));
      for (const file of state.files) form.append("files", file, file.name);
      for (const file of state.refs) form.append("refs", file, file.name);
      setBusy(true, M.analyzing);
      try {
        const response = await fetch(D.urls.analyze, { method: "POST", body: form });
        const payload = await readJson(response);
        window.location.assign(`/run/${encodeURIComponent(payload.run_id)}`);
      } catch (error) {
        showError(String(error.message || error));
        setBusy(false);
      }
    }

    $("#pick-files").addEventListener("click", () => fileInput.click());
    $("#pick-folder").addEventListener("click", () => dirInput.click());
    $("#pick-refs").addEventListener("click", () => refsInput.click());
    dropzone.addEventListener("click", (event) => {
      if (event.target.closest("button")) return;
      fileInput.click();
    });
    dropzone.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        fileInput.click();
      }
    });
    dropzone.addEventListener("dragover", (event) => {
      event.preventDefault();
      dropzone.classList.add("dragover");
    });
    dropzone.addEventListener("dragleave", () => dropzone.classList.remove("dragover"));
    dropzone.addEventListener("drop", (event) => handleDrop(event, state.files));

    fileInput.addEventListener("change", () => {
      addFiles(Array.from(fileInput.files), state.files);
      fileInput.value = "";
    });
    dirInput.addEventListener("change", () => {
      addFiles(Array.from(dirInput.files), state.files);
      dirInput.value = "";
    });
    refsInput.addEventListener("change", () => {
      addFiles(Array.from(refsInput.files), state.refs);
      refsInput.value = "";
    });

    [filesList, refsList].forEach((list) => {
      list.addEventListener("click", (event) => {
        const button = event.target.closest("button[data-kind]");
        if (!button) return;
        const target = button.dataset.kind === "refs" ? state.refs : state.files;
        target.splice(Number(button.dataset.index), 1);
        refresh();
      });
    });

    $("#clear-files").addEventListener("click", () => {
      state.files = [];
      state.refs = [];
      refresh();
    });
    analyzeBtn.addEventListener("click", submit);
    // Браузер відновлює сторінку з bfcache після повернення з результатів:
    // без скидання лишаються спінер і заблоковані кнопки від старого запиту.
    window.addEventListener("pageshow", () => setBusy(false));
    refresh();
  }

  // Результати аналізу.

  function summaryCards(report) {
    const maxAst = report.pairs.reduce((max, pair) => Math.max(max, pair.ast), 0);
    const errors = report.files.filter((file) => !file.ok).length;
    const cards = [
      [M.card_files, report.files.length],
      [M.card_pairs, report.pairs.length],
      [M.card_baseline, pct(report.baseline_mean)],
      [M.card_max, pct(maxAst)],
      [M.card_clusters, report.clusters.length],
      [M.card_errors, errors],
    ];
    return cards
      .map(
        ([label, value]) => `
        <div class="card">
          <div class="card-label">${esc(label)}</div>
          <div class="card-value">${esc(value)}</div>
        </div>`
      )
      .join("");
  }

  function renderBanners(report) {
    const banners = [];
    const degenerateNotes = report.warnings.filter(isDegenerateWarning);
    if (report.degenerate) {
      const body = degenerateNotes.length
        ? degenerateNotes.map(esc).join("<br>")
        : esc(M.degenerate_title);
      banners.push(`
        <div class="banner banner-danger">
          <div class="banner-title">${esc(M.degenerate_title)}</div>
          <div>${body}</div>
        </div>`);
    }
    for (const warning of report.warnings) {
      if (report.degenerate && degenerateNotes.includes(warning)) continue;
      banners.push(`<div class="banner banner-warn">${esc(warning)}</div>`);
    }
    $("#banners").innerHTML = banners.join("");
  }

  function initTabs() {
    $("#report-tabs").addEventListener("click", (event) => {
      const button = event.target.closest("button[data-tab]");
      if (!button) return;
      $$("#report-tabs .tab").forEach((tab) => tab.classList.toggle("active", tab === button));
      $$(".panel[data-panel]").forEach((panel) => {
        panel.classList.toggle("active", panel.dataset.panel === button.dataset.tab);
      });
    });
  }

  function initPairs(report) {
    const root = $("#pairs-root");
    if (!report.pairs.length) {
      root.innerHTML = `<div class="empty">${esc(M.no_pairs)}</div>`;
      return;
    }
    const state = { key: "ast", dir: -1 };
    const columns = [
      ["a", M.col_a],
      ["b", M.col_b],
      ["ast", M.col_ast],
      ["coverage", M.col_coverage],
      ["text", M.col_text],
      ["shared_fragments", M.col_fragments],
      ["verdict", M.col_verdict],
    ];

    function value(pair, key) {
      if (key === "coverage") return pair.coverage_a + pair.coverage_b;
      return pair[key];
    }

    function sorted() {
      return report.pairs.slice().sort((left, right) => {
        if (state.key === "verdict") {
          const order = { low: 0, medium: 1, high: 2 };
          const delta = order[left.verdict] - order[right.verdict];
          if (delta) return delta * state.dir;
        }
        const a = value(left, state.key);
        const b = value(right, state.key);
        if (typeof a === "string") return a.localeCompare(b, "uk") * state.dir;
        return (a - b) * state.dir;
      });
    }

    function render() {
      const rows = sorted()
        .map((pair) => {
          const kind = verdictClass(pair.verdict);
          const notes = [];
          if (pair.insufficient) notes.push(`<span class="pill pill-muted">${esc(M.pair_insufficient)}</span>`);
          if (pair.degenerate) notes.push(`<span class="pill pill-muted">${esc(M.pair_fallback)}</span>`);
          return `
            <tr class="verdict-${kind}" data-a="${esc(pair.a)}" data-b="${esc(pair.b)}">
              <td><span class="cell-name">${esc(pair.a)}</span></td>
              <td><span class="cell-name">${esc(pair.b)}</span></td>
              <td class="num">${esc(pct(pair.ast))}</td>
              <td class="num">${esc(pct(pair.coverage_a))} / ${esc(pct(pair.coverage_b))}</td>
              <td class="num">${esc(pct(pair.text))}</td>
              <td class="num">${pair.shared_fragments} ${notes.join(" ")}</td>
              <td>${verdictPill(pair.verdict)}</td>
            </tr>`;
        })
        .join("");
      const headers = columns
        .map(([key, label]) => {
          const arrow = state.key === key ? (state.dir < 0 ? " ▾" : " ▴") : "";
          return `<th data-key="${key}">${esc(label)}${arrow}</th>`;
        })
        .join("");
      root.innerHTML = `<div class="table-wrap"><table>
        <thead><tr>${headers}</tr></thead><tbody>${rows}</tbody>
      </table></div>`;
      $("#pairs-shown").textContent = rowsShown(report.pairs.length);

      $$("#pairs-root th").forEach((header) => {
        header.addEventListener("click", () => {
          const key = header.dataset.key;
          if (state.key === key) state.dir *= -1;
          else { state.key = key; state.dir = key === "a" || key === "b" ? 1 : -1; }
          render();
        });
      });
      $$("#pairs-root tbody tr").forEach((row) => {
        row.addEventListener("click", () => openPair(report.run_id, row.dataset.a, row.dataset.b));
      });
    }

    render();
  }

  function openPair(runId, a, b) {
    if (D.standalone && D.details) {
      openStandaloneDiff(a, b);
      return;
    }
    window.location.assign(pairUrl(runId, a, b));
  }

  function initClusters(report) {
    const root = $("#clusters-root");
    if (!report.clusters.length) {
      root.innerHTML = `<div class="empty">${esc(M.no_clusters)}</div>`;
      return;
    }
    root.innerHTML = `<div class="cluster-grid">${report.clusters
      .map((cluster, index) => {
        const title = String(M.cluster_title).replace("{index}", index + 1);
        return `
          <article class="cluster-card">
            <h3>${esc(title)}</h3>
            <div class="cluster-stats">
              <div class="cluster-stat">${esc(M.cluster_max)}<strong>${esc(pct(cluster.max_score))}</strong></div>
              <div class="cluster-stat">${esc(M.cluster_avg)}<strong>${esc(pct(cluster.avg_score))}</strong></div>
            </div>
            <ul class="cluster-members">
              ${cluster.members.map((member) => `<li>${esc(member)}</li>`).join("")}
            </ul>
          </article>`;
      })
      .join("")}</div>`;
  }

  function initFiles(report) {
    const root = $("#files-root");
    if (!report.files.length) {
      root.innerHTML = `<div class="empty">${esc(M.no_files_results)}</div>`;
      return;
    }
    const rows = report.files
      .map((file) => {
        const status = file.ok
          ? `<span class="status-ok">${esc(M.file_ok)}</span>`
          : `<span class="status-error">${esc(M.file_error)}</span>`;
        const notes = [];
        if (file.too_short) notes.push(`<span class="pill pill-muted">${esc(M.file_too_short)}</span>`);
        if (file.error) notes.push(`<span class="cell-muted">${esc(file.error)}</span>`);
        return `
          <tr>
            <td><span class="cell-name">${esc(file.name)}</span></td>
            <td>${status}</td>
            <td class="num">${file.node_count}</td>
            <td class="num">${file.fingerprint_count}</td>
            <td class="num">${file.line_count}</td>
            <td>${notes.join(" ") || `<span class="cell-muted">${esc(M.dash)}</span>`}</td>
          </tr>`;
      })
      .join("");
    root.innerHTML = `<div class="table-wrap"><table>
      <thead><tr>
        <th>${esc(M.col_file)}</th><th>${esc(M.file_status)}</th><th>${esc(M.file_nodes)}</th>
        <th>${esc(M.file_fingerprints)}</th><th>${esc(M.file_lines)}</th><th>${esc(M.file_notes)}</th>
      </tr></thead><tbody>${rows}</tbody>
    </table></div>`;
  }

  function initReport() {
    const report = D.report;
    $("#summary-cards").innerHTML = summaryCards(report);
    renderBanners(report);
    initTabs();
    initPairs(report);
    initClusters(report);
    initFiles(report);
  }

  // Диф двох робіт.

  function lineColor(index) { return `frag-color-${index % 8}`; }

  function diffMarkup(pair) {
    const metrics = [
      [M.pair_ast, pct(pair.ast)],
      [M.pair_coverage, `${pct(pair.coverage_a)} / ${pct(pair.coverage_b)}`],
      [M.pair_text, pct(pair.text)],
      [M.pair_shared, pair.shared_fragments],
      [M.pair_verdict, verdictPill(pair.verdict), true],
    ];
    const notes = [];
    if (pair.insufficient) notes.push(`<div class="banner banner-warn">${esc(M.pair_insufficient_note)}</div>`);
    if (pair.degenerate) notes.push(`<div class="banner banner-warn">${esc(M.pair_fallback_note)}</div>`);

    const fragments = pair.fragments.map((fragment, index) => {
      const meta = String(M.fragment_meta)
        .replace("{size}", fragment.size)
        .replace("{weight}", fragment.weight.toFixed(2))
        .replace("{a1}", fragment.a_start)
        .replace("{a2}", fragment.a_end)
        .replace("{b1}", fragment.b_start)
        .replace("{b2}", fragment.b_end);
      return `
        <li class="fragment-item ${fragment.universal ? "fragment-universal" : ""}" data-index="${index}">
          <span class="fragment-index">${index + 1}</span>
          <span>${esc(meta)}</span>
          ${fragment.universal ? `<div class="fragment-meta">${esc(M.universal_badge)}</div>` : ""}
        </li>`;
    }).join("");

    return `
      <div class="pair-metrics">
        ${metrics.map(([label, value, raw]) => `
          <div class="card">
            <div class="card-label">${esc(label)}</div>
            <div class="card-value ${raw ? "small" : ""}">${raw ? value : esc(value)}</div>
          </div>`).join("")}
      </div>
      ${notes.join("")}
      <div class="diff-layout">
        <aside class="fragments-panel">
          <h2>${esc(M.fragments_title)}</h2>
          <p class="fragment-legend">${esc(M.fragment_legend)}</p>
          ${pair.fragments.length
            ? `<ul class="fragment-list">${fragments}</ul>`
            : `<div class="empty">${esc(M.no_fragments)}</div>`}
        </aside>
        <div class="code-panes">
          ${codePane(pair, "a")}
          ${codePane(pair, "b")}
        </div>
      </div>`;
  }

  function codePane(pair, side) {
    const lines = side === "a" ? pair.lines_a : pair.lines_b;
    const name = side === "a" ? pair.a : pair.b;
    const ranges = new Map();
    pair.fragments.forEach((fragment, index) => {
      const start = side === "a" ? fragment.a_start : fragment.b_start;
      const end = side === "a" ? fragment.a_end : fragment.b_end;
      for (let line = start; line <= end; line += 1) {
        if (!ranges.has(line)) ranges.set(line, { index, universal: fragment.universal });
      }
    });
    const body = lines.length
      ? lines.map((text, offset) => {
          const number = offset + 1;
          const range = ranges.get(number);
          const classes = ["code-line"];
          if (range) classes.push(range.universal ? "frag-universal" : lineColor(range.index));
          return `<div class="${classes.join(" ")}" data-line="${number}"${range ? ` data-frag="${range.index}"` : ""}><span class="ln">${number}</span><span class="code-text">${esc(text) || " "}</span></div>`;
        }).join("")
      : `<div class="empty">${esc(M.dash)}</div>`;
    return `
      <section class="code-pane">
        <div class="code-title">
          <span>${esc(side === "a" ? M.code_a : M.code_b)}</span>
          <span class="hint">${esc(name)}</span>
        </div>
        <div class="code-scroll"><pre class="code">${body}</pre></div>
      </section>`;
  }

  function bindDiff(root) {
    const items = $$(".fragment-item", root);
    items.forEach((item) => {
      item.addEventListener("click", () => {
        const index = item.dataset.index;
        items.forEach((other) => other.classList.toggle("active", other === item));
        $$(".code-line.is-selected", root).forEach((line) => line.classList.remove("is-selected"));
        const selected = $$(`.code-line[data-frag="${index}"]`, root);
        selected.forEach((line) => line.classList.add("is-selected"));
        selected.forEach((line) => {
          const pane = line.closest(".code-scroll");
          if (!pane) return;
          const paneRect = pane.getBoundingClientRect();
          const lineRect = line.getBoundingClientRect();
          pane.scrollTop += lineRect.top - paneRect.top - pane.clientHeight / 2 + lineRect.height / 2;
        });
      });
    });
  }

  function initPair() {
    const root = $("#pair-root");
    root.innerHTML = diffMarkup(D.pair);
    bindDiff(root);
  }

  function openStandaloneDiff(a, b) {
    const key = a < b ? `${a}\u0000${b}` : `${b}\u0000${a}`;
    const pair = (D.details || {})[key];
    if (!pair) return;
    $("#report-root").hidden = true;
    const container = $("#diff-root");
    container.hidden = false;
    container.innerHTML = `
      <div class="results-head">
        <div>
          <a class="back-link" href="#" id="standalone-back">${esc(M.pair_back)}</a>
          <h1>${esc(pair.a)} <span class="pair-vs">↔</span> ${esc(pair.b)}</h1>
        </div>
      </div>
      <div id="standalone-diff"></div>`;
    const diff = $("#standalone-diff");
    diff.innerHTML = diffMarkup(pair);
    bindDiff(diff);
    $("#standalone-back").addEventListener("click", (event) => {
      event.preventDefault();
      container.hidden = true;
      container.innerHTML = "";
      $("#report-root").hidden = false;
    });
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  if (D.page === "upload") initUpload();
  else if (D.page === "pair") initPair();
  else initReport();
})();
