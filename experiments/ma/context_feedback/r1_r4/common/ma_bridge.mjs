import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  HybridMA,
  maCues,
  maSignals,
  remember,
  reinforce,
  retrievalInducedForgetting,
  retentionOf,
  retrieve,
  ripple,
  sweep,
  list,
} from '../../../../../rebuild/ma_runtime/dsh_ma.mjs';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const DSH_MA_PATH = path.resolve(__dirname, '../../../../../rebuild/ma_runtime/dsh_ma.mjs');

function dshSha256() {
  return crypto.createHash('sha256').update(fs.readFileSync(DSH_MA_PATH)).digest('hex');
}

function rankDesc(arr, key) {
  return arr
    .filter((x) => x[key] > 1e-12)
    .sort((a, b) => b[key] - a[key] || a.id.localeCompare(b.id));
}

function handleMaSignalsBatch(packet) {
  const { rows, queries, halfLifeDays = 30, topK = 20 } = packet;
  const sortedRows = [...rows].sort((a, b) => a.day - b.day || a.id.localeCompare(b.id));
  const cuesByRow = Object.fromEntries(sortedRows.map((r) => [r.id, maCues(r.text)]));
  const results = [];
  for (const q of queries) {
    const day = Number.isFinite(q.day) ? q.day : (sortedRows.at(-1)?.day ?? 0) + 1;
    const context = q.context || '';
    const visible = new Set(q.visible || []);
    const activeRows = sortedRows.filter((r) => r.day <= day);
    const sigs = maSignals(activeRows, q.q, context, day, halfLifeDays);
    const filtered = sigs.filter((s) => !visible.has(s.id));
    const pools = {};
    for (const mode of ['B', 'A', 'G', 'P']) {
      pools[mode] = rankDesc(filtered, mode)
        .slice(0, topK)
        .map((x) => ({
          id: x.id,
          score: x[mode],
          B: x.B,
          A: x.A,
          G: x.G,
          P: x.P,
          direct: x.direct,
          via: x.via,
          day: x.day,
        }));
    }
    results.push({
      qid: q.qid,
      cues: maCues(q.q),
      pools,
    });
  }
  return {
    dsh_ma_sha256: dshSha256(),
    node_version: process.version,
    cuesByRow,
    results,
  };
}

function handleMaCuesBatch(packet) {
  const { texts } = packet;
  return {
    dsh_ma_sha256: dshSha256(),
    cues: texts.map((t) => maCues(t)),
  };
}

/**
 * Deterministic DSH episode lifecycle simulator for R4.
 * Runs verbatim remember / reinforce / retrievalInducedForgetting / retentionOf / sweep
 * using explicit simulated timestamps (ms), without mutating any production store.
 */
function handleDshSimulate(packet) {
  const { events, actions, baseEpochMs = Date.UTC(2026, 0, 1) } = packet;
  const HOUR_MS = 3600 * 1000;
  const DAY_MS = 24 * HOUR_MS;
  const st = {};
  const idToDsh = new Map();
  const dshToId = new Map();
  const confirmedReceipts = new Set();

  // Populate initial DSH brain using remember(), then align timestamps to event.day
  for (const ev of events) {
    const it = remember(st, { text: ev.text, source: ev.source || 'chat' });
    if (it) {
      const ts = baseEpochMs + ev.day * DAY_MS;
      it.createdAt = ts;
      it.updatedAt = ts;
      it.lastRecalledAt = 0;
      idToDsh.set(ev.id, it.id);
      dshToId.set(it.id, ev.id);
    }
  }

  const findDsh = (refId) => {
    const did = idToDsh.get(refId);
    if (!did) return null;
    const live = (st.brain?.items || []).find((x) => x.id === did);
    if (live) return { item: live, archived: false };
    const arch = (st.brain?.archive || []).find((x) => x.id === did);
    if (arch) return { item: arch, archived: true };
    return null;
  };

  const snapshots = [];
  for (const act of actions) {
    const now = baseEpochMs + act.day * DAY_MS;
    if (act.op === 'observe') {
      const ev = act.event;
      const it = remember(st, { text: ev.text, source: ev.source || 'chat' });
      if (it) {
        it.createdAt = now;
        it.updatedAt = now;
        idToDsh.set(ev.id, it.id);
        dshToId.set(it.id, ev.id);
      }
    } else if (act.op === 'reinforce') {
      const found = findDsh(act.id);
      if (found) {
        if (act.receipt) {
          if (confirmedReceipts.has(act.receipt)) continue;
          confirmedReceipts.add(act.receipt);
        }
        reinforce(found.item, now);
        if (act.rif) {
          retrievalInducedForgetting(st, found.item, now, act.rifFactor ?? 0.88);
        }
      }
    } else if (act.op === 'suppress') {
      const found = findDsh(act.id);
      if (found) {
        const factor = act.factor ?? 0.65;
        found.item.stabilityHours = Math.max(0.5, (Number(found.item.stabilityHours) || 10) * factor);
        found.item.missCount = (Number(found.item.missCount) || 0) + 1;
      }
    } else if (act.op === 'sweep') {
      sweep(st, now);
    } else if (act.op === 'snapshot') {
      const items = {};
      for (const [refId] of idToDsh.entries()) {
        const found = findDsh(refId);
        if (found) {
          items[refId] = {
            retention: retentionOf(found.item, now),
            stabilityHours: found.item.stabilityHours,
            salience: found.item.salience,
            tier: found.item.tier,
            hits: found.item.hits,
            recallCount: found.item.recallCount,
            missCount: found.item.missCount,
            archived: found.archived,
          };
        }
      }
      snapshots.push({ tag: act.tag, day: act.day, items });
    }
  }

  return {
    dsh_ma_sha256: dshSha256(),
    node_version: process.version,
    snapshots,
  };
}

const raw = fs.readFileSync(0, 'utf8');
const packet = JSON.parse(raw);
let out;
if (packet.op === 'ma_signals_batch') {
  out = handleMaSignalsBatch(packet);
} else if (packet.op === 'ma_cues_batch') {
  out = handleMaCuesBatch(packet);
} else if (packet.op === 'dsh_simulate') {
  out = handleDshSimulate(packet);
} else if (packet.op === 'info') {
  out = { dsh_ma_sha256: dshSha256(), node_version: process.version };
} else {
  throw new Error(`Unsupported op: ${packet.op}`);
}
process.stdout.write(JSON.stringify(out));
