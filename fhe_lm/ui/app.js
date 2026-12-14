"use strict";
// The browser demo for fhe-tiny-lm. Plain JavaScript, no libraries.
// Everything shown comes from the local client process (/api/*), which holds
// the key; the right-hand panel shows the model server's own log entries.

const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g,
  (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

let keys = null;
let sent = 0;

$("#tech").addEventListener("change", (e) => document.body.classList.toggle("tech", e.target.checked));

function showError(msg) {
  const el = $("#err");
  el.textContent = msg;
  el.hidden = !msg;
}

function renderKeys(k) {
  keys = k;
  const parts = Object.entries(k.sent_mb).map(([n, mb]) => `${esc(n)} ${mb} MB`).join(" · ");
  $("#out1").innerHTML = `
    ${k.encrypted ? "" : `<p class="err">⚠ Test mode (FHE_BACKEND=plain): nothing is encrypted.</p>`}
    <div class="facts">
      <div class="fact"><b>${k.key_seconds} s</b><small>to make the key on your computer</small></div>
      <div class="fact"><b>${k.sent_total_mb} MB</b><small>of public key material sent to the server: it can lock, never unlock</small></div>
      <div class="fact good"><b>${k.secret_key_here ? "only here" : "?"}</b><small>where the secret key is</small></div>
      <div class="fact good"><b>${k.secret_key_on_server ? "YES" : "no"}</b><small>the server reports having a secret key</small></div>
    </div>
    <div class="blob techonly">${esc(k.backend)} · session ${esc(k.session)} · ${parts}</div>`;
  $("#step1").classList.add("done");
}

async function makeKeys() {
  const b = $("#btn-keys");
  b.disabled = true;
  b.textContent = "making the key …";
  try {
    const r = await fetch("/api/connect", { method: "POST" });
    const j = await r.json();
    if (!r.ok) throw new Error(j.detail || r.statusText);
    renderKeys(j);
    b.textContent = "🔑 Make a new key";
  } catch (e) {
    $("#out1").innerHTML = `<p class="err">${esc(e.message)}</p>`;
    b.textContent = "🔑 Make my key";
  } finally {
    b.disabled = false;
  }
}

function label(ch) { return ch === "." ? "end" : ch; }

function guesses(top) {
  return "next letter? " + top.map(([ch, p]) =>
    `<span class="bar"><b>${esc(label(ch))}</b><i style="width:${Math.max(4, Math.round(p * 70))}px"></i>${Math.round(p * 100)}%</span>`
  ).join("");
}

function seenEntry(ev) {
  const s = ev.server;
  const div = document.createElement("div");
  div.className = "entry";
  if (!s) {
    div.innerHTML = `<span class="tag">🔒 locked message</span> ${ev.sent_mb} MB <span class="meta">(server log entry not found)</span>`;
    return div;
  }
  const same = s.received_sha256 === ev.sha;
  const bytes = ev.sample.split(" ").slice(0, 12).join(" ");
  div.innerHTML = `
    <span class="tag">🔒 ${esc(s.received)} in</span>
    <span class="meta">· worked ${esc(s.computed_seconds)} s · ${esc(s.sent)} locked back ·</span>
    can read it: <span class="no">${s.can_decrypt ? "YES" : "no"}</span>
    <div class="bytes">${esc(bytes)} …</div>
    <div class="techonly meta">${esc(s.t)} · fingerprint ${esc(s.received_sha256)}
      <span class="match">${same ? "✓ same bytes your computer sent" : "✗ differs"}</span> · levels used ${esc(s.levels_used)}</div>`;
  return div;
}

function complete() {
  return new Promise((resolve) => {
    showError("");
    const prefix = $("#prefix").value.trim().toLowerCase();
    if (!/^[a-z]{0,8}$/.test(prefix)) { showError("Use up to 8 letters a–z."); return resolve(); }
    const go = $("#btn-go");
    go.disabled = true;
    $("#btn-keys").disabled = true;
    $("#names").innerHTML = "";
    $("#seen").innerHTML = "";
    $("#step2").classList.remove("done");
    const started = performance.now();
    let msgs = 0, mb = 0, rtt = 0;
    const done = [];
    let cur = null;

    const q = new URLSearchParams({ prefix, count: $("#count").value, temperature: $("#temp").value });
    const es = new EventSource("/api/complete?" + q);
    const finish = () => {
      es.close();
      go.disabled = false;
      $("#btn-keys").disabled = false;
      resolve();
    };
    es.onmessage = (m) => {
      const ev = JSON.parse(m.data);
      if (ev.type === "keys") {
        renderKeys(ev);
      } else if (ev.type === "name") {
        cur = document.createElement("div");
        cur.className = "name";
        cur.innerHTML = `<div class="word"><span class="typed">${esc(ev.prefix)}</span><span class="caret"></span></div><div class="guess"></div>`;
        $("#names").appendChild(cur);
      } else if (ev.type === "letter") {
        msgs += 1; mb += ev.sent_mb + ev.got_mb; rtt += ev.rtt;
        sent += 1;
        $("#c-sent").textContent = sent;
        if (ev.letter) {
          const s = document.createElement("span");
          s.className = "new";
          s.textContent = ev.letter;
          cur.querySelector(".caret").before(s);
        }
        cur.querySelector(".guess").innerHTML = guesses(ev.top);
        const seen = $("#seen");
        seen.appendChild(seenEntry(ev));
        seen.scrollTop = seen.scrollHeight;
      } else if (ev.type === "done_name") {
        cur.classList.add("finished");
        done.push(ev.name);
      } else if (ev.type === "done") {
        $("#step2").classList.add("done");
        summary(done, msgs, mb, rtt, (performance.now() - started) / 1000);
        finish();
      } else if (ev.type === "error") {
        showError(ev.message);
        finish();
      }
    };
    es.onerror = () => {
      // A 409/400 or a dropped connection: EventSource can't show the body, so ask plainly.
      showError("The connection to the demo program dropped, or another run is in progress.");
      finish();
    };
  });
}

function summary(names, msgs, mb, rtt, secs) {
  $("#out3").innerHTML = `
    <p>Your computer now shows <b>${names.map((n) => esc(n)).join(", ")}</b>. The server did all the model's work, yet:</p>
    <div class="facts">
      <div class="fact good"><b>0</b><small>letters the server could read, of everything you typed and it suggested</small></div>
      <div class="fact"><b>${msgs}</b><small>locked messages, one per letter</small></div>
      <div class="fact"><b>${mb.toFixed(1)} MB</b><small>of locked data back and forth</small></div>
      <div class="fact"><b>${(rtt / Math.max(msgs, 1)).toFixed(1)} s</b><small>per letter, about ${secs.toFixed(0)} s in total</small></div>
    </div>
    <p class="hint">The right-hand panel is the server's own log. It holds sizes, fingerprints and timings — nothing it could turn back into a letter.
      Without encryption, the same log would have to be trusted to leave things out.</p>`;
  $("#step3").classList.add("done");
}

async function typeInto(el, text) {
  el.value = "";
  for (const ch of text) { el.value += ch; await sleep(220); }
}

async function playAll() {
  const p = $("#btn-play");
  p.disabled = true;
  $("#step1").scrollIntoView({ behavior: "smooth", block: "center" });
  await sleep(900);
  await makeKeys();
  await sleep(1800);
  $("#step2").scrollIntoView({ behavior: "smooth", block: "start" });
  await sleep(700);
  await typeInto($("#prefix"), $("#prefix").value || "ka");
  await sleep(500);
  await complete();
  await sleep(1500);
  $("#step3").scrollIntoView({ behavior: "smooth", block: "center" });
  p.disabled = false;
}

$("#btn-keys").addEventListener("click", makeKeys);
$("#btn-go").addEventListener("click", complete);
$("#prefix").addEventListener("keydown", (e) => { if (e.key === "Enter" && !$("#btn-go").disabled) complete(); });
$("#btn-play").addEventListener("click", playAll);
if (new URLSearchParams(location.search).has("autoplay")) playAll();
