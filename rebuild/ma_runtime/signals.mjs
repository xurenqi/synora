import fs from 'node:fs';
import {configureMACues, maSignals, maCues, remember, reinforce, retentionOf} from './dsh_ma.mjs';
function rankDesc(arr, key) {
  return arr
    .filter((x) => x[key] > 1e-12)
    .sort((a, b) => b[key] - a[key] || a.id.localeCompare(b.id));
}

// Rebuild the per-source DSH contribution from version-checked, durable feedback.
function retentions(rows, feedback, now) {
  const values = {};
  if (!feedback) return values;
  for (const row of rows) {
    const receipts = feedback[row.id];
    if (!receipts?.length) continue;
    const item = remember({}, {text:row.text, source:'chat'});
    if (!item) continue;
    item.createdAt = item.updatedAt = row.day * 86400000;
    let confirmed = false;
    for (const receipt of receipts) {
      if (receipt.reward === 2) {
        reinforce(item, receipt.created * 1000);
        confirmed = true;
      } else if (receipt.reward === -2) {
        item.stabilityHours = Math.max(.5, item.stabilityHours * .6);
      }
    }
    if (confirmed) values[row.id] = retentionOf(item, now);
  }
  return values;
}

function handleMaSignalsBatch(packet) {
  configureMACues(packet.cues??null);
  const { rows, queries, halfLifeDays = 30, topK = 20 } = packet;
  const sortedRows = [...rows].sort((a, b) => a.day - b.day || (packet.tokenizer ? 0 : a.id.localeCompare(b.id)));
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
      groundingA: rankDesc(sigs, "A").slice(0, 1).map(r => ({score:r.A, day:r.day})),
      pools,
    });
  }
  return {
    retentions: retentions(rows, packet.feedback, packet.now),
    previousCues: (packet.previous || []).map(t => maCues(t)),
    node_version: process.version,
    cuesByRow,
    results,
  };
}

process.stdout.write(JSON.stringify(handleMaSignalsBatch(JSON.parse(fs.readFileSync(0, 'utf8')))));
