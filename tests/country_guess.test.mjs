import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
const {guessCountry} = createRequire(import.meta.url)('../static/country-guess.js');
const S = ['FI','SE','US','GB','JP','DE','AT','AR','AU','CA'];
const g = (z, l) => guessCountry(z, l, S);
// English device: location wins, even for en-US in Finland (the old bug).
assert.deepEqual(g('Europe/Helsinki', ['en-US']), {country:'FI', source:'location', other:null});
// Finnish device in Finland: agree, no question.
assert.deepEqual(g('Europe/Helsinki', ['fi-FI']), {country:'FI', source:'language', other:null});
// Plain language code without a region uses the language's home country.
assert.deepEqual(g('Europe/Helsinki', ['fi']), {country:'FI', source:'language', other:null});
// Swedish device in Finland: prefer language, offer location.
assert.deepEqual(g('Europe/Helsinki', ['sv-SE']), {country:'SE', source:'language', other:{country:'FI', source:'location'}});
// Finland-Swedish setting stays Finland.
assert.deepEqual(g('Europe/Helsinki', ['sv-FI']), {country:'FI', source:'language', other:null});
// Finnish traveller in Tokyo: Finland, with Japan offered.
assert.deepEqual(g('Asia/Tokyo', ['fi-FI']), {country:'FI', source:'language', other:{country:'JP', source:'location'}});
// Prefix time zones and English fallbacks.
assert.equal(g('America/Argentina/Cordoba', ['en']).country, 'AR');
assert.equal(g('Australia/Sydney', ['en-AU']).country, 'AU');
assert.deepEqual(g('', ['en-GB']), {country:'GB', source:'language', other:null});
assert.deepEqual(g('Mars/Base', ['en']), {country:'', source:'', other:null});
// Unsupported language country falls back to location.
assert.deepEqual(g('Europe/Berlin', ['uk-UA']), {country:'DE', source:'location', other:null});
console.log('country guess: all cases pass');
