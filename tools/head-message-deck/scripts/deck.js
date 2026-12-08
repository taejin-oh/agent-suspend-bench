// head-message-deck 공용 부품.
// 틀: 제목 → head message → sub message → 그림/표 → 출처. 배경 없음, 모노톤, 글꼴 하나.
// 사용법은 ../SKILL.md, 실제 사용 예는 example.js.
'use strict';
const fs = require('fs');
const pptxgen = require('pptxgenjs');

// 색. navy 가 기본이고, gray 는 색을 전혀 쓰지 않을 때(문서에 붙일 그림 등) 쓴다.
// main 은 강조, warn 은 주의·한계. 둘 다 채도를 낮춘 색이다.
const PALETTES = {
  navy: { ink: '222B33', gray: '5B6670', mute: '8A939B', line: 'C9CED3', grid: 'E3E6E9', pale: 'F3F5F7',
    main: '2F4B66', mainMid: '8FA3B8', mainPale: 'DCE4EC', warn: '9A4B45', warnPale: 'F1E3E1', white: 'FFFFFF' },
  gray: { ink: '000000', gray: '595959', mute: '7F7F7F', line: 'BFBFBF', grid: 'D9D9D9', pale: 'F2F2F2',
    main: '404040', mainMid: '8C8C8C', mainPale: 'E6E6E6', warn: '000000', warnPale: 'D9D9D9', white: 'FFFFFF' },
};

// 글자 폭 어림값(pt). 한글·한자는 전각, 그 밖은 반각으로 본다. 넘침 경고에만 쓴다.
const textWidth = (str, size) => [...str].reduce((a, ch) => a + (/[ᄀ-ᇿ⺀-ￜ]/.test(ch) ? 0.95 : ch === ' ' ? 0.3 : 0.55) * size, 0);
const lineCount = (str, size, wIn) => String(str).split('\n').reduce((n, p) => n + Math.max(1, Math.ceil(textWidth(p, size) / (wIn * 72))), 0);

function createDeck(opt = {}) {
  const paletteName = opt.palette || 'navy';
  if (!PALETTES[paletteName]) throw new Error(`palette 는 ${Object.keys(PALETTES).join(', ')} 중 하나여야 한다: ${paletteName}`);
  // 글꼴은 맑은 고딕(Malgun Gothic) 하나만 쓴다. DECK_FONT 는 맑은 고딕이 없는 PC에서 미리보기를 확인할 때만 쓴다.
  const F = opt.font || process.env.DECK_FONT || 'Malgun Gothic';
  const K = { ...PALETTES[paletteName], ...(opt.colors || {}) };

  const pres = new pptxgen();
  pres.layout = 'LAYOUT_WIDE'; // 13.333 x 7.5 인치
  pres.theme = { headFontFace: F, bodyFontFace: F };
  pres.title = opt.title || '';

  const X = 0.7, W = 11.93, R = X + W;
  const BODY = { x: X, y: 2.95, w: W, h: 3.8, bottom: 6.75 }; // slide() 의 그림 영역
  const FIG = { x: X, y: 1.75, w: W, h: 5.0, bottom: 6.75 };  // figure() 의 그림 영역
  const warnings = [];
  const warn = (m) => warnings.push(m);

  const ph = (name, type, y, h, o) => ({ placeholder: { options: { name, type, x: X, y, w: W, h, fontFace: F, margin: 0, ...o }, text: '' } });
  const titlePh = ph('title', 'title', 0.4, 0.55, { fontSize: 22, bold: true, color: K.ink, valign: 'middle', align: 'left' });
  const rulePh = { line: { x: X, y: 1.03, w: W, h: 0, line: { color: K.ink, width: 1 } } };
  const sourcePh = ph('source', 'body', 6.88, 0.46, { w: 10.6, fontSize: 9, color: K.mute, valign: 'middle' });
  const slideNumber = { x: 11.75, y: 6.98, w: 0.88, h: 0.28, fontFace: F, fontSize: 9, color: K.mute, align: 'right', margin: 0 };
  pres.defineSlideMaster({ title: 'CONTENT', background: { color: K.white }, slideNumber, objects: [
    titlePh, rulePh,
    ph('head', 'body', 1.2, 0.72, { fontSize: 17, bold: true, color: K.main, valign: 'middle' }),
    ph('sub', 'body', 1.98, 0.78, { fontSize: 12.5, color: K.gray, valign: 'top' }),
    sourcePh,
  ] });
  pres.defineSlideMaster({ title: 'FIGURE', background: { color: K.white }, slideNumber, objects: [
    titlePh, rulePh,
    ph('sub', 'body', 1.15, 0.42, { fontSize: 12.5, color: K.gray, valign: 'middle' }),
    sourcePh,
  ] });
  pres.defineSlideMaster({ title: 'COVER', background: { color: K.white }, objects: [] });

  let section = null, count = 0;
  const enter = (sec) => {
    const name = sec || section || '본문';
    if (name !== section) { pres.addSection({ title: name }); section = name; }
    return name;
  };
  const fit = (where, what, text, size, w, max) => {
    const n = lineCount(text, size, w);
    if (n > max) warn(`${where}: ${what} 이(가) 약 ${n}줄이다(자리는 ${max}줄). 문장을 줄인다.`);
  };
  const fill = (s, where, a, names) => {
    for (const [name, size, w, max, required] of names) {
      const text = a[name];
      if (!text) {
        if (required) throw new Error(`${where}: ${name} 이(가) 비어 있다. 이 틀에서는 반드시 채운다.`);
        warn(`${where}: ${name} 이(가) 비어 있다.`);
        s.addText(' ', { placeholder: name }); // 빈 개체 틀에 "텍스트를 입력하십시오"가 보이지 않게 한다
        continue;
      }
      fit(where, name, text, size, w, max);
      s.addText(text, { placeholder: name });
    }
    if (a.notes) s.addNotes(a.notes);
  };

  // 표지. { title, subtitle, note, section }
  function cover(a) {
    count++;
    const s = pres.addSlide({ masterName: 'COVER', sectionTitle: enter(a.section) });
    T(s, a.title, X, 2.7, W, 0.8, { fontSize: 30, bold: true, valign: 'middle' });
    s.addShape(pres.ShapeType.line, { x: X, y: 3.62, w: 2.2, h: 0, line: { color: K.main, width: 2 } });
    if (a.subtitle) T(s, a.subtitle, X, 3.8, W, 0.45, { fontSize: 15, color: K.gray, valign: 'middle' });
    if (a.note) T(s, a.note, X, 6.6, W, 0.3, { fontSize: 10.5, color: K.mute, valign: 'middle' });
    return s;
  }
  // 본문 장. { section, title, head, sub, source, notes }. 그림은 BODY 영역에 직접 그린다.
  function slide(a) {
    const where = `${++count}번째 장(${a.title || '제목 없음'})`;
    const s = pres.addSlide({ masterName: 'CONTENT', sectionTitle: enter(a.section) });
    fill(s, where, a, [['title', 22, W, 1, true], ['head', 17, W, 2, true], ['sub', 12.5, W, 3, false], ['source', 9, 10.6, 2, false]]);
    return s;
  }
  // 그림만 전달하는 장(head message 없음). { section, title, sub, source, notes }. 그림은 FIG 영역에 그린다.
  function figure(a) {
    const where = `${++count}번째 장(${a.title || '제목 없음'})`;
    const s = pres.addSlide({ masterName: 'FIGURE', sectionTitle: enter(a.section) });
    fill(s, where, a, [['title', 22, W, 1, true], ['sub', 12.5, W, 1, false], ['source', 9, 10.6, 2, false]]);
    return s;
  }

  // ----- 그림 부품. 좌표와 크기는 인치 -----
  // 글상자
  const T = (s, text, x, y, w, h, o = {}) =>
    s.addText(text, { x, y, w, h, margin: 0, isTextBox: true, fontFace: F, fontSize: 11, color: K.ink, valign: 'top', ...o });
  // 글자 없는 상자(영역 표시). fill, line 은 색 또는 null
  const box = (s, x, y, w, h, o = {}) => s.addShape(o.round ? pres.ShapeType.roundRect : pres.ShapeType.rect, {
    x, y, w, h, ...(o.round ? { rectRadius: 0.06 } : {}),
    fill: o.fill ? { color: o.fill } : { type: 'none' },
    line: o.line === null ? { type: 'none' } : { color: o.line || K.main, width: o.width || 0.75, dashType: o.dash ? 'dash' : 'solid' },
  });
  // 글자가 든 상자. 도형 하나로 만들어 PowerPoint에서 글자와 상자가 함께 움직인다.
  const node = (s, text, x, y, w, h, o = {}) => s.addText(text, {
    shape: o.round ? pres.ShapeType.roundRect : pres.ShapeType.rect, ...(o.round ? { rectRadius: 0.06 } : {}),
    x, y, w, h,
    fill: o.fill === null ? { type: 'none' } : { color: o.fill || K.white },
    line: o.line === null ? { type: 'none' } : { color: o.line || K.main, width: o.width || 0.75, dashType: o.dash ? 'dash' : 'solid' },
    fontFace: F, fontSize: o.size || 10.5, color: o.color || K.ink,
    ...(Array.isArray(text) ? {} : { bold: !!o.bold }), // 글이 여러 조각이면 굵기는 조각마다 정한다
    align: o.align || 'center', valign: o.valign || 'middle', margin: 3,
  });
  // node 에 넘기는 모양 네 가지. 강한 강조는 장마다 한두 곳에만 쓴다.
  const STYLE = {
    strong: { fill: K.main, line: K.main, color: K.white, bold: true }, // 핵심 한두 개
    soft: { fill: K.mainPale, line: K.mainMid },                        // 같은 묶음
    quiet: { fill: K.pale, line: K.line, color: K.gray },               // 배경이 되는 요소
    ghost: { line: K.mainMid, color: K.gray, dash: true },              // 비어 있음, 나중에 일어남
  };
  // 화살표 (x1,y1) → (x2,y2). { both, dash, color, plain }
  const arrow = (s, x1, y1, x2, y2, o = {}) => s.addShape(pres.ShapeType.line, {
    x: Math.min(x1, x2), y: Math.min(y1, y2), w: Math.abs(x2 - x1), h: Math.abs(y2 - y1), flipH: x2 < x1, flipV: y2 < y1,
    line: { color: o.color || K.gray, width: o.width || 1, endArrowType: o.plain ? 'none' : 'triangle',
      beginArrowType: o.both ? 'triangle' : 'none', dashType: o.dash ? 'dash' : 'solid' },
  });
  // 화살표 없는 선(구분선)
  const rule = (s, x1, y1, x2, y2, o = {}) => arrow(s, x1, y1, x2, y2, { color: K.line, width: 0.75, ...o, plain: true });

  // ----- 글 부품 -----
  const para = (t, o = {}) => ({ text: t, options: { breakLine: true, ...o } });
  const bullets = (arr, o = {}) => arr.map((d, j) => ({ text: d, options: { bullet: true, breakLine: j < arr.length - 1, paraSpaceAfter: 5, ...o } }));

  // ----- 표 -----
  const th = (t, o = {}) => ({ text: t, options: { bold: true, fill: { color: K.mainPale }, color: K.ink, ...o } });
  const td = (t, o = {}) => ({ text: t, options: { color: K.ink, ...o } });
  const tb = (t, o = {}) => td(t, { bold: true, ...o });
  // colW 는 비율(합 1). 예: [0.2, 0.5, 0.3]
  const table = (s, rows, x, y, w, colW, o = {}) => s.addTable(rows, {
    x, y, w, colW: colW.map((c) => w * c), fontFace: F, fontSize: 10.5, color: K.ink,
    border: { type: 'solid', pt: 0.5, color: K.line }, margin: [0.04, 0.09, 0.04, 0.09], valign: 'middle', ...o,
  });

  // ----- 차트(PowerPoint 차트로 들어가 데이터와 서식을 고칠 수 있다) -----
  const chartBase = (o = {}) => ({
    chartColors: [K.main, K.warn, K.mainMid, K.gray], fontFace: F,
    showTitle: !!o.title, titleFontFace: F, titleFontSize: 10.5, titleColor: K.ink,
    legendFontFace: F, legendFontSize: 9, legendColor: K.gray,
    dataLabelFontFace: F, dataLabelFontSize: 9.5, dataLabelColor: K.ink,
    catAxisLabelFontFace: F, catAxisLabelFontSize: 9, catAxisLabelColor: K.gray,
    valAxisLabelFontFace: F, valAxisLabelFontSize: 9, valAxisLabelColor: K.gray,
    catAxisTitleFontFace: F, catAxisTitleFontSize: 9, catAxisTitleColor: K.gray, showCatAxisTitle: !!o.catAxisTitle,
    valAxisTitleFontFace: F, valAxisTitleFontSize: 9, valAxisTitleColor: K.gray, showValAxisTitle: !!o.valAxisTitle,
    valGridLine: { color: K.grid, size: 0.5 }, catGridLine: { style: 'none' },
    ...o,
  });
  // type: 'bar' | 'line' | 'pie' | 'area' | 'scatter' | 'doughnut'. series: [{ name, labels, values }]
  const chart = (s, type, series, x, y, w, h, o = {}) => {
    const t = pres.charts[String(type).toUpperCase()];
    if (!t) throw new Error(`chart type 을 알 수 없다: ${type}`);
    const d = t === pres.charts.BAR ? { barDir: 'col', barGapWidthPct: 80, showLegend: series.length > 1 }
      : t === pres.charts.LINE ? { lineSize: 2, lineDataSymbolSize: 6, showLegend: series.length > 1, legendPos: 'r' } : {};
    return s.addChart(t, series, chartBase({ x, y, w, h, ...d, ...o }));
  };
  // 막대 + 선처럼 섞은 차트. parts: [{ type: 'bar', data: [...], options: {...} }, ...]
  const combo = (s, parts, x, y, w, h, o = {}) =>
    s.addChart(parts.map((p) => ({ ...p, type: pres.charts[String(p.type).toUpperCase()] })), chartBase({ x, y, w, h, ...o }));

  // 파일로 쓴 뒤 테마 색과 이름을 넣고, pptxgenjs 가 남기는 흠 두 가지를 고친다.
  async function save(file) {
    if (!file) throw new Error('출력 파일 이름이 없다. 예: node my-deck.js out.pptx');
    await pres.writeFile({ fileName: file });
    await finish(file, opt.themeName || opt.title || 'Head Message Deck', K);
    for (const m of warnings) console.log('경고: ' + m);
    console.log(`wrote ${file} (${count}장, 경고 ${warnings.length}건)`);
    return warnings;
  }

  return { pres, K, F, X, W, R, BODY, FIG, STYLE, warnings, cover, slide, figure, T, box, node, arrow, rule, para, bullets, th, td, tb, table, chartBase, chart, combo, save };
}

const DASHES = ['solid', 'dot', 'dash', 'lgDash', 'dashDot', 'lgDashDot', 'lgDashDotDot', 'sysDash', 'sysDot', 'sysDashDot', 'sysDashDotDot'];

async function finish(file, themeName, K) {
  const JSZip = require(require.resolve('jszip', { paths: [require.resolve('pptxgenjs')] }));
  const src = await JSZip.loadAsync(fs.readFileSync(file));
  const slots = { dk1: K.ink, lt1: K.white, dk2: K.main, lt2: K.pale, accent1: K.main, accent2: K.warn, accent3: K.mainMid,
    accent4: K.mainPale, accent5: K.gray, accent6: K.warnPale, hlink: K.main, folHlink: K.gray };
  const name = String(themeName).replace(/[\x00-\x1F]/g, '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  const scheme = `<a:clrScheme name="${name}">` + Object.entries(slots).map(([k, v]) => `<a:${k}><a:srgbClr val="${v}"/></a:${k}>`).join('') + '</a:clrScheme>';
  const dst = new JSZip();
  for (const [part, f] of Object.entries(src.files)) {
    if (f.dir) continue; // 폴더 항목은 문서의 일부가 아니다. 일부 편집 도구가 문제 삼아서 뺀다.
    if (!/\.(xml|rels)$/.test(part)) { dst.file(part, await f.async('nodebuffer'), { createFolders: false }); continue; }
    let xml = await f.async('string');
    if (part === 'ppt/theme/theme1.xml') {
      // PowerPoint 의 색 고르기 창에 이 장표의 색이 나오게 한다.
      xml = xml.replace(/<a:clrScheme\b[\s\S]*?<\/a:clrScheme>/, () => scheme)
        .replace(/(<a:(?:theme|fontScheme)\b[^>]*?\bname=")[^"]*"/g, (_, head) => `${head}${name}"`);
    }
    // 축이 0에서 만나게 한 차트에 pptxgenjs 가 잘못된 요소를 쓴다(PowerPoint 가 복구를 묻는다).
    xml = xml.split('<c:crossesAt val="autoZero"/>').join('<c:crosses val="autoZero"/>');
    const badColor = xml.match(/<a:srgbClr val="((?![0-9A-Fa-f]{6}")[^"]*)"/);
    if (badColor) throw new Error(`${part}: 색 값 "${badColor[1]}" 이(가) 6자리 16진수가 아니다. 색은 '2F4B66' 처럼 # 없이 6자리로 쓴다.`);
    const badDash = [...xml.matchAll(/<a:prstDash val="([^"]*)"/g)].find((m) => !DASHES.includes(m[1]));
    if (badDash) throw new Error(`${part}: 선 모양 "${badDash[1]}" 은(는) 쓸 수 없다. ${DASHES.join(', ')} 중 하나를 쓴다(차트의 lineDash 는 배열로 준다).`);
    dst.file(part, xml, { createFolders: false });
  }
  fs.writeFileSync(file, await dst.generateAsync({ type: 'nodebuffer', compression: 'DEFLATE' }));
}

module.exports = { createDeck, PALETTES };
