"use strict";
const $ = id => document.getElementById(id);
const node = (tag, text, cls) => {
  const el = document.createElement(tag);
  if (text !== undefined) el.textContent = text;
  if (cls) el.className = cls;
  return el;
};
const live = document.body.dataset.live === "true";
const maxSources = Number(document.body.dataset.max);
const state = {events: [], busy: false, sequence: 1};
function syncInputs() {
  $("addSource").disabled = state.busy || !live || $("sources").children.length >= maxSources;
  for (const input of $("sources").querySelectorAll("input,button")) input.disabled = state.busy || !live;
  $("generate").disabled = state.busy || !live;
  $("demo").disabled = state.busy;
  $("importFile").disabled = state.busy;
  $("enrich").disabled = state.busy || !live;
}
$("addSource").addEventListener("click", () => {
  if ($("sources").children.length >= maxSources) return;
  const row = node("div", undefined, "source-row");
  const id = "url" + (++state.sequence);
  const label = node("label", "Event source " + state.sequence, "sr-only"); label.htmlFor = id;
  const input = node("input"); input.id = id; input.type = "url"; input.placeholder = "https://www.example.com/events";
  const remove = node("button", "×", "remove"); remove.type = "button"; remove.setAttribute("aria-label", "Remove source");
  remove.onclick = () => { row.remove(); syncInputs(); };
  row.append(label, input, remove); $("sources").append(row); input.focus(); syncInputs();
});
function warning(message) { $("warnings").append(node("p", message)); }
function safeURL(value) {
  try { const url = new URL(value); return ["https:", "http:"].includes(url.protocol) && !url.username && !url.password ? url.href : null; }
  catch { return null; }
}
function heading(e) {
  const location = e.display_location ? " @ " + e.display_location : "";
  const time = e.display_time ? (location ? ", " : " ") + (e.end_time ? "from " : "at ") + e.display_time : "";
  return (e.generated_title || e.title || "Untitled event") + location + time;
}
function highlightReviewWords(element, text, issues) {
  const phrases = issues
      .filter(issue =>
          issue.startsWith("Verify ") && issue.includes(": ")
      )
      .map(issue => issue.split(": ").slice(1).join(": "))
      .filter(Boolean)
      .sort((a, b) => b.length - a.length);

  if (!phrases.length) {
      element.textContent = text;
      return;
  }

  const escaped = phrases.map(phrase =>
      phrase.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")
  );

  const pattern = new RegExp(
      `(?<![\\w-])(${escaped.join("|")})(?![\\w-])`,
      "gi"
  );

  const parts = text.split(pattern);

  parts.forEach((part, index) => {
      if (index % 2 === 1) {
          const highlight = node("mark", part, "review-word");
          highlight.title = "Double check this information";
          element.append(highlight);
      } else {
          element.append(document.createTextNode(part));
      }
  });
}
const reviewMessages = new WeakMap();
function render() {
  const list = $("eventList"); list.replaceChildren();
  $("count").textContent = state.events.length;
  $("flagged").textContent = state.events.filter(e => e.review.length).length;
  const events = $("onlyReview").checked ? state.events.filter(e => e.review.length) : state.events;
  let last = null;
  if (!events.length) list.append(node("p", "No events match this view.", "help"));
  for (const e of events) {
    if (last !== e.display_date) {
      list.append(node("h3", e.display_date, "date-heading")); last = e.display_date;
    }
    const card = node("article", undefined, "event-card" + (e.review.length ? " flagged" : ""));
    const top = node("div", undefined, "event-top");
    const title = node("h4", e.generated_title || e.title || "Untitled event");
    const edit = node("button", "Edit", "outline"); edit.type = "button"; edit.disabled = state.busy;
    top.append(title, edit);
    const meta = node("p", [e.display_location, e.display_time].filter(Boolean).join(" · "), "meta");
    const summary = node("p", undefined, "summary");

    highlightReviewWords(
        summary,
        e.summary || "No summary yet.",
        e.review
    );
    const editPanel = node("form", undefined, "edit-panel"); editPanel.hidden = true;
    const titleLabel = node("label", "Event title"), titleInput = node("input"); titleInput.value = title.textContent; titleInput.required = true; titleInput.maxLength = 500; titleLabel.append(titleInput);
    const summaryLabel = node("label", "Summary"), summaryInput = node("textarea"); summaryInput.value = e.summary || ""; summaryInput.maxLength = 5000; summaryLabel.append(summaryInput);
    const save = node("button", "Save edits", "outline"); save.type = "submit";
    const cancel = node("button", "Cancel", "outline"); cancel.type = "button";
    editPanel.append(titleLabel, summaryLabel, save, document.createTextNode(" "), cancel);
    edit.onclick = () => { editPanel.hidden = false; edit.hidden = true; titleInput.focus(); };
    cancel.onclick = () => { editPanel.hidden = true; edit.hidden = false; };
    editPanel.onsubmit = async (ev) => {
        ev.preventDefault();
    
        const updatedTitle = titleInput.value.trim() || e.title;
        const updatedSummary = summaryInput.value.trim();
    
        save.disabled = true;
    
        try {
            const response = await fetch("/api/validate", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json"
                },
                body: JSON.stringify({
                    summary: updatedSummary
                })
            });
    
            if (!response.ok) {
                throw new Error("Validation failed.");
            }
    
            const result = await response.json();
    
            // Save the updated content
            e.generated_title = updatedTitle;
            e.summary = updatedSummary || null;
    
            // Preserve existing extraction concerns
            const extractionIssues = e.review.filter(issue =>
                issue.startsWith("Check missing") ||
                issue === "Original description is missing." ||
                issue === "Check the time format."
            );
    
            const hadWarnings = e.review.length > 0;
            // Replace previous summary warnings
            e.review = [
                ...extractionIssues,
                ...result.review
            ];

            if (hadWarnings && e.review.length === 0) {
                reviewMessages.set(e, "Previous warnings resolved.");
            } else {
                reviewMessages.delete(e);
            }
    
            render();
    
        } catch (error) {
            alert("Unable to validate your changes. Please try again.");
        } finally {
            save.disabled = false;
        }
    };
    card.append(top, meta);

    if (Array.isArray(e.tags) && e.tags.length > 0) {
        const tags = node("div", undefined, "event-tags");

        e.tags.forEach(tag => {
            const badge = node("span", tag, "event-tag");
            badge.dataset.tag = tag;
            tags.append(badge);
        });

        card.append(tags);
    }

    card.append(summary, editPanel);
    if (reviewMessages.has(e)) {
        const message = node(
            "p", reviewMessages.get(e),
            "review-status"
        );
    
        message.setAttribute("role", "status");
        card.append(message);
    }
    if (e.review.length) {
        const issues = node("ul", undefined, "issues");
    
        e.review.forEach(issue => {
            issues.append(node("li", "⚠ " + issue));
        });
    
        card.append(issues);
    }
    const links = node("div", undefined, "event-links");
    const url = safeURL(e.event_url);
    if (url) { const link = node("a", "View original listing ↗"); link.href = url; link.target = "_blank"; link.rel = "noopener noreferrer"; links.append(link); }
    card.append(links);
    const detail = node("details");
    detail.append(node("summary", "Original event information"), node("p", e.title || "Title unavailable"));
    if (e.address) detail.append(node("p", e.address));
    detail.append(node("p", e.description || "No description extracted."));
    card.append(detail); list.append(card);
  }
}
function handle(message) {
  if (message.type === "progress") { $("statusText").textContent = message.message; }
  else if (message.type === "warning" || message.type === "error") { warning(message.message); }
  else if (message.type === "event") {
    state.events.push(message.event); $("results").hidden = false;
    $("progressBar").style.width = Math.max(12, 100 * message.index / message.total) + "%";
    render();
  } else if (message.type === "done") {
    $("coverage").textContent = message.coverage + "%";
    $("statusText").textContent = "Newsletter ready · " + message.count + " events";
    $("progressBar").style.width = "100%";
    if (message.demo) { $("resultNote").textContent = "Fictional example events for demonstration only."; $("resultNote").hidden = false; }
  }
}
async function generate(data) {
  if (state.busy) return;
  state.busy = true; state.events = []; syncInputs();
  $("status").hidden = false; $("progressBar").style.width = "12%"; $("statusText").textContent = "Preparing your newsletter…";
  $("warnings").replaceChildren(); $("results").hidden = true; $("resultNote").hidden = true; $("coverage").textContent = "…"; $("onlyReview").checked = false;
  try {
    const response = await fetch("/api/generate", {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(data)});
    if (!response.ok) {
      const result = await response.json().catch(()=>({}));
      throw new Error(result.error || "Request failed (" + response.status + ").");
    }
    const reader = response.body.getReader(), decoder = new TextDecoder();
    let pending = "";
    while (true) {
      const {value, done} = await reader.read();
      pending += decoder.decode(value, {stream: !done});
      const lines = pending.split("\n"); pending = lines.pop();
      for (const line of lines) if (line.trim()) handle(JSON.parse(line));
      if (done) break;
    }
    if (pending.trim()) handle(JSON.parse(pending));
    if (!state.events.length) $("statusText").textContent = "No newsletter generated.";
  } catch (error) { warning(error.message); $("statusText").textContent = "Could not complete the request."; }
  finally { state.busy = false; syncInputs(); render(); if (state.events.length) $("results").scrollIntoView({behavior:"smooth",block:"start"}); }
}
$("sourceForm").addEventListener("submit", e => {
  e.preventDefault();
  const urls = [...$("sources").querySelectorAll("input")].map(i=>i.value.trim()).filter(Boolean);
  if (!urls.length) { $("warnings").replaceChildren(); warning("Enter at least one event source URL."); return; }
  generate({mode:"live", urls, enrich:$("enrich").checked});
});
$("demo").onclick = () => generate({mode:"demo"});
$("importFile").addEventListener("change", async e => {
  const file = e.target.files[0]; if (!file) return;
  try { if (file.size > 2 * 1024 * 1024) throw new Error("Choose a JSON file smaller than 2 MB."); const events = JSON.parse(await file.text()); await generate({mode:"saved", events}); }
  catch(error) { $("warnings").replaceChildren(); warning("Could not import file: " + error.message); }
  finally { e.target.value = ""; }
});
$("onlyReview").onchange = render;
$("startOver").onclick = () => {
  if (state.busy) return;

  // Reset application state
  state.events = [];
  state.sequence = 1;

  // Reset form and remove additional URL fields
  $("sourceForm").reset();

  while ($("sources").children.length > 1) {
      $("sources").lastElementChild.remove();
  }

  // Clear generated results
  $("eventList").replaceChildren();
  $("results").hidden = true;

  // Reset metrics
  $("count").textContent = "0";
  $("coverage").textContent = "…";
  $("flagged").textContent = "0";

  // Reset progress and validation messages
  $("status").hidden = true;
  $("statusText").textContent = "";
  $("progressBar").style.width = "0%";
  $("warnings").replaceChildren();
  $("exportStatus").textContent = "";
  $("resultNote").hidden = true;
  $("onlyReview").checked = false;

  syncInputs();

  // Return to the submission form
  window.scrollTo({
      top: 0,
      behavior: "smooth"
  });
};
$("copy").onclick = async () => {
  let last = "", text = "";
  for (const e of state.events) {
    if (last !== e.display_date) { last = e.display_date; text += (text ? "\n\n" : "") + last + "\n" + "=".repeat(last.length) + "\n"; }
    text += "\n" + heading(e) + (e.summary ? "\n" + e.summary : "") + "\n";
  }
  try { await navigator.clipboard.writeText(text.trim()); $("exportStatus").textContent = "Newsletter copied."; }
  catch { $("exportStatus").textContent = "Clipboard unavailable. Use Export JSON instead."; }
};
$("export").onclick = () => {
  const data = new Blob([JSON.stringify(state.events, null, 2)], {type:"application/json"});
  const url = URL.createObjectURL(data), a = node("a"); a.href = url; a.download = "eventlens-newsletter.json"; a.click(); setTimeout(()=>URL.revokeObjectURL(url), 1000);
  $("exportStatus").textContent = "Newsletter JSON exported.";
};
syncInputs();
