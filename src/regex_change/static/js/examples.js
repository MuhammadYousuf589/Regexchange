// Example pairs. Each result text is what the real engine reports for that pair
// (checked against `regex-change compare --json` when the UI was written); the page
// still sends every example to the real API when it is chosen.
export const EXAMPLES = [
  { old: 'a|b', new: '[ab]', result: 'Equivalent' },
  { old: '\\d+', new: '\\d*', result: 'Expanded, the added example is the empty string' },
  { old: 'a{1,3}', new: 'a{2,3}', result: 'Narrowed, the removed example is "a"' },
  { old: 'a|b', new: 'b|c', result: 'Changed, added "c", removed "a"' },
  { old: '[ab]*a[ab]{11}', new: '[ab]*a[ab]{12}', result: 'Inconclusive, a limit is reached and no relation is claimed' },
  { old: '(?=a)', new: 'a', result: 'Invalid syntax, lookahead is not supported' },
];

export const labelOf = (example) => example.old + '  →  ' + example.new;

// Shown on the empty state: an equivalent edit, an expansion and the inconclusive case.
export const QUICK = [EXAMPLES[0], EXAMPLES[1], EXAMPLES[4]];
