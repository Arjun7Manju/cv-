const form = document.getElementById("analyze-form");
const fileInput = document.getElementById("resume-file");
const dropzone = document.getElementById("dropzone");
const dropzoneText = document.getElementById("dropzone-text");
const dropzoneMeta = document.getElementById("dropzone-meta");
const jdTextarea = document.getElementById("job-description");
const sampleJdBtn = document.getElementById("fill-sample-jd");
const analyzeBtn = document.getElementById("analyze-btn");
const btnLabel = document.getElementById("btn-label");
const btnSpinner = document.getElementById("btn-spinner");
const errorBanner = document.getElementById("error-banner");
const resultsSection = document.getElementById("results-section");

let selectedFile = null;
let lastReport = null;
let currentSeverityFilter = "all";

function escapeHtml(str) {
  if (str === null || str === undefined) return "";
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function setSelectedFile(file) {
  selectedFile = file;
  if (file) {
    dropzone.classList.add("has-file");
    dropzoneText.innerHTML = `Selected: <strong>${escapeHtml(file.name)}</strong>`;
    dropzoneMeta.textContent = `${(file.size / 1024).toFixed(1)} KB · Ready to inspect`;
    errorBanner.classList.add("hidden");
  }
}

dropzone.addEventListener("click", () => fileInput.click());
dropzone.addEventListener("keydown", (e) => {
  if (e.key === "Enter" || e.key === " ") {
    e.preventDefault();
    fileInput.click();
  }
});

fileInput.addEventListener("change", () => {
  if (fileInput.files && fileInput.files[0]) {
    setSelectedFile(fileInput.files[0]);
  }
});

dropzone.addEventListener("dragover", (e) => {
  e.preventDefault();
  dropzone.classList.add("dragover");
});

dropzone.addEventListener("dragleave", () => {
  dropzone.classList.remove("dragover");
});

dropzone.addEventListener("drop", (e) => {
  e.preventDefault();
  dropzone.classList.remove("dragover");
  if (e.dataTransfer.files && e.dataTransfer.files[0]) {
    setSelectedFile(e.dataTransfer.files[0]);
  }
});

sampleJdBtn.addEventListener("click", () => {
  jdTextarea.value = `Senior Software Engineer
Requirements:
- 4+ years building backend microservices and REST APIs using Python, FastAPI, or Node.js
- Production experience with PostgreSQL, Redis, Docker, Kubernetes, and CI/CD pipelines
- Cloud deployment on AWS (ECS/EKS/Lambda) and infrastructure as code with Terraform
- Strong Agile / Scrum collaboration, automated testing (Pytest), and system scalability`;
});

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  errorBanner.classList.add("hidden");

  if (!selectedFile) {
    errorBanner.textContent = "Please select or drop a .pdf, .docx, or .txt resume file first.";
    errorBanner.classList.remove("hidden");
    return;
  }

  analyzeBtn.disabled = true;
  btnLabel.textContent = "Inspecting Resume...";
  btnSpinner.classList.remove("hidden");

  try {
    const fd = new FormData();
    fd.append("file", selectedFile);
    if (jdTextarea.value.trim()) {
      fd.append("job_description", jdTextarea.value.trim());
    }

    const resp = await fetch("/api/analyze", { method: "POST", body: fd });
    const data = await resp.json();
    if (!resp.ok) {
      throw new Error(data.detail || "Failed to analyze resume.");
    }

    lastReport = data;
    renderReport(data);
    resultsSection.classList.remove("hidden");
    resultsSection.scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (err) {
    errorBanner.textContent = err.message || "Unexpected error while analyzing resume.";
    errorBanner.classList.remove("hidden");
  } finally {
    analyzeBtn.disabled = false;
    btnLabel.textContent = "Run Deep ATS Check";
    btnSpinner.classList.add("hidden");
  }
});

function scoreColor(score) {
  if (score >= 85) return "#059669";
  if (score >= 68) return "#d97706";
  return "#dc2626";
}

function renderReport(r) {
  // 1. Score ring
  const scoreEl = document.getElementById("overall-score");
  const ring = document.getElementById("ring-progress");
  const circumference = 2 * Math.PI * 52;
  const offset = circumference - (r.overall_score / 100) * circumference;
  scoreEl.textContent = r.overall_score;
  ring.style.stroke = scoreColor(r.overall_score);
  ring.style.strokeDashoffset = offset;

  const badge = document.getElementById("verdict-badge");
  badge.textContent = r.verdict;
  badge.className = "verdict-badge " + (
    r.overall_score >= 85 ? "verdict-pass" : r.overall_score >= 68 ? "verdict-warn" : "verdict-fail"
  );

  document.getElementById("telemetry-file-pill").textContent =
    `${r.telemetry.filename} · ${r.telemetry.file_type.toUpperCase()} · ${r.telemetry.page_count} page(s) · ${r.telemetry.word_count} words`;
  document.getElementById("verdict-summary").textContent = r.verdict_summary;

  setCategoryBar("structure", r.category_scores.structure_format);
  setCategoryBar("content", r.category_scores.content_keywords);
  setCategoryBar("final", r.category_scores.final_checks);

  renderTelemetry(r.telemetry);
  renderIssues(r.issues);
  renderChecklist(r.checklist);
  renderAtsLines(r.telemetry.highlighted_lines);
  renderBullets(r.bullet_analysis);
  renderKeywords(r.keywords);
  renderChronologyAndWriting(r.chronology, r.writing);
}

function setCategoryBar(key, val) {
  document.getElementById(`score-${key}`).textContent = `${val}%`;
  const bar = document.getElementById(`bar-${key}`);
  bar.style.width = `${val}%`;
  bar.style.background = scoreColor(val);
}

function renderTelemetry(t) {
  const fontsStr = t.fonts_used.length
    ? t.fonts_used.slice(0, 2).map((f) => `${f.name} (${f.percentage}%)`).join(", ")
    : "N/A";
  const sizesStr = t.body_font_size_pt
    ? `${t.body_font_size_pt}pt body / ${t.heading_font_size_pt || "?"}pt heading`
    : "N/A";
  const contactStr = [
    t.contact_info.email ? "Email" : null,
    t.contact_info.phone ? "Phone" : null,
    t.contact_info.linkedin ? "LinkedIn" : null,
  ].filter(Boolean).join(" · ") || "Missing";

  const cards = [
    { label: "Layout", val: t.layout_type === "single-column" ? "Single-Column" : t.layout_type === "multi-column" ? `${t.column_count}-Column Risk` : "Unknown", sub: `${t.page_count} page(s)` },
    { label: "Typography", val: fontsStr, sub: sizesStr },
    { label: "Parser Hazards", val: `${t.tables_count} tbl · ${t.text_boxes_count} box · ${t.images_count} img`, sub: t.has_non_standard_colors ? `Colors: ${t.colors_detected.slice(0, 3).join(", ") || "Shading"}` : "Clean black/neutral" },
    { label: "Contact Parsed", val: contactStr, sub: t.contact_info.in_header_or_footer ? "⚠ Found in header/footer" : "In main body" },
    { label: "Sections Found", val: `${t.sections_detected.length} standard`, sub: t.sections_detected.slice(0, 4).join(", ") || "None detected" },
  ];

  document.getElementById("telemetry-strip").innerHTML = cards.map((c) => `
    <div class="tel-card">
      <div class="tel-label">${escapeHtml(c.label)}</div>
      <div class="tel-val">${escapeHtml(c.val)}</div>
      <div class="tel-sub">${escapeHtml(c.sub)}</div>
    </div>
  `).join("");
}

function renderIssues(issues) {
  const listEl = document.getElementById("issues-list");
  const filtered = currentSeverityFilter === "all"
    ? issues
    : issues.filter((i) => i.severity === currentSeverityFilter);

  if (!filtered.length) {
    listEl.innerHTML = `<div class="issue-card" style="border-left-color:#059669;background:#ecfdf5;">
      <strong>No issues in this filter!</strong> Your resume looks clean here.
    </div>`;
    return;
  }

  listEl.innerHTML = filtered.map((iss) => `
    <div class="issue-card issue-${iss.severity}">
      <div class="issue-top">
        <div class="issue-title-wrap">
          <span class="sev-badge sev-${iss.severity}">${escapeHtml(iss.severity)}</span>
          <span class="issue-title">${escapeHtml(iss.title)}</span>
        </div>
        <span class="issue-loc">${escapeHtml(iss.location)}</span>
      </div>
      <p class="issue-detail">${escapeHtml(iss.detail)}</p>
      <div class="issue-suggestion"><strong>Fix:</strong> ${escapeHtml(iss.suggestion)}</div>
      ${iss.snippet ? `<div class="issue-snippet">${escapeHtml(iss.snippet)}</div>` : ""}
    </div>
  `).join("");
}

document.getElementById("severity-filters").addEventListener("click", (e) => {
  const btn = e.target.closest(".filter-pill");
  if (!btn || !lastReport) return;
  document.querySelectorAll(".filter-pill").forEach((b) => b.classList.remove("active"));
  btn.classList.add("active");
  currentSeverityFilter = btn.dataset.sev;
  renderIssues(lastReport.issues);
});

function renderChecklist(items) {
  const pillars = [
    { key: "structure", title: "Resume Structure & Format" },
    { key: "content", title: "Content & Keywords" },
    { key: "final", title: "Final Checks" },
  ];

  const iconMap = { pass: "✓", warn: "!", fail: "✕", info: "i" };

  document.getElementById("checklist-pillars").innerHTML = pillars.map((p) => {
    const group = items.filter((it) => it.category === p.key);
    return `
      <div class="pillar-col">
        <div class="pillar-head">${escapeHtml(p.title)}</div>
        <div class="pillar-items">
          ${group.map((it) => `
            <div class="chk-item">
              <div class="chk-top">
                <span class="chk-icon chk-${it.status}">${iconMap[it.status] || "•"}</span>
                <div>
                  <div class="chk-title">${escapeHtml(it.title)}</div>
                  <div class="chk-summary">${escapeHtml(it.summary)}</div>
                  ${it.recommendation && it.status !== "pass" ? `<div class="chk-rec">${escapeHtml(it.recommendation)}</div>` : ""}
                </div>
              </div>
            </div>
          `).join("")}
        </div>
      </div>
    `;
  }).join("");
}

function renderAtsLines(lines) {
  const el = document.getElementById("ats-lines-view");
  if (!lines || !lines.length) {
    el.innerHTML = `<div style="padding:16px;color:#dc2626;">No extractable text found in this document!</div>`;
    return;
  }
  el.innerHTML = lines.map((ln) => `
    <div class="ats-line line-${escapeHtml(ln.level)}">
      <span class="ats-line-num">${ln.line_number}</span>
      <div class="ats-line-body">
        <div>${escapeHtml(ln.text)}</div>
        ${ln.notes && ln.notes.length ? `<span class="ats-line-note">${escapeHtml(ln.notes.join(" · "))}</span>` : ""}
      </div>
    </div>
  `).join("");
}

function renderBullets(bullets) {
  const el = document.getElementById("bullets-container");
  if (!bullets.length) {
    el.innerHTML = `<p style="color:#64748b;">No work experience or project bullets detected.</p>`;
    return;
  }
  el.innerHTML = bullets.map((b) => `
    <div class="bullet-card">
      <div class="bullet-badges">
        <span class="mini-tag tag-neutral">${escapeHtml(b.section)}</span>
        <span class="mini-tag ${b.has_action_verb ? "tag-pass" : "tag-fail"}">
          ${b.has_action_verb ? `Verb: ${escapeHtml(b.leading_word)}` : `Weak opener: ${escapeHtml(b.weak_phrase || b.leading_word)}`}
        </span>
        <span class="mini-tag ${b.has_metric ? "tag-pass" : "tag-warn"}">
          ${b.has_metric ? `Metrics: ${escapeHtml(b.metrics_found.join(", "))}` : "No metrics found"}
        </span>
      </div>
      <div style="font-size:13.5px;margin-bottom:6px;">${escapeHtml(b.text)}</div>
      <div style="font-size:12px;color:${b.status === "strong" ? "#059669" : "#9a3412"};">
        ${escapeHtml(b.suggestion)}
      </div>
    </div>
  `).join("");
}

function renderKeywords(kw) {
  const el = document.getElementById("keywords-container");
  const jdBox = kw.has_job_description
    ? `
      <div class="kw-box">
        <h3>JD Match (${kw.jd_match_score ?? 0}%)</h3>
        ${kw.job_title_expected ? `<p style="font-size:12.5px;margin:0 0 8px;">Target Title: <strong>${escapeHtml(kw.job_title_expected)}</strong> — ${kw.job_title_found ? '<span style="color:#059669;">Found</span>' : '<span style="color:#dc2626;">Not found</span>'}</p>` : ""}
        <div class="chip-wrap">
          ${kw.matched_keywords.map((k) => `<span class="chip chip-match">✓ ${escapeHtml(k)}</span>`).join("")}
          ${kw.missing_keywords.map((k) => `<span class="chip chip-miss">✕ ${escapeHtml(k)}</span>`).join("")}
        </div>
      </div>
    `
    : `<div class="kw-box"><h3>Job Description Matching</h3><p style="font-size:13px;color:#64748b;">Paste a Job Description above to see exact matched vs missing keywords.</p></div>`;

  el.innerHTML = `
    <div class="kw-grid">
      ${jdBox}
      <div class="kw-box">
        <h3>Detected Tools, Platforms &amp; Skills (${kw.detected_tools_platforms.length})</h3>
        <div class="chip-wrap">
          ${kw.detected_tools_platforms.length
            ? kw.detected_tools_platforms.map((t) => `<span class="chip chip-tool">${escapeHtml(t)}</span>`).join("")
            : `<span style="color:#64748b;font-size:13px;">None detected</span>`}
        </div>
      </div>
      <div class="kw-box">
        <h3>Certifications &amp; Quality Flags</h3>
        <div class="chip-wrap" style="margin-bottom:8px;">
          ${kw.detected_certifications.length
            ? kw.detected_certifications.map((c) => `<span class="chip chip-match">${escapeHtml(c)}</span>`).join("")
            : `<span style="color:#64748b;font-size:13px;">No formal certifications detected</span>`}
        </div>
        ${kw.buzzword_cliches.length ? `<div class="chip-wrap">${kw.buzzword_cliches.map((b) => `<span class="chip chip-warn">Cliché: ${escapeHtml(b)}</span>`).join("")}</div>` : ""}
        ${kw.stuffing_flags.length ? `<p style="font-size:12px;color:#dc2626;margin-top:8px;">${escapeHtml(kw.stuffing_flags.join(" "))}</p>` : ""}
      </div>
    </div>
  `;
}

function renderChronologyAndWriting(chrono, writing) {
  const el = document.getElementById("chronology-container");
  const timelineHtml = chrono.entries.length
    ? chrono.entries.map((e) => `
        <div class="timeline-item ${e.is_ordered_correctly === false ? "timeline-bad" : ""}">
          <div style="font-size:12px;color:#64748b;">${escapeHtml(e.section)} · <strong>${escapeHtml(e.raw_date)}</strong> (${escapeHtml(e.start_ym || "?")} → ${escapeHtml(e.end_ym || "?")})</div>
          <div style="font-size:13.5px;font-weight:600;">${escapeHtml(e.title_or_context)}</div>
          ${e.note ? `<div style="font-size:12px;color:#dc2626;">${escapeHtml(e.note)}</div>` : ""}
        </div>
      `).join("")
    : `<p style="color:#64748b;font-size:13px;">No dated timeline entries parsed.</p>`;

  const gapsHtml = chrono.gaps_detected.length
    ? `<div style="margin-top:10px;padding:10px;background:#fffbeb;border-radius:8px;font-size:12.5px;color:#92400e;"><strong>Timeline Gaps:</strong> ${escapeHtml(chrono.gaps_detected.join(" | "))}</div>`
    : "";

  const spellHtml = writing.spelling_issues.length
    ? writing.spelling_issues.map((s) => `<div style="font-size:13px;margin-bottom:4px;">• <strong>${escapeHtml(s.word)}</strong> → <span style="color:#059669;">${escapeHtml(s.suggestion)}</span> (${escapeHtml(s.location)})</div>`).join("")
    : `<p style="color:#059669;font-size:13px;">No spelling errors detected.</p>`;

  const gramHtml = writing.grammar_issues.length
    ? writing.grammar_issues.map((g) => `<div style="font-size:13px;margin-bottom:4px;">• <strong>${escapeHtml(g.issue_type)}:</strong> ${escapeHtml(g.explanation)} (${escapeHtml(g.location)})</div>`).join("")
    : `<p style="color:#059669;font-size:13px;">No grammar/style issues detected.</p>`;

  el.innerHTML = `
    <div class="kw-grid">
      <div class="kw-box">
        <h3>Parsed Timeline (${chrono.is_reverse_chronological === true ? "✓ Reverse Chronological" : chrono.is_reverse_chronological === false ? "✕ Out of Order" : "Unverified"})</h3>
        ${timelineHtml}
        ${gapsHtml}
      </div>
      <div class="kw-box">
        <h3>Spelling &amp; Grammar Audit</h3>
        <h4 style="margin:6px 0;font-size:12.5px;color:#64748b;">Spelling</h4>
        ${spellHtml}
        <h4 style="margin:12px 0 6px;font-size:12.5px;color:#64748b;">Grammar &amp; Style</h4>
        ${gramHtml}
      </div>
    </div>
  `;
}

// Tab switching
document.querySelector(".tabs-bar").addEventListener("click", (e) => {
  const btn = e.target.closest(".tab-btn");
  if (!btn) return;
  document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
  document.querySelectorAll(".tab-pane").forEach((p) => p.classList.remove("active"));
  btn.classList.add("active");
  document.getElementById(btn.dataset.tab).classList.add("active");
});
