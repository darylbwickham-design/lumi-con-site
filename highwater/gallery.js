const machines = [{"name": "Ore Crusher", "recipe": "Crushed Siderite", "start": 0, "sec": 4.0}, {"name": "Smelting Furnace", "recipe": "Iron Billet", "start": 4.0, "sec": 6.0}, {"name": "Rolling Mill", "recipe": "Iron Channel", "start": 10.0, "sec": 6.0}, {"name": "Machining Center", "recipe": "Gear", "start": 16.0, "sec": 8.0}, {"name": "Mechanical Assembler", "recipe": "Geared Motor", "start": 24.0, "sec": 12.0}, {"name": "Ore Separator", "recipe": "Punched Strip", "start": 36.0, "sec": 6.0}, {"name": "Alloy Furnace", "recipe": "Bronze Ingot", "start": 42.0, "sec": 6.0}, {"name": "Rotary Kiln", "recipe": "Clinker", "start": 48.0, "sec": 4.0}, {"name": "Assembly Gantry", "recipe": "Compressor", "start": 52.0, "sec": 20.0}, {"name": "Induction Furnace", "recipe": "Molten Iron", "start": 72.0, "sec": 4.0}, {"name": "Continuous Caster", "recipe": "Iron Ingot  Continuous Casting", "start": 76.0, "sec": 4.0}, {"name": "Solvent Still", "recipe": "Resin Distillation", "start": 80.0, "sec": 4.0}, {"name": "Industrial Mixer", "recipe": "Coolant", "start": 84.0, "sec": 4.0}, {"name": "Precision Assembler", "recipe": "Servo Board", "start": 88.0, "sec": 6.0}, {"name": "Hydraulic Press", "recipe": "Alternate  Reinforced Pressure Plate", "start": 94.0, "sec": 12.0}, {"name": "Ore Washer", "recipe": "Alumina", "start": 106.0, "sec": 4.0}, {"name": "Paper Mill", "recipe": "Cardstock", "start": 110.0, "sec": 6.0}];
const byId = id => document.getElementById(id);
const movie = byId('movie');
const chapters = byId('chapters');
const machine = byId('machine');
let view = 'overview';
function selectView() {
  const index = Number(machine.value);
  const file = 'media/' + String(index + 1).padStart(2, '0') + '-' + view + '.jpg';
  byId('photo').src = byId('enlarge').href = file;
  byId('photo').alt = machines[index].name + ', ' + (view === 'overview' ? 'full installation' : 'production detail');
  byId('position').textContent = (index + 1) + ' / ' + machines.length;
  for (const key of ['detail','overview']) byId(key).setAttribute('aria-pressed', String(key === view));
}
for (const key of ['detail','overview']) byId(key).onclick = () => { view = key; selectView(); };
for (const [key, step] of [['prev',-1],['next',1]]) byId(key).onclick = () => { machine.selectedIndex = (machine.selectedIndex + step + machines.length) % machines.length; selectView(); };
machine.onchange = selectView;
chapters.onchange = () => { movie.currentTime = machines[chapters.selectedIndex].start; movie.play().catch(() => {}); };
function syncChapter() {
  let index = machines.findIndex((item,i) => i + 1 === machines.length || movie.currentTime < machines[i + 1].start);
  chapters.selectedIndex = index;
  byId('recipe').textContent = machines[index].recipe + ' · ' + machines[index].sec + ' s';
}
movie.ontimeupdate = syncChapter;
syncChapter();
