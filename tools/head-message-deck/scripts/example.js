// 예시 장표: 이 스타일의 규칙을 이 스타일로 설명한다(표지 1장 + 본문 4장 + 부록 1장).
// 새 장표를 만들 때 이 파일을 복사해 내용만 바꾼다.
// 사용: NODE_PATH=<pptxgenjs 가 설치된 node_modules> node example.js <out.pptx> [gray]
const { createDeck } = require('./deck.js');

const d = createDeck({ title: '장표 스타일 가이드', palette: process.argv[3] || 'navy' });
const { K, X, W, BODY, FIG, STYLE } = d;
const MAIN = '본문', APX = '부록';

d.cover({
  section: MAIN,
  title: '장표 스타일 가이드',
  subtitle: '제목, head message, sub message, 그림으로 만드는 장표의 틀과 스타일',
  note: '예시 자료  ·  수치는 모두 설명용 예시 값',
});

// ===== 1. 틀 =====
{
  const s = d.slide({
    section: MAIN,
    title: '1. 장표의 틀',
    head: '모든 장표를 제목, head message, sub message, 그림의 네 층으로 만들어, head message만 읽어도 그 장의 결론을 알 수 있게 한다.',
    sub: 'head message는 그 장이 말하려는 것을 한 문장으로 적은 것이고, sub message는 그 문장을 이해하는 데 필요한 조건과 배경이다.\n그림, 표, 차트는 head message를 뒷받침하는 근거이고, 맨 아래 출처 줄에 그 근거가 어디에서 왔는지 적는다.',
    source: '출처: 이 줄에 그림과 수치의 출처, 측정 조건을 적는다. 예) 문서 이름과 절, 측정 환경, 날짜.',
  });
  // 왼쪽: 장표 한 장의 축소 그림
  const mx = X, my = BODY.y + 0.1, mw = 5.6, mh = 3.5;
  d.box(s, mx, my, mw, mh, { line: K.gray });
  d.node(s, '제목', mx + 0.2, my + 0.18, mw - 0.4, 0.36, { ...STYLE.quiet, align: 'left', bold: true, color: K.ink });
  d.node(s, 'head message: 이 장의 결론 한 문장', mx + 0.2, my + 0.66, mw - 0.4, 0.5, { ...STYLE.strong, align: 'left' });
  d.node(s, 'sub message: 결론을 이해하는 데 필요한 조건과 배경', mx + 0.2, my + 1.24, mw - 0.4, 0.5, { ...STYLE.soft, align: 'left' });
  d.node(s, '그림 · 표 · 차트: 결론을 뒷받침하는 근거', mx + 0.2, my + 1.86, mw - 0.4, 1.1, { ...STYLE.ghost, color: K.ink });
  d.node(s, '출처', mx + 0.2, my + 3.06, mw - 0.4, 0.3, { line: null, fill: null, align: 'left', color: K.mute, size: 9 });
  d.arrow(s, mx + mw + 0.1, my + 1.75, mx + mw + 0.75, my + 1.75, { color: K.main });
  // 오른쪽: 층마다 무엇을 적는가
  d.table(s, [
    [d.th('층'), d.th('무엇을 적는가'), d.th('분량')],
    [d.tb('제목'), d.td('무엇에 대한 장인지. 본문은 "1. …", 부록은 "A1. …"로 번호를 붙인다'), d.td('1줄')],
    [d.tb('head message'), d.td('결론을 주어와 서술어가 있는 한 문장으로. 수치가 있으면 수치를 넣는다'), d.td('1~2줄')],
    [d.tb('sub message'), d.td('조건, 배경, 용어 풀이, 한계. head message를 되풀이하지 않는다'), d.td('2~3줄')],
    [d.tb('그림'), d.td('도식, 표, 차트 가운데 결론을 가장 잘 보여 주는 것. 장마다 하나 이상'), d.td('영역의 대부분')],
    [d.tb('출처'), d.td('근거의 위치와 측정 조건'), d.td('1~2줄')],
  ], mx + mw + 0.9, my, W - mw - 0.9, [0.24, 0.58, 0.18], { fontSize: 10 });
}

// ===== 2. 색과 글꼴 =====
{
  const s = d.slide({
    section: MAIN,
    title: '2. 색과 글꼴',
    head: '배경을 두지 않고, 무채색과 채도를 낮춘 색 두 가지만 쓰며, 글꼴은 맑은 고딕 하나만 쓴다.',
    sub: '색은 꾸밈이 아니라 구분에 쓴다. 강조색(main)은 그 장에서 가장 중요한 한두 곳에, 주의색(warn)은 한계나 나쁜 쪽 값에만 쓴다.\n그림자, 그라데이션, 아이콘 장식, 굵은 테두리는 쓰지 않는다. 선은 0.75~1 pt로 가늘게 긋는다.',
    source: '출처: 이 스킬의 scripts/deck.js 에 정의한 색(PALETTES)과 글자 크기.',
  });
  const y0 = BODY.y + 0.05;
  d.T(s, '색 (palette: navy)', X, y0, 5.6, 0.28, { bold: true, fontSize: 12.5 });
  const sw = [['ink', '글자'], ['gray', '보조 글자'], ['mute', '출처'], ['line', '구분선'], ['pale', '옅은 바탕'],
    ['main', '강조'], ['mainMid', '강조 보조'], ['mainPale', '표 머리'], ['warn', '주의'], ['warnPale', '주의 바탕']];
  sw.forEach(([key, use], i) => {
    const cx = X + (i % 5) * 1.12, cy = y0 + 0.42 + Math.floor(i / 5) * 1.5;
    d.box(s, cx, cy, 1.0, 0.62, { fill: K[key], line: K.line });
    d.T(s, [d.para(key, { bold: true }), d.para(use, { color: K.gray }), { text: K[key], options: { color: K.mute } }], cx, cy + 0.68, 1.0, 0.66, { fontSize: 9.5 });
  });
  d.rule(s, X + 5.85, y0, X + 5.85, y0 + 3.5, { dash: true });
  d.T(s, '글자 크기 (맑은 고딕)', X + 6.1, y0, 5.6, 0.28, { bold: true, fontSize: 12.5 });
  d.table(s, [
    [d.th('요소'), d.th('크기'), d.th('굵기 · 색')],
    [d.tb('표지 제목'), d.td('30 pt'), d.td('굵게, ink')],
    [d.tb('제목'), d.td('22 pt'), d.td('굵게, ink. 아래에 1 pt 선')],
    [d.tb('head message'), d.td('17 pt'), d.td('굵게, main')],
    [d.tb('sub message'), d.td('12.5 pt'), d.td('보통, gray')],
    [d.tb('그림 안의 글자'), d.td('10~13 pt'), d.td('보통, ink. 소제목만 굵게')],
    [d.tb('캡션 · 축 · 범례'), d.td('9~10 pt'), d.td('보통, gray')],
    [d.tb('출처 · 쪽 번호'), d.td('9 pt'), d.td('보통, mute')],
  ], X + 6.1, y0 + 0.42, W - 6.1, [0.34, 0.2, 0.46], { fontSize: 10 });
}

// ===== 3. 차트와 표 =====
{
  const s = d.slide({
    section: MAIN,
    title: '3. 차트와 표',
    head: '차트와 표는 PowerPoint에서 고칠 수 있는 형태로 넣고, 수치 옆에 그 수치가 뜻하는 바를 문장으로 적는다.',
    sub: '차트를 이미지로 붙이면 받은 사람이 숫자와 글자를 고칠 수 없다. PowerPoint 차트, 표, 도형으로 넣는다.\n수치에는 성격(실측, 계산, 추정)을 적고, 이 자료로 말할 수 없는 것도 함께 적는다.',
    source: '출처: 설명용 예시 값(실제 측정값이 아님).',
  });
  const y0 = BODY.y + 0.1, pw = 5.7, gap = W - 2 * pw, ch = 2.35;
  const lab = ['10', '20', '40', '60', '80'];
  d.chart(s, 'bar', [{ name: 'GiB', labels: ['전체 용량', '예약', '실제 사용'], values: [64, 60, 22] }], X, y0, pw, ch, {
    title: '① 메모리: 예약과 실제 사용 (GiB, 예시)', chartColors: [K.mainMid, K.main, K.warn],
    showValue: true, dataLabelPosition: 'outEnd', dataLabelFormatCode: '0', valAxisMinVal: 0, valAxisMaxVal: 80, valAxisMajorUnit: 20,
  });
  d.chart(s, 'line', [
    { name: '방식 A', labels: lab, values: [0.5, 0.5, 0.6, 2.4, 15] },
    { name: '방식 B', labels: lab, values: [0.4, 0.5, 1.2, 28, 55] },
  ], X + pw + gap, y0, pw, ch, {
    title: '② 응답 지연 p95 (초, 로그 축, 예시)', catAxisTitle: '동시 사용자 수',
    valAxisLogScaleBase: 10, valAxisMinVal: 0.1, valAxisMaxVal: 100,
  });
  const cap = (i, lines) => d.T(s, d.bullets(lines, { fontSize: 10 }), X + i * (pw + gap), y0 + ch + 0.1, pw, 0.8, { fontSize: 10 });
  cap(0, ['예약은 용량을 거의 채웠지만 실제로 쓴 양은 절반이 안 된다', '더 받을 수 있는 수를 정하는 것은 실제 사용량이 아니라 예약이다']);
  cap(1, ['40명까지는 두 방식 모두 1초 안팎이다', '60명부터 급증하고, 방식 B가 더 나쁘다']);
  d.T(s, '이 자료로 말할 수 없는 것: 41~59명 구간(재지 않음), 장시간 안정성.', X, BODY.bottom - 0.28, W, 0.26, { fontSize: 9.5, color: K.warn });
}

// ===== 4. 그림만 전달하는 장 =====
{
  const s = d.figure({
    section: MAIN,
    title: '4. 그림만 전달할 때: 처리 한 번의 단계',
    sub: '문서에 넣을 그림을 고칠 수 있게 전달할 때 쓰는 틀이다. head message 없이 제목과 그림만 둔다.',
    source: '회색 바탕: 저장 장치가 관여하는 단계 · 점선: 응답 뒤에 진행되는 일 (설명용 예시)',
  });
  const bw = 2.3, bh = 1.35, gx = (W - 4 * bw) / 3, row = (i) => FIG.y + 0.6 + i * 2.5;
  const bx = (i) => X + i * (bw + gx);
  const step = (i, r, name, lines, style) => d.node(s, [
    { text: name, options: { fontSize: 14, bold: true, breakLine: lines.length > 0 } },
    ...lines.map((t, j) => ({ text: t, options: { fontSize: 11, color: style === STYLE.strong ? K.white : K.gray, bold: false, breakLine: j < lines.length - 1 } })),
  ], bx(i), row(r), bw, bh, { round: true, ...style });
  d.T(s, '저장', X, row(0) - 0.4, 2, 0.3, { bold: true, fontSize: 12, color: K.gray });
  d.T(s, '복원', X, row(1) - 0.4, 2, 0.3, { bold: true, fontSize: 12, color: K.gray });
  step(0, 0, '실행 중', [], {});
  step(1, 0, '상태 저장', ['메모리 내용을', '로컬 디스크에 씀'], STYLE.soft);
  step(2, 0, '원격 보관', ['저장 5분 뒤'], STYLE.soft);
  step(3, 0, '로컬 사본 삭제', ['저장 30분 뒤'], STYLE.ghost);
  step(0, 1, '자리 확보', ['빈 자리가 날 때까지 대기'], {});
  step(1, 1, '상태 읽기', ['대기 시간에 따라', '읽는 곳이 달라짐'], STYLE.strong);
  step(2, 1, '복원', ['메모리를 되살림'], {});
  step(3, 1, '실행 재개', [], {});
  for (let r = 0; r < 2; r++) for (let i = 0; i < 3; i++) d.arrow(s, bx(i) + bw, row(r) + bh / 2, bx(i + 1), row(r) + bh / 2, { dash: r === 0 && i > 0 });
  d.arrow(s, bx(1) + bw / 2, row(0) + bh, bx(1) + bw / 2, row(1), { color: K.main });
  d.T(s, '대기 시간', bx(1) + bw / 2 + 0.1, row(0) + bh + 0.42, 1.5, 0.26, { color: K.gray });
}

// ===== A1. 만드는 순서 =====
{
  const s = d.slide({
    section: APX,
    title: 'A1. 만드는 순서',
    head: '장표를 그리기 전에 장마다 네 층을 글로 먼저 채우고, 만든 뒤에는 점검 스크립트와 눈으로 확인한다.',
    sub: '본문은 결론을 전하는 데 꼭 필요한 장만 두고, 근거의 세부와 환경 설명은 부록으로 보낸다.',
    source: '출처: 이 스킬의 SKILL.md "만드는 순서".',
  });
  d.table(s, [
    [d.th('순서'), d.th('하는 일'), d.th('확인')],
    [d.tb('1. 개요'), d.td('장마다 제목, head message, sub message, 그림의 종류, 출처를 표로 적는다'), d.td('head message만 이어 읽어도 이야기가 통하는가')],
    [d.tb('2. 대본 작성'), d.td('example.js 를 복사해 장마다 내용을 채우고, 그림을 BODY 영역 안에 그린다'), d.td('좌표가 영역(BODY, FIG)을 벗어나지 않는가')],
    [d.tb('3. 생성'), d.td('node <대본>.js <출력>.pptx'), d.td('경고 0건')],
    [d.tb('4. 점검'), d.td('node check.js <출력>.pptx'), d.td('"실패 0건"')],
    [d.tb('5. 눈으로 확인'), d.td('render.sh 로 이미지를 만들어 장마다 본다'), d.td('글자 넘침, 겹침, 빈 자리')],
  ], X, BODY.y + 0.1, W, [0.16, 0.5, 0.34], { fontSize: 10.5 });
}

d.save(process.argv[2]).catch((e) => { console.error('오류: ' + e.message); process.exit(1); });
