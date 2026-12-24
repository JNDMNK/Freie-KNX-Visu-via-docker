/* ES5 only: this must run in very old browsers. No let, no arrow functions, no newer browser APIs. */
(function () {
  'use strict';

  var REPORT_SECONDS = 15;
  var TIMEOUT_MS = 8000;

  var body = document.body;
  var runId = body.getAttribute('data-run');
  var table = document.getElementById('results');
  var summary = document.getElementById('summary');
  var started = new Date().getTime();
  var cells = {};
  var results = {};
  var checks = {};
  var reportTimer = null;

  function show(name, value) {
    var row;
    var label;
    results[name] = String(value).substring(0, 300);
    if (!cells[name]) {
      row = document.createElement('tr');
      label = document.createElement('td');
      label.className = 'name';
      label.appendChild(document.createTextNode(name));
      cells[name] = document.createElement('td');
      row.appendChild(label);
      row.appendChild(cells[name]);
      table.appendChild(row);
    }
    cells[name].innerHTML = '';
    cells[name].appendChild(document.createTextNode(results[name]));
  }

  function summarize() {
    var failed = [];
    var open = [];
    var name;
    for (name in checks) {
      if (checks.hasOwnProperty(name)) {
        if (checks[name] === 'bad') { failed.push(name); }
        if (checks[name] === 'open') { open.push(name); }
      }
    }
    var text = 'OK: alle Prüfungen bestanden';
    var style = 'summary ok';
    if (failed.length) {
      text = 'FEHLER: ' + failed.join(', ');
      style = 'summary bad';
    } else if (open.length) {
      text = 'Offen: ' + open.join(', ');
      style = 'summary';
    }
    summary.innerHTML = '';
    summary.appendChild(document.createTextNode(text));
    summary.className = style;
    results.Gesamt = text;
  }

  function begin(name, text) {
    checks[name] = 'open';
    show(name, text);
  }

  function finish(name, ok, text) {
    checks[name] = ok ? 'ok' : 'bad';
    show(name, (ok ? 'OK' : 'FEHLER') + (text ? ' (' + text + ')' : ''));
    summarize();
    reportSoon();
  }

  function request(method, url, payload, done) {
    var xhr = new XMLHttpRequest();
    xhr.open(method, url, true);
    xhr.timeout = TIMEOUT_MS;
    xhr.onreadystatechange = function () {
      if (xhr.readyState === 4 && done) {
        done(xhr.status >= 200 && xhr.status < 300, xhr.status);
      }
    };
    if (payload) { xhr.setRequestHeader('Content-Type', 'application/json'); }
    xhr.send(payload || null);
  }

  function showSizes() {
    show('Nutzbare Fläche', window.innerWidth + ' x ' + window.innerHeight + ' px');
    show('Bildschirm', screen.width + ' x ' + screen.height + ' px');
    show('Pixelverhältnis', window.devicePixelRatio || 'unbekannt');
  }

  function report() {
    var seconds = Math.round((new Date().getTime() - started) / 1000);
    show('Seite offen seit', seconds + ' s');
    request('POST', '/panel/test/report', JSON.stringify({ run_id: runId, results: results }));
  }

  function reportSoon() {
    if (reportTimer) { clearTimeout(reportTimer); }
    reportTimer = setTimeout(report, 500);
  }

  function browserVersion() {
    var match = /(?:Chrome|Chromium)\/([0-9.]+)/.exec(navigator.userAgent);
    return match ? 'Chromium ' + match[1] : 'siehe unten';
  }

  function testImage(id, name) {
    var image = document.getElementById(id);
    function check() { finish(name, image.naturalWidth > 0, ''); }
    begin(name, 'lädt');
    if (image.complete) {
      check();
    } else {
      image.onload = check;
      image.onerror = check;
    }
  }

  function testPolling() {
    var name = 'Abfrage (Polling)';
    begin(name, 'läuft');
    request('GET', '/panel/test/ping?t=' + started, null, function (ok, status) {
      finish(name, ok, ok ? '' : 'Status ' + status);
    });
  }

  function testSocket() {
    var name = 'WebSocket';
    var settled = false;
    var socket;
    var sentAt;
    function settle(ok, text) {
      if (settled) { return; }
      settled = true;
      finish(name, ok, text);
    }
    begin(name, 'verbindet');
    if (!window.WebSocket) {
      settle(false, 'nicht vorhanden');
      return;
    }
    try {
      socket = new WebSocket(
        (location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/panel/test/ws'
      );
    } catch (error) {
      settle(false, 'blockiert');
      return;
    }
    socket.onopen = function () {
      sentAt = new Date().getTime();
      socket.send(runId);
    };
    socket.onmessage = function (event) {
      settle(event.data === runId, (new Date().getTime() - sentAt) + ' ms');
      socket.close();
    };
    socket.onerror = function () { settle(false, 'keine Verbindung'); };
    socket.onclose = function () { settle(false, 'getrennt'); };
    setTimeout(function () { settle(false, 'keine Antwort'); }, TIMEOUT_MS);
  }

  function testTouch() {
    var name = 'Touch';
    var target = document.getElementById('touch');
    var sawTouch = false;
    begin(name, 'bitte auf das Feld tippen');
    target.addEventListener('touchstart', function () { sawTouch = true; }, false);
    target.addEventListener('click', function () {
      target.className = 'touch done';
      finish(name, true, sawTouch ? 'Touch-Ereignis' : 'nur Klick-Ereignis');
    }, false);
  }

  function supportsFlex() {
    return document.createElement('div').style.flexBasis !== undefined ? 'ja' : 'nein';
  }

  function storageWorks() {
    try {
      window.localStorage.setItem('knxvisu-test', '1');
      window.localStorage.removeItem('knxvisu-test');
      return 'ja';
    } catch (error) {
      return 'nein';
    }
  }

  document.getElementById('agent').appendChild(document.createTextNode(navigator.userAgent));
  show('Browser', browserVersion());
  showSizes();
  testSocket();
  testPolling();
  testTouch();
  testImage('img-png', 'Bild PNG');
  testImage('img-jpg', 'Bild JPG');
  testImage('img-svg', 'Bild SVG');
  show('Flexbox', supportsFlex());
  show('Lokaler Speicher', storageWorks());
  show('Im Rahmen eingebettet', window.top !== window.self ? 'ja' : 'nein');
  show('Uhrzeit am Panel', new Date().toString());
  summarize();
  reportSoon();

  window.onresize = function () {
    showSizes();
    reportSoon();
  };
  setInterval(report, REPORT_SECONDS * 1000);
}());
