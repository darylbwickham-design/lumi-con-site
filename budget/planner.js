"use strict";

const $ = id => document.getElementById(id);
const formatMoney = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });
const money = cents => formatMoney.format(cents / 100);
const source = "https://www.bls.gov/regions/midwest/data/consumerexpenditures_selectedareas_table.htm";
const groups = {
  Home: "#326c59", Transport: "#cd864e", Food: "#9aba82", Health: "#668ba2",
  Lifestyle: "#9c77a3", Other: "#9a8b73", Savings: "#5d739a", Debt: "#a65f63"
};
const periods = {
  monthly: ["Monthly", 12], weekly: ["Weekly", 52], biweekly: ["Every two weeks", 26],
  semimonthly: ["Twice a month", 24], quarterly: ["Quarterly", 4], annually: ["Yearly", 1]
};
// Annual Detroit means from the BLS 2023–24 Consumer Expenditure Surveys.
// Keep non-overlapping categories. Payroll-funded pensions and insurance are excluded.
const annual = [
  ["Housing & household costs", "Home", 22649 - 4560], ["Utilities & fuels", "Home", 4560],
  ["Transportation", "Transport", 12503], ["Groceries", "Food", 5815],
  ["Dining out", "Food", 3250], ["Healthcare", "Health", 5542],
  ["Entertainment & reading", "Lifestyle", 3311 + 45], ["Clothing & personal care", "Lifestyle", 1801 + 969],
  ["Education", "Other", 1375], ["Gifts & contributions", "Other", 1612],
  ["Alcohol & tobacco", "Other", 666 + 597], ["Miscellaneous", "Other", 1262]
];
const prefix = "lumicon.budget.v1.";
const now = new Date();
let month = now.getFullYear() + "-" + String(now.getMonth() + 1).padStart(2, "0");
let section = "expenses";
let editId = null;
const memory = new Map();
let savingAvailable = true;
let plan;
const monthly = entry => Math.round(entry.cents * periods[entry.frequency][1] / 12);
const total = entries => entries.reduce((sum, item) => sum + monthly(item), 0);
const periodName = () => new Intl.DateTimeFormat("en-US", { month: "long", year: "numeric" }).format(new Date(month + "-15T12:00:00"));
function starter() {
  return { incomes: [], expenses: annual.map(([name, group, amount], i) => ({
    id: "starter-" + i, name, group, cents: Math.round(amount * 100 / 12), frequency: "monthly"
  })) };
}
function loadPlan(key = month) {
  let data;
  try { data = localStorage.getItem(prefix + key); } catch { savingAvailable = false; }
  if (memory.has(key) && (!savingAvailable || !data)) return memory.get(key);
  if (!data) return starter();
  try {
    const saved = JSON.parse(data);
    for (const key of ["incomes", "expenses"]) {
      if (!Array.isArray(saved[key]) || !saved[key].every(e => e && typeof e.id === "string" && typeof e.name === "string" &&
        Number.isSafeInteger(e.cents) && e.cents >= 0 && Object.hasOwn(periods,e.frequency) &&
        (key === "incomes" || Object.hasOwn(groups,e.group)))) throw Error("Invalid budget");
    }
    return saved;
  } catch {
    notice("A saved budget could not be read. Changes will stay in this tab. Download a PDF to keep a copy.");
    savingAvailable = false;
    return memory.get(key) || starter();
  }
}
function notice(message) { $("notice").textContent = message; $("notice").hidden = !message; }
function previousMonth() {
  const date = new Date(month + "-15T12:00:00");
  date.setMonth(date.getMonth() - 1);
  return date.getFullYear() + "-" + String(date.getMonth()+1).padStart(2,"0");
}
function hasSaved(key) {
  if (memory.has(key)) return true;
  try { return localStorage.getItem(prefix + key) !== null; } catch { return false; }
}
function persist() {
  memory.set(month, plan);
  if (savingAvailable) {
    try { localStorage.setItem(prefix + month, JSON.stringify(plan)); } catch { savingAvailable = false; }
  }
  render();
}
function node(tag, text, cls) {
  const el = document.createElement(tag);
  if (text !== undefined) el.textContent = text;
  if (cls) el.className = cls;
  return el;
}
function dot(color) {
  const marker = node("span", "", "dot");
  marker.style.setProperty("--swatch",color);
  return marker;
}
function renderBreakdown(spending) {
  const sums = {};
  for (const item of plan.expenses) sums[item.group] = (sums[item.group] || 0) + monthly(item);
  const ordered = Object.entries(sums).filter(([,value]) => value > 0).sort((a,b) => b[1] - a[1]);
  const parts = ordered.slice(0,4);
  if (ordered.length > 4) parts.push(["Remaining",ordered.slice(4).reduce((sum,part) => sum + part[1],0)]);
  let offset = 0;
  const gradient = [], list = $("legend");
  list.replaceChildren();
  for (const [name,value] of parts) {
    const percent = value / spending * 100;
    const color = groups[name] || "#bec7c0";
    gradient.push(color + " " + offset + "% " + (offset + percent) + "%");
    offset += percent;
    const li = node("li");
    li.append(dot(color), node("span",name), node("b",Math.round(percent) + "%"));
    list.append(li);
  }
  if (!parts.length) list.append(node("li","No spending planned."));
  document.querySelector(".ring").style.background = parts.length ? "conic-gradient(" + gradient.join(",") + ")" : "var(--line)";
}
function render() {
  const previous = previousMonth();
  $("carry").hidden = hasSaved(month) || !hasSaved(previous);
  $("copy-month").textContent = "Copy " + new Intl.DateTimeFormat("en-US",{month:"long"}).format(new Date(previous + "-15T12:00:00")) + " entries";
  const income = total(plan.incomes), spending = total(plan.expenses), balance = income - spending;
  const hasIncome = plan.incomes.length > 0;
  document.querySelector(".period").textContent = periodName();
  $("balance-label").textContent = hasIncome && balance < 0 ? "Monthly shortfall" : "Left after expenses";
  $("balance").textContent = hasIncome ? money(Math.abs(balance)) : "—";
  $("balance-note").replaceChildren();
  if (!hasIncome) {
    const addIncome = node("button","Add take-home income");
    addIncome.onclick = () => { section = "incomes"; render(); openEditor(); };
    $("balance-note").append(addIncome, " to see your balance.");
  } else {
    $("balance-note").textContent = balance < 0 ? "Expenses exceed your take-home income." :
      balance === 0 ? "Every dollar of income is allocated." : "Available after your planned spending.";
  }
  $("income-total").textContent = money(income);
  $("expense-total").textContent = money(spending);
  renderBreakdown(spending);
  const expenses = section === "expenses";
  $("expenses").setAttribute("aria-pressed", String(expenses));
  $("incomes").setAttribute("aria-pressed", String(!expenses));
  $("add").textContent = expenses ? "+ Add expense" : "+ Add income";
  $("entries-note").textContent = expenses ? "Starting amounts use Detroit-area averages. Select an entry to adjust it." :
    "Enter take-home pay, benefits and other income after deductions.";
  const list = $("entries");
  list.replaceChildren();
  for (const item of plan[section]) {
    const entry = node("button",undefined,"row entry");
    const value = money(monthly(item));
    entry.setAttribute("aria-label","Edit " + item.name + ", " + value + " monthly");
    const label = node("span",item.name,"entry-text");
    label.append(node("small",(expenses ? item.group + " · " : "") + terms(item)));
    entry.append(dot(expenses ? groups[item.group] : "#326c59"),label,node("span",value,"value"),node("span","›","edit-mark"));
    entry.onclick = () => openEditor(item);
    const li = node("li"); li.append(entry); list.append(li);
  }
  if (!plan[section].length) list.append(node("li",expenses ? "No expenses entered." : "No income entered yet.","empty"));
  $("storage").textContent = savingAvailable ? "Budgets are saved in this browser." : "Storage unavailable. Download a PDF to keep a copy.";
  makePrintReport();
}
function terms(item) { return item.frequency === "monthly" ? "Monthly" : money(item.cents) + " · " + periods[item.frequency][0]; }
function openEditor(item) {
  editId = item?.id ?? null;
  const type = section === "expenses" ? "expense" : "income";
  $("edit-title").textContent = (item ? "Edit " : "Add ") + type;
  $("name").value = item?.name ?? "";
  $("group-label").hidden = section === "incomes";
  $("group").value = item?.group ?? "Other";
  $("amount").value = item ? (item.cents / 100).toFixed(2) : "";
  $("frequency").value = item?.frequency ?? "monthly";
  $("remove").hidden = !item;
  $("remove").textContent = "Delete";
  updateConversion();
  $("editor").showModal();
  $("name").focus();
}
function updateConversion() {
  const amount = $("amount").valueAsNumber;
  $("conversion").textContent = Number.isFinite(amount) && amount >= 0 ?
    money(monthly({cents: Math.round(amount * 100), frequency: $("frequency").value})) + " per month on average." : "";
}
function closeEditor() {
  $("editor").close();
  $("add").focus();
}
function updateEntry(remove) {
  const latest = loadPlan();
  const rows = latest[section];
  const index = rows.findIndex(e => e.id === editId);
  if (editId !== null && index < 0) {
    plan = latest; closeEditor(); render(); notice("That entry was removed in another tab."); return;
  }
  if (remove) rows.splice(index,1);
  else {
    const entry = { id: editId ?? Array.from(crypto.getRandomValues(new Uint32Array(4))).join("-"), name: $("name").value.trim(),
      group: section === "expenses" ? $("group").value : "Income",
      cents: Math.round($("amount").valueAsNumber * 100), frequency: $("frequency").value };
    if (index < 0) rows.push(entry); else rows[index] = entry;
  }
  plan = latest;
  closeEditor(); persist();
}
const reportNote = "Starting expenses use 2023–24 Detroit metro household averages (U.S. Bureau of Labor Statistics). Personal insurance and pension deductions are excluded from starting amounts.";
function reportSummary() {
  const income = total(plan.incomes), expenses = total(plan.expenses);
  return [["Take-home income",money(income)],["Monthly expenses",money(expenses)],
    ["Balance after expenses",plan.incomes.length ? money(income - expenses) : "Income needed"]];
}
function reportSections() {
  return [["Income",plan.incomes],["Expenses",plan.expenses]].map(([title,items]) => ({
    title, rows: items.map(e => [e.name,terms(e),money(monthly(e))])
  }));
}
function makePrintReport() {
  const report = $("print-report");
  report.replaceChildren(node("p","LumiCon · Household budget"),node("h1",periodName()));
  for (const [key,value] of reportSummary()) report.append(node("p",key + "  " + value));
  for (const {title,rows} of reportSections()) {
    report.append(node("h2",title));
    if (!rows.length) { report.append(node("p","No entries.")); continue; }
    const table = node("table"), head = table.createTHead().insertRow(), body = table.createTBody();
    for (const label of ["Entry","Frequency","Monthly"]) head.append(node("th",label));
    for (const row of rows) { const tr = body.insertRow(); for (const cell of row) tr.insertCell().textContent = cell; }
    report.append(table);
  }
  report.append(node("p",reportNote,"footnote"));
}
function loadScript(path) {
  return new Promise((resolve,reject) => {
    const script = document.createElement("script");
    script.src = path; script.onload = resolve; script.onerror = reject;
    document.head.append(script);
  });
}
let pdfReady;
async function downloadPdf() {
  $("pdf").disabled = true; $("pdf").textContent = "Preparing…";
  try {
    pdfReady ??= loadScript("./vendor/pdfmake.min.js").then(() => loadScript("./vendor/vfs_fonts.js"));
    await pdfReady;
    const content = [
      {text:"LumiCon   /   Household budget",color:"#326c59",fontSize:12},
      {text:periodName(),fontSize:26,bold:true,margin:[0,4,0,12]},
      ...reportSummary().map(([key,value]) => ({columns:[key,{text:value,alignment:"right",bold:true}],margin:[0,2]}))
    ];
    for (const {title,rows} of reportSections()) {
      content.push({text:title,fontSize:15,bold:true,margin:[0,14,0,4]});
      if (!rows.length) { content.push({text:"No entries.",color:"#52655d"}); continue; }
      const tableRows = [["Entry","Frequency","Monthly"].map((text,i) => ({text,bold:true,alignment:i === 2 ? "right" : "left",fillColor:"#e8f0e8"})),
        ...rows.map(([name,freq,value]) => [name,freq,{text:value,alignment:"right"}])];
      content.push({table:{headerRows:1,dontBreakRows:true,widths:["*","auto","auto"],body:tableRows},layout:"lightHorizontalLines"});
    }
    content.push({text:reportNote,link:source,color:"#37584a",fontSize:9,margin:[0,12,0,0]});
    const doc = {pageSize:"LETTER",pageMargins:[34,30,34,34],defaultStyle:{fontSize:11,color:"#18332a"},
      info:{title:"Monthly budget · " + periodName()},content,
      footer:(page,pages) => ({text:page + " / " + pages,alignment:"right",fontSize:9,margin:[0,8,34,0]})};
    const pdf = window.pdfMake.createPdf(doc);
    const blob = await new Promise(resolve => pdf.getBlob(resolve));
    const url = URL.createObjectURL(blob), link = node("a");
    link.href = url; link.download = "LumiCon-budget-" + month + ".pdf";
    document.body.append(link); link.click(); link.remove();
    setTimeout(() => URL.revokeObjectURL(url),60000);
  } catch {
    pdfReady = undefined; notice("PDF download could not finish. Use Print and choose Save as PDF.");
  } finally { $("pdf").disabled = false; $("pdf").textContent = "Download PDF"; }
}
for (const group of Object.keys(groups)) $("group").add(new Option(group,group));
for (const [key,[name]] of Object.entries(periods)) $("frequency").add(new Option(name,key));
$("month").value = month;
$("copy-month").onclick = () => {
  if (hasSaved(month)) { plan = loadPlan(); render(); return; }
  const previous = loadPlan(previousMonth());
  plan = { incomes: previous.incomes.map(e => ({...e})), expenses: previous.expenses.map(e => ({...e})) };
  persist();
};
$("month").onchange = () => {
  if (!/^\d{4}-\d{2}$/.test($("month").value)) { $("month").value = month; return; }
  month = $("month").value; plan = loadPlan(); render();
};
for (const id of ["incomes","expenses"]) $(id).onclick = () => { section = id; render(); };
$("add").onclick = () => openEditor();
$("form").onsubmit = event => {
  event.preventDefault();
  if (!$("name").value.trim()) { $("name").setCustomValidity("Enter a name."); $("name").reportValidity(); return; }
  updateEntry(false);
};
$("name").oninput = () => $("name").setCustomValidity("");
$("editor").addEventListener("close", () => $("name").setCustomValidity(""));
$("amount").oninput = updateConversion; $("frequency").onchange = updateConversion;
$("remove").onclick = () => {
  if ($("remove").textContent === "Confirm delete") updateEntry(true);
  else $("remove").textContent = "Confirm delete";
};
$("cancel").onclick = closeEditor;
$("print").onclick = () => window.print();
$("pdf").onclick = downloadPdf;
window.addEventListener("storage", event => { if (event.key === prefix + month && !$("editor").open) { plan = loadPlan(); render(); } });
plan = loadPlan();
render();
