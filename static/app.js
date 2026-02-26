(() => {
  const path = window.location.pathname;
  const basePath = path.startsWith('/games/risk') ? '/games/risk' : '';
  const API = {
    createRoom: `${basePath}/api/create-room`,
    joinRoom: `${basePath}/api/join-room`,
    addAi: `${basePath}/api/add-ai`,
    removeAi: `${basePath}/api/remove-ai`,
    invite: `${basePath}/api/invite`,
    state: `${basePath}/api/state`,
    start: `${basePath}/api/start-game`,
    action: `${basePath}/api/action`,
  };

  const TERRITORY_POSITIONS = {
    na1: [160, 170], na2: [320, 170], na3: [480, 170], na4: [220, 300], na5: [420, 300], na6: [330, 430],
    eu1: [640, 170], eu2: [800, 170], eu3: [640, 300], eu4: [800, 300], eu5: [960, 170], eu6: [960, 300],
    af1: [690, 500], af2: [850, 500], af3: [1010, 500], af4: [690, 650], af5: [850, 650], af6: [1010, 650],
    sa1: [220, 560], sa2: [350, 560], sa3: [220, 720], sa4: [350, 720],
    as1: [1120, 230], as2: [1260, 230], as3: [1120, 460], as4: [1260, 460],
  };

  const CONTINENT_SHAPES = {
    north: [[70, 90], [520, 90], [580, 220], [520, 450], [160, 470], [70, 320]],
    south: [[120, 510], [420, 510], [460, 790], [140, 820], [80, 670]],
    europe: [[570, 100], [1020, 100], [1060, 360], [600, 380], [550, 250]],
    africa: [[600, 430], [1060, 430], [1110, 730], [640, 810], [560, 620]],
    asia: [[1040, 150], [1360, 190], [1380, 580], [1080, 760], [980, 470]],
  };

  const CONTINENT_COLORS = {
    north: '#4f79a4',
    south: '#5f8793',
    europe: '#8576a6',
    africa: '#8d7f53',
    asia: '#5d8e67',
  };

  const state = {
    code: '',
    playerId: '',
    name: '',
    snapshot: null,
    pollId: null,
    busy: false,
    drag: null,
  };

  const el = {
    setup: byId('setup'),
    roomPanel: byId('roomPanel'),
    gamePanel: byId('gamePanel'),
    logPanel: byId('logPanel'),
    nameInput: byId('nameInput'),
    codeInput: byId('codeInput'),
    createBtn: byId('createBtn'),
    joinBtn: byId('joinBtn'),
    setupMessage: byId('setupMessage'),
    roomCode: byId('roomCode'),
    roomState: byId('roomState'),
    playersList: byId('playersList'),
    slotInfo: byId('slotInfo'),
    startBtn: byId('startBtn'),
    addAiBtn: byId('addAiBtn'),
    removeAiBtn: byId('removeAiBtn'),
    turnInfo: byId('turnInfo'),
    phaseInfo: byId('phaseInfo'),
    phaseHint: byId('phaseHint'),
    actionMessage: byId('actionMessage'),
    phaseControls: byId('phaseControls'),
    attackDice: byId('attackDice'),
    fortifyCount: byId('fortifyCount'),
    endTurnBtn: byId('endTurnBtn'),
    inviteNameInput: byId('inviteNameInput'),
    inviteEmailInput: byId('inviteEmailInput'),
    sendInviteBtn: byId('sendInviteBtn'),
    inviteMessage: byId('inviteMessage'),
    boardWrap: byId('boardWrap'),
    boardSvg: byId('boardSvg'),
    continents: byId('continents'),
    links: byId('links'),
    dragLayer: byId('dragLayer'),
    territories: byId('territories'),
    reinforcePool: byId('reinforcePool'),
    legend: byId('legend'),
    logList: byId('logList'),
  };

  function byId(id) { return document.getElementById(id); }

  function svg(tag, attrs = {}) {
    const n = document.createElementNS('http://www.w3.org/2000/svg', tag);
    Object.entries(attrs).forEach(([k, v]) => n.setAttribute(k, String(v)));
    return n;
  }

  function isMyTurn() {
    const game = state.snapshot?.game;
    if (!game) return false;
    const turn = game.turn_order[game.turn_index];
    return turn === state.playerId && !game.winner_id;
  }

  async function post(url, payload) {
    const res = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!data.ok) throw new Error(data.error || 'Request failed');
    return data;
  }

  async function getState() {
    if (!state.code || !state.playerId) return;
    const res = await fetch(`${API.state}?room=${encodeURIComponent(state.code)}&player=${encodeURIComponent(state.playerId)}`);
    const data = await res.json();
    if (!data.ok) throw new Error(data.error || 'State fetch failed');
    state.snapshot = data.state;
    render();
  }

  function startPolling() {
    stopPolling();
    state.pollId = setInterval(() => {
      getState().catch((err) => setActionMessage(err.message));
    }, 1000);
  }

  function stopPolling() {
    if (state.pollId) clearInterval(state.pollId);
    state.pollId = null;
  }

  function playerById(id) {
    return state.snapshot?.players.find((p) => p.id === id) || null;
  }

  function setSetupMessage(text) { el.setupMessage.textContent = text; }
  function setActionMessage(text) { el.actionMessage.textContent = text; }
  function setInviteMessage(text) { el.inviteMessage.textContent = text; }

  function currentPlayerName(game) {
    const pid = game.turn_order[game.turn_index];
    return playerById(pid)?.name || 'Unknown';
  }

  function territoryAdj(game, a, b) {
    return game.territory_defs[a]?.adj?.includes(b);
  }

  function render() {
    const snap = state.snapshot;
    if (!snap) return;

    el.setup.classList.add('hidden');
    el.roomPanel.classList.remove('hidden');
    el.logPanel.classList.remove('hidden');

    el.roomCode.textContent = snap.code;
    el.roomState.textContent = snap.status === 'lobby' ? 'Lobby' : (snap.status === 'finished' ? 'Finished' : 'In Progress');

    renderPlayers();
    renderLogs();

    if (snap.game) {
      el.gamePanel.classList.remove('hidden');
      renderGame();
      el.startBtn.classList.add('hidden');
      el.addAiBtn.classList.add('hidden');
      el.removeAiBtn.classList.add('hidden');
    } else {
      el.gamePanel.classList.add('hidden');
      el.phaseControls.classList.add('hidden');
      renderLobbyActions();
    }
  }

  function renderLobbyActions() {
    const snap = state.snapshot;
    const isHost = snap.host_id === state.playerId;
    const openSlots = snap.config?.open_slots || 0;
    const aiCount = snap.players.filter((p) => !p.is_human).length;
    el.startBtn.classList.toggle('hidden', !isHost);
    el.addAiBtn.classList.toggle('hidden', !(isHost && openSlots > 0));
    el.removeAiBtn.classList.toggle('hidden', !(isHost && aiCount > 0));
  }

  function renderPlayers() {
    const snap = state.snapshot;
    const openSlots = Math.max(0, (snap.config?.max_players || 6) - snap.players.length);
    el.slotInfo.textContent = `Seats: ${snap.players.length}/${snap.config?.max_players || 6} (${openSlots} open)`;

    el.playersList.innerHTML = '';
    snap.players.forEach((p) => {
      const li = document.createElement('li');
      const leftWrap = document.createElement('span');
      leftWrap.className = 'player-left';
      const left = document.createElement('span');
      left.textContent = `${p.name}${p.id === snap.host_id ? ' (Host)' : ''}${p.id === state.playerId ? ' (You)' : ''}`;
      leftWrap.appendChild(left);
      if (!p.is_human) {
        const badge = document.createElement('span');
        badge.className = 'badge-ai';
        badge.textContent = 'AI';
        leftWrap.appendChild(badge);
      }
      const right = document.createElement('span');
      right.textContent = p.alive ? 'Alive' : 'Out';
      right.style.color = p.alive ? '#74d680' : '#ff8b8b';
      li.style.borderColor = p.color;
      li.append(leftWrap, right);
      el.playersList.appendChild(li);
    });
  }

  function renderLogs() {
    el.logList.innerHTML = '';
    [...(state.snapshot.log || [])].reverse().forEach((line) => {
      const li = document.createElement('li');
      li.textContent = line;
      el.logList.appendChild(li);
    });
  }

  function renderGame() {
    const game = state.snapshot.game;
    const myTurn = isMyTurn();

    if (game.winner_id) {
      el.turnInfo.textContent = `Winner: ${playerById(game.winner_id)?.name || 'Unknown'}`;
      el.phaseInfo.textContent = 'Game Over';
      el.phaseHint.textContent = 'Match finished.';
      el.phaseControls.classList.add('hidden');
      el.reinforcePool.classList.add('hidden');
    } else {
      el.turnInfo.textContent = `Turn: ${currentPlayerName(game)}`;
      let t = `Phase: ${game.phase}`;
      if (game.phase === 'reinforce') t += ` | Remaining: ${game.reinforcements_left}`;
      el.phaseInfo.textContent = t;
      el.phaseControls.classList.toggle('hidden', !myTurn);
      el.reinforcePool.classList.toggle('hidden', !(myTurn && game.phase === 'reinforce' && game.reinforcements_left > 0));
      el.phaseHint.textContent = phaseHintText(game.phase, myTurn);
    }

    renderBoard();
    renderLegend();
  }

  function phaseHintText(phase, myTurn) {
    if (!myTurn) return 'Opponent turn. Watch the battlefield updates.';
    if (phase === 'reinforce') return 'Drag +1 chip onto one of your territories.';
    if (phase === 'attack') return 'Drag from your territory to an adjacent enemy territory.';
    if (phase === 'fortify') return 'Drag from one of your territories to adjacent friendly territory.';
    return 'Use board actions.';
  }

  function renderLegend() {
    el.legend.innerHTML = '';
    state.snapshot.players.forEach((p) => {
      const item = document.createElement('div');
      item.className = 'legend-item';
      const sw = document.createElement('span');
      sw.className = 'swatch';
      sw.style.background = p.color;
      const tx = document.createElement('span');
      tx.textContent = p.name;
      item.append(sw, tx);
      el.legend.appendChild(item);
    });
  }

  function continentPath(points) {
    return points.map((p, i) => `${i === 0 ? 'M' : 'L'} ${p[0]} ${p[1]}`).join(' ') + ' Z';
  }

  function renderBoard() {
    const game = state.snapshot.game;
    const defs = game.territory_defs;
    const myTurn = isMyTurn();

    el.continents.innerHTML = '';
    Object.entries(CONTINENT_SHAPES).forEach(([name, pts]) => {
      const p = svg('path', {
        d: continentPath(pts),
        class: 'continent',
        fill: CONTINENT_COLORS[name] || '#5a7183',
      });
      el.continents.appendChild(p);
    });

    el.links.innerHTML = '';
    Object.entries(defs).forEach(([tid, def]) => {
      const [x1, y1] = TERRITORY_POSITIONS[tid];
      def.adj.forEach((other) => {
        if (tid < other) {
          const [x2, y2] = TERRITORY_POSITIONS[other];
          el.links.appendChild(svg('line', {
            x1, y1, x2, y2, class: 'link',
          }));
        }
      });
    });

    el.territories.innerHTML = '';
    Object.entries(defs).forEach(([tid, def]) => {
      const [x, y] = TERRITORY_POSITIONS[tid];
      const terr = game.territories[tid];
      const owner = playerById(terr.owner);
      const color = owner?.color || '#9bb6c9';
      const selected = state.drag && (state.drag.from === tid || state.drag.to === tid);

      const g = svg('g', {
        class: `territory-node${selected ? ' selected' : ''}`,
        transform: `translate(${x},${y})`,
        'data-territory': tid,
      });

      const rect = svg('rect', {
        x: -72, y: -42, rx: 16, ry: 16, width: 144, height: 84,
        class: 'territory-core', fill: color,
      });
      const hit = svg('rect', {
        x: -80, y: -50, rx: 20, ry: 20, width: 160, height: 100,
        class: 'territory-hit',
      });

      const name = svg('text', { x: 0, y: -10, class: 'territory-name' });
      name.textContent = def.name;
      const troops = svg('text', { x: 0, y: 26, class: 'territory-troops' });
      troops.textContent = String(terr.troops);

      g.append(rect, name, troops, hit);

      if (myTurn) {
        g.addEventListener('pointerdown', (evt) => onTerritoryPointerDown(evt, tid));
      }

      el.territories.appendChild(g);
    });
  }

  function boardPointFromEvent(evt) {
    const pt = el.boardSvg.createSVGPoint();
    pt.x = evt.clientX;
    pt.y = evt.clientY;
    const ctm = el.boardSvg.getScreenCTM();
    if (!ctm) return { x: 0, y: 0 };
    const p = pt.matrixTransform(ctm.inverse());
    return { x: p.x, y: p.y };
  }

  function findTerritoryFromElement(target) {
    const node = target?.closest?.('[data-territory]');
    return node ? node.getAttribute('data-territory') : '';
  }

  function onTerritoryPointerDown(evt, tid) {
    const game = state.snapshot?.game;
    if (!game || !isMyTurn() || state.busy || game.winner_id) return;

    const terr = game.territories[tid];
    if (game.phase === 'attack' && terr.owner === state.playerId && terr.troops >= 2) {
      startDrag('attack', tid, evt);
      evt.preventDefault();
      return;
    }
    if (game.phase === 'fortify' && terr.owner === state.playerId && terr.troops >= 2) {
      startDrag('fortify', tid, evt);
      evt.preventDefault();
      return;
    }
  }

  function onReinforcePointerDown(evt) {
    const game = state.snapshot?.game;
    if (!game || !isMyTurn() || state.busy) return;
    if (game.phase !== 'reinforce' || game.reinforcements_left < 1) return;
    startDrag('reinforce', 'pool', evt);
    evt.preventDefault();
  }

  function startDrag(type, from, evt) {
    const p = boardPointFromEvent(evt);
    state.drag = { type, from, x: p.x, y: p.y };
    drawDragLine(p.x, p.y);

    window.addEventListener('pointermove', onDragMove);
    window.addEventListener('pointerup', onDragEnd, { once: true });
  }

  function onDragMove(evt) {
    if (!state.drag) return;
    const p = boardPointFromEvent(evt);
    state.drag.x = p.x;
    state.drag.y = p.y;
    drawDragLine(p.x, p.y);
  }

  function drawDragLine(x2, y2) {
    const game = state.snapshot?.game;
    if (!state.drag || !game) return;

    el.dragLayer.innerHTML = '';
    let x1 = x2;
    let y1 = y2;

    if (state.drag.from === 'pool') {
      x1 = 1320;
      y1 = 56;
    } else {
      const pos = TERRITORY_POSITIONS[state.drag.from];
      x1 = pos[0];
      y1 = pos[1];
    }

    el.dragLayer.appendChild(svg('line', {
      x1, y1, x2, y2,
      class: 'drag-line',
    }));
  }

  async function onDragEnd(evt) {
    window.removeEventListener('pointermove', onDragMove);

    const drag = state.drag;
    state.drag = null;
    el.dragLayer.innerHTML = '';
    if (!drag || state.busy) return;

    const targetTid = findTerritoryFromElement(evt.target);
    if (!targetTid) return;

    try {
      if (drag.type === 'reinforce') {
        await tryReinforce(targetTid);
      } else if (drag.type === 'attack') {
        await tryAttack(drag.from, targetTid);
      } else if (drag.type === 'fortify') {
        await tryFortify(drag.from, targetTid);
      }
    } catch (err) {
      setActionMessage(err.message);
    }
  }

  async function sendAction(action) {
    state.busy = true;
    try {
      await post(API.action, {
        code: state.code,
        player: state.playerId,
        action,
      });
      await getState();
    } finally {
      state.busy = false;
    }
  }

  async function tryReinforce(tid) {
    const game = state.snapshot.game;
    if (game.phase !== 'reinforce') return;
    const t = game.territories[tid];
    if (t.owner !== state.playerId) return setActionMessage('Reinforce your own territory.');
    await sendAction({ type: 'reinforce', territory: tid, count: 1 });
    setActionMessage('');
  }

  async function tryAttack(from, to) {
    const game = state.snapshot.game;
    if (game.phase !== 'attack') return;
    const src = game.territories[from];
    const dst = game.territories[to];
    if (src.owner !== state.playerId) return setActionMessage('Attack must start from your territory.');
    if (dst.owner === state.playerId) return setActionMessage('Target must be enemy territory.');
    if (!territoryAdj(game, from, to)) return setActionMessage('Attack requires adjacent territories.');
    if (src.troops < 2) return setActionMessage('Need at least 2 troops to attack.');

    const dice = Number(el.attackDice.value || 1);
    await sendAction({ type: 'attack', from, to, dice });
    setActionMessage('');
  }

  async function tryFortify(from, to) {
    const game = state.snapshot.game;
    if (game.phase !== 'fortify') return;
    const src = game.territories[from];
    const dst = game.territories[to];
    if (src.owner !== state.playerId || dst.owner !== state.playerId) return setActionMessage('Fortify requires two friendly territories.');
    if (!territoryAdj(game, from, to)) return setActionMessage('Fortify requires adjacent territories.');

    const count = Number(el.fortifyCount.value || 1);
    await sendAction({ type: 'fortify', from, to, count });
    setActionMessage('');
  }

  async function createRoom() {
    const name = (el.nameInput.value || '').trim();
    if (!name) return setSetupMessage('Enter your name first.');
    try {
      const res = await post(API.createRoom, { name });
      state.name = name;
      state.code = res.code;
      state.playerId = res.player;
      setSetupMessage('');
      await getState();
      startPolling();
    } catch (err) {
      setSetupMessage(err.message);
    }
  }

  async function joinRoom() {
    const name = (el.nameInput.value || '').trim();
    const code = (el.codeInput.value || '').trim().toUpperCase();
    if (!name || !code) return setSetupMessage('Enter name and room code.');

    try {
      const res = await post(API.joinRoom, { name, code });
      state.name = name;
      state.code = code;
      state.playerId = res.player;
      setSetupMessage('');
      await getState();
      startPolling();
    } catch (err) {
      setSetupMessage(err.message);
    }
  }

  async function startGame() {
    try {
      await post(API.start, { code: state.code, player: state.playerId });
      await getState();
      setActionMessage('');
    } catch (err) {
      setActionMessage(err.message);
    }
  }

  async function addAi() {
    try {
      await post(API.addAi, { code: state.code, player: state.playerId });
      await getState();
    } catch (err) {
      setActionMessage(err.message);
    }
  }

  async function removeAi() {
    try {
      await post(API.removeAi, { code: state.code, player: state.playerId });
      await getState();
    } catch (err) {
      setActionMessage(err.message);
    }
  }

  async function sendInvite() {
    const invite_name = (el.inviteNameInput.value || '').trim();
    const invite_email = (el.inviteEmailInput.value || '').trim();
    if (!invite_name || !invite_email) return setInviteMessage('Enter invitee name and email.');

    try {
      const res = await post(API.invite, {
        code: state.code,
        player: state.playerId,
        invite_name,
        invite_email,
      });
      const result = res.result || {};
      if (result.delivery === 'sent') {
        setInviteMessage(`Invite sent to ${result.email}.`);
      } else {
        setInviteMessage(`${result.detail} Link: ${result.invite_link}`);
      }
    } catch (err) {
      setInviteMessage(err.message);
    }
  }

  async function endTurn() {
    try {
      const game = state.snapshot?.game;
      if (!game || !isMyTurn()) return;
      if (game.phase === 'attack') {
        await sendAction({ type: 'end_attack' });
      }
      await sendAction({ type: 'end_turn' });
      setActionMessage('');
    } catch (err) {
      setActionMessage(err.message);
    }
  }

  function bindEvents() {
    const roomFromLink = new URLSearchParams(window.location.search).get('room');
    if (roomFromLink) el.codeInput.value = String(roomFromLink).toUpperCase().slice(0, 5);

    el.createBtn.addEventListener('click', createRoom);
    el.joinBtn.addEventListener('click', joinRoom);
    el.startBtn.addEventListener('click', startGame);
    el.addAiBtn.addEventListener('click', addAi);
    el.removeAiBtn.addEventListener('click', removeAi);
    el.sendInviteBtn.addEventListener('click', sendInvite);
    el.endTurnBtn.addEventListener('click', endTurn);
    el.reinforcePool.addEventListener('pointerdown', onReinforcePointerDown);
  }

  bindEvents();
})();
