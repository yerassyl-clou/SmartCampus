// Calculator values are estimates, not official institution rules. The draft is
// plain JSON; exact, reduced fractions never cross the module boundary.
const ZERO = Object.freeze({ n: 0n, d: 1n });
const ONE = Object.freeze({ n: 1n, d: 1n });
const HUNDRED = Object.freeze({ n: 100n, d: 1n });
const MAX_INPUT = Object.freeze({ n: 10000n, d: 1n });
const MAX_GPA = Object.freeze({ n: 10n, d: 1n });
const present = (v) => v !== null && v !== undefined;
const record = (v) => v !== null && typeof v === 'object' && !Array.isArray(v);
const own = (v, k) => record(v) && Object.hasOwn(v, k);

function gcd(a, b) {
  while (b !== 0n) [a, b] = [b, a % b];
  return a < 0n ? -a : a;
}
function rat(n, d = 1n) {
  if (n === 0n) return ZERO;
  const k = gcd(n, d);
  return { n: n / k, d: d / k };
}
const add = (a, b) => rat(a.n * b.d + b.n * a.d, a.d * b.d);
const sub = (a, b) => rat(a.n * b.d - b.n * a.d, a.d * b.d);
const mul = (a, b) => rat(a.n * b.n, a.d * b.d);
const div = (a, b) => rat(a.n * b.d, a.d * b.n);
const cmp = (a, b) => a.n * b.d < b.n * a.d ? -1 : a.n * b.d === b.n * a.d ? 0 : 1;
const min = (a, b) => cmp(a, b) <= 0 ? a : b;
const sum = (xs) => xs.reduce(add, ZERO);
const pow10 = (p) => 10n ** BigInt(p);
const ceilDiv = (n, d) => (n + d - 1n) / d;
function rounded(a, digits, mode) {
  const unit = pow10(digits), n = a.n * unit;
  let q = n / a.d;
  if (mode === 'ceil' && n % a.d !== 0n) q++;
  if (mode === 'half-up' && (n % a.d) * 2n >= a.d) q++;
  return rat(q, unit);
}
// Output numbers are UI-friendly; all threshold, cap and target comparisons
// below use fractions, not these serialized values.
const num = (a) => Number((a.n * 10000000000n + a.d / 2n) / a.d) / 1e10;

const trimLabel = s => s.replace(/^\p{White_Space}+|\p{White_Space}+$/gu, '');
const trimDecimal = s => s.replace(/^[\p{White_Space}\u001c-\u001f]+|[\p{White_Space}\u001c-\u001f]+$/gu, '');

function decimal(v) {
  if (typeof v !== 'string' && typeof v !== 'number') return null;
  const s = trimDecimal(String(v)).replace(',', '.');
  // No exponent, signed values, NaN/Infinity or thousands separators.
  if (!/^\d{1,5}(?:\.\d{1,4})?$/.test(s)) return null;
  const [i, f = ''] = s.split('.');
  return rat(BigInt(i + f), pow10(f.length));
}
// Match the persisted DTO, including Python's Unicode code-point length.
const textLabel = (v, limit = 80) => typeof v === 'string' && !!trimLabel(v) &&
  [...trimLabel(v)].length <= limit && !/[\x00-\x1f\x7f]/.test(trimLabel(v));
const idOk = (v) => typeof v === 'string' && /^[A-Za-z0-9_-]{1,80}$(?![\s\S])/.test(v) &&
  !['__proto__', 'prototype', 'constructor'].includes(v);
const documentIdOk = (v) => typeof v === 'string' && v.length === 36 && /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/.test(v);
const revisionOk = (v) => typeof v === 'string' && v.length === 64 && /^[0-9a-f]{64}$/.test(v);

/** Quick mode never silently installs institution-specific weights or grades. */
export function createQuickDraft({ labels = ['Attestation 1', 'Attestation 2', 'Final exam'], example = false } = {}) {
  const ids = ['a1', 'a2', 'final'];
  return {
    version: 1, mode: 'quick',
    groups: ids.map((id, i) => ({
      id, label: labels[i], mode: 'total',
      weight: example ? [30, 30, 40][i] : null, max: example ? [30, 30, 40][i] : null, score: null,
    })),
    finalGroupId: 'final', rounding: { digits: 2, mode: 'half-up', basis: 'raw' }, scale: [],
  };
}

function inspect(draft) {
  const errors = [];
  const err = (path, code) => { if (errors.length < 100) errors.push({ path, code }); };
  const fields = (v, path, allowed) => {
    for (const key of Object.keys(v)) if (!allowed.includes(key)) err(path === '$' ? key : path + '.' + key, 'field');
  };
  const value = (v, path, { positive = false, limit = MAX_INPUT, optional = false } = {}) => {
    if (optional && !present(v)) return null;
    const a = decimal(v);
    if (!a) { err(path, present(v) ? 'decimal' : 'required'); return ZERO; }
    if ((positive && cmp(a, ZERO) <= 0) || cmp(a, limit) > 0) err(path, 'range');
    return a;
  };
  const readBonus = (b, path, limit = MAX_INPUT) => {
    if (b == null) return null;
    if (!record(b)) { err(path, 'object'); return null; }
    fields(b, path, ['max', 'earned', 'cap']);
    const max = value(b.max, path + '.max', { positive: true, limit });
    const earned = value(b.earned, path + '.earned', { optional: true, limit: max });
    const cap = b.cap === undefined ? 'at-max' : b.cap;
    if (!['at-max', 'extra'].includes(cap)) err(path + '.cap', 'rule');
    return { max, earned, cap };
  };
  const checkIdentity = (x, p, seen) => {
    if (!idOk(x.id) || seen.has(x.id)) err(p + '.id', 'identity');
    seen.add(x.id);
    if (!textLabel(x.label)) err(p + '.label', 'label');
  };
  const bad = () => ({ errors });
  if (!record(draft)) { err('$', 'object'); return bad(); }
  fields(draft, '$', ['version', 'mode', 'groups', 'finalGroupId', 'rounding', 'bonus', 'scale', 'schemaSource']);
  if (draft.version !== 1) err('version', 'version');
  if (!['quick', 'detailed'].includes(draft.mode)) err('mode', 'mode');
  if (!Array.isArray(draft.groups) || !draft.groups.length || draft.groups.length > 40) {
    err('groups', 'group-count'); return bad();
  }

  const groups = [], ids = new Set();
  let itemCount = 0;
  for (const [index, input] of draft.groups.entries()) {
    const p = 'groups[' + index + ']';
    if (!record(input)) { err(p, 'object'); continue; }
    fields(input, p, ['id', 'label', 'mode', 'weight', 'max', 'score', 'items', 'bonus']);
    checkIdentity(input, p, ids);
    const g = { id: input.id, mode: input.mode, weight: value(input.weight, p + '.weight', { positive: true, limit: HUNDRED }), bonus: readBonus(input.bonus, p + '.bonus') };
    if (input.mode === 'total') {
      if (input.items !== undefined && (!Array.isArray(input.items) || input.items.length)) err(p, 'double-count');
      g.max = value(input.max, p + '.max', { positive: true });
      g.score = value(input.score, p + '.score', { optional: true, limit: g.max });
    } else if (input.mode === 'items') {
      if (present(input.score)) err(p + '.score', 'double-count');
      if (!Array.isArray(input.items) || !input.items.length || input.items.length > 80) {
        err(p + '.items', 'item-count'); continue;
      }
      itemCount += input.items.length;
      if (itemCount > 200) { err('groups', 'item-count'); return bad(); }
      g.items = []; const localIds = new Set();
      for (const [j, item] of input.items.entries()) {
        const ip = p + '.items[' + j + ']';
        if (!record(item)) { err(ip, 'object'); continue; }
        fields(item, ip, ['id', 'label', 'max', 'score', 'weight']);
        checkIdentity(item, ip, localIds);
        const max = value(item.max, ip + '.max', { positive: true });
        g.items.push({
          id: item.id, max,
          score: value(item.score, ip + '.score', { optional: true, limit: max }),
          weight: value(item.weight, ip + '.weight', { optional: true, positive: true, limit: HUNDRED }),
        });
      }
      g.weighted = g.items.some(it => it.weight !== null);
      if (g.weighted && (g.items.some(it => it.weight === null) ||
          cmp(sum(g.items.map(it => it.weight || ZERO)), HUNDRED) !== 0)) err(p + '.items', 'item-weights');
      g.max = g.weighted ? HUNDRED : sum(g.items.map(it => it.max));
      if (cmp(g.max, MAX_INPUT) > 0) err(p + '.items', 'range');
      if (present(input.max)) {
        const supplied = value(input.max, p + '.max', { positive: true });
        if (cmp(supplied, g.max) !== 0) err(p + '.max', 'inconsistent-max');
      }
    } else { err(p + '.mode', 'mode'); continue; }
    groups.push(g);
  }
  if (cmp(sum(groups.map(g => g.weight)), HUNDRED) !== 0) err('groups', 'weight-sum');
  if (present(draft.finalGroupId) && (!idOk(draft.finalGroupId) || !ids.has(draft.finalGroupId))) err('finalGroupId', 'unknown-group');
  const rounding = draft.rounding;
  if (record(rounding)) fields(rounding, 'rounding', ['digits', 'mode', 'basis']);
  if (!record(rounding) || !Number.isInteger(rounding.digits) || rounding.digits < 0 || rounding.digits > 4 ||
      !['half-up', 'floor', 'ceil'].includes(rounding.mode) || !['raw', 'rounded'].includes(rounding.basis === undefined ? 'raw' : rounding.basis)) err('rounding', 'rounding');
  const bonus = readBonus(draft.bonus, 'bonus', HUNDRED);
  const scale = [], scaleIn = draft.scale === undefined ? [] : draft.scale;
  if (!Array.isArray(scaleIn) || scaleIn.length > 32) err('scale', 'scale');
  else {
    const mins = new Set(), letters = new Set();
    for (const [i, line] of scaleIn.entries()) {
      const p = 'scale[' + i + ']';
      if (!record(line)) { err(p, 'object'); continue; }
      fields(line, p, ['min', 'letter', 'gpa']);
      const threshold = value(line.min, p + '.min', { limit: HUNDRED });
      const key = threshold.n + '/' + threshold.d;
      if (mins.has(key)) err(p + '.min', 'duplicate-threshold'); mins.add(key);
      const letter = typeof line.letter === 'string' ? trimLabel(line.letter) : '';
      if (!textLabel(line.letter, 12) || letters.has(letter.toUpperCase())) err(p + '.letter', 'letter');
      letters.add(letter.toUpperCase());
      scale.push({ threshold, letter, gpa: value(line.gpa, p + '.gpa', { limit: MAX_GPA }) });
    }
    if (scale.length && !mins.has('0/1')) err('scale', 'zero-threshold');
    scale.sort((a, b) => cmp(b.threshold, a.threshold));
  }
  if (present(draft.schemaSource)) {
    if (!record(draft.schemaSource)) err('schemaSource', 'object');
    else {
      fields(draft.schemaSource, 'schemaSource', ['documentId', 'revision']);
      if (!documentIdOk(draft.schemaSource.documentId)) err('schemaSource.documentId', 'identity');
      if (!revisionOk(draft.schemaSource.revision)) err('schemaSource.revision', 'identity');
    }
  }
  return { errors, groups, rounding, bonus, scale, finalGroupId: draft.finalGroupId };
}

export function validateDraft(draft) {
  const { errors } = inspect(draft);
  return { ok: !errors.length, errors };
}
function bonusAdjusted(raw, bonus, baseMax, allowPending) {
  if (!bonus) return raw;
  const award = bonus.earned ?? (allowPending ? bonus.max : ZERO);
  const x = add(raw, award);
  return bonus.cap === 'at-max' ? min(x, baseMax) : x;
}
const weighted = (g, raw) => mul(g.weight, div(raw, g.max));

function tally(data) {
  const groups = data.groups.map(g => {
    let raw = ZERO, possible = ZERO, coverage = ZERO;
    if (g.mode === 'total') {
      raw = g.score ?? ZERO; possible = g.score ?? g.max;
      coverage = g.score === null ? ZERO : ONE;
    } else {
      for (const it of g.items) {
        const maxForItem = g.weighted ? it.weight : it.max;
        const normalized = it.score === null ? ZERO : mul(maxForItem, div(it.score, it.max));
        raw = add(raw, normalized);
        possible = add(possible, it.score === null ? maxForItem : normalized);
        if (it.score !== null) coverage = add(coverage, div(maxForItem, g.max));
      }
    }
    const earned = weighted(g, bonusAdjusted(raw, g.bonus, g.max, false));
    const maxPossible = weighted(g, bonusAdjusted(possible, g.bonus, g.max, true));
    const complete = cmp(coverage, ONE) === 0 && (!g.bonus || g.bonus.earned !== null);
    return { g, raw, possible, coverage, earned, maxPossible, complete };
  });
  const earned = bonusAdjusted(sum(groups.map(x => x.earned)), data.bonus, HUNDRED, false);
  const maxPossible = bonusAdjusted(sum(groups.map(x => x.maxPossible)), data.bonus, HUNDRED, true);
  const gradedWeight = sum(groups.map(x => mul(x.g.weight, x.coverage)));
  const complete = groups.every(x => x.complete) && (!data.bonus || data.bonus.earned !== null);
  return { groups, earned, maxPossible, gradedWeight, complete };
}
function basis(value, r) { return r.basis === 'rounded' ? rounded(value, r.digits, r.mode) : value; }

/** Earned = secured course percentage points. Remaining = points that are still
 * achievable, not 100 minus earned. Coverage counts zero grades as graded. */
export function calculate(draft) {
  const data = inspect(draft);
  if (data.errors.length) return { ok: false, errors: data.errors };
  const t = tally(data);
  const grade = t.complete && data.scale.find(x => cmp(basis(t.earned, data.rounding), x.threshold) >= 0);
  return {
    ok: true, errors: [], complete: t.complete, earned: num(t.earned), maxPossible: num(t.maxPossible),
    remaining: num(sub(t.maxPossible, t.earned)), gradedWeight: num(t.gradedWeight), pendingWeight: num(sub(HUNDRED, t.gradedWeight)),
    finalPercent: t.complete ? num(t.earned) : null,
    displayedFinal: t.complete ? num(rounded(t.earned, data.rounding.digits, data.rounding.mode)) : null,
    letter: grade ? grade.letter : null, gpa: grade ? num(grade.gpa) : null,
    groups: t.groups.map(({ g, raw, coverage, earned, maxPossible, complete }) => ({
      id: g.id, earned: num(earned), remaining: num(sub(maxPossible, earned)), maxPossible: num(maxPossible),
      rawEarned: num(raw), rawMax: num(g.max), complete, gradedWeight: num(mul(g.weight, coverage)),
      unit: g.weighted ? 'percent' : 'points',
    })),
  };
}

/** Inverse of the same exact calculation. A required result is rounded UP to
 * the requested score-entry grid (default .01); the exact max is always allowed.
 * For individually weighted final items, "percent" means normalized combined
 * final performance, not an invented count of raw points. */
export function requiredFinal(draft, target, { places = 2 } = {}) {
  const d = inspect(draft);
  const goal = decimal(target);
  if (!goal || cmp(goal, MAX_INPUT) > 0) d.errors.push({ path: 'target', code: 'range' });
  if (!Number.isInteger(places) || places < 0 || places > 4) d.errors.push({ path: 'places', code: 'range' });
  const result = { ok: !d.errors.length, status: 'invalid', required: null, additional: null, unit: 'points', maxPossible: null, errors: d.errors };
  if (!result.ok) return result;
  const t = tally(d), final = t.groups.find(x => x.g.id === d.finalGroupId);
  result.maxPossible = num(t.maxPossible);
  if (!final) return { ...result, status: 'no-final' };
  result.unit = final.g.weighted ? 'percent' : 'points';
  const meets = val => cmp(basis(val, d.rounding), goal) >= 0;
  if (meets(t.earned)) return { ...result, status: 'met', required: num(final.raw), additional: 0 };
  if (!meets(t.maxPossible)) return { ...result, status: 'unreachable' };
  if (t.groups.some(x => x !== final && cmp(x.coverage, ONE) !== 0)) return { ...result, status: 'missing-other' };
  if (d.bonus?.earned === null || t.groups.some(x => x.g.bonus?.earned === null)) return { ...result, status: 'pending-bonus' };

  const rest = sum(t.groups.filter(x => x !== final).map(x => x.earned));
  const courseAt = points => bonusAdjusted(add(rest, weighted(final.g, bonusAdjusted(points, final.g.bonus, final.g.max, false))), d.bonus, HUNDRED, false);
  const grid = pow10(places);
  let lo = ceilDiv(final.raw.n * grid, final.raw.d), hi = ceilDiv(final.possible.n * grid, final.possible.d);
  const at = tick => min(rat(tick, grid), final.possible);
  while (lo < hi) {
    const mid = (lo + hi) / 2n;
    if (meets(courseAt(at(mid)))) hi = mid; else lo = mid + 1n;
  }
  const need = at(lo);
  return { ...result, status: 'needed', required: num(need), additional: num(sub(need, final.raw)) };
}

/** Takes only scores and bonus awards. No labels, weights, thresholds or base
 * scores are changed. Stale/unknown ids are ignored rather than reassigned. */
export function applyWhatIf(draft, edits = {}) {
  const d = structuredClone(draft);
  if (own(edits, 'bonus') && record(d.bonus)) d.bonus.earned = edits.bonus;
  for (const g of d.groups || []) {
    if (!own(edits.groups, g.id)) continue;
    const e = edits.groups[g.id];
    if (own(e, 'score') && g.mode === 'total') g.score = e.score;
    if (own(e, 'bonus') && record(g.bonus)) g.bonus.earned = e.bonus;
    if (g.mode === 'items') for (const it of g.items || []) if (own(e?.items, it.id)) it.score = e.items[it.id];
  }
  return d;
}
