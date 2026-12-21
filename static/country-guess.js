// Suggest a country for first-time setup, without asking for location permission.
// Location comes from the device time zone; nothing is sent anywhere.
// A non-English device language is preferred, because it says more about the
// person than where the device happens to be. When the two disagree, both are offered.
(function (root) {
  const ZONES = {
    'Europe/Helsinki': 'FI', 'Europe/Mariehamn': 'FI', 'Europe/Stockholm': 'SE', 'Europe/Oslo': 'NO',
    'Europe/Copenhagen': 'DK', 'Europe/Tallinn': 'EE', 'Europe/Riga': 'LV', 'Europe/Vilnius': 'LT',
    'Europe/London': 'GB', 'Europe/Belfast': 'GB', 'Europe/Dublin': 'IE', 'Europe/Berlin': 'DE',
    'Europe/Busingen': 'DE', 'Europe/Vienna': 'AT', 'Europe/Zurich': 'CH', 'Europe/Amsterdam': 'NL',
    'Europe/Brussels': 'BE', 'Europe/Luxembourg': 'LU', 'Europe/Paris': 'FR', 'Europe/Madrid': 'ES',
    'Atlantic/Canary': 'ES', 'Africa/Ceuta': 'ES', 'Europe/Lisbon': 'PT', 'Atlantic/Madeira': 'PT',
    'Atlantic/Azores': 'PT', 'Europe/Rome': 'IT', 'Europe/Athens': 'GR', 'Europe/Warsaw': 'PL',
    'Europe/Prague': 'CZ', 'Europe/Bratislava': 'SK', 'Europe/Budapest': 'HU', 'Europe/Bucharest': 'RO',
    'Europe/Sofia': 'BG', 'Europe/Istanbul': 'TR', 'Asia/Istanbul': 'TR', 'Europe/Moscow': 'RU',
    'Europe/Kaliningrad': 'RU', 'Europe/Samara': 'RU', 'Europe/Volgograd': 'RU', 'Asia/Yekaterinburg': 'RU',
    'Asia/Omsk': 'RU', 'Asia/Novosibirsk': 'RU', 'Asia/Krasnoyarsk': 'RU', 'Asia/Irkutsk': 'RU',
    'Asia/Yakutsk': 'RU', 'Asia/Vladivostok': 'RU', 'Asia/Magadan': 'RU', 'Asia/Kamchatka': 'RU',
    'America/New_York': 'US', 'America/Chicago': 'US', 'America/Denver': 'US', 'America/Phoenix': 'US',
    'America/Los_Angeles': 'US', 'America/Anchorage': 'US', 'America/Detroit': 'US', 'America/Boise': 'US',
    'Pacific/Honolulu': 'US', 'America/Toronto': 'CA', 'America/Montreal': 'CA', 'America/Vancouver': 'CA',
    'America/Edmonton': 'CA', 'America/Winnipeg': 'CA', 'America/Regina': 'CA', 'America/Halifax': 'CA',
    'America/St_Johns': 'CA', 'America/Mexico_City': 'MX', 'America/Cancun': 'MX', 'America/Monterrey': 'MX',
    'America/Tijuana': 'MX', 'America/Sao_Paulo': 'BR', 'America/Manaus': 'BR', 'America/Fortaleza': 'BR',
    'America/Recife': 'BR', 'America/Bahia': 'BR', 'America/Santiago': 'CL', 'America/Bogota': 'CO',
    'America/Lima': 'PE', 'America/Guayaquil': 'EC', 'America/Caracas': 'VE', 'Pacific/Auckland': 'NZ',
    'Asia/Tokyo': 'JP', 'Asia/Seoul': 'KR', 'Asia/Kolkata': 'IN', 'Asia/Calcutta': 'IN', 'Asia/Jakarta': 'ID',
    'Asia/Makassar': 'ID', 'Asia/Jayapura': 'ID', 'Asia/Kuala_Lumpur': 'MY', 'Asia/Kuching': 'MY',
    'Asia/Manila': 'PH', 'Asia/Singapore': 'SG', 'Asia/Bangkok': 'TH', 'Africa/Johannesburg': 'ZA',
  };
  const ZONE_PREFIXES = [['America/Argentina/', 'AR'], ['America/Indiana/', 'US'], ['America/Kentucky/', 'US'],
    ['America/North_Dakota/', 'US'], ['Australia/', 'AU']];
  // A language's home country, used when the device language has no region (e.g. plain "fi").
  const LANGUAGE_HOMES = {
    fi: 'FI', sv: 'SE', nb: 'NO', nn: 'NO', no: 'NO', da: 'DK', et: 'EE', lv: 'LV', lt: 'LT',
    de: 'DE', fr: 'FR', es: 'ES', pt: 'PT', it: 'IT', nl: 'NL', pl: 'PL', cs: 'CZ', sk: 'SK',
    hu: 'HU', ro: 'RO', bg: 'BG', el: 'GR', tr: 'TR', ru: 'RU', ja: 'JP', ko: 'KR', th: 'TH',
    id: 'ID', ms: 'MY',
  };

  function zoneCountry(timeZone) {
    if (!timeZone) return '';
    if (ZONES[timeZone]) return ZONES[timeZone];
    const prefix = ZONE_PREFIXES.find(([start]) => timeZone.startsWith(start));
    return prefix ? prefix[1] : '';
  }

  function languageCountry(tag) {
    const [language, ...rest] = String(tag || '').split(/[-_]/);
    const region = rest.find(part => /^[A-Za-z]{2}$/.test(part));
    return {language: language.toLowerCase(), country: region ? region.toUpperCase() : (LANGUAGE_HOMES[language.toLowerCase()] || '')};
  }

  // Returns {country, source: 'location' | 'language' | '', other: {country, source} | null}.
  function guessCountry(timeZone, languages, supported) {
    const ok = code => supported.includes(code);
    const located = zoneCountry(timeZone);
    const first = (languages || []).find(Boolean) || '';
    const spoken = languageCountry(first);
    const fromLanguage = spoken.language && spoken.language !== 'en' && ok(spoken.country) ? spoken.country : '';
    const fromLocation = ok(located) ? located : '';
    if (fromLanguage) {
      const other = fromLocation && fromLocation !== fromLanguage ? {country: fromLocation, source: 'location'} : null;
      return {country: fromLanguage, source: 'language', other};
    }
    if (fromLocation) return {country: fromLocation, source: 'location', other: null};
    // English with no usable location: fall back to the language's region, e.g. en-GB.
    if (ok(spoken.country)) return {country: spoken.country, source: 'language', other: null};
    return {country: '', source: '', other: null};
  }

  root.msnoGuessCountry = guessCountry;
  if (typeof module !== 'undefined') module.exports = {guessCountry, zoneCountry, languageCountry};
})(typeof window !== 'undefined' ? window : globalThis);
