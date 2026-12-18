import test from 'node:test';
import assert from 'node:assert/strict';
import S from '../../v3/store-v3.js';
import Cases from './adapter_cases.js';

/** adapter_cases.js 가 쓰는 작은 assert 도구 — node:assert 로 위임합니다. */
const A = {
  eq(a, b) { assert.equal(a, b); },
  deep(a, b) { assert.deepEqual(a, b); },
  ok(a) { assert.ok(a); },
  throws(fn, re) { assert.throws(fn, re); },
  async rejects(p) {
    try {
      await p;
    } catch (e) {
      return e;
    }
    assert.fail('reject 되어야 합니다');
  }
};

for (const c of Cases.cases) {
  test(c.name, async () => {
    await c.run(A, S);
  });
}
