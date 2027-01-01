// '재고 예측' 화면. 계산은 forecast.js가 한다.
const Inv = (() => {
  let inv, rows = [], R, G = [], opt = { by: "item", site: "", days: 60, delay: 0, lead: "", sailed: "" }, openKeys = new Set();
  const fmt = n => (Math.abs(n) < 1000 ? Math.round(n * 10) / 10 : Math.round(n)).toLocaleString("ko-KR"), md = d => d ? `${+d.slice(5, 7)}/${+d.slice(8)}` : "-";
  const WD = "일월화수목금토", wd = d => WD[new Date(d).getUTCDay()], left = d => gap(today, d);
  const TAG = { short: ["소진 예상", "late"], low: ["안전재고 미달", "warn"], ok: ["여유", "early"] };
  const when = d => left(d) <= 0 ? "오늘" : `${left(d)}일 후`;

  function calc() {
    R = FC.forecast(inv, rows, { today, days: opt.days, delay: opt.delay, lead: opt.lead === "" ? null : +opt.lead, sailed: !!opt.sailed });
    G = FC.group(R.items.filter(x => !opt.site || x.site == opt.site), opt.by);
    const o = { short: 0, low: 1, ok: 2 };
    G.sort((a, b) => o[a.state] - o[b.state] || (a.short || a.low || "9").localeCompare(b.short || b.low || "9") || a.name.localeCompare(b.name, "ko"));
  }
  function render() {
    if (!inv) { $("vInv").innerHTML = `<div class="panel empty"><b>아직 재고 자료가 없습니다</b><p class="sub" style="margin-top:8px">조회용 PC의 private 폴더에 <b>재고.xlsx</b>를 넣으면 10분 안에 표시됩니다.</p></div>`; return; }
    // 규격 구분이 없는 자료면 공급사별로 본다
    const specs = new Set(inv.stock.map(s => FC.norm(s.item))).size > 1; if (!specs && opt.by == "item") opt.by = "vendor";
    calc();
    const n = s => R.items.filter(x => (!opt.site || x.site == opt.site) && x.state == s).length;
    const sites = [...new Set(inv.stock.map(s => s.site))].filter(Boolean), base = inv.stock.map(s => s.date).sort()[0], age = gap(base, today);
    const late = R.items.flatMap(x => x.got).filter(a => a.late), lateBl = new Set(late.map(a => a.bl)).size;
    const notes = [age > 3 && `현재고 기준일이 ${age}일 전(${md(base)})인 품목이 있습니다. 그 뒤는 사용량으로 추정했습니다.`,
      lateBl && `ETA가 지났는데 도착 기록이 없는 BL ${lateBl}건은 오늘 도착하는 것으로 계산했습니다.`,
      R.assumed.length && `기준일 이후 예정일이 지난 ${R.assumed.length}건(${fmt(R.assumed.reduce((a, x) => a + x.qty, 0))} ${inv.stock[0].unit})은 입고된 것으로 계산했습니다. 아래에서 확인해 주세요.`].filter(Boolean);
    const sel = (id, label, v, o) => `<label>${label}<select data-o="${id}">${o.map(([k, t]) => `<option value="${esc(k)}"${String(k) == String(v) ? " selected" : ""}>${esc(t)}</option>`).join("")}</select></label>`;
    $("vInv").innerHTML = `${notes.length ? `<p class="note">${notes.join(" ")}</p>` : ""}
<div class="flt">${sel("by", "묶어 보기", opt.by, [...(specs ? [["item", "품목·규격"]] : []), ["all", "전체 합계"], ["vendor", "공급사"], ["site", "입고지"]])}${sel("site", "입고지", opt.site, [["", "전체"], ...sites.map(s => [s, s])])}${sel("days", "기간", opt.days, [[30, "30일"], [60, "60일"], [90, "90일"]])}${sel("delay", "도착 지연 가정", opt.delay, [[0, "없음"], [3, "3일"], [7, "7일"], [14, "14일"]])}${sel("lead", "도착 후 입고까지", opt.lead, [["", `기본 (${inv.lead[""] ?? 3}일)`], [0, "당일"], [1, "1일"], [2, "2일"], [3, "3일"]])}${sel("sailed", "입고 범위", opt.sailed, [["", "출항 예정 포함"], ["1", "출항 확정만"]])}</div>
<div class="kpi"><div><b>${n("short")}</b>소진 예상 품목</div><div><b>${n("low")}</b>안전재고 미달</div><div><b>${n("ok")}</b>여유</div></div>
<div class="panel">${G.map(card).join("") || '<p class="empty">해당하는 품목이 없습니다.</p>'}</div>
${miss()}
<p class="sub" style="margin-top:12px">예측재고 = 전일 재고 + 입고 − 사용량. 엑셀에 적지 않은 발주는 반영되지 않습니다.</p>`;
    $("vInv").querySelectorAll("details[data-k][open]").forEach(draw);
  }
  function card(g) {
    const [t, c] = TAG[g.state], now = g.line[0], next = g.got[0];
    return `<details data-k="${esc(g.key)}"${openKeys.has(g.key) ? " open" : ""}><summary><div><div class="top"><span class="bl">${esc(g.name)}</span><span class="tag ${c}">${t}</span></div><p class="sub">${esc(g.sub.filter(Boolean).join(" · "))}</p></div>
<div class="dates"><div><span>오늘 재고</span>${now ? fmt(now.bal) : "-"} ${esc(g.unit)}</div><div><span>${g.short ? "소진 예상일" : g.low ? "안전재고 미달일" : "가장 적은 날"}</span>${g.short || g.low ? `${md(g.short || g.low)} <em>${when(g.short || g.low)}</em>` : g.min ? `${md(g.min.date)} <em>${fmt(g.min.bal)}</em>` : "-"}</div><div><span>다음 입고</span>${next ? `${md(next.ready)} <em>+${fmt(g.got.reduce((t, a) => t + (a.ready == next.ready ? a.qty : 0), 0))}</em>` : "없음"}</div></div></summary><div class="more"></div></details>`;
  }
  function miss() {
    const a = [...R.unmatched, ...R.assumed.map(x => ({ ...x, problem: `${md(x.ready)} 입고로 계산, 실제 입고 미확인` }))], b = inv.bad || []; if (!a.length && !b.length) return "";
    return `<h2>확인이 필요한 자료</h2><div class="panel"><details><summary><b>예측에서 빠졌거나 확인할 항목 ${a.length + b.length}건</b></summary><div class="more"><ul>${a.map(x => `<li>${esc(x.bl || "BL 없음")} · ${esc([x.po && "PO " + x.po, x.site, x.vendor, x.item].filter(Boolean).join(" / ") || "품목 미기재")} · ${x.qty == null ? "" : fmt(x.qty) + " · "}${esc(x.problem)}</li>`).join("")}${b.map(x => `<li>${esc(x)}</li>`).join("")}</ul></div></details></div>`;
  }
  function draw(el) {
    const g = G.find(x => x.key == el.dataset.k), box = el.querySelector(".more"); if (!g || !g.line.length) return;
    const single = g.parts.length == 1, lack = (single && g.low ? `<p>${md(g.low)}에 안전재고 아래로 내려갑니다.</p>` : "") + (single && g.min.bal < 0 ? `<p>${md(g.min.date)}에 최대 <b>${fmt(-g.min.bal)} ${esc(g.unit)}</b> 부족합니다.</p>` : "");
    box.innerHTML = `${lack}<div class="chart" tabindex="0" role="group" aria-label="${esc(g.name)} 일일 예측재고 그래프. 좌우 화살표로 날짜를 옮깁니다."></div>
${single ? "" : `<b>품목별</b><ul>${g.parts.map(p => `<li>${esc([p.item, opt.by == "vendor" ? p.site : opt.by == "site" ? p.vendor : p.vendor + " " + p.site].filter(Boolean).join(" · "))}: ${TAG[p.state][0]}${p.short || p.low ? ` (${md(p.short || p.low)})` : ""}</li>`).join("")}</ul>`}
<b>입고 예정</b>${g.got.length ? `<div class="tw"><table><thead><tr><th>사용 가능일</th><th>BL</th>${single ? "" : `<th>${opt.by == "vendor" ? "품목" : "공급사"}</th>`}<th>근거</th><th class="n">수량</th></tr></thead><tbody>${g.got.map(a => `<tr><td>${md(a.ready)} (${wd(a.ready)})</td><td>${esc(a.bl || (a.po ? "BL 없음" : "-"))}${a.po ? `<br><span class="sub">PO ${esc(a.po)}</span>` : ""}</td>${single ? "" : `<td>${esc(opt.by == "vendor" ? a.item : a.vendor)}</td>`}<td>${esc(a.bl || a.po ? a.src == "엑셀" ? "엑셀 ETA" : a.src : a.src)}${a.port ? " " + md(a.port) : ""}${a.late ? ' <span class="tag warn">도착 미확인</span>' : ""}</td><td class="n">${fmt(a.qty)}</td></tr>`).join("")}</tbody></table></div>` : '<p class="sub">기간 안에 예정된 입고가 없습니다.</p>'}
<details class="day"><summary><b>일자별 표</b></summary><div class="tw"><table><thead><tr><th>날짜</th><th class="n">입고</th><th class="n">사용</th><th class="n">예측재고</th></tr></thead><tbody>${g.line.map(l => `<tr${l.bal < 0 ? ' class="neg"' : ""}><td>${md(l.date)} (${wd(l.date)})</td><td class="n">${l.in ? "+" + fmt(l.in) : "-"}</td><td class="n">${l.use ? fmt(l.use) : "-"}</td><td class="n">${fmt(l.bal)}</td></tr>`).join("")}</tbody></table></div></details>`;
    chart(box.querySelector(".chart"), g);
  }
  function chart(el, g) {
    const L = g.line, W = Math.max(280, el.clientWidth), H = 220, l = 52, r = 10, t = 20, b = 24;
    let lo = Math.min(0, ...L.map(x => x.bal)), hi = Math.max(g.safe, 1, ...L.map(x => x.bal));
    const raw = (hi - lo) / 4, p = 10 ** Math.floor(Math.log10(raw)), step = [1, 2, 2.5, 5, 10].map(k => k * p).find(k => k >= raw);
    lo = Math.floor(lo / step) * step; hi = Math.ceil(hi / step) * step;
    const x = i => l + (W - l - r) * i / Math.max(1, L.length - 1), y = v => t + (H - t - b) * (hi - v) / (hi - lo);
    const ticks = []; for (let v = lo; v <= hi + step / 2; v += step) ticks.push(v);
    const pts = L.map((d, i) => `${x(i).toFixed(1)},${y(d.bal).toFixed(1)}`).join(" L"), every = Math.ceil(L.length / (W < 480 ? 4 : 8));
    el.innerHTML = `<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" aria-hidden="true">${ticks.map(v => `<line x1="${l}" x2="${W - r}" y1="${y(v)}" y2="${y(v)}" stroke="var(--line)"${Math.abs(v) < step / 1e3 ? ' style="stroke:var(--sub)"' : ""}/><text x="${l - 6}" y="${y(v) + 4}" text-anchor="end">${fmt(v)}</text>`).join("")}
${L.map((d, i) => i % every ? "" : `<text x="${x(i)}" y="${H - 6}" text-anchor="${i ? "middle" : "start"}">${md(d.date)}</text>`).join("")}
<path d="M${x(0)},${y(0)} L${pts} L${x(L.length - 1)},${y(0)}Z" fill="var(--sea)" opacity=".1"/>
${g.safe ? `<line x1="${l}" x2="${W - r}" y1="${y(g.safe)}" y2="${y(g.safe)}" stroke="var(--sub)" stroke-width="1.5" stroke-dasharray="6 4"/>` : ""}
<path d="M${pts}" fill="none" stroke="var(--sea)" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>
${L.map((d, i) => d.in ? `<circle cx="${x(i)}" cy="${y(d.bal)}" r="4.5" fill="var(--sea)" stroke="var(--card)" stroke-width="2"/>` : "").join("")}
${g.safe ? `<text class="halo" x="${W - r}" y="${y(g.safe) - 6}" text-anchor="end">안전재고 ${fmt(g.safe)}</text>` : ""}
<g class="cur" visibility="hidden"><line y1="${t}" y2="${H - b}" stroke="var(--sub)"/><circle r="5" fill="var(--sea)" stroke="var(--card)" stroke-width="2"/></g></svg><div class="tip" hidden aria-live="polite"></div><p class="sub">선은 일일 예측재고(${esc(g.unit)}), 점은 입고일입니다.</p>`;
    const cur = el.querySelector(".cur"), tip = el.querySelector(".tip"); let at = 0;
    const go = i => { at = Math.max(0, Math.min(L.length - 1, i)); const d = L[at], X = x(at); cur.setAttribute("visibility", "visible");
      cur.firstChild.setAttribute("x1", X); cur.firstChild.setAttribute("x2", X); cur.lastChild.setAttribute("cx", X); cur.lastChild.setAttribute("cy", y(d.bal));
      tip.hidden = false; tip.innerHTML = `<b>${fmt(d.bal)} ${esc(g.unit)}</b><br>${md(d.date)} (${wd(d.date)})${d.in ? `<br>입고 +${fmt(d.in)}` : ""}${d.use ? `<br>사용 ${fmt(d.use)}` : ""}${g.safe ? `<br>안전재고 ${fmt(g.safe)}` : ""}`;
      tip.style.left = Math.max(0, Math.min(W - tip.offsetWidth, X > W / 2 ? X - tip.offsetWidth - 12 : X + 12)) + "px"; };
    const hide = () => { cur.setAttribute("visibility", "hidden"); tip.hidden = true; };
    el.onpointermove = el.onpointerdown = e => { const q = el.getBoundingClientRect(); go(Math.round((e.clientX - q.left - l) / (W - l - r) * (L.length - 1))); };
    el.onpointerleave = el.onblur = hide;
    el.onkeydown = e => { const k = { ArrowLeft: -1, ArrowRight: 1 }[e.key]; if (k) { e.preventDefault(); go(tip.hidden ? at : at + k); } };
  }
  function csv() {
    if (!inv) return []; calc();
    return [["날짜", "입고지", "공급사", "품목·규격", "단위", "전일 재고", "입고", "사용", "예측재고", "안전재고"],
      ...R.items.filter(x => !opt.site || x.site == opt.site).flatMap(x => x.line.map(l => [l.date, x.site, x.vendor, x.item, x.unit, l.open, l.in, l.use, l.bal, x.safe]))];
  }
  const host = $("vInv");
  host.addEventListener("change", e => { const k = e.target.dataset.o; if (!k) return; const v = e.target.value; opt[k] = k == "days" || k == "delay" ? +v : v; openKeys.clear(); render(); host.querySelector(`[data-o="${k}"]`).focus(); });
  host.addEventListener("toggle", e => { const d = e.target; if (!d.dataset.k) return; d.open ? (openKeys.add(d.dataset.k), draw(d)) : openKeys.delete(d.dataset.k); }, true);
  let w = innerWidth; addEventListener("resize", () => { if (w != innerWidth && inv && !host.hidden) { w = innerWidth; host.querySelectorAll("details[data-k][open]").forEach(draw); } });
  return { set(i, r) { if (i !== undefined) inv = i; rows = r; }, render, csv, at: () => inv && inv.at };
})();

// ?demo=1 에서 쓰는 가짜 재고
function sampleInv() {
  const S = (site, vendor, item, qty, use, safe) => ({ site, vendor, item, unit: "kg", date: today, qty, use, safe });
  const N = (bl, site, vendor, item, qty) => ({ bl, site, vendor, item, qty, eta: null });
  return { at: today + " 08:20", lead: { "": 3 }, sat: false, sun: false, off: [], plan: [], bad: [],
    stock: [S("입고지 1", "업체 A", "강종 A 0.10×22.4", 5200, 620, 3000), S("입고지 2", "업체 A", "강종 A 0.10×22.4", 9800, 410, 2500),
      S("입고지 1", "업체 B", "강종 B 0.08×18.0", 7400, 380, 3000), S("입고지 2", "업체 C", "강종 C 0.076×6.0", 16500, 240, 2000)],
    lines: [N("SSDEMO0001", "입고지 1", "업체 A", "강종 A 0.10×22.4", 18000), N("SSDEMO0005", "입고지 2", "업체 A", "강종 A 0.10×22.4", 12000),
      N("SSDEMO0003", "입고지 1", "업체 B", "강종 B 0.08×18.0", 9000), N("SSDEMO0004", "입고지 1", "업체 B", "강종 B 0.08×18.0", 9000), N("SSDEMO0006", "입고지 2", "업체 C", "강종 D 0.10×9.0", 6000)] };
}
