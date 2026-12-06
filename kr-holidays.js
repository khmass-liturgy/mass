// 한국 공휴일 — 날짜 색(토요일 파랑, 일요일·공휴일 빨강)에 쓴다.
// 「관공서의 공휴일에 관한 규정」 기준: 신정, 설날 연휴, 삼일절, 어린이날, 부처님오신날, 현충일, 광복절,
// 추석 연휴, 개천절, 한글날, 성탄절, 선거일, 대체공휴일. (근로자의 날·제헌절은 관공서 공휴일이 아니라 넣지 않았다)
(function () {
  // 음력 명절의 양력 날짜 [설날(음 1/1), 부처님오신날(음 4/8), 추석(음 8/15)].
  // ICU 단기(dangi) 달력으로 계산해 적었다 (윤달은 뺌).
  var LUNAR = {
    2020: ['01-25', '04-30', '10-01'], 2021: ['02-12', '05-19', '09-21'], 2022: ['02-01', '05-08', '09-10'],
    2023: ['01-22', '05-27', '09-29'], 2024: ['02-10', '05-15', '09-17'], 2025: ['01-29', '05-05', '10-06'],
    2026: ['02-17', '05-24', '09-25'], 2027: ['02-07', '05-13', '09-15'], 2028: ['01-27', '05-02', '10-03'],
    2029: ['02-13', '05-20', '09-22'], 2030: ['02-03', '05-09', '09-12'], 2031: ['01-23', '05-28', '10-01'],
    2032: ['02-11', '05-16', '09-19'], 2033: ['01-31', '05-06', '09-08'], 2034: ['02-19', '05-25', '09-27'],
    2035: ['02-08', '05-15', '09-16'], 2036: ['01-28', '05-03', '10-04'], 2037: ['02-15', '05-22', '09-24'],
    2038: ['02-04', '05-11', '09-13'], 2039: ['01-24', '04-30', '10-02'], 2040: ['02-12', '05-18', '09-21'],
    2041: ['02-01', '05-07', '09-10'], 2042: ['01-22', '05-26', '09-28'], 2043: ['02-10', '05-16', '09-17'],
    2044: ['01-30', '05-05', '10-05'], 2045: ['02-17', '05-24', '09-25'], 2046: ['02-06', '05-13', '09-15'],
    2047: ['01-26', '05-02', '10-04'], 2048: ['02-14', '05-20', '09-22'], 2049: ['02-02', '05-09', '09-11'],
    2050: ['01-23', '05-28', '09-30']
  };
  // 해마다 따로 정해지는 공휴일(선거일·임시공휴일). 새로 정해지면 여기에 더한다.
  var EXTRA = {
    '2024-04-10': '국회의원 선거일', '2024-10-01': '임시공휴일 (국군의 날)',
    '2025-01-27': '임시공휴일', '2025-06-03': '대통령 선거일',
    '2026-06-03': '전국동시지방선거일', '2028-04-12': '국회의원 선거일', '2030-06-05': '전국동시지방선거일'
  };
  var FIXED = [['01-01', '신정'], ['03-01', '삼일절'], ['05-05', '어린이날'], ['06-06', '현충일'],
               ['08-15', '광복절'], ['10-03', '개천절'], ['10-09', '한글날'], ['12-25', '성탄절']];
  // 토·일요일이나 다른 공휴일과 겹치면 대체공휴일이 붙는 날 (신정·현충일은 붙지 않는다)
  var SUBST = { '삼일절': 1, '어린이날': 1, '부처님오신날': 1, '광복절': 1, '개천절': 1, '한글날': 1, '성탄절': 1 };

  function pad(n) { return (n < 10 ? '0' : '') + n; }
  function md(d) { return pad(d.getMonth() + 1) + '-' + pad(d.getDate()); }
  function at(y, mmdd) { var p = mmdd.split('-'); return new Date(y, +p[0] - 1, +p[1]); }
  function plus(d, n) { return new Date(d.getFullYear(), d.getMonth(), d.getDate() + n); }

  var cache = {};
  function yearTable(y) {
    if (cache[y]) return cache[y];
    var h = {};
    function add(d, name) { var k = md(d); (h[k] = h[k] || []).push(name); }
    FIXED.forEach(function (f) { add(at(y, f[0]), f[1]); });
    Object.keys(EXTRA).forEach(function (k) { if (+k.slice(0, 4) === y) add(at(y, k.slice(5)), EXTRA[k]); });
    var lu = LUNAR[y], eves = [];
    if (lu) {
      [[lu[0], '설날'], [lu[2], '추석']].forEach(function (x) {
        var c = at(y, x[0]);
        add(plus(c, -1), x[1] + ' 연휴'); add(c, x[1]); add(plus(c, 1), x[1] + ' 연휴');
        eves.push(c);
      });
      add(at(y, lu[1]), '부처님오신날');
    }
    // 대체공휴일: 겹친 날 다음의 첫 '쉬지 않는 평일'(토·일·공휴일이 아닌 날)
    var from = [];
    // ① 설날·추석 연휴 사흘 가운데 일요일이거나 다른 공휴일과 겹친 날마다, 연휴 다음 날부터 찾는다
    eves.forEach(function (c) {
      for (var i = -1; i <= 1; i++) {
        var d = plus(c, i);
        if (d.getDay() === 0 || h[md(d)].length > 1) from.push(plus(c, 1));
      }
    });
    // ② 삼일절·어린이날·부처님오신날·광복절·개천절·한글날·성탄절이 토·일요일이거나 다른 공휴일과 겹치면 그날 다음부터
    //    (설날·추석 연휴와 겹친 경우는 ①에서 이미 셌다. 두 공휴일이 한날에 겹치면 대체공휴일은 하루다)
    Object.keys(h).forEach(function (k) {
      var names = h[k];
      if (!names.some(function (n) { return SUBST[n]; })) return;
      if (names.some(function (n) { return /설날|추석/.test(n); })) return;
      var d = at(y, k);
      if (d.getDay() === 0 || d.getDay() === 6 || names.length > 1) from.push(d);
    });
    from.sort(function (a, b) { return a - b; }).forEach(function (s) {
      var d = plus(s, 1);
      while (d.getDay() === 0 || d.getDay() === 6 || h[md(d)]) d = plus(d, 1);
      if (d.getFullYear() === y) add(d, '대체공휴일');
    });
    cache[y] = h;
    return h;
  }

  // date: 그 날짜의 연·월·일이 담긴 Date (시각은 보지 않는다)
  function name(date) {
    var h = yearTable(date.getFullYear())[md(date)];
    return h ? h.join(' · ') : '';
  }
  // 일요일·공휴일 'd-hol', 토요일 'd-sat', 평일 '' (공휴일인 토요일은 빨강)
  function cls(date) {
    if (date.getDay() === 0 || name(date)) return 'd-hol';
    return date.getDay() === 6 ? 'd-sat' : '';
  }
  // 날짜 글자(text)를 색 span 으로 감싼 HTML. 공휴일이면 이름을 툴팁으로 단다.
  function wrap(date, text) {
    var c = cls(date), n = name(date);
    var esc = String(text).replace(/&/g, '&amp;').replace(/</g, '&lt;');
    return c ? '<span class="' + c + '"' + (n ? ' title="' + n + '"' : '') + '>' + esc + '</span>' : esc;
  }

  window.KRHolidays = { name: name, cls: cls, wrap: wrap, yearTable: yearTable };
})();
