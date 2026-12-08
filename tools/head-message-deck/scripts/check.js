// 만든 장표가 스타일 규칙을 지켰는지 본다. 실패가 있으면 종료 코드 1.
// 사용: NODE_PATH=<pptxgenjs 가 설치된 node_modules> node check.js <deck.pptx>
//   실패: 글꼴이 섞임, 개체가 슬라이드 밖으로 나감
//   주의: 쨍한 색, 그림이 없는 장, 이미지로 넣은 그림, 출처 줄 영역을 침범한 개체
'use strict';
const fs = require('fs');
const JSZip = require(require.resolve('jszip', { paths: [require.resolve('pptxgenjs')] }));

const file = process.argv[2];
if (!file) { console.error('사용: node check.js <deck.pptx>'); process.exit(2); }

const EMU = 914400, SW = 13.333 * EMU, SH = 7.5 * EMU, TOL = 0.02 * EMU;
const SOURCE_TOP = 6.86 * EMU; // 출처 줄이 시작하는 높이

// 채도와 밝기가 모두 높으면 "쨍한 색"으로 본다.
function vivid(hex) {
  const [r, g, b] = [0, 2, 4].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
  const max = Math.max(r, g, b), min = Math.min(r, g, b);
  return max > 0.55 && (max - min) / (max || 1) > 0.6;
}

(async () => {
  const zip = await JSZip.loadAsync(fs.readFileSync(file));
  const read = (name) => zip.file(name).async('string');
  const fails = [], notes = [];

  const theme = await read('ppt/theme/theme1.xml');
  const font = (theme.match(/<a:minorFont>\s*<a:latin typeface="([^"]*)"/) || [])[1];
  const slides = Object.keys(zip.files).filter((n) => /^ppt\/slides\/slide\d+\.xml$/.test(n))
    .sort((a, b) => a.match(/\d+/)[0] - b.match(/\d+/)[0]);
  const charts = Object.keys(zip.files).filter((n) => /^ppt\/charts\/chart\d+\.xml$/.test(n));

  // 1. 글꼴: 슬라이드와 차트에는 장표 글꼴 하나만 있어야 한다.
  for (const name of [...slides, ...charts]) {
    const xml = await read(name);
    const other = [...new Set([...xml.matchAll(/typeface="([^"]*)"/g)].map((m) => m[1]))].filter((f) => f && f !== font && !f.startsWith('+'));
    if (other.length) fails.push(`${name}: 장표 글꼴(${font})이 아닌 글꼴이 있다: ${other.join(', ')}. 차트는 d.chart / d.chartBase 로 만들고 fontFace 를 따로 주지 않는다.`);
    const loud = [...new Set([...xml.matchAll(/<a:srgbClr val="([0-9A-Fa-f]{6})"/g)].map((m) => m[1].toUpperCase()))].filter(vivid);
    if (loud.length) notes.push(`${name}: 쨍한 색이 있다: ${loud.join(', ')}. d.K 의 색(main, warn 등)으로 바꾼다.`);
  }

  // 2. 장마다: 슬라이드 밖으로 나간 개체, 그림 유무, 이미지
  for (let i = 0; i < slides.length; i++) {
    const xml = await read(slides[i]);
    const no = `${i + 1}번째 장`;
    for (const m of xml.matchAll(/<a:off x="(-?\d+)" y="(-?\d+)"\s*\/>\s*<a:ext cx="(\d+)" cy="(\d+)"\s*\/>/g)) {
      const [x, y, w, h] = m.slice(1).map(Number);
      const at = `x=${(x / EMU).toFixed(2)}, y=${(y / EMU).toFixed(2)}, w=${(w / EMU).toFixed(2)}, h=${(h / EMU).toFixed(2)}`;
      if (x < -TOL || y < -TOL || x + w > SW + TOL || y + h > SH + TOL) fails.push(`${no}: 개체가 슬라이드(13.33 x 7.5) 밖으로 나갔다 (${at}).`);
      else if (i > 0 && y < SOURCE_TOP && y + h > SOURCE_TOP + TOL && y > 1.1 * EMU) notes.push(`${no}: 개체가 출처 줄 영역(y 6.86 아래)을 침범한다 (${at}). 그림은 d.BODY.bottom(6.75) 위에서 끝낸다.`);
    }
    const objects = (xml.match(/<p:(sp|cxnSp|graphicFrame|pic)>/g) || []).length;
    const holders = (xml.match(/<p:ph\b/g) || []).length;
    if (i > 0 && objects - holders <= 0) notes.push(`${no}: 그림, 표, 차트가 하나도 없다. head message 를 뒷받침하는 그림을 넣는다.`);
    const pics = (xml.match(/<p:pic>/g) || []).length;
    if (pics) notes.push(`${no}: 이미지가 ${pics}개 있다. 차트나 도식을 이미지로 넣었다면 PowerPoint 차트와 도형으로 바꾼다(받은 사람이 고칠 수 있어야 한다).`);
  }

  console.log(`${file}: ${slides.length}장, 차트 ${charts.length}개, 글꼴 ${font}`);
  for (const m of fails) console.log('실패: ' + m);
  for (const m of notes) console.log('주의: ' + m);
  console.log(`실패 ${fails.length}건, 주의 ${notes.length}건`);
  process.exit(fails.length ? 1 : 0);
})().catch((e) => { console.error('오류: ' + e.message); process.exit(2); });
