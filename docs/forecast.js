// 재고 예측 계산. 화면과 분리해 node로 테스트한다 (tests/forecast.test.js).
(function (root) {
  const DAY = 864e5, add = (d, n) => new Date(Date.parse(d) + n * DAY).toISOString().slice(0, 10);
  const norm = s => String(s ?? "").normalize("NFC").toLowerCase().replace(/\s/g, "").replace(/[×*]/g, "x");
  const id = r => [r.site, r.vendor, r.item].map(norm).join("|");

  // inv: 재고 엑셀, rows: BL 조회 결과, opt: {today, days, delay}
  function forecast(inv, rows, { today, days = 60, delay = 0, lead: fixed = null, sailed = false }) {
    const bls = new Map(rows.map(r => [r.bl, r])), last = add(today, days);
    const off = new Set((inv.off || []).map(o => norm(o.site) + "|" + o.date));
    const works = (d, site) => {
      const w = new Date(d).getUTCDay();
      return !(w == 6 && !inv.sat || w == 0 && !inv.sun || off.has("|" + d) || off.has(norm(site) + "|" + d));
    };
    const leads = Object.fromEntries(Object.entries(inv.lead || {}).map(([k, v]) => [norm(k), v]));
    const plan = new Map();
    for (const p of inv.plan || []) { const k = id(p) + "|" + p.date; plan.set(k, (plan.get(k) || 0) + p.qty); }

    // 입고 한 줄 -> 사용 가능일. 지연 가정은 아직 오지 않은 것에만 더한다
    const slip = (d, late) => late || d > today ? add(d, delay) : d;
    function arrival(l) {
      const r = l.bl && bls.get(l.bl), etd = r && r.etd || l.etd;
      const a = { ...l, late: false, src: "엑셀", gone: !!l.bl && !(etd > today) };
      // 세부스케줄의 ETA는 항구 도착일, 입고예정 시트의 날짜는 공장 입고일이다
      if (!l.bl && !l.po) return { ...a, src: "입고예정일", ready: l.eta && slip(l.eta), plain: l.eta };
      const lead = fixed ?? leads[norm(l.site)] ?? leads[""] ?? 3;
      if (r && r.ata) return { ...a, src: "ATA", port: r.ata, ready: add(r.ata, lead), plain: add(r.ata, lead) };
      let port = l.eta;
      if (r && r.checked && r.eta) {
        a.src = "ETA"; port = r.eta;
        // 실시간 조회되는데 ETA가 지나도 도착 기록이 없으면 아직 안 온 것으로 본다
        if (port < today) { port = today; a.late = true; }
      }
      if (!port) return { ...a, problem: "ETA 없음" };
      return { ...a, port, ready: slip(add(port, lead), a.late), plain: add(port, lead) };
    }

    const known = new Set(inv.stock.map(id)), coming = new Map(), unmatched = [], assumed = [];
    for (const l of inv.lines || []) {
      const a = arrival(l);
      if (sailed && !a.gone) continue;
      if (!known.has(id(l))) a.problem = "재고표에 없는 품목";
      else if (l.qty == null) a.problem = "수량 없음";
      if (a.problem) { if (!a.plain || a.plain >= today) unmatched.push(a); continue; }
      coming.set(id(l), [...(coming.get(id(l)) || []), a]);
    }

    const items = inv.stock.map(s => {
      const k = id(s), got = [], byDay = new Map();
      for (const a of coming.get(k) || []) {
        let d = a.ready;
        if (a.plain <= s.date) {                    // 기준일까지 들어온 물량은 현재고에 포함
          if (!(a.plan > s.date)) continue;         // 단, 엑셀 일자별 표에 기준일 뒤 입고로 잡혀 있으면 그날 더한다
          d = a.plan;
        }
        for (let i = 0; i < 31 && !works(d, s.site); i++) d = add(d, 1);
        if (d > last) continue;
        if (a.src != "ATA" && d <= today) assumed.push({ ...a, ready: d });
        got.push({ ...a, ready: d }); byDay.set(d, (byDay.get(d) || 0) + a.qty);
      }
      let bal = s.qty; const all = [];
      for (let d = s.date; d <= last; d = add(d, 1)) {
        let inn = 0, use = 0; const open = bal;
        if (d > s.date) { inn = byDay.get(d) || 0; use = plan.get(k + "|" + d) ?? (works(d, s.site) ? (s.month || {})[d.slice(0, 7)] ?? s.use ?? 0 : 0); bal = bal + inn - use; }
        all.push({ date: d, open, in: inn, use, bal });
      }
      const line = all.filter(x => x.date >= today), safe = s.safe || 0;
      return { ...s, key: k, safe, line, got: got.filter(g => g.ready > today).sort((a, b) => a.ready.localeCompare(b.ready)),
        ...judge(line, x => x.bal, safe) };
    });
    return { items, unmatched, assumed, today, last };
  }

  function judge(line, f, safe) {
    const short = line.find(x => f(x) < 0)?.date || null, low = safe > 0 ? line.find(x => f(x) < safe)?.date || null : null;
    const min = line.reduce((m, x) => !m || f(x) < f(m) ? x : m, null);
    return { short, low, min: min && { date: min.date, bal: f(min) }, state: short ? "short" : low ? "low" : "ok" };
  }

  // 여러 품목을 합칠 때 한 품목의 부족분이 다른 품목의 여유에 가려지지 않게 0 미만은 0으로 더한다
  function group(items, by) {
    if (by == "item") return items.map(x => ({ ...x, name: x.item, sub: [x.vendor, x.site], parts: [x] }));
    const m = new Map(), rank = { short: 0, low: 1, ok: 2 };
    for (const x of items) { const k = (by == "all" ? "" : norm(x[by])) + "|" + x.unit; m.set(k, [...(m.get(k) || []), x]); }
    return [...m.entries()].map(([key, p]) => {
      const dates = p.reduce((a, x) => x.line.length > a.length ? x.line : a, []).map(x => x.date);
      const at = p.map(x => new Map(x.line.map(l => [l.date, l])));
      const line = dates.map(date => { const t = { date, open: 0, in: 0, use: 0, bal: 0 };
        for (const q of at) { const l = q.get(date); if (l) { t.open += Math.max(0, l.open); t.in += l.in; t.use += l.use; t.bal += Math.max(0, l.bal); } } return t; });
      const first = f => p.map(x => x[f]).filter(Boolean).sort()[0] || null, safe = p.reduce((a, x) => a + x.safe, 0);
      return { key, name: by == "all" ? "전체 합계" : p[0][by] || "미지정", sub: p.length == 1 ? [p[0].item, by == "site" ? p[0].vendor : p[0].site] : [by == "all" ? `${p.length}개 업체·품목` : `${p.length}개 품목`], unit: p[0].unit, safe, line, parts: p,
        got: p.flatMap(x => x.got).sort((a, b) => a.ready.localeCompare(b.ready)), short: first("short"), low: first("low"),
        min: judge(line, x => x.bal, 0).min, date: p.map(x => x.date).sort()[0], state: p.map(x => x.state).sort((a, b) => rank[a] - rank[b])[0] };
    });
  }
  const api = { forecast, group, add, norm };
  if (typeof module == "object") module.exports = api; else root.FC = api;
})(this);
