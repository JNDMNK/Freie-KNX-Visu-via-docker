/* ES5 only: this must run in very old browsers. No let, no arrow functions, no newer browser APIs. */
(function () {
  'use strict';

  var POLL_MS = 3000;
  var SOCKET_RETRY_MS = 30000;
  var SILENCE_MS = 40000;
  var TIMEOUT_MS = 8000;
  var ANSWER_MS = 5000;
  var IDLE_MS = 120000;
  var LONG_PRESS_MS = 500;
  var SETTLE_MS = 900;
  var SETPOINTS = [5, 35];
  var UNKNOWN_KEY = 4401;

  var TEXTS = {
    offline: 'Keine Verbindung zum Server. Alle Werte sind veraltet.',
    interrupted: 'Die Verbindung zum KNX ist unterbrochen.',
    stale: 'Veraltet',
    staleValue: 'Veraltet, zuletzt ',
    unknown: 'Unbekannt',
    none: 'Kein Status',
    pending: 'Wird ausgeführt …',
    silent: 'Keine Rückmeldung vom Gerät',
    not_connected: 'Nicht gesendet: Verbindung unterbrochen',
    device_offline: 'Nicht gesendet: Gerät nicht erreichbar',
    write_unclear: 'Unklar, ob der Befehl ankam',
    not_allowed: 'Dafür fehlt die Freigabe',
    no_answer: 'Unklar, ob der Befehl ankam',
    sent: 'Gesendet',
    failed: 'Der Befehl konnte nicht gesendet werden'
  };

  var body = document.body;
  var key = body.getAttribute('data-key');
  var first = JSON.parse(body.getAttribute('data-state'));
  var start = body.getAttribute('data-start');
  var revision = first.revision;
  var cells = first.cells;
  var interrupted = first.interrupted;
  var online = true;
  var pending = {};
  var notes = {};
  var socketWorks = false;
  var pollTimer = null;
  var silenceTimer = null;
  var idleTimer = null;
  var asked = null;
  var dragging = false;
  var wished = null;

  function each(list, work) {
    var index;
    for (index = 0; index < list.length; index += 1) { work(list[index]); }
  }

  function on(element, names, work) {
    each(names.split(' '), function (name) { element.addEventListener(name, work, false); });
  }

  function write(element, text) {
    if (element && element.textContent !== text) { element.textContent = text; }
  }

  /* Showing the status. Only what the server reported counts. */

  function textOf(cell, isShort) {
    if (!online && cell.state === 'current') {
      return isShort ? TEXTS.stale : TEXTS.staleValue + cell.text;
    }
    if (isShort && TEXTS[cell.state]) { return TEXTS[cell.state]; }
    return cell.text;
  }

  function range(slider) {
    return {
      low: Number(slider.getAttribute('data-low') || 0),
      high: Number(slider.getAttribute('data-high') || 100),
      round: Number(slider.getAttribute('data-round') || 1),
      unit: slider.getAttribute('data-unit') || '%'
    };
  }

  function showLevel(slider, level) {
    var known = typeof level === 'number';
    var its = range(slider);
    var part = known ? Math.max(0, Math.min(1, (level - its.low) / (its.high - its.low))) : 0;
    slider.className = known ? 'slider' : 'slider empty';
    slider.querySelector('.fill').style.width = part * 100 + '%';
    write(
      slider.parentNode.querySelector('.level-value'),
      known ? Math.round(level) + ' ' + its.unit : TEXTS.unknown
    );
  }

  function showSetpoint(element, value) {
    write(
      element.querySelector('.setpoint-value'),
      typeof value === 'number' ? String(value).replace('.', ',') + ' °C' : TEXTS.unknown
    );
  }

  /* Marks the reported color and mode among the buttons. */
  function showChosen(element, chosen) {
    each(element.querySelectorAll('.choice .button'), function (button) {
      var isIt = online && chosen[button.getAttribute('data-slot')] === JSON.parse(button.getAttribute('data-value'));
      button.className = button.className.replace(' here', '') + (isIt ? ' here' : '');
    });
  }

  function show(element) {
    var name = element.getAttribute('data-cell');
    var cell = cells[name];
    var certain;
    var active;
    var mark;
    var face;
    var color;
    if (!cell) { return; }
    certain = online && (cell.state === 'current' || cell.state === 'ready');
    active = certain && cell.active;
    element.className = element.className.split(' ')[0] +
      (element.className.indexOf('chip ') === 0 ? ' ' + element.className.split(' ')[1] : '') +
      (active ? ' on' : '') + (certain ? '' : ' unsure');
    if (name.indexOf('c-') === 0) { element.style.display = cell.text ? 'block' : 'none'; }
    write(
      element.querySelector('.value'),
      pending[name] ? TEXTS.pending : textOf(cell, element.getAttribute('data-short'))
    );
    write(element.querySelector('.note'), pending[name] ? '' : notes[name] || '');
    mark = element.querySelector('.mark');
    if (mark) {
      write(mark, pending[name] ? '…' : cell.state === 'unknown' ? '?' : certain || cell.state === 'none' ? '' : '!');
      mark.style.display = mark.textContent ? 'block' : 'none';
    }
    face = element.querySelector('.face');
    if (face) {
      color = certain ? face.getAttribute(active ? 'data-on' : 'data-off') : '';
      face.style.background = color || '';
    }
    if (!dragging) {
      each(element.querySelectorAll('.slider'), function (slider) {
        showLevel(slider, online ? cell.levels[slider.getAttribute('data-slot')] : null);
      });
    }
    if (element.querySelector('.setpoint')) {
      showSetpoint(element, wished !== null ? wished : online ? cell.levels.setpoint : null);
    }
    if (cell.chosen) { showChosen(element, cell.chosen); }
  }

  function showAll() {
    var notice = document.getElementById('notice');
    write(notice, !online ? TEXTS.offline : interrupted ? TEXTS.interrupted : '');
    notice.style.display = notice.textContent ? 'block' : 'none';
    each(document.querySelectorAll('[data-cell]'), show);
  }

  function setOnline(value) {
    if (online === value) { return; }
    online = value;
    showAll();
  }

  function receive(state) {
    var name;
    if (state.revision !== revision) {
      location.reload(); // rooms, devices or rights changed
      return;
    }
    for (name in state.cells) {
      if (state.cells.hasOwnProperty(name)) { cells[name] = state.cells[name]; }
    }
    interrupted = state.interrupted;
    online = true;
    for (name in pending) {
      if (pending.hasOwnProperty(name) && pending[name] && pending[name].waits &&
          cells[name].answers[pending[name].slot] !== pending[name].before) {
        clearTimeout(pending[name].timer);
        pending[name] = null;
      }
    }
    showAll();
  }

  /* The connection: a WebSocket, and asking again and again where it does not work. */

  function request(method, url, payload, done) {
    var xhr = new XMLHttpRequest();
    xhr.open(method, url, true);
    xhr.timeout = TIMEOUT_MS;
    xhr.setRequestHeader('X-Panel-Key', key);
    if (payload) { xhr.setRequestHeader('Content-Type', 'application/json'); }
    xhr.onreadystatechange = function () {
      var answer = null;
      if (xhr.readyState !== 4) { return; }
      try { answer = JSON.parse(xhr.responseText); } catch (error) { answer = null; }
      done(xhr.status, answer);
    };
    xhr.send(payload ? JSON.stringify(payload) : null);
  }

  function poll() {
    clearTimeout(pollTimer);
    pollTimer = null;
    request('GET', '/panel/state', null, function (status, answer) {
      if (status === 404) {
        location.reload(); // the address was withdrawn, the page says so
        return;
      }
      if (socketWorks) { return; }
      if (status === 200 && answer) { receive(answer); } else { setOnline(false); }
      clearTimeout(pollTimer);
      pollTimer = setTimeout(poll, POLL_MS);
    });
  }

  function connect() {
    var socket;
    var over = false;
    function lost() {
      if (over) { return; }
      over = true;
      clearTimeout(silenceTimer);
      socketWorks = false;
      poll();
      setTimeout(connect, SOCKET_RETRY_MS);
    }
    function listen() {
      clearTimeout(silenceTimer);
      silenceTimer = setTimeout(function () {
        lost();
        socket.close();
      }, SILENCE_MS);
    }
    if (!window.WebSocket) {
      poll();
      return;
    }
    try {
      socket = new WebSocket(
        (location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/panel/ws'
      );
    } catch (error) {
      lost();
      return;
    }
    listen();
    socket.onopen = function () { socket.send(key); };
    socket.onmessage = function (event) {
      if (over) { return; }
      socketWorks = true;
      clearTimeout(pollTimer);
      listen();
      receive(JSON.parse(event.data));
    };
    socket.onclose = function (event) {
      if (event.code === UNKNOWN_KEY) {
        location.reload();
      } else {
        lost();
      }
    };
  }

  /* Commands. The page never shows a sent value, it waits for the answer of the bus. */

  function command(element, slot, value) {
    var name = element.getAttribute('data-cell');
    var before = cells[name].answers;
    var waits = before.hasOwnProperty(slot);
    var mine = { slot: slot, before: before[slot], waits: waits, timer: null };
    function end(text) {
      if (pending[name] !== mine) { return; }
      clearTimeout(mine.timer);
      pending[name] = null;
      notes[name] = text;
      showAll();
    }
    if (!key) { return; }
    if (!online) {
      notes[name] = TEXTS.not_connected;
      showAll();
      return;
    }
    if (pending[name]) { clearTimeout(pending[name].timer); }
    pending[name] = mine;
    notes[name] = '';
    showAll();
    request('POST', '/panel/command', {
      device: Number(element.getAttribute('data-device')), slot: slot, value: value
    }, function (status, answer) {
      if (status !== 200 || !answer) {
        end(TEXTS.no_answer);
      } else if (answer.error) {
        end(TEXTS[answer.error] || TEXTS.failed);
      } else if (!waits) {
        end(TEXTS.sent);
        setTimeout(function () {
          if (notes[name] === TEXTS.sent) {
            notes[name] = '';
            showAll();
          }
        }, ANSWER_MS);
      } else {
        mine.timer = setTimeout(function () { end(TEXTS.silent); }, ANSWER_MS);
        if (!socketWorks) { poll(); }
      }
    });
  }

  function ask(element, slot, value) {
    if (!element.getAttribute('data-confirm')) {
      command(element, slot, value);
      return;
    }
    asked = function () { command(element, slot, value); };
    document.getElementById('question').style.display = 'block';
  }

  function answer(isYes) {
    return function (event) {
      var work = asked;
      event.preventDefault();
      asked = null;
      document.getElementById('question').style.display = 'none';
      if (isYes && work) { work(); }
    };
  }

  function owner(element) {
    while (element && !element.getAttribute('data-device')) { element = element.parentNode; }
    return element;
  }

  /* Without the server a new page would end in an error page that nobody can leave. */
  function go(address) {
    if (online && key) { location.href = address; }
  }

  function prepareTap(link) {
    var element = owner(link);
    var timer = null;
    var wasLong = false;
    function release() { clearTimeout(timer); }
    on(link, 'touchstart mousedown', function () {
      release();
      wasLong = false;
      timer = setTimeout(function () {
        wasLong = true;
        go(link.href);
      }, LONG_PRESS_MS);
    });
    on(link, 'touchend touchmove touchcancel mouseup mouseleave', release);
    on(link, 'contextmenu', function (event) { event.preventDefault(); });
    on(link, 'click', function (event) {
      var name = element.getAttribute('data-cell');
      var next = online && cells[name].toggle;
      event.preventDefault();
      event.stopPropagation();
      if (wasLong || pending[name]) { return; }
      if (next) { ask(element, next[0], next[1]); } else { go(link.href); }
    });
  }

  /* Several taps in a row become one command. */
  function prepareSetpoint(element) {
    var device = owner(element);
    var timer = null;
    each(element.querySelectorAll('[data-step]'), function (button) {
      on(button, 'click', function (event) {
        var reported = cells[device.getAttribute('data-cell')].levels.setpoint;
        event.preventDefault();
        if (!online || (wished === null && typeof reported !== 'number')) { return; }
        wished = Math.max(SETPOINTS[0], Math.min(SETPOINTS[1],
          (wished === null ? reported : wished) + Number(button.getAttribute('data-step'))));
        showAll();
        clearTimeout(timer);
        timer = setTimeout(function () {
          var value = wished;
          wished = null;
          showAll(); // back to what the bus says
          ask(device, 'setpoint', value);
        }, SETTLE_MS);
      });
    });
  }

  function prepareSlider(slider) {
    var level = null;
    var its = range(slider);
    function follow(event) {
      var box = slider.getBoundingClientRect();
      var point = event.touches && event.touches.length ? event.touches[0] : event;
      level = its.low + Math.max(0, Math.min(1, (point.clientX - box.left) / box.width)) * (its.high - its.low);
      level = Math.round(level / its.round) * its.round;
      showLevel(slider, level);
      event.preventDefault();
    }
    on(slider, 'touchstart mousedown', function (event) {
      dragging = true;
      follow(event);
    });
    on(slider, 'touchmove', follow);
    on(document, 'mousemove', function (event) { if (level !== null) { follow(event); } });
    on(slider, 'touchcancel', function () {
      level = null;
      dragging = false;
      showAll();
    });
    function release() {
      var value = level;
      if (value === null) { return; }
      level = null;
      dragging = false;
      showAll(); // back to what the bus says
      ask(owner(slider), slider.getAttribute('data-slot'), value);
    }
    on(slider, 'touchend', release);
    on(document, 'mouseup', release);
  }

  function prepareMap() {
    var picture = document.getElementById('picture');
    var plan = document.getElementById('plan');
    var zoom = 1;
    var widths;
    function load() {
      var wanted = plan.clientWidth;
      var index = 0;
      while (index < widths.length - 1 && Number(widths[index]) < wanted) { index += 1; }
      picture.src = picture.getAttribute('data-src') + widths[index];
    }
    function change(factor) {
      return function (event) {
        var stage = document.getElementById('stage');
        var x = (stage.scrollLeft + stage.clientWidth / 2) / plan.clientWidth;
        event.preventDefault();
        zoom = Math.max(1, Math.min(4, zoom * factor));
        plan.style.width = (zoom * 100) + '%';
        stage.scrollLeft = x * plan.clientWidth - stage.clientWidth / 2;
        load();
      };
    }
    if (!picture) { return; }
    widths = picture.getAttribute('data-widths').split(',');
    load();
    on(document.getElementById('larger'), 'click', change(1.5));
    on(document.getElementById('smaller'), 'click', change(1 / 1.5));
  }

  function touched() {
    clearTimeout(idleTimer);
    if (key && !body.getAttribute('data-is-start')) {
      idleTimer = setTimeout(function () {
        if (online) { go(start); } else { touched(); }
      }, IDLE_MS);
    }
  }

  each(document.querySelectorAll('[data-tap]'), prepareTap);
  each(document.querySelectorAll('.slider'), prepareSlider);
  each(document.querySelectorAll('.setpoint'), prepareSetpoint);
  each(document.querySelectorAll('[data-value]'), function (button) {
    on(button, 'click', function (event) {
      event.preventDefault();
      ask(owner(button), button.getAttribute('data-slot'), JSON.parse(button.getAttribute('data-value')));
    });
  });
  on(document.getElementById('yes'), 'click', answer(true));
  on(document.getElementById('no'), 'click', answer(false));
  if (document.getElementById('back')) {
    on(document.getElementById('back'), 'click', function (event) {
      if (online && window.history.length > 1) {
        event.preventDefault();
        window.history.back();
      }
    });
  }
  on(document, 'click', function (event) {
    if (!online) { event.preventDefault(); }
  });
  on(document, 'touchstart mousedown keydown', touched);
  window.addEventListener('pageshow', function (event) {
    if (event.persisted) { location.reload(); } // kept from before, so its values are old
  }, false);
  prepareMap();
  showAll();
  touched();
  if (key) { connect(); }
}());
