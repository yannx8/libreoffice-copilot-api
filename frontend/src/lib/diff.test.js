import assert from 'node:assert/strict';
import {test} from 'node:test';
import {diffWords} from './diff.js';

const side = (parts, skipped) => parts.filter((part) => part.type !== skipped).map((part) => part.text).join('');

test('both texts can be rebuilt from the difference', () => {
  for (const [before, after] of [
    ['She go to the library', 'She goes to the library'],
    ['', 'New text'],
    ['Old text', ''],
    ['a  b\tc', 'c b a'],
    ['Même 😀 texte', 'Le même 😀 texte'],
  ]) {
    const parts = diffWords(before, after);
    assert.equal(side(parts, 'added'), before);
    assert.equal(side(parts, 'removed'), after);
  }
});

test('only the changed word is marked', () => {
  const changed = diffWords('She go to the library', 'She goes to the library').filter((part) => part.type !== 'same');
  assert.deepEqual(changed, [{type: 'removed', text: 'go'}, {type: 'added', text: 'goes'}]);
});

test('a rewritten sentence is shown whole, before and after', () => {
  assert.deepEqual(diffWords('The books are old and bad', 'The library owns a fragile collection'), [
    {type: 'removed', text: 'The books are old and bad'},
    {type: 'added', text: 'The library owns a fragile collection'},
  ]);
});
