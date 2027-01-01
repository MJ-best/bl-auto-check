// node --test tests/forecast.test.js
const t = require("node:test"), eq = require("node:assert").deepEqual, { forecast, group } = require("../docs/forecast.js");
// 2027-01-04는 월요일
const S = x => ({ site: "가", vendor: "V", item: "P 1", unit: "kg", date: "2027-01-04", qty: 100, use: 10, safe: 30, ...x });
const run = (inv, rows = [], o = {}) => forecast({ lead: { "": 3 }, stock: [S()], ...inv }, rows, { today: "2027-01-04", days: 30, ...o });
const L = x => ({ bl: "SS1", site: "가", vendor: "v", item: "p1", qty: 50, eta: "2027-01-05", ...x });
const at = (r, d, i = 0) => r.items[i].line.find(l => l.date == d).bal;

t.test("평일만 사용하고 소진일을 찾는다", () => {
  const r = run({});
  eq([at(r, "2027-01-08"), at(r, "2027-01-10"), at(r, "2027-01-11")], [60, 60, 50]);
  eq([r.items[0].low, r.items[0].short, r.items[0].state], ["2027-01-14", "2027-01-19", "short"]);
});
t.test("ATA > 조회 ETA > 엑셀 ETA 순으로 쓰고 소요일을 더한다", () => {
  const day = rows => run({ lines: [L()] }, rows).items[0].got[0].ready;
  eq(day([]), "2027-01-08");
  eq(day([{ bl: "SS1", checked: "x", eta: "2027-01-11" }]), "2027-01-14");
  eq(day([{ bl: "SS1", checked: "x", eta: "2027-01-11", ata: "2027-01-10" }]), "2027-01-13");
});
t.test("사용 가능일이 주말이면 다음 근무일", () => eq(run({ lines: [L({ eta: "2027-01-06" })] }).items[0].got[0].ready, "2027-01-11"));
t.test("기준일까지 들어온 물량은 두 번 세지 않는다", () => {
  eq(run({ lines: [L({ eta: "2026-12-30" })] }).items[0].got, []);
  eq(run({ lines: [L()] }, [{ bl: "SS1", checked: "x", eta: "2026-12-30", ata: "2026-12-31" }]).items[0].got, []);
});
t.test("ETA가 지났는데 도착 기록이 없으면 오늘 도착으로 본다", () => {
  const a = run({ lines: [L()] }, [{ bl: "SS1", checked: "x", eta: "2026-12-20" }]).items[0].got[0];
  eq([a.late, a.ready], [true, "2027-01-07"]);
});
t.test("지연 가정은 도착하지 않은 BL에만", () => {
  eq(run({ lines: [L()] }, [], { delay: 7 }).items[0].got[0].ready, "2027-01-15");
  eq(run({ lines: [L()] }, [{ bl: "SS1", checked: "x", ata: "2027-01-04" }], { delay: 7 }).items[0].got[0].ready, "2027-01-07");
});
t.test("일별 계획과 휴일, 입고지별 소요일", () => {
  const r = run({ plan: [S({ date: "2027-01-05", qty: 40 })], off: [{ date: "2027-01-06", site: "" }], lead: { "": 3, "가": 1 }, lines: [L({ eta: "2027-01-06" })] });
  eq([at(r, "2027-01-05"), at(r, "2027-01-06"), at(r, "2027-01-07")], [60, 60, 100]);
});
t.test("연결되지 않는 품목은 따로 알린다", () => {
  const r = run({ lines: [L({ item: "없는 것" }), L({ qty: null }), L({ bl: "", eta: "2027-01-07" })] });
  eq(r.unmatched.map(x => x.problem), ["재고표에 없는 품목", "수량 없음"]);
  eq(r.items[0].got[0].ready, "2027-01-07");
});
t.test("예정일이 지난 미확인 입고는 들어온 것으로 세되 따로 알린다", () => {
  const r = run({ stock: [S({ date: "2026-12-28" })], lines: [L({ eta: "2026-12-28" })] }, [], { delay: 7 });
  eq([r.assumed.length, r.items[0].line[0].bal], [1, 100]);
});
t.test("일자별 표에 잡힌 입고, 월별 사용량, 소요일 지정, 출항 확정만", () => {
  const p = L({ eta: "2027-01-02", plan: "2027-01-05" });
  eq(run({ lines: [p] }, [], { lead: 0 }).items[0].got[0].ready, "2027-01-05");
  eq(run({ lines: [L({ eta: "2027-01-06" })] }, [], { lead: 0 }).items[0].got[0].ready, "2027-01-06");
  eq(at(run({ stock: [S({ month: { "2027-01": 20 } })] }), "2027-01-05"), 80);
  const s = run({ lines: [L({ etd: "2027-01-01" }), L({ bl: "", po: "B" }), L({ bl: "SS2", etd: "2027-01-09" })] }, [], { sailed: true });
  eq(s.items[0].got.length, 1);
  eq(run({ lines: [L({ bl: "", po: "B" })] }).items[0].got[0].ready, "2027-01-08");
});
t.test("합계에서 한 품목의 부족이 가려지지 않는다", () => {
  const r = run({ stock: [S({ qty: 0, use: 10 }), S({ item: "P2", qty: 1000, use: 0 })] }), g = group(r.items, "vendor");
  eq([g.length, g[0].state, g[0].line.at(-1).bal], [1, "short", 1000]);
});
t.test("오래된 기준일은 오늘까지 사용량으로 굴린다", () => eq(at(run({ stock: [S({ date: "2026-12-31" })] }), "2027-01-04"), 80));
