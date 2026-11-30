const assert = require('node:assert/strict');
const { weatherQuery, weatherReply } = require('../public/synapse.js');

const settlements = [
  { name: 'Равнинный', admin1: 'Саратовская область', country: 'Россия', latitude: 52.41528, longitude: 46.38111, feature_code: 'PPL' },
  { name: 'Равнинный', admin1: 'Ростовская область', country: 'Россия', latitude: 47.85187, longitude: 40.60037, feature_code: 'PPL' }
];
const pluralCity = { name: 'Ленты', admin1: 'Ростовская область', country: 'Россия', latitude: 47.72, longitude: 40.23, feature_code: 'PPLA2', population: 221312 };
const singularVillage = { name: 'Лента', admin1: 'Пермский край', country: 'Россия', latitude: 59, longitude: 56, feature_code: 'PPL', population: 2767 };
const dates = Array.from({ length: 7 }, (_, index) => '2026-12-0' + (index + 1));
const hours = dates.flatMap(date => Array.from({ length: 24 }, (_, index) => date + 'T' + String(index).padStart(2, '0') + ':00'));
const calls = [];
const fetchBefore = globalThis.fetch;

async function main() {
  globalThis.fetch = async input => {
    const url = new URL(input);
    calls.push(url);
    if (url.hostname === 'geocoding-api.open-meteo.com') {
      const name = url.searchParams.get('name').toLowerCase();
      const places = {равнинный:settlements,лентах:[{...singularVillage,name:'Лентахты'}],ленты:[pluralCity],лента:[singularVillage]};
      return Response.json({ results: places[name] || [] });
    }
    assert.equal(url.hostname, 'api.open-meteo.com');
    return Response.json({
      current: { time: dates[0] + 'T14:00', temperature_2m: 3 },
      daily: {
        time: dates, temperature_2m_min: dates.map(() => -2), temperature_2m_max: dates.map(() => 4),
        precipitation_probability_max: dates.map(() => 57)
      },
      hourly: { time: hours, temperature_2m: hours.map(() => 1), precipitation_probability: hours.map(() => 16) }
    });
  };
  try {
    const ambiguous = await weatherReply(weatherQuery('погода в хуторе равнином'));
    assert.equal(ambiguous.title, 'Какое место выбрать?');
    assert.equal(ambiguous.weatherOptions.length, 2);
    assert(!calls.some(url => url.hostname === 'api.open-meteo.com'));

    const region = weatherQuery('А в Ростовской области?', ambiguous.weatherContext);
    assert.equal(region.place, 'равнином, Ростовской области');
    const forecast = await weatherReply(region);
    assert.match(forecast.title, /Равнинный.*Ростовская/u);
    assert.equal(calls.at(-1).searchParams.get('latitude'), '47.85187');
    const scoped = await weatherReply(weatherQuery('Погода в Равнинном Ростовской области'));
    assert.match(scoped.title, /Ростовская/u);

    const evening = await weatherReply(weatherQuery('А завтра вечером?', forecast.weatherContext));
    assert.deepEqual(evening.table.rows.map(row => row[0]), ['18:00','19:00','20:00','21:00','22:00','23:00']);
    assert.match(evening.text.join(' '), /02\.12\.2026/u);
    assert.deepEqual(weatherQuery('А послезавтра?', evening.weatherContext).hours,[18,23]);
    const week = await weatherReply(weatherQuery('А на неделю?', forecast.weatherContext));
    assert.equal(week.table.rows.length, 7);
    assert.equal(calls.at(-1).searchParams.get('forecast_days'), '7');
    assert.equal(weatherQuery('Доход людей на доске', forecast.weatherContext), null);

    const plural = weatherQuery('какая погода завтра в лентах');
    const city = await weatherReply(plural);
    assert.match(city.title, /Ленты.*Ростовская/u);
    assert.match(city.text[0], /^Завтра/u);
    assert.equal(calls.at(-1).searchParams.get('latitude'), '47.72');
    const clarification = weatherQuery('ленты в ростовской области', plural);
    assert.equal(clarification?.place, 'ленты, ростовской области');
    assert.equal(clarification.day, 'tomorrow');
    assert.match((await weatherReply(clarification)).title, /Ленты.*Ростовская/u);
    assert.equal(weatherQuery('Ростовской области', plural)?.place, 'лентах, Ростовской области');
    assert.equal(weatherQuery('расскажи о работе', plural), null);
    assert.equal(weatherQuery('объясни погода', plural), null);
  } finally {
    globalThis.fetch = fetchBefore;
  }
}

main().then(() => console.log('PASS — small settlements, regional follow-ups, hourly and weekly weather')).catch(error => {
  console.error(error);
  process.exitCode = 1;
});
