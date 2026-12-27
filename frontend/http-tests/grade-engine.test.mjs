import test from 'node:test';
import assert from 'node:assert/strict';
import { createQuickDraft, calculate, requiredFinal, applyWhatIf, validateDraft } from '../src/features/grades/gradeEngine.mjs';

function quick(...scores) {
  const d = createQuickDraft({ example: true });
  d.groups.forEach((g, i) => g.score = scores[i] ?? null);
  return d;
}
function one(score = null, max = 100) {
  const d = quick();
  d.groups = [{ id: 'final', label: 'Exam', mode: 'total', weight: 100, max, score }];
  return d;
}
function mixed() {
  const d = quick(null, 27, null);
  d.mode = 'detailed';
  d.groups[0] = { id: 'a1', label: 'A1', mode: 'items', weight: 30,
    items: [{ id: 'practice', label: 'Practice', max: 3, score: 3 },
      { id: 'mid', label: 'Midterm', max: 15, score: 9 }] };
  return d;
}
function error(d, code) { return validateDraft(d).errors.some(e => e.code === code); }

test('custom template never creates an institutional policy or treats missing grades as zero', () => {
  const d = createQuickDraft({ labels: ['Аттестация 1', 'Аттестация 2', 'Қорытынды емтихан'] });
  assert.equal(d.groups[2].label, 'Қорытынды емтихан');
  assert(d.groups.every(g => g.score === null && g.weight === null && g.max === null));
  assert.deepEqual(d.scale, []);
  assert.equal(calculate(d).ok, false);
  assert(error(d, 'required'));
});

test('explicit quick points 24/30 + 27/30 + 32/40 = 83/100', () => {
  const d = quick(24, 27, 32), a = calculate(d);
  assert(a.ok && a.complete);
  assert.equal(a.finalPercent, 83); assert.equal(a.displayedFinal, 83);
  assert.deepEqual([a.earned, a.remaining, a.maxPossible, a.gradedWeight, a.pendingWeight], [83, 0, 83, 100, 0]);
  assert.equal(a.letter, null); assert.equal(a.gpa, null);
});

test('maxima and weights may differ; no averaging already weighted points', () => {
  const d = quick(80, 90, 80);
  d.groups.forEach(g => g.max = 100);
  assert.equal(calculate(d).earned, 83);
});

test('ungraded is unknown, zero is a grade, including numeric strings; UI blank is normalized to null before calculation', () => {
  const a = calculate(quick(0, '0', null));
  assert(a.ok); assert(!a.complete); assert.equal(a.finalPercent, null);
  assert.deepEqual([a.earned, a.remaining, a.maxPossible, a.gradedWeight, a.pendingWeight], [0, 40, 40, 60, 40]);
  assert.equal(calculate(quick(0, '0', 0)).finalPercent, 0);
  assert(error(quick(0, 0, ' '), 'decimal'));
});

test('detailed sum-of-points normalizes inside each group and never infers equal weighting', () => {
  const d = mixed(), a = calculate(d);
  assert(a.ok); assert.equal(a.groups[0].rawEarned, 12); assert.equal(a.groups[0].rawMax, 18);
  assert.equal(a.groups[0].earned, 20); assert.equal(a.earned, 47);
  assert.equal(a.remaining, 40);
  assert.equal(requiredFinal(d, 80).required, 33);
});

test('detailed explicitly weighted items and pending-weight coverage use percentages, not maxima', () => {
  const d = mixed();
  d.groups[0].items[0].weight = 10; d.groups[0].items[1].weight = 90;
  d.groups[0].items[1].score = null;
  const a = calculate(d);
  assert.equal(a.groups[0].rawMax, 100); assert.equal(a.groups[0].rawEarned, 10);
  assert.equal(a.earned, 30); assert.equal(a.gradedWeight, 33); assert.equal(a.maxPossible, 97);
});

test('decimal 0.1+0.2 and comma decimals: exact threshold, no early rounding', () => {
  const d = quick('0.1', '0,2', 0);
  d.scale = [{ min: '0.3', letter: 'P', gpa: '5' }, { min: 0, letter: 'N', gpa: 0 }];
  const a = calculate(d);
  assert.equal(a.finalPercent, 0.3); assert.equal(a.letter, 'P'); assert.equal(a.gpa, 5);
});

test('letter/GPA cutoffs are inclusive, order-independent and not silently official', () => {
  const d = quick(20, 20, 40);
  d.scale = [{ min: 0, letter: 'N', gpa: '0' }, { min: 90, letter: 'S', gpa: 7 }, { min: 80, letter: 'P', gpa: 5 }];
  assert.equal(calculate(d).letter, 'P'); assert.equal(calculate(d).gpa, 5);
  d.groups[2].score = null; assert.equal(calculate(d).letter, null);
  d.groups[2].score = 0; assert.equal(calculate(d).gpa, 0);
});

test('rounding policy: half-up, floor, ceil, raw-vs-explicit-rounded thresholds', () => {
  const d = one('79.995');
  d.scale = [{ min: 80, letter: 'B', gpa: 3 }, { min: 0, letter: 'C', gpa: 2 }];
  assert.equal(calculate(d).finalPercent, 79.995); assert.equal(calculate(d).displayedFinal, 80);
  assert.equal(calculate(d).letter, 'C');
  d.rounding.basis = 'rounded'; assert.equal(calculate(d).letter, 'B');
  d.rounding.mode = 'floor'; assert.equal(calculate(d).displayedFinal, 79.99); assert.equal(calculate(d).letter, 'C');
  d.rounding.mode = 'ceil'; assert.equal(calculate(d).displayedFinal, 80); assert.equal(calculate(d).letter, 'B');
});

test('group bonus units are raw points and separate course bonus is percentage points', () => {
  const d = quick(75, 27, 32);
  d.groups[0].max = 100;
  d.groups[0].bonus = { max: 10, earned: 5, cap: 'at-max' };
  d.bonus = { max: 10, earned: 3, cap: 'at-max' };
  assert.equal(calculate(d).finalPercent, 86);
});

test('extra credit only exceeds group/course max when a user explicitly selects extra', () => {
  const d = quick(30, 30, 40);
  d.groups[0].bonus = { earned: 5, max: 5, cap: 'at-max' };
  assert.equal(calculate(d).earned, 100);
  d.groups[0].bonus.cap = 'extra'; assert.equal(calculate(d).earned, 105);
  d.bonus = { max: 10, earned: 4, cap: 'at-max' }; assert.equal(calculate(d).earned, 100);
  d.bonus.cap = 'extra'; assert.equal(calculate(d).earned, 109);
});

test('declared but unknown bonus contributes to potential, is not a received 0; award capped', () => {
  const d = quick(30, 29, 40);
  d.bonus = { max: 5, earned: null, cap: 'at-max' };
  const a = calculate(d);
  assert.equal(a.complete, false); assert.equal(a.finalPercent, null); assert.equal(a.earned, 99);
  assert.equal(a.maxPossible, 100); assert.equal(a.remaining, 1);
  assert.equal(requiredFinal(d, 100).status, 'pending-bonus');
  d.bonus.earned = 0; assert.equal(calculate(d).finalPercent, 99);
});

test('target solver: reached, needed and impossible bounds', () => {
  const d = quick(24, 27, null);
  assert.equal(requiredFinal(d, 50).status, 'met');
  const r = requiredFinal(d, 80); assert.equal(r.status, 'needed'); assert.equal(r.required, 29);
  assert.equal(r.additional, 29); assert.equal(r.unit, 'points');
  assert.equal(requiredFinal(d, 91).required, 40); assert.equal(requiredFinal(d, '91.01').status, 'unreachable');
  assert.equal(requiredFinal(quick(null, 15, null), 95).status, 'unreachable');
  assert.equal(requiredFinal(quick(null, 15, null), 75).status, 'missing-other');
  assert.equal(requiredFinal(quick(20, 27, 0), 65).status, 'unreachable');
});

test('target ceil to entry step and use selected final rounding basis; no under-estimation', () => {
  const d = one(null, 3);
  assert.equal(requiredFinal(d, 88.5).required, 2.66);
  d.rounding = { digits: 0, mode: 'half-up', basis: 'rounded' };
  assert.equal(requiredFinal(d, 89, { places: 3 }).required, 2.655);
  d.rounding.mode = 'ceil'; assert.equal(requiredFinal(d, 89, { places: 3 }).required, 2.641);
  d.rounding.mode = 'floor'; assert.equal(requiredFinal(d, 89, { places: 3 }).required, 2.67);
  const small = one(null, '1.2345');
  assert.equal(requiredFinal(small, 100, { places: 2 }).required, 1.2345);
});

test('target accounts for known course + group bonuses and cap saturation', () => {
  const d = quick(24, 27, null);
  d.groups[2].bonus = { earned: 4, max: 4, cap: 'at-max' };
  d.bonus = { earned: 3, max: 5, cap: 'extra' };
  assert.equal(requiredFinal(d, 90).required, 32);
  assert.equal(requiredFinal(d, 96).status, 'unreachable');
});

test('detailed final: return additional vs total; individual weights yield normalized percent only', () => {
  const d = mixed(); d.finalGroupId = 'a1'; d.groups[2].score = 30;
  d.groups[0].items[1].score = null;
  const a = requiredFinal(d, 80, { places: 2 });
  assert.equal(a.status, 'needed'); assert.equal(a.unit, 'points'); assert.equal(a.required, 13.8); assert.equal(a.additional, 10.8);
  d.groups[0].items[0].weight = 10; d.groups[0].items[1].weight = 90;
  const b = requiredFinal(d, 80); assert.equal(b.unit, 'percent'); assert.equal(b.required, 76.67); assert.equal(b.additional, 66.67);
});

test('What if is immutable, score-only and preserves zero, clearing, bonuses and source', () => {
  const d = mixed(); d.bonus = { earned: 0, max: 10, cap: 'extra' }; d.groups[0].bonus = { earned: 1, max: 3, cap: 'at-max' };
  d.schemaSource = { documentId: '123e4567-e89b-42d3-a456-426614174000', revision: 'a'.repeat(64) };
  const before = JSON.stringify(d);
  const w = applyWhatIf(d, { groups: { a1: { items: { practice: 0, mid: null }, bonus: 0 }, final: {score: 31, weight: 99} }, bonus: 2 });
  assert.equal(JSON.stringify(d), before); assert.notEqual(w.schemaSource, d.schemaSource);
  assert.equal(w.groups[0].items[0].score, 0); assert.equal(w.groups[0].items[1].score, null);
  assert.equal(w.groups[0].bonus.earned, 0); assert.equal(w.bonus.earned, 2);
  assert.equal(w.groups[2].weight, 40); assert.equal(w.groups[2].score, 31); assert(calculate(w).ok);
});

test('reject malformed, negative and oversized numbers; do not substitute zero or NaN', () => {
  for (const s of [-1, NaN, Infinity, '-0.1', '1e1', '1.12345', [1], {}, true, '1 000', '2,,0']) {
    const a = calculate(quick(s, 20, null)); assert(!a.ok, JSON.stringify(s)); assert(a.errors.length);
  }
  assert(error(quick(31, 0, null), 'range'));
  const d = one(0, 0); assert(error(d, 'range'));
  assert.equal(requiredFinal(one(null), 'not a number').status, 'invalid');
  assert.equal(requiredFinal(one(null), 90, { places: -1 }).status, 'invalid');
});

test('reject ambiguous or inconsistent schemes rather than approximate or double count', () => {
  let d = quick(); d.groups[1].weight = 15; assert(error(d, 'weight-sum'));
  d = quick(); d.groups[2].id = 'a1'; assert(error(d, 'identity'));
  d = mixed(); d.groups[0].score = 0; assert(error(d, 'double-count'));
  d = mixed(); d.groups[1].items = [{id:'x',max:1,score:1}]; assert(error(d, 'double-count'));
  d = mixed(); d.groups[0].items[1].weight = 50; assert(error(d, 'item-weights'));
  d = mixed(); d.groups[0].items.forEach(it => it.weight = 40); assert(error(d, 'item-weights'));
  d = mixed(); d.groups[0].max = 17; assert(error(d, 'inconsistent-max'));
  d = quick(); d.bonus = {max: 2, earned: 2, cap: null}; assert(error(d,'rule'));
  d = quick(); d.bonus = {max: 2, earned: 3, cap: 'at-max'}; assert(error(d,'range'));
  d = one(); d.finalGroupId = 'unknown'; assert(error(d,'unknown-group'));
  d.finalGroupId = null; assert.equal(requiredFinal(d, 10).status,'no-final');
});

test('scale must cover 0 and have unambiguous thresholds and labels', () => {
  const d = one(0);
  d.scale = [{ min: '0.00', letter:'C',gpa:0 }, { min: 0,letter:'A',gpa:1 }];
  assert(error(d,'duplicate-threshold'));
  d.scale = [{min:40,letter:'AA',gpa:1}]; assert(error(d,'zero-threshold'));
  d.scale = [{min:0,letter:'B',gpa:0}, {min:70,letter:'b',gpa:1}]; assert(error(d,'letter'));
});

test('bounded data and invalid object inputs never crash calculations', () => {
  for (const d of [null, [], 'x', {}, {groups:[]}, {groups:[null, undefined, false]}, { version:1, groups: Array(65).fill({}) }]) {
    assert.equal(calculate(d).ok,false);
  }
});

test('DTO parity: points, group/aggregate limits, bonus units and decimal boundaries', () => {
  assert.equal(calculate(one('10000.0000', 10000)).finalPercent, 100);
  assert(error(one(0, '10000.0001'), 'range'));
  assert(!calculate(one(0, '000001')).ok);
  assert(!calculate(one('٠', 1)).ok);
  assert.equal(calculate(one(' 1,0000 ', 1)).finalPercent, 100);
  const d = mixed();
  d.groups[0].items[0].max = 9999;
  d.groups[0].items[1].max = 1; d.groups[0].items[1].score = null;
  assert(calculate(d).ok); d.groups[0].items[1].max = '1.0001';
  assert(error(d, 'range'));
  const bonus = one(100, 100);
  bonus.bonus = { max: 100, earned: 100, cap: 'extra' };
  assert.equal(calculate(bonus).finalPercent, 200);
  bonus.bonus.max = '100.0001'; assert(error(bonus,'range'));
  bonus.bonus = {max: 0, earned: 0}; assert(error(bonus,'range'));
  delete bonus.bonus; bonus.groups[0].bonus = {max:10000,earned:0}; assert(calculate(bonus).ok);
  bonus.groups[0].bonus.max = '10000.0001'; assert(error(bonus,'range'));
});

test('DTO parity: 40 groups, 80 items per group and 200 items overall inclusive', () => {
  const d = one();
  d.finalGroupId = null;
  const groups = n => Array.from({ length:n },(_,i)=>({id:`g${i}`,label:`G${i}`,mode:'total',max:1,weight:'2.5',score:null}));
  d.groups=groups(40); assert(calculate(d).ok);
  d.groups=groups(41); assert(error(d,'group-count'));
  const items = n => Array.from({length:n},(_,i)=>({id:`i${i}`,label:`I${i}`,max:1,score:null}));
  d.groups = [80,80,40].map((n,i)=>({id:`g${i}`,label:`G${i}`,mode:'items',weight:[30,30,40][i],items:items(n)}));
  assert(calculate(d).ok);
  d.groups[0].items = items(81); assert(error(d,'item-count'));
  d.groups[0].items = items(80); d.groups[2].items = items(41); assert(error(d,'item-count'));
});

test('DTO parity: labels, identifiers and bounded custom letter/GPA scale', () => {
  const d = one(10,100);
  d.groups[0].id = 'a'.repeat(80); d.finalGroupId = d.groups[0].id;
  d.groups[0].label = '  ' + '𐐀'.repeat(80) + '\u0085';
  assert(calculate(d).ok);
  d.groups[0].label += '𐐀'; assert(error(d,'label'));
  d.groups[0].label = 'A\tB'; assert(error(d,'label'));
  d.groups[0].label = 'Valid';
  for (const invalid of ['a'.repeat(81),'a.b','a:b','a/b','a\n','__proto__','constructor','prototype','а']) {
    d.groups[0].id = invalid; assert(error(d,'identity'), JSON.stringify(invalid));
  }
  d.groups[0].id = 'valid_ID-1'; d.finalGroupId = 'valid_ID-1';
  d.scale = Array.from({length:32},(_,i)=>({min:i,letter:'grade-'+i,gpa:'10.0000'}));
  assert(calculate(d).ok);
  d.scale.push({min:100,letter:'TOP',gpa:10}); assert(error(d,'scale'));
  d.scale = [{min:0,letter:'А'.repeat(12),gpa:10}]; assert(calculate(d).ok);
  d.scale[0].letter += 'A'; assert(error(d,'letter'));
  d.scale[0].letter = 'Grade\tA'; assert(error(d,'letter'));
  d.scale[0].letter = 'A'; d.scale[0].gpa = '10.0001'; assert(error(d,'range'));
  d.scale[0].gpa = null; assert(error(d,'required'));
  delete d.scale[0].gpa; assert(error(d,'required'));
});

test('DTO parity: optional defaults, explicit null, provenance and extra fields', () => {
  const d = one(100);
  d.bonus = {max:5,earned:5}; delete d.scale; delete d.rounding.basis;
  assert.equal(calculate(d).finalPercent, 100);
  d.groups[0].items = []; assert(calculate(d).ok);
  d.groups[0].items = null; assert(error(d,'double-count')); delete d.groups[0].items;
  d.scale = null; assert(error(d,'scale')); delete d.scale;
  d.rounding.basis = null; assert(error(d,'rounding')); delete d.rounding.basis;
  d.bonus.cap = null; assert(error(d,'rule')); delete d.bonus.cap;
  d.version = true; assert(error(d,'version')); d.version=1;
  d.schemaSource = {documentId:'123e4567-e89b-42d3-a456-426614174000',revision:'a'.repeat(64)};
  assert(calculate(d).ok);
  d.schemaSource.revision+='\n'; assert(error(d,'identity')); d.schemaSource.revision='a'.repeat(64);
  d.schemaSource.documentId=d.schemaSource.documentId.toUpperCase(); assert(error(d,'identity'));
  d.schemaSource.documentId='not-a-uuid'; assert(error(d,'identity')); delete d.schemaSource;
  const x = mixed();
  x.unexpected=true; assert(error(x,'field')); delete x.unexpected;
  x.groups[0].unsupported=1; assert(error(x,'field')); delete x.groups[0].unsupported;
  x.groups[0].items[0].unsupported=1; assert(error(x,'field')); delete x.groups[0].items[0].unsupported;
  x.rounding.unsupported=1; assert(error(x,'field')); delete x.rounding.unsupported;
  x.bonus={max:5,earned:0,unsupported:1}; assert(error(x,'field')); delete x.bonus;
  x.scale=[{min:0,letter:'N',gpa:0,unsupported:1}]; assert(error(x,'field'));
});

test('property: inverse target meets threshold and immediately preceding grid point falls short', () => {
  for (const rawMax of [3, 7, 13]) for (const mode of ['floor','ceil','half-up']) for (const basis of ['raw','rounded']) {
    const d = one(null, rawMax); d.rounding = {digits:0, mode, basis};
    for (const goal of [1, 13, 49, 77, 90, 100]) {
      const result = requiredFinal(d, goal, {places:2});
      assert.equal(result.status, 'needed');
      const at = v => { const x=structuredClone(d); x.groups[0].score = v; const a=calculate(x); return basis==='rounded'?a.displayedFinal:a.finalPercent; };
      assert(at(result.required) >= goal);
      if (result.required >= 0.01) assert(at((result.required - 0.01).toFixed(2)) < goal);
    }
  }
});
