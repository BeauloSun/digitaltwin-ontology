import assert from 'node:assert/strict';
import test from 'node:test';

import { parseEnvironmentValue } from '../start.mjs';

const parse = (value) => parseEnvironmentValue(value, '/tmp/manju.env', 1);

test('single-quoted values preserve literal backslashes', () => {
  const value = String.raw`'C:\\archive\raw'`;

  assert.equal(parse(value), String.raw`C:\\archive\raw`);
});

test('quoted values support trailing inline comments', () => {
  assert.equal(parse('"secret#value" # local credential'), 'secret#value');
  assert.equal(parse("'secret # value' # local credential"), 'secret # value');
});

test('unquoted comments require preceding whitespace', () => {
  assert.equal(parse('secret#value # local credential'), 'secret#value');
});

test('double-quoted values decode common Compose escapes', () => {
  assert.equal(parse(String.raw`"line\npath\\file\""`), 'line\npath\\file"');
});

test('quoted values reject non-comment trailing content', () => {
  assert.throws(
    () => parse('"value" trailing'),
    /invalid quoted environment value/,
  );
});
