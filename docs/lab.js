const byId = id => document.getElementById(id);
const seed = [[10, 0], [30, 1], [50, 0], [70, 1], [90, 1], [60, null]];
const percent = value => Number((value * 100).toFixed(1)) + '%';
const trials = seed.map((_, i) => {
  const row = document.createElement('div');
  row.className = 'row';
  row.innerHTML = `
    <strong>${i + 1}</strong>
    <label><input type="range" min="0" max="100" aria-label="Trial ${i + 1} probability"><span></span></label>
    <select aria-label="Trial ${i + 1} outcome">
      <option value="1">Success</option><option value="0">Failure</option><option value="">Pending</option>
    </select>
    <span class="loss"></span>`;
  byId('cases').append(row);
  return {
    slider: row.querySelector('input'), outcome: row.querySelector('select'),
    display: row.querySelector('label span'), loss: row.querySelector('.loss')
  };
});

function refresh() {
  const bins = Array.from({length: 5}, () => ({count: 0, predicted: 0, observed: 0}));
  let sum = 0, resolved = 0;
  for (const {slider, outcome, display, loss} of trials) {
    const p = slider.valueAsNumber / 100;
    display.textContent = percent(p);
    slider.setAttribute('aria-valuetext', percent(p));
    if (outcome.value === '') {
      loss.textContent = '—';
      continue;
    }
    const y = Number(outcome.value);
    const error = (p - y) ** 2;
    loss.textContent = error.toFixed(4);
    sum += error;
    resolved++;
    const bin = bins[Math.min(4, Math.floor(p * 5))];
    bin.count++;
    bin.predicted += p;
    bin.observed += y;
  }
  byId('score').textContent = resolved ? (sum / resolved).toFixed(4) : '—';
  byId('count').textContent = `${resolved} resolved · ${trials.length - resolved} pending`;
  byId('bins').innerHTML = bins.map(({count, predicted, observed}, i) => `
    <tr><th scope="row">${i * 20}–${(i + 1) * 20}%</th><td>${count}</td>
      <td>${count ? percent(predicted / count) : '—'}</td>
      <td>${count ? percent(observed / count) : '—'}</td></tr>`).join('');
}

function reset() {
  trials.forEach(({slider, outcome}, i) => {
    slider.value = seed[i][0];
    outcome.value = seed[i][1] ?? '';
  });
  refresh();
}

byId('cases').addEventListener('input', refresh);
byId('reset').addEventListener('click', reset);
reset();
