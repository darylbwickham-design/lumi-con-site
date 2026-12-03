"use strict";

const $ = id => document.getElementById(id);
const formatMoney = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });
const money = cents => formatMoney.format(cents / 100);
const source = "https://www.bls.gov/regions/midwest/data/consumerexpenditures_selectedareas_table.htm";
const groups = {
  Home: "#326c59", Transport: "#cd864e", Food: "#9aba82", Health: "#668ba2",
  Lifestyle: "#9c77a3", Other: "#9a8b73", Savings: "#5d739a", Debt: "#a65f63",
  Utilities: "#468680", "Children & care": "#a0667d", Education: "#7176a0",
  Pets: "#aa8558", "Work & taxes": "#697d52"
};
const periods = {
  monthly: ["Monthly", 12], weekly: ["Weekly", 52], biweekly: ["Every two weeks", 26],
  semimonthly: ["Twice a month", 24], bimonthly: ["Every two months", 6], quarterly: ["Quarterly", 4],
  semiannually: ["Twice a year", 2], annually: ["Yearly", 1], once: ["This month only", 12]
};
const prefix = "lumicon.budget.v1.";
const now = new Date();
let month = now.getFullYear() + "-" + String(now.getMonth() + 1).padStart(2, "0");
let section = "expenses";
let editId = null;
const memory = new Map();
let savingAvailable = true;
let plan;
const expandedGroups = new Set(["Utilities"]);
let splitItem;
const monthly = entry => Math.round(entry.cents * periods[entry.frequency][1] / 12);
const total = entries => entries.reduce((sum, item) => sum + monthly(item), 0);
const periodName = () => new Intl.DateTimeFormat("en-US", { month: "long", year: "numeric" }).format(new Date(month + "-15T12:00:00"));
function starter() {
  return { incomes: [], expenses: [] };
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
function isBundle(item) {
  return item.id.startsWith("starter-") && Object.hasOwn(bundledEstimates,item.name);
}
function billGroup(item) {
  return isBundle(item) && !item.selectedGroup ? bundledEstimates[item.name] : item.group;
}
function entryRow(item) {
  const expense = section === "expenses";
  const entry = node("button",undefined,"row entry");
  entry.dataset.id = item.id;
  const value = money(monthly(item));
  entry.setAttribute("aria-label","Edit " + item.name + ", " + value + " monthly");
  const label = node("span",item.name,"entry-text");
  label.append(node("small",terms(item)));
  entry.append(dot(expense ? groups[billGroup(item)] : "#326c59"),label,node("span",value,"value"));
  entry.onclick = () => openEditor(item);
  const row = node("div",undefined,"bill-row");
  row.append(entry);
  if (expense && (isBundle(item) || item.name === "Combined utility bill")) {
    const split = node("button","Itemize","split-button");
    split.setAttribute("aria-label","Itemize " + item.name);
    split.onclick = () => openSplit(item);
    row.append(split);
  }
  return row;
}
function showBills() {
  const list = $("entries");
  const query = $("bill-search").value.trim().toLowerCase();
  let found = false;
  for (const [group,guide] of Object.entries(expenseCatalog)) {
    const saved = plan.expenses.filter(item => billGroup(item) === group);
    const names = new Set(saved.map(item => item.name.toLowerCase()));
    const groupMatch = group.toLowerCase().includes(query);
    const matches = name => groupMatch || name.toLowerCase().includes(query);
    const existing = saved.filter(item => matches(item.name));
    const suggested = guide.bills.filter(name => !names.has(name.toLowerCase()) && matches(name));
    if (!existing.length && !suggested.length) continue;
    found = true;
    const details = node("details",undefined,"bill-group");
    details.open = Boolean(query) || expandedGroups.has(group);
    details.ontoggle = () => {
      if (!query && details.isConnected) {
        if (details.open) expandedGroups.add(group); else expandedGroups.delete(group);
      }
    };
    const header = node("summary");
    header.append(node("strong",group),node("span",saved.length ? money(total(saved)) : "Add amounts","subtotal"));
    details.append(header,node("p",guide.hint,"entry-note"));
    for (const item of existing) details.append(entryRow(item));
    for (const name of suggested) {
      const button = node("button",undefined,"row suggestion");
      button.setAttribute("aria-label","Add " + name);
      button.append(node("span",name),node("span","+ Add","add-bill"));
      button.onclick = () => openEditor(undefined,{name,group});
      details.append(button);
    }
    list.append(details);
  }
  if (!found) list.append(node("p","No matching bills. Use Add custom expense to enter your own.","empty"));
}
function renderBreakdown(spending) {
  const sums = {};
  for (const item of plan.expenses) {
    const group = billGroup(item);
    sums[group] = (sums[group] || 0) + monthly(item);
  }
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
      !plan.expenses.length ? "Add your bills to see how much is available." :
      balance === 0 ? "Every dollar of income is allocated." : "Available after the expenses entered so far.";
  }
  $("income-total").textContent = money(income);
  $("expense-total").textContent = money(spending);
  renderBreakdown(spending);
  const expenses = section === "expenses";
  $("expenses").setAttribute("aria-pressed", String(expenses));
  $("incomes").setAttribute("aria-pressed", String(!expenses));
  $("add").textContent = expenses ? "Add custom expense" : "+ Add income";
  $("entries-note").textContent = expenses ? "Open a category and add the bills you pay. Choose the amount and how often you pay it." :
    "Enter take-home pay, benefits and other income after deductions.";
  $("search-label").hidden = !expenses;
  const list = $("entries");
  list.replaceChildren();
  if (expenses) showBills();
  else if (plan.incomes.length) list.append(...plan.incomes.map(entryRow));
  else list.append(node("p","No income entered yet.","empty"));
  $("storage").textContent = savingAvailable ? "Budgets are saved in this browser." : "Storage unavailable. Download a PDF to keep a copy.";
  makePrintReport();
}
function terms(item) { return item.frequency === "monthly" ? "Monthly" : money(item.cents) + " · " + periods[item.frequency][0]; }
function overlapNote() {
  const group = $("group").value;
  const existing = plan.expenses.filter(e => billGroup(e) === group && (isBundle(e) || e.name === "Combined utility bill"));
  const show = section === "expenses" && editId === null && existing.length > 0;
  $("overlap-note").hidden = !show;
  if (show) $("overlap-note").textContent = "Already budgeted here: " + existing.map(e => e.name + " (" + money(monthly(e)) + ")").join(", ") +
    ". If this bill is included, cancel and use Itemize on the existing amount. Saving here adds a separate expense.";
}
function openEditor(item,preset) {
  editId = item?.id ?? null;
  const type = section === "expenses" ? "expense" : "income";
  $("edit-title").textContent = (item ? "Edit " : "Add ") + type;
  $("name").value = item?.name ?? preset?.name ?? "";
  $("group-label").hidden = section === "incomes";
  $("group").value = item && section === "expenses" ? billGroup(item) : preset?.group ?? "Other";
  $("amount").value = item ? (item.cents / 100).toFixed(2) : "";
  $("frequency").value = item?.frequency ?? "monthly";
  $("remove").hidden = !item;
  $("remove").textContent = "Delete";
  overlapNote();
  updateConversion();
  $("editor").showModal();
  (preset ? $("amount") : $("name")).focus();
}
function updateConversion() {
  const amount = $("amount").valueAsNumber;
  const frequency = $("frequency").value;
  $("conversion").textContent = Number.isFinite(amount) && amount >= 0 ?
    money(monthly({cents: Math.round(amount * 100), frequency})) + (frequency === "once" ? " in this month only." : " per month on average.") : "";
}
function closeEditor() {
  $("editor").close();
}
function updateEntry(remove) {
  const latest = loadPlan();
  const rows = latest[section];
  const index = rows.findIndex(e => e.id === editId);
  let focusId;
  if (editId !== null && index < 0) {
    plan = latest; closeEditor(); render(); notice("That entry was removed in another tab."); return;
  }
  if (remove) rows.splice(index,1);
  else {
    const entry = { id: editId ?? Array.from(crypto.getRandomValues(new Uint32Array(4))).join("-"), name: $("name").value.trim(),
      group: section === "expenses" ? $("group").value : "Income",
      cents: Math.round($("amount").valueAsNumber * 100), frequency: $("frequency").value };
    if (index >= 0 && isBundle(rows[index])) entry.selectedGroup = true;
    if (index < 0) rows.push(entry); else rows[index] = entry;
    if (section === "expenses") expandedGroups.add(billGroup(entry));
    focusId = entry.id;
  }
  plan = latest;
  closeEditor(); persist();
  const target = [...$("entries").querySelectorAll("button.entry")].find(button => button.dataset.id === focusId);
  (target || $("add")).focus({preventScroll:true});
}
function splitTotal() {
  let amount = 0;
  for (const row of $("split-lines").children) {
    amount += monthly({cents:Math.round((row.querySelector('[name="amount"]').valueAsNumber || 0) * 100),
      frequency:row.querySelector("select").value});
  }
  $("split-totals").textContent = "Current entry " + money(monthly(splitItem)) + " per month · Replacement bills " + money(amount) + " per month.";
}
function addSplitLine() {
  const row = node("fieldset",undefined,"split-line");
  const name = node("input"), amount = node("input"), frequency = node("select");
  name.name = "name"; name.required = true; name.maxLength = 80;
  name.setAttribute("list","split-names"); name.placeholder = "Choose or type a bill";
  amount.name = "amount"; amount.type = "number"; amount.min = 0; amount.max = 999999999;
  amount.step = "0.01"; amount.required = true; amount.inputMode = "decimal";
  for (const [key,[label]] of Object.entries(periods)) frequency.add(new Option(label,key));
  const fields = node("div",undefined,"form-pair");
  for (const [caption,input,parent] of [["Bill name",name,row],["Amount in USD",amount,fields],["Frequency",frequency,fields]]) {
    const label = node("label",caption); label.append(input); parent.append(label);
  }
  row.append(fields);
  const remove = node("button","Remove line");
  remove.type = "button";
  remove.onclick = () => {
    row.remove();
    if (!$("split-lines").children.length) addSplitLine();
    splitTotal();
  };
  row.append(remove); $("split-lines").append(row); name.focus();
}
function openSplit(item) {
  splitItem = {...item};
  $("split-note").textContent = "Replace “" + item.name + "” with the bills it covers. Enter each amount you want to keep. Saving removes the old entry and uses the new total for this month.";
  $("split-names").replaceChildren(...expenseCatalog[billGroup(item)].bills.map(name => new Option(name,name)));
  $("split-lines").replaceChildren();
  $("split-dialog").showModal(); addSplitLine(); splitTotal();
}
function saveSplit(event) {
  event.preventDefault();
  const latest = loadPlan();
  const index = latest.expenses.findIndex(e => e.id === splitItem.id);
  if (index < 0 || JSON.stringify(latest.expenses[index]) !== JSON.stringify(splitItem)) {
    $("split-dialog").close(); plan = latest; render();
    notice("This entry changed in another tab. Review it before itemizing."); return;
  }
  const group = billGroup(splitItem);
  const items = [];
  for (const row of $("split-lines").children) {
    const field = row.querySelector('[name="name"]');
    const name = field.value.trim();
    if (!name) { field.setCustomValidity("Enter a bill name."); field.reportValidity(); return; }
    items.push({id:Array.from(crypto.getRandomValues(new Uint32Array(4))).join("-"),name,group,
      cents:Math.round(row.querySelector('[name="amount"]').valueAsNumber * 100),frequency:row.querySelector("select").value});
  }
  latest.expenses.splice(index,1,...items);
  plan = latest; expandedGroups.add(group); $("split-dialog").close(); persist();
}
const reportNote = "Monthly amounts reflect the entries in this budget. Older budgets may include Detroit metro estimates from the 2023–24 U.S. Bureau of Labor Statistics survey.";
function reportSummary() {
  const income = total(plan.incomes), expenses = total(plan.expenses);
  return [["Take-home income",money(income)],["Monthly expenses",money(expenses)],
    ["Balance after expenses",plan.incomes.length ? money(income - expenses) : "Income needed"]];
}
function reportSections() {
  const sections = [["Income",plan.incomes]];
  for (const group of Object.keys(expenseCatalog)) {
    const items = plan.expenses.filter(e => billGroup(e) === group);
    if (items.length) sections.push([group + " · " + money(total(items)),items]);
  }
  if (!plan.expenses.length) sections.push(["Expenses",[]]);
  return sections.map(([title,items]) => ({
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
  const recurring = items => items.filter(e => e.frequency !== "once").map(e => ({...e}));
  plan = { incomes: recurring(previous.incomes), expenses: recurring(previous.expenses) };
  persist();
};
$("month").onchange = () => {
  if (!/^\d{4}-\d{2}$/.test($("month").value)) { $("month").value = month; return; }
  month = $("month").value; $("bill-search").value = ""; plan = loadPlan(); render();
};
for (const id of ["incomes","expenses"]) $(id).onclick = () => { section = id; render(); };
$("add").onclick = () => openEditor();
$("bill-search").oninput = () => { $("entries").replaceChildren(); showBills(); };
$("group").onchange = overlapNote;
$("another-line").onclick = addSplitLine;
$("split-lines").oninput = event => { event.target.setCustomValidity(""); splitTotal(); };
$("split-form").onsubmit = saveSplit;
$("cancel-split").onclick = () => $("split-dialog").close();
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
window.addEventListener("storage", event => { if (event.key === prefix + month && !$("editor").open && !$("split-dialog").open) { plan = loadPlan(); render(); } });
plan = loadPlan();
render();
