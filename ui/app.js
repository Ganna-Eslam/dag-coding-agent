"use strict";
const TEXT = {
  en: {
    other: "العربية", runs: "Runs", newRun: "New run", startTitle: "What should the agent build?",
    requestLabel: "Your request", requestHint: "A command-line expense tracker with CSV export and tests",
    existing: "Change an existing project", folderLabel: "Project folder on this computer",
    folderNote: "The agent works on a copy. Your folder stays as it is.",
    makePlan: "Make a plan", demo: "Try the demo", demoNote: "The demo needs no API key: its model answers are scripted.",
    pause: "Pause", pausing: "Pausing…", continue: "Continue", planTitle: "The plan is ready",
    questionsTitle: "Questions for you", assumptions: n => `Decisions the planner made (${n})`,
    approve: "Start coding", cancel: "Cancel the run", reviseLabel: "Or say what to change in the plan", revise: "Change the plan",
    changeLabel: "Change something in this project", planChange: "Plan the change", folder: "Files are in",
    activity: "Activity", files: "Files", noFiles: "Files appear here when a worker writes them.", close: "Close",
    phases: ["Plan", "Check the plan", "Your approval", "Build", "Verify"],
    status: { running: "Working", approval: "Waiting for your approval", success: "Finished", failed: "Not finished", paused: "Paused", error: "Could not start" },
    resultTitle: { success: "The project is ready", failed: "The agent stopped before finishing", paused: "Paused, your progress is saved", error: "The run could not start" },
    lamps: { idle: "Waiting", running: "Working", done: "Done", failed: "Failed" },
    emptyMap: "The planner is drawing the task map.", attempt: n => `attempt ${n}`, reviewed: "Checked by a critic",
    detail: { task: "Task", files: "Owns", model: "Model", source: "Spec", tools: "Tools", system: "System prompt", prompt: "Instructions" },
    ev: {
      request: () => "Request received", continued: () => "Run continued", change: () => "Change requested",
      plan: e => `Plan with ${e.tasks.length} tasks`, plan_rejected: e => `Plan rejected: ${e.error}`,
      plan_critic: e => e.verdict === "OK" ? "Critic accepted the plan" : `Critic on the plan: ${e.verdict}`,
      approved: () => "You approved the plan", user_change: e => `You asked for: ${e.text}`,
      task_start: e => `${e.task} started, attempt ${e.attempt}`, tool: e => `${[e.task, e.tool, e.path].filter(Boolean).join(" ")}: ${e.result}`,
      task_rejected: e => `${e.task} rejected: ${e.error}`, code_critic: e => e.verdict === "OK" ? `Critic accepted ${e.task}` : `Critic on ${e.task}: ${e.verdict}`,
      task_done: e => `${e.task} done`, task_failed: e => `${e.task} failed`, repair: () => "Planner is repairing the plan",
      model_switch: e => `${e.model} did not answer (${e.code}), trying the next model`, waiting: e => `All models are busy, waiting ${e.seconds} s`,
      verify: e => e.ok ? "Final check passed" : `Final check failed: ${e.message}`, finished: e => TEXT.en.status[e.status], paused: () => "Paused",
    },
  },
  ar: {
    other: "English", runs: "التشغيلات", newRun: "تشغيلة جديدة", startTitle: "الـ agent يبني إيه؟",
    requestLabel: "طلبك", requestHint: "موقع كورسات بالعربي فيه تسجيل دخول واختبارات",
    existing: "تعديل مشروع موجود", folderLabel: "فولدر المشروع على الجهاز ده",
    folderNote: "الـ agent بيشتغل على نسخة، والفولدر الأصلي مش بيتغير.",
    makePlan: "اعمل الخطة", demo: "جرّب الـ demo", demoNote: "الـ demo مش محتاج API key، لأن ردود الموديل فيه مكتوبة مسبقًا.",
    pause: "إيقاف مؤقت", pausing: "بيقف…", continue: "كمّل", planTitle: "الخطة جاهزة",
    questionsTitle: "أسئلة ليك", assumptions: n => `قرارات أخدها الـ planner (${n})`,
    approve: "ابدأ الكود", cancel: "إلغاء التشغيلة", reviseLabel: "أو اكتب التعديل المطلوب في الخطة", revise: "عدّل الخطة",
    changeLabel: "عدّل حاجة في المشروع ده", planChange: "خطط للتعديل", folder: "الملفات في",
    activity: "النشاط", files: "الملفات", noFiles: "الملفات هتظهر هنا أول ما worker يكتبها.", close: "إغلاق",
    phases: ["التخطيط", "مراجعة الخطة", "موافقتك", "التنفيذ", "التحقق"],
    status: { running: "شغال", approval: "مستني موافقتك", success: "خلص", failed: "ماخلصش", paused: "متوقف مؤقتًا", error: "ماقدرش يبدأ" },
    resultTitle: { success: "المشروع جاهز", failed: "الـ agent وقف قبل ما يخلص", paused: "متوقف، والتقدم محفوظ", error: "التشغيلة ماقدرتش تبدأ" },
    lamps: { idle: "مستني", running: "شغال", done: "خلص", failed: "فشل" },
    emptyMap: "الـ planner بيرسم خريطة المهام.", attempt: n => `محاولة ${n}`, reviewed: "critic بيراجعها",
    detail: { task: "المهمة", files: "ملفاتها", model: "الموديل", source: "الـ spec", tools: "الأدوات", system: "System prompt", prompt: "التعليمات" },
    ev: {
      request: () => "الطلب وصل", continued: () => "التشغيلة كملت", change: () => "تعديل مطلوب",
      plan: e => `خطة فيها ${e.tasks.length} مهام`, plan_rejected: e => `الخطة اترفضت: ${e.error}`,
      plan_critic: e => e.verdict === "OK" ? "الـ critic وافق على الخطة" : `ملاحظة الـ critic على الخطة: ${e.verdict}`,
      approved: () => "وافقت على الخطة", user_change: e => `طلبت: ${e.text}`,
      task_start: e => `${e.task} بدأت، محاولة ${e.attempt}`, tool: e => `${[e.task, e.tool, e.path].filter(Boolean).join(" ")}: ${e.result}`,
      task_rejected: e => `${e.task} اترفضت: ${e.error}`, code_critic: e => e.verdict === "OK" ? `الـ critic وافق على ${e.task}` : `ملاحظة الـ critic على ${e.task}: ${e.verdict}`,
      task_done: e => `${e.task} خلصت`, task_failed: e => `${e.task} فشلت`, repair: () => "الـ planner بيصلّح الخطة",
      model_switch: e => `${e.model} ماردش (${e.code})، بنجرّب اللي بعده`, waiting: e => `كل الموديلات مزحومة، انتظار ${e.seconds} ثانية`,
      verify: e => e.ok ? "التحقق النهائي نجح" : `التحقق النهائي فشل: ${e.message}`, finished: e => TEXT.ar.status[e.status], paused: () => "وقف مؤقتًا",
    },
  },
};
const $ = id => document.getElementById(id);
const el = (tag, text = "", cls = "") => { const n = document.createElement(tag); n.textContent = text; if (cls) n.className = cls; return n; };
const svg = (tag, attrs = {}, text = "") => {
  const n = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
  n.textContent = text;
  return n;
};
let lang = "en";
try { lang = localStorage.getItem("lang") || (navigator.language.startsWith("ar") ? "ar" : "en"); } catch {}
let t = TEXT[lang], run = null, selected = null, timer = 0, pausing = false, drawn = "";

async function api(path, data) {
  const options = data === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json", "X-Agent-UI": "1" }, body: JSON.stringify(data) };
  const response = await fetch(path, options);
  const json = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(json.error || `Error ${response.status}`);
  return json;
}
function toast(message) {
  $("toast").textContent = message;
  $("toast").hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => { $("toast").hidden = true; }, 7000);
}
const attempt = action => async event => { event?.preventDefault(); try { await action(event); } catch (e) { toast(e.message); } };

/* What the events say about each task */
function tasksFrom(events) {
  let tasks = new Map();
  for (const e of events) {
    if (e.event === "plan") {
      const next = new Map([...tasks].filter(([, x]) => x.state === "done"));
      for (const x of e.tasks) next.set(x.id, { ...x, state: "idle", attempt: 0 });
      tasks = next;
    }
    const x = tasks.get(e.task);
    if (!x) continue;
    if (e.event === "task_start") Object.assign(x, { state: "running", attempt: e.attempt });
    if (e.event === "task_done") x.state = "done";
    if (e.event === "task_failed") x.state = "failed";
  }
  return tasks;
}
function phaseFrom(events, status) {
  if (status === "success") return 5;
  let phase = 0;
  for (const e of events) {
    if (["request", "change", "user_change"].includes(e.event)) phase = 0;
    if (e.event === "plan" && phase < 3) phase = 1;
    if (["approved", "task_start", "repair"].includes(e.event)) phase = 3;
    if (e.event === "verify") phase = 4;
  }
  if (status === "approval") return 2;
  if (phase === 3 && status === "running") {
    const tasks = [...tasksFrom(events).values()];
    if (tasks.length && tasks.every(x => x.state === "done")) return 4;
  }
  return phase;
}

/* The map: a column for each wave of tasks, tracks for the dependencies */
function drawMap(tasks) {
  const key = JSON.stringify([lang, selected, [...tasks.values()].map(x => [x.id, x.state, x.attempt])]);
  if (key === drawn) return;
  drawn = key;
  const map = $("map"), focused = document.activeElement?.dataset?.task;
  if (!tasks.size) { map.replaceChildren(el("p", run.status === "running" ? t.emptyMap : "")); return; }
  const depth = {}, level = id => depth[id] ??= Math.max(-1, ...tasks.get(id).deps.filter(d => tasks.has(d)).map(level)) + 1;
  const columns = [];
  for (const id of tasks.keys()) (columns[level(id)] ??= []).push(id);
  const W = 232, H = 88, GX = 76, GY = 26, P = 14, rows = Math.max(...columns.map(c => c.length));
  const width = columns.length * (W + GX) - GX + 2 * P, height = rows * (H + GY) - GY + 2 * P, rtl = lang === "ar";
  const at = {};
  columns.forEach((ids, c) => ids.forEach((id, r) => {
    const x = P + c * (W + GX);
    at[id] = { x: rtl ? width - x - W : x, y: P + (height - 2 * P - ids.length * (H + GY) + GY) / 2 + r * (H + GY) };
  }));
  const root = svg("svg", { width, height, viewBox: `0 0 ${width} ${height}`, role: "group" });
  for (const [id, x] of tasks) for (const d of x.deps) {
    if (!at[d]) continue;
    const s = rtl ? -1 : 1, x1 = at[d].x + (rtl ? 0 : W), y1 = at[d].y + H / 2, x2 = at[id].x + (rtl ? W : 0), y2 = at[id].y + H / 2;
    const bend = Math.min(20, Math.abs(y2 - y1) / 2), m = x2 - s * GX / 2;
    root.append(svg("path", { class: `track ${tasks.get(d).state === "done" ? "clear" : ""}`, d: `M${x1} ${y1}H${m - s * bend}L${m + s * bend} ${y2}H${x2}` }));
  }
  const cut = (s, n) => s.length > n ? s.slice(0, n - 1) + "…" : s;
  for (const [id, x] of tasks) {
    const g = svg("g", { class: `station ${x.state} ${selected === id ? "selected" : ""}`, transform: `translate(${at[id].x} ${at[id].y})`,
      tabindex: 0, role: "button", "aria-label": `${id} ${x.title}. ${t.lamps[x.state]}` });
    g.dataset.task = id;
    const start = rtl ? W - 48 : 48, common = { x: start, direction: rtl ? "rtl" : "ltr" };
    g.append(svg("title", {}, x.title), svg("rect", { width: W, height: H }), svg("circle", { class: "lamp", cx: rtl ? W - 25 : 25, cy: 28, r: 11 }),
      svg("text", { ...common, y: 34, class: "id" }, id), svg("text", { ...common, y: 56, class: "name" }, cut(x.title, 23)),
      svg("text", { ...common, y: 75 }, t.lamps[x.state] + (x.attempt > 1 && x.state !== "done" ? (rtl ? "، " : ", ") + t.attempt(x.attempt) : "")));
    const pick = () => { selected = selected === id ? null : id; render(); };
    g.addEventListener("click", pick);
    g.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(); } });
    root.append(g);
  }
  const scroll = map.scrollLeft;
  map.replaceChildren(root);
  map.scrollLeft = scroll;
  if (focused) map.querySelector(`[data-task="${CSS.escape(focused)}"]`)?.focus();
}

function drawDetail(x) {
  $("detail").hidden = !x;
  if (!x) return;
  const s = x.subagent, d = t.detail, dl = el("dl");
  for (const [name, value, cls] of [[d.files, x.files.join(", ")], [d.source, s.source], [d.model, s.model], [d.tools, s.tools.join(", ")], [d.prompt, x.prompt, "long"], [d.system, s.system_prompt, "long"]]) {
    const dd = el("dd", value || "–", cls);
    dd.dir = "auto";
    dl.append(el("dt", name), dd);
  }
  const title = el("h3", `${x.id}: ${x.title}`);
  title.dir = "auto";
  $("detail").replaceChildren(title, el("p", s.name + (x.review ? `. ${t.reviewed}` : ""), "note"), dl);
}

function drawLog(events) {
  const log = $("log"), mark = `${lang}${run.id}`;
  if (log.dataset.mark !== mark) { log.replaceChildren(); log.dataset.mark = mark; log.dataset.count = 0; }
  const bottom = log.scrollHeight - log.scrollTop - log.clientHeight < 40;
  for (const e of events.slice(+log.dataset.count)) {
    const li = el("li"), minutes = Math.floor(e.t / 60), words = el("span", (t.ev[e.event]?.(e) ?? e.event).split("\n")[0].slice(0, 300));
    if (e.event === "tool") words.dir = "ltr";
    if (["task_done", "approved"].includes(e.event) || e.ok === true || e.verdict === "OK") words.className = "good";
    if (["task_rejected", "task_failed", "plan_rejected"].includes(e.event) || e.ok === false || /^(ERROR|FAILED)/.test(e.result ?? "")) words.className = "bad";
    li.append(el("time", `${minutes}:${String(Math.floor(e.t % 60)).padStart(2, "0")}`), words);
    log.append(li);
  }
  log.dataset.count = events.length;
  if (bottom) log.scrollTop = log.scrollHeight;
}

function render() {
  if (!run) return;
  const { events, status } = run, tasks = tasksFrom(events), live = status === "running" || status === "approval";
  const request = events.find(e => e.event === "request");
  $("status").textContent = t.status[status];
  $("status").className = status;
  $("title").textContent = request?.text ?? "";
  $("pause").hidden = !live;
  $("pause").disabled = pausing;
  $("pause").textContent = pausing ? t.pausing : t.pause;
  $("continue").hidden = status !== "paused";
  const phase = phaseFrom(events, status);
  $("phases").replaceChildren(...t.phases.map((name, i) => el("li", name, i < phase ? "past" : i === phase && live ? "now" : "")));
  drawMap(tasks);
  drawDetail(tasks.get(selected));
  drawLog(events);

  $("plan").hidden = status !== "approval";
  if (run.plan && $("plan").dataset.key !== lang + events.length) {
    $("plan").dataset.key = lang + events.length;
    $("summary").textContent = run.plan.summary;
    $("open-issue").textContent = run.plan.open_issue || "";
    const list = items => items.map(x => { const li = el("li", x); li.dir = "auto"; return li; });
    const questions = el("ul");
    questions.append(...list(run.plan.questions));
    $("questions").replaceChildren(...(run.plan.questions.length ? [el("strong", t.questionsTitle), questions] : []));
    $("assumptions").hidden = !run.plan.assumptions.length;
    $("assumptions").querySelector("summary").textContent = t.assumptions(run.plan.assumptions.length);
    $("assumptions").querySelector("ul").replaceChildren(...list(run.plan.assumptions));
  }
  $("result").hidden = live;
  $("result").className = `plan ${status}`;
  $("result-title").textContent = t.resultTitle[status] ?? "";
  $("message").textContent = run.error || events.findLast(e => e.event === "finished" || e.event === "verify")?.message || "";
  $("folder").textContent = run.folder ?? "";
  $("folder").parentElement.hidden = !run.files.length;
  $("change").hidden = !tasks.size;

  $("no-files").hidden = run.files.length > 0;
  const names = run.files.join("\n");
  if ($("files").dataset.names !== names) {
    $("files").dataset.names = names;
    $("files").replaceChildren(...run.files.map(name => {
      const li = el("li"), b = el("button", name);
      b.onclick = attempt(async () => {
        const { text } = await api(`/api/runs/${run.id}/file?path=${encodeURIComponent(name)}`);
        $("viewer-name").textContent = name;
        $("viewer-text").textContent = text ?? "(binary file)";
        $("viewer").showModal();
      });
      li.append(b);
      return li;
    }));
  }
}

async function poll() {
  clearTimeout(timer);
  const current = run;
  if (!current) return;
  try {
    const next = await api(`/api/runs/${current.id}?after=${current.events.length}`);
    if (run !== current) return;
    const changed = current.status !== next.status, ended = changed && !["running", "approval"].includes(next.status);
    Object.assign(current, next, { events: current.events.concat(next.events) });
    if (ended) pausing = false;
    if (changed) loadRuns();
    render();
  } catch (e) { toast(e.message); }
  if (run === current && ["running", "approval", ""].includes(current.status)) timer = setTimeout(poll, 700);
}
function open(id) {
  run = id ? { id, status: "", events: [], files: [], plan: null } : null;
  selected = null; pausing = false; drawn = "";
  $("plan").dataset.key = "";
  $("start").hidden = !!id;
  $("run").hidden = !id;
  if (location.hash.slice(1) !== (id || "")) history.replaceState(null, "", id ? `#${id}` : location.pathname);
  $("runs").value = id || "";
  if (id) poll(); else $("request").focus();
}
async function loadRuns() {
  const data = await api("/api/runs");
  const options = [new Option(t.newRun, "")];
  for (const r of data.runs) options.push(new Option(`${t.status[r.status]}: ${r.title || r.id}`, r.id));
  if (run && !data.runs.some(r => r.id === run.id)) options.push(new Option(run.id, run.id));
  $("runs").replaceChildren(...options);
  $("runs").value = run?.id || "";
  return data;
}
async function begin(path, data) {
  const { id } = await api(path, data);
  open(id);
  loadRuns();
}
function applyLanguage() {
  t = TEXT[lang];
  document.documentElement.lang = lang;
  document.documentElement.dir = lang === "ar" ? "rtl" : "ltr";
  document.querySelectorAll("[data-t]").forEach(n => { n.textContent = t[n.dataset.t]; });
  document.querySelectorAll("[data-p]").forEach(n => { n.placeholder = t[n.dataset.p]; });
  $("lang").textContent = t.other;
  $("lang").lang = lang === "ar" ? "en" : "ar";
  const colors = { idle: "#cfd8de", running: "#e6a700", done: "#17866a", failed: "#c02f43" };
  $("legend").replaceChildren(...Object.entries(t.lamps).map(([k, v]) => { const li = el("li", v), i = el("i"); i.style.background = colors[k]; li.prepend(i); return li; }));
  render();
}

$("lang").onclick = () => { lang = lang === "ar" ? "en" : "ar"; try { localStorage.setItem("lang", lang); } catch {} applyLanguage(); loadRuns().catch(() => {}); };
$("home").onclick = () => open("");
$("runs").onchange = e => open(e.target.value);
$("start-form").onsubmit = attempt(() => begin("/api/start", { request: $("request").value, project: $("project").value }));
$("demo").onclick = attempt(() => begin("/api/start", { demo: true }));
$("continue").onclick = attempt(() => begin(`/api/runs/${run.id}/continue`, {}));
$("pause").onclick = attempt(async () => { pausing = true; render(); await api("/api/stop", {}); });
const answer = async value => { await api("/api/answer", { answer: value }); $("revise-text").value = ""; run.status = "running"; render(); poll(); };
$("approve").onclick = attempt(() => answer(true));
$("cancel").onclick = attempt(() => answer(false));
$("revise").onsubmit = attempt(() => answer($("revise-text").value));
$("change").onsubmit = attempt(async () => { await begin(`/api/runs/${run.id}/change`, { text: $("change-text").value }); $("change-text").value = ""; });
$("viewer-close").onclick = () => $("viewer").close();

applyLanguage();
attempt(async () => { const { active } = await loadRuns(); open(location.hash.slice(1) || active); })();
