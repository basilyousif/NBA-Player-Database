'use strict';

const element = id => document.getElementById(id);
const number = new Intl.NumberFormat('en-US');
const seasonLabel = value => value.replace('-', '–');
const stats = {
  pts: 'Points', reb: 'Rebounds', ast: 'Assists', stl: 'Steals', blk: 'Blocks',
  fg3m: '3-pointers made', fg3a: '3-point attempts', fgm: 'Field goals made', fga: 'Field goal attempts',
  ftm: 'Free throws made', fta: 'Free throw attempts', oreb: 'Offensive rebounds',
  dreb: 'Defensive rebounds', tov: 'Turnovers', pf: 'Fouls', plus_minus: 'Plus/minus'
};
const labels = {
  rank: 'Rank', player: 'Player', games: 'Games', qualifying_games: 'Qualifying games',
  game_date: 'Date', team: 'Team', opponent: 'Opponent', venue: 'Venue', minutes: 'Minutes', metric: 'Stat', ...stats
};
const types = {ranking: 'Ranking', game_log: 'Game log', threshold_count: 'Threshold count',
  comparison: 'Player comparison', player_summary: 'Player totals and averages'};
const filters = {
  season: 'Season', from_season: 'From season', to_season: 'To season',
  from_date: 'From', to_date: 'Through', team: 'Team', opponent: 'Opponent', venue: 'Venue',
};
let activeRequest = 0;
let searchReady = false;
let pendingQuestion = false;

function fieldLabel(key) {
  if (labels[key]) return labels[key];
  if (key.startsWith('total_') && stats[key.slice(6)]) return `${stats[key.slice(6)]} total`;
  if (key.endsWith('_per_game') && stats[key.slice(0, -9)]) return `${stats[key.slice(0, -9)]} per game`;
  return key;
}

function numericColumn(key) {
  return Boolean(stats[key] || ['rank', 'games', 'qualifying_games', 'minutes'].includes(key) ||
    key.startsWith('total_') || key.endsWith('_per_game'));
}

async function json(path, options) {
  let response;
  let body;
  try {
    response = await fetch(path, {...options, signal: AbortSignal.timeout(55000)});
    body = await response.json();
    if (!body || typeof body !== 'object' || Array.isArray(body)) throw new Error('Invalid response');
  } catch {
    throw new Error('NBAdb could not finish this request. Try again shortly.');
  }
  if (!response.ok) throw new Error(body.error || 'The service could not finish the request.');
  return body;
}

function showCoverage(demo) {
  const seasons = demo.seasons;
  const original = demo.dataset === 'historical';
  element('dataset-label').textContent = original ? 'REGULAR-SEASON PLAYER STATS' : 'SAMPLE DATA · PLAYER STATS';
  element('coverage-range').textContent = seasons.length === 1 ? seasonLabel(seasons[0].season) :
    `${seasonLabel(seasons[0].season)} to ${seasonLabel(seasons.at(-1).season)}`;
  element('game-count').textContent = number.format(seasons.reduce((sum, season) => sum + season.games, 0));
  element('row-count').textContent = number.format(seasons.reduce((sum, season) => sum + season.rows, 0));
  element('data-source').hidden = !original;
  const partial = seasons.find(season => season.season === '2024-25' && season.games === 1223);
  const note = original ? (partial ? '2024–25 is partial. The source snapshot is missing seven games.' : '') : 'Fictional players in the bundled fixture';
  element('coverage-note').textContent = note;
  element('coverage-note').hidden = !note;
}

function resultSummary(data) {
  if (!data.rows.length) return 'No rows match this search.';
  const plan = data.interpretation;
  if (plan.intent === 'player_summary') {
    const player = data.columns[1];
    const values = Object.fromEntries(data.rows);
    if (values.games === '0') return `${player} had no appearances matching these filters.`;
    const stat = plan.stats[0];
    const totals = `${number.format(Number(values[`total_${stat}`]))} ${stats[stat].toLowerCase()}`;
    const averages = plan.stats.map(key => `${values[`${key}_per_game`]} ${stats[key].toLowerCase()}`);
    const perGame = new Intl.ListFormat('en-US', {type: 'conjunction'}).format(averages);
    return `${player} recorded ${totals} in ${values.games} games and averaged ${perGame} per game.`;
  }
  const first = Object.fromEntries(data.columns.map((key, index) => [key, data.rows[0][index]]));
  if (plan.intent === 'threshold_count' && plan.players?.length === 1) {
    const stat = stats[plan.stats[0]].toLowerCase();
    return `${first.player} recorded at least ${plan.at_least} ${stat} in ${first.qualifying_games} of ${first.games} games.`;
  }
  if (plan.intent === 'ranking') {
    const stat = plan.stats[0];
    const label = stats[stat].toLowerCase();
    return plan.aggregation === 'total' ? `${first.player} recorded ${first[`total_${stat}`]} ${label} in ${first.games} games.` :
      `${first.player} averaged ${first[`${stat}_per_game`]} ${label} across ${first.games} games.`;
  }
  if (plan.intent === 'game_log' && first.pts !== undefined) {
    return `Latest matching game · ${first.player} scored ${first.pts} points against ${first.opponent} on ${first.game_date}.`;
  }
  return '';
}

function showResult(data) {
  const plan = data.interpretation;
  const playerStats = plan.intent === 'comparison' || plan.intent === 'player_summary';
  element('result-kind').textContent = types[data.interpretation.intent].toUpperCase();
  element('result-title').textContent = data.question;
  const shown = data.rows.length;
  const total = data.total_rows;
  const count = shown === total ? `${number.format(total)} ${total === 1 ? 'row' : 'rows'}` :
    `${number.format(shown)} of ${number.format(total)} rows`;
  element('result-count').textContent = plan.intent === 'player_summary' ? '' :
    playerStats ? `${data.columns.length - 1} players` : count;

  const applied = Object.entries(plan.filters).map(([key, value]) =>
    `${filters[key]} ${key.includes('season') ? seasonLabel(value) : value}`);
  if (plan.min_value !== undefined) applied.push(`At least ${plan.min_value} ${stats[plan.stats[0]].toLowerCase()} ${plan.aggregation === 'total' ? 'total' : 'per game'}`);
  if (plan.at_least !== undefined) applied.push(`At least ${plan.at_least} ${stats[plan.stats[0]].toLowerCase()} in a game`);
  if (plan.min_games > 1) applied.push(`Minimum ${plan.min_games} games`);
  if (plan.last) applied.push(`Latest ${plan.last} games`);
  element('interpretation').textContent = applied.join(' · ');
  element('interpretation').hidden = applied.length === 0;

  const columns = data.columns.map((key, index) => ({key, index})).filter(({key}) => !['player_id', 'game_id'].includes(key));
  const table = element('result-table');
  table.dataset.intent = plan.intent;
  table.replaceChildren();
  const header = table.createTHead().insertRow();
  for (const {key} of columns) {
    const cell = document.createElement('th');
    cell.scope = 'col';
    cell.textContent = playerStats && key !== 'metric' ? key : fieldLabel(key);
    cell.classList.toggle('numeric', !playerStats && numericColumn(key));
    header.append(cell);
  }
  const rows = table.createTBody();
  for (const values of data.rows) {
    if (playerStats && values[0] === 'player_id') continue;
    const row = rows.insertRow();
    for (const {key, index} of columns) {
      const cell = row.insertCell();
      cell.textContent = key === 'metric' ? fieldLabel(values[index]) : values[index];
      cell.classList.toggle('player', key === 'player');
      cell.classList.toggle('numeric', numericColumn(key) || (playerStats && key !== 'metric'));
    }
  }
  element('table-scroll').hidden = data.rows.length === 0;
  element('status').textContent = resultSummary(data);
}

function showPlayerChoices(data) {
  const {token, players} = data.clarification;
  const buttons = element('choice-buttons');
  buttons.replaceChildren();
  element('choice-title').textContent = `Did you mean ${players[0].name}?`;
  for (const player of players) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'example';
    const duplicateName = players.some(other => other.id !== player.id && other.name === player.name);
    button.textContent = duplicateName ? `${player.name} (ID ${player.id})` : player.name;
    button.addEventListener('click', () => search({token, player_id: player.id}, data.question, '/api/choose-player'));
    buttons.append(button);
  }
  element('status').textContent = '';
  element('player-choices').hidden = false;
  buttons.firstElementChild.focus();
}

async function search(payload, label, path = '/api/search') {
  const typed = typeof payload.question === 'string';
  if (typed) {
    if (pendingQuestion) return;
    pendingQuestion = true;
    element('submit').disabled = true;
  }
  const requestId = ++activeRequest;
  element('results').setAttribute('aria-busy', 'true');
  for (const button of element('examples').children) button.setAttribute('aria-pressed', String(button.dataset.id === payload.example));
  element('result-kind').textContent = 'RESULTS';
  element('result-title').textContent = label;
  if (element('player-choices').contains(document.activeElement)) element('result-title').focus({preventScroll: true});
  element('result-count').textContent = '';
  element('interpretation').hidden = true;
  element('player-choices').hidden = true;
  element('table-scroll').hidden = true;
  const status = element('status');
  status.classList.remove('error');
  status.textContent = 'Running the search…';
  try {
    const data = await json(path, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(payload)});
    if (requestId !== activeRequest) return;
    if (data.clarification) showPlayerChoices(data);
    else showResult(data);
  } catch (error) {
    if (requestId !== activeRequest) return;
    status.classList.add('error');
    status.textContent = error.message;
  } finally {
    if (typed) {
      pendingQuestion = false;
      element('submit').disabled = false;
    }
    if (requestId === activeRequest) element('results').removeAttribute('aria-busy');
  }
}

function runExample(example) {
  element('question').value = example.question;
  search({example: example.id}, example.question);
}

async function init() {
  try {
    const demo = await json('/api/demo');
    showCoverage(demo);
    searchReady = true;
    element('question').disabled = false;
    element('submit').disabled = false;
    element('search-hint').textContent = demo.can_ask ?
      'Try a short query like “Jokić last 2 games vs Lakers in 2023–24.”' :
      'Try a game log, a ranking, a game count, or a player comparison using the examples below.';
    for (const example of demo.examples) {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'example';
      button.dataset.id = example.id;
      button.title = example.question;
      button.textContent = example.label;
      button.addEventListener('click', () => runExample(example));
      element('examples').append(button);
    }
    if (demo.examples.length) runExample(demo.examples[0]);
    else element('status').textContent = 'No examples are available for these season files.';
  } catch {
    element('status').classList.add('error');
    element('status').textContent = 'The stats service is unavailable. Refresh to try again.';
  }
}

element('search-form').addEventListener('submit', event => {
  event.preventDefault();
  const question = element('question').value.trim();
  if (searchReady && question) search({question}, question);
});

init();
