# head-message-deck

제목 → head message → sub message → 그림·표·차트 → 출처의 틀과, 배경 없는 모노톤·맑은 고딕 스타일로 PowerPoint(.pptx) 장표를 만드는 스킬이다. 이 저장소의 측정 코드와는 독립된 도구다.

## 들어 있는 것

| 파일 | 내용 |
|---|---|
| `SKILL.md` | 설명서. 준비, 만드는 순서, 틀, 구성, 스타일 규칙, 부품 사용법, 흔한 실수 |
| `scripts/deck.js` | 공용 부품. 틀(제목·head·sub·출처·쪽 번호), 색, 글꼴, 도형·표·차트 부품, 저장 |
| `scripts/example.js` | 예시 대본(표지 1 + 본문 4 + 부록 1). 새 장표는 이 파일을 복사해 내용만 바꾼다 |
| `scripts/check.js` | 점검. 글꼴 섞임, 슬라이드 밖으로 나간 개체, 쨍한 색, 그림 없는 장, 이미지로 넣은 그림 |
| `scripts/render.sh` | 장마다 PNG로 바꿔 눈으로 확인(LibreOffice, poppler가 있을 때만) |
| `scripts/package.json` | `npm install`이 받을 것(pptxgenjs 4.x) |

예시의 수치는 모두 지어낸 값이다.

## 쓰는 방법

필요한 것은 Node.js 18 이상과 pptxgenjs 4.x(npm)뿐이다. 눈으로 확인하는 단계에만 LibreOffice와 poppler가 더 필요하다(없으면 건너뛴다). 인터넷이 막힌 곳에서는 `npm install`이 안 되므로 `node_modules` 폴더를 복사해 간다.

**가. Claude Code** — 이 폴더(`head-message-deck`)를 `~/.claude/skills/` 아래(모든 프로젝트) 또는 프로젝트의 `.claude/skills/` 아래(그 프로젝트만)에 복사한다. 그 뒤 "장표 만들어 줘"라고 하면 이 스킬을 쓴다.

**나. 스킬 기능이 없는 에이전트** — 작업을 시킬 때 아래 문구를 앞에 붙인다.

> `<이 폴더의 경로>/SKILL.md`를 끝까지 읽고 거기 적힌 순서를 그대로 따라 장표를 만들어라. 글자 크기, 색, 위치를 직접 정하지 말고 `scripts/deck.js`의 부품만 써라. 생성할 때 "경고 0건", 점검할 때 "실패 0건"이 나올 때까지 고쳐라.

**다. 사람이 직접**

```sh
cd scripts
npm install
node example.js out.pptx        # 남색 계열(기본)
node example.js out-gray.pptx gray   # 회색 계열
node check.js out.pptx          # "실패 0건"이면 통과
```

## 확인한 것과 확인하지 못한 것

확인한 것(macOS, 2026-12-08): 예시 대본이 경고 0건으로 만들어지고 점검이 "실패 0건, 주의 0건"을 낸다. 만든 파일이 OOXML 검증을 통과한다.

확인하지 못한 것: Windows PowerPoint에서 직접 열어 본 모습, 리눅스에서의 실행(Node.js만 쓰므로 같을 것으로 본다. 추정).
