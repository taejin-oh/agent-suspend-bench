#!/bin/sh
# 장표를 장마다 PNG 로 바꿔 눈으로 확인한다. LibreOffice(soffice)와 poppler(pdftoppm)가 있어야 한다.
# 사용: sh render.sh <deck.pptx> <출력 폴더>
# 맑은 고딕이 없는 PC에서는 다른 글꼴로 바뀌어 그려지므로 줄바꿈 위치가 실제와 조금 다를 수 있다.
set -e
deck="$1"; out="$2"
[ -n "$deck" ] && [ -n "$out" ] || { echo "사용: sh render.sh <deck.pptx> <출력 폴더>"; exit 2; }
command -v soffice >/dev/null || { echo "soffice(LibreOffice)가 없다. 이 단계는 건너뛰고 PowerPoint에서 직접 열어 확인한다."; exit 3; }
command -v pdftoppm >/dev/null || { echo "pdftoppm(poppler)이 없다. 이 단계는 건너뛰고 PowerPoint에서 직접 열어 확인한다."; exit 3; }
mkdir -p "$out"
soffice --headless --convert-to pdf --outdir "$out" "$deck" >/dev/null
name=$(basename "$deck" .pptx)
pdftoppm -r 80 -png "$out/$name.pdf" "$out/slide"
ls "$out"/slide*.png
