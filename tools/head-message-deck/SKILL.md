---
name: head-message-deck
description: 제목 → head message → sub message → 그림 → 출처의 틀과, 배경 없는 모노톤·맑은 고딕 스타일로 PowerPoint(.pptx) 장표를 만든다. 사용자가 장표, PPT, 슬라이드, 발표 자료, 보고 자료, 공유 자료, 과제 제안 자료를 만들어 달라고 할 때, "이전 장표와 같은 스타일/포맷/구성으로"라고 할 때, 문서나 주간 보고에 들어갈 그림·차트를 "고칠 수 있게 PPT로" 달라고 할 때는 형식 이름을 말하지 않았더라도 이 스킬을 쓴다. 공용 부품(scripts/deck.js), 예시 대본(scripts/example.js), 점검 스크립트(scripts/check.js)가 들어 있어 Node.js와 pptxgenjs만 있으면 어디서나 같은 결과가 나온다.
---

# head-message-deck

모든 장을 같은 틀로 만드는 장표 스킬이다. 읽는 사람은 장마다 head message 한 문장만 읽어도 결론을 알 수 있고, 받은 사람은 PowerPoint에서 글자, 도형, 차트 데이터를 직접 고칠 수 있다.

틀과 스타일은 `scripts/deck.js`가 정한다. 글자 크기, 위치, 색을 직접 정하지 말고 이 부품을 쓴다. 장표마다 모양이 달라지지 않게 하려는 것이다.

## 준비 (작업 폴더마다 한 번)

Node.js 18 이상이 필요하다. `scripts` 폴더를 작업 폴더로 통째로 복사하고 그 안에서 설치하면 경로를 맞출 일이 없다.

```bash
cp -r <이 스킬 폴더>/scripts ./deck-kit && cd deck-kit
npm install            # package.json 에 적힌 pptxgenjs 4.x 를 받는다
node example.js example.pptx && node check.js example.pptx   # "실패 0건"이 나오면 준비 끝
```

- pptxgenjs가 이미 다른 곳에 설치돼 있으면 `npm install` 대신 `export NODE_PATH=<그 node_modules 의 절대 경로>`를 쓴다.
- 인터넷이 막힌 곳이면 pptxgenjs가 설치된 `node_modules` 폴더를 다른 PC에서 통째로 복사해 온다.

## 만드는 순서

1. **개요를 글로 먼저 쓴다.** 장마다 제목, head message, sub message, 그림의 종류(도식·표·차트), 출처를 표로 적는다. head message만 위에서 아래로 이어 읽어 이야기가 통하는지 확인한 뒤에 그리기 시작한다. 그림부터 그리면 결론이 없는 장이 생긴다.
2. **대본을 쓴다.** `example.js`를 같은 폴더(`deck-kit`) 안에 `<이름>.js`로 복사해 내용을 바꾼다. `deck.js`와 같은 폴더에 있어야 `require('./deck.js')`가 맞는다. 한 장이 `{ ... }` 블록 하나다. 그림은 `d.BODY`(본문 장) 또는 `d.FIG`(그림만 있는 장) 영역 안에 그린다.
3. **만든다.** `node <이름>.js <출력>.pptx`. "경고"가 나오면(문장이 자리보다 길다, 층이 비었다) 대본을 고쳐 0건으로 만든다.
4. **점검한다.** `node check.js <출력>.pptx`. "실패"는 반드시 고치고, "주의"는 하나씩 읽고 의도한 것이 아니면 고친다.
5. **눈으로 본다.** `sh render.sh <출력>.pptx <폴더>`로 장마다 PNG를 만들어 본다. 글자 넘침, 겹침, 한쪽으로 쏠린 배치, 빈 자리를 찾는다. LibreOffice가 없으면 이 단계는 건너뛰고, 건너뛰었다고 사용자에게 알린다.
6. **전달한다.** `.pptx`와 대본(`.js`)을 함께 둔다. 대본이 있어야 나중에 내용을 바꿔 다시 만들 수 있다.

## 틀: 한 장의 네 층과 출처

| 층 | 무엇을 적는가 | 분량 |
|---|---|---|
| 제목 | 무엇에 대한 장인지. 본문은 `1. …`, 부록은 `A1. …`로 번호를 붙인다 | 1줄 |
| head message | 그 장의 결론을 주어와 서술어가 있는 한 문장으로. 수치가 결론이면 수치를 넣는다 | 1~2줄 |
| sub message | 결론을 이해하는 데 필요한 조건, 배경, 용어 풀이, 한계. head message를 되풀이하지 않는다 | 2~3줄 |
| 그림 | 도식, 표, 차트 가운데 결론을 가장 잘 보여 주는 것. 장마다 하나 이상 | 영역의 대부분 |
| 출처 | 그림과 수치가 어디에서 왔는지, 어떤 조건에서 잰 것인지 | 1~2줄 |

- head message가 "~에 대해 알아본다", "~의 구조" 같은 주제 소개면 다시 쓴다. "그래서 무엇인가"에 답하는 문장이어야 한다.
  - 나쁨: `응답 지연 측정 결과`
  - 좋음: `동시 사용자 40명까지는 응답이 1초 이내였고, 60명부터 급증했다.`
- 한 장에 결론은 하나다. 결론이 둘이면 장을 나눈다.
- 그림 아래에 그 그림에서 읽어야 할 것을 한두 줄로 적는다. 숫자만 두지 않고 그 숫자가 뜻하는 바를 적는다.

## 구성: 장표 전체

- **표지**(`d.cover`): 제목, 한 줄 부제, 날짜와 기준(버전, 측정일 등).
- **본문**: 결론을 전하는 데 꼭 필요한 장만 둔다. 보통 5~10장. 순서는 "무엇인가 → 어떻게 동작하나 → 무엇을 확인했나 → 그래서 무엇을 할 것인가".
- **부록**(`section: '부록'`, 제목 `A1. …`): 환경, 상세 수치, 하지 않은 것, 용어. 본문에서 "(부록 A3)"처럼 가리킨다.
- **그림만 전달할 때**(`d.figure`): 문서나 보고서에 넣을 그림을 고칠 수 있는 형태로 달라는 요청에 쓴다. head message 없이 제목, 한 줄 설명, 그림, 출처만 둔다. 표지는 만들지 않는다.

## 스타일 규칙

- **배경 없음.** 흰 바탕에 제목 아래 1 pt 선 하나만 둔다. 로고, 띠, 바탕 그림을 넣지 않는다.
- **모노톤.** 무채색에 채도를 낮춘 색 두 가지만 쓴다. `d.K.main`(강조)은 그 장에서 가장 중요한 한두 곳에, `d.K.warn`(주의)은 한계나 나쁜 쪽 값에만 쓴다. 쨍한 파랑·빨강·초록, 그림자, 그라데이션, 장식용 아이콘은 쓰지 않는다. 색을 전혀 쓰지 않으려면 `palette: 'gray'`.
- **글꼴은 맑은 고딕 하나.** 부품이 넣어 주므로 `fontFace`를 따로 주지 않는다.
- **글자 크기.** 표지 제목 30, 제목 22, head 17, sub 12.5, 그림 안 10~13, 캡션·축·범례 9~10, 출처 9 pt. 9 pt보다 작게 쓰지 않는다. 자리가 모자라면 글자를 줄이지 말고 문장을 줄이거나 장을 나눈다.
- **선은 가늘게.** 0.75~1 pt. 점선은 "비어 있음", "나중에 일어남", "영역 묶음"처럼 뜻이 있을 때만 쓴다.
- **고칠 수 있는 형태.** 차트는 PowerPoint 차트(`d.chart`), 표는 표(`d.table`), 도식은 도형(`d.node`, `d.arrow`)으로 넣는다. 다른 도구로 그린 그림을 이미지로 붙이지 않는다. 받은 사람이 숫자와 글자를 고칠 수 없기 때문이다.

## 부품 (`scripts/deck.js`)

좌표와 크기는 인치다. 슬라이드는 13.33 × 7.5, 쓸 수 있는 가로는 `d.X`(0.7)부터 폭 `d.W`(11.93)이다.

```js
const { createDeck } = require('./deck.js');
const d = createDeck({ title: '장표 제목', palette: 'navy' });   // palette: 'navy'(기본) | 'gray'
const { K, X, W, BODY, FIG, STYLE } = d;

d.cover({ section: '본문', title: '…', subtitle: '…', note: '2026-12-08 · 기준: …' });
const s = d.slide({ section: '본문', title: '1. …', head: '…', sub: '…', source: '출처: …' });
// 여기서 s 의 BODY 영역(y 2.95 ~ 6.75)에 그림을 그린다
d.save(process.argv[2]);
```

| 부품 | 쓰임 |
|---|---|
| `d.slide({section,title,head,sub,source,notes})` | 본문 장. title과 head가 비면 오류가 난다. 그림 영역은 `d.BODY` = `{x:0.7, y:2.95, w:11.93, h:3.8, bottom:6.75}` |
| `d.figure({section,title,sub,source})` | 그림만 있는 장. 그림 영역은 `d.FIG` = `{y:1.75, h:5.0, bottom:6.75}` |
| `d.T(s, text, x, y, w, h, {fontSize,color,bold,align,valign})` | 글상자. text는 문자열 또는 `d.bullets([...])`, `[d.para('줄1'), {text:'줄2'}]` |
| `d.node(s, text, x, y, w, h, opts)` | 글자가 든 상자(도형 하나라 글자와 함께 움직인다). opts에 `d.STYLE.strong / soft / quiet / ghost` 또는 `{fill,line,color,size,bold,dash,round,align}` |
| `d.box(s, x, y, w, h, {fill,line,dash,round})` | 글자 없는 상자. 여러 요소를 묶는 영역 표시 |
| `d.arrow(s, x1, y1, x2, y2, {both,dash,color})` | 화살표. `d.rule(...)`은 화살촉 없는 구분선 |
| `d.table(s, rows, x, y, w, [비율…], opts)` | 표. 칸은 `d.th('머리')`, `d.td('내용')`, `d.tb('굵게')`. 비율의 합은 1. opts는 pptxgenjs 표 옵션으로 그대로 넘어간다: `fontSize`, `rowH`(행 높이, 인치. 표가 영역보다 작을 때 키운다), `align` |
| `d.chart(s, 'bar'\|'line'\|…, series, x, y, w, h, opts)` | 차트. series는 `[{name, labels, values}]`. opts는 pptxgenjs 차트 옵션으로 그대로 넘어간다(아래 목록) |
| `d.combo(s, [{type:'bar',data,options},{type:'line',data,options}], x, y, w, h, opts)` | 막대와 선을 겹친 차트 |
| `d.pres` | pptxgenjs 객체. 부품에 없는 것이 필요할 때만 직접 쓰고, 색은 `d.K`, 글꼴은 `d.F`를 넘긴다 |

자주 쓰는 차트 옵션: `title`, `catAxisTitle`, `valAxisTitle`, `chartColors: [K.main, K.warn]`, `showLegend`, `legendPos: 'b'|'r'`, `showValue: true`와 `dataLabelPosition`(막대 `'outEnd'`, 선 `'t'`, 누적 막대 `'ctr'`), `dataLabelFormatCode: '0'|'0.0'|'General'`, `valAxisMinVal`, `valAxisMaxVal`, `valAxisMajorUnit`, `valAxisLogScaleBase: 10`, `barGrouping: 'stacked'`, `barDir: 'bar'`(가로 막대), `lineDataSymbol: 'none'`.

`example.js`에 도식, 색 견본, 표, 차트 두 개, 흐름도, 부록 표의 실제 코드가 있다. 비슷한 장을 찾아 그 블록을 복사해 고치는 것이 가장 빠르다.

## 그림을 그릴 때

- 기준점을 변수로 잡고(`const y0 = BODY.y + 0.1`) 상대 좌표로 그린다. 숫자를 흩어 쓰면 한 곳을 옮길 때 나머지가 어긋난다.
- 같은 종류의 상자는 크기와 간격을 같게 한다. 반복은 `for`로 돌린다.
- 그림은 `BODY.bottom`(6.75) 위에서 끝낸다. 그 아래는 출처 줄이다.
- 그림이 영역의 절반도 못 채우면 크게 키우거나, 옆에 표나 설명을 둔다. 상자 한 줄만 있는 흐름도라면 상자 높이를 1인치 이상으로 하고 상자 안에 설명 한두 줄을 넣는다. 한쪽 구석에 작은 그림만 있는 장을 만들지 않는다.
- 차트 여러 개를 나란히 둘 때는 폭과 높이를 같게 하고, 각 차트 아래에 `d.bullets`로 읽는 법을 적는다.

## 흔한 실수 (pptxgenjs)

- 색은 `'2F4B66'`처럼 `#` 없이 6자리로 쓴다. `#`이 있거나 8자리면 파일이 깨진다.
- 한 `addText`에 여러 조각을 넣을 때 마지막을 뺀 조각마다 `breakLine: true`. 목록은 글자 `•`를 쓰지 말고 `d.bullets`.
- 누적 막대(`barGrouping: 'stacked'`)의 `dataLabelPosition`은 `'ctr'`만 쓴다. `'outEnd'`는 파일이 깨진다.
- 차트의 점선은 `lineDash: ['dash']`처럼 계열마다 하나씩 배열로 준다.
- 옵션 객체를 변수에 담아 두 번 넘기지 않는다(라이브러리가 값을 바꿔 버린다). `d.STYLE.*`은 `{ ...STYLE.soft, align: 'left' }`처럼 펼쳐서 쓴다.
- `d.node`에 조각 배열을 넘기면 굵기는 조각마다 정한다(`{ text, options: { bold: true } }`).
- 맑은 고딕이 없는 PC(맥, 리눅스)에서는 미리보기가 다른 글꼴로 그려져 줄바꿈이 실제와 조금 다르고, 글자 굵기가 섞여 보일 수 있다(파일의 문제가 아니다). 미리보기만 확인할 때는 `DECK_FONT='<설치된 한글 글꼴>' node <이름>.js preview.pptx`로 따로 만들어 본다. 전달하는 파일은 `DECK_FONT` 없이 만든 것이다. 글꼴 파일을 내려받아 설치하지 않는다.

## 표현 원칙

- 읽는 사람이 전문가면 쉬운 비유보다 정식 용어를 쓴다. 낯선 용어는 처음 나올 때 괄호나 작은 글씨로 풀어 준다.
- 수치마다 성격을 적는다: 실측, 계산, 추정, 문서의 예시 값. 남의 수치는 "우리가 확인한 값은 아니다"처럼 구분한다.
- "이 자료로 말할 수 없는 것"을 한 줄로 적는다(`color: K.warn`). 재지 않은 구간, 짧은 시험, 한 가지 환경 같은 한계다.
- 문장은 "~이다/~한다"로 끝내고, 한 문장에 한 가지만 담는다.
