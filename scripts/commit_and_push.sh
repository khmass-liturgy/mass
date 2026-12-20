#!/usr/bin/env bash
# 자동 업데이트 워크플로가 만든 데이터 파일을 main 에 커밋·푸시한다.
#
#   사용법: scripts/commit_and_push.sh "<커밋 메시지>" <경로> [<경로> ...]
#   환경변수: SKIP_IF_ONLY_UPDATED=1  → 바뀐 줄이 "updated" 갱신 시각뿐이면 커밋하지 않는다.
#             PUSH_MAX_ATTEMPTS (기본 6), PUSH_BRANCH (기본 main)
#
# 왜 필요한가
#   스무 개 가까운 워크플로가 같은 main 에 푸시한다. 체크아웃 뒤 다른 워크플로가
#   먼저 푸시하면 'rejected (fetch first)' 나 'cannot lock ref' 로 거절되고,
#   GitHub 쪽 일시 오류(Internal Server Error)도 가끔 난다. 그냥 'git push' 한 번이면
#   이럴 때 그 회차 갱신이 통째로 실패한다.
#
# 어떻게 하나
#   1. 넘겨받은 경로만 스테이징하고, 바뀐 게 없으면 성공으로 끝낸다.
#   2. 커밋하고 푸시한다. 거절되면 잠깐 기다렸다가 origin/main 을 새로 받는다.
#   3. rebase 대신 '최신 main 위에 내 결과 파일을 다시 얹어' 커밋한다.
#      이 파일들은 매번 통째로 다시 만드는 결과물이라 이쪽이 충돌 없이 항상 맞다.
#      (같은 워크플로가 겹쳐 돌아 같은 파일을 고쳐도 rebase 충돌로 멈추지 않는다.)
#   4. 정해진 횟수를 다 써도 안 되면 ::error:: 를 남기고 실패로 끝낸다.
#      (예전 재시도 반복문은 끝까지 실패해도 단계가 '성공'으로 끝나 실패를 숨겼다.)
set -euo pipefail

if [ "$#" -lt 2 ]; then
  echo "사용법: $0 \"<커밋 메시지>\" <경로> [<경로> ...]" >&2
  exit 2
fi

MESSAGE="$1"
shift
PATHS=("$@")
BRANCH="${PUSH_BRANCH:-main}"
MAX_ATTEMPTS="${PUSH_MAX_ATTEMPTS:-6}"

git config user.name "github-actions[bot]"
git config user.email "github-actions[bot]@users.noreply.github.com"

# 있는 경로만 다룬다 (수집 단계가 파일을 못 만든 경우 대비).
EXISTING=()
for p in "${PATHS[@]}"; do
  if [ -e "$p" ]; then
    EXISTING+=("$p")
  else
    echo "::warning::$p 가 없어 건너뜁니다."
  fi
done
if [ "${#EXISTING[@]}" -eq 0 ]; then
  echo "커밋할 파일이 없습니다."
  exit 0
fi

git add -- "${EXISTING[@]}"
if git diff --cached --quiet; then
  echo "No changes."
  exit 0
fi
# grep -q 로 일찍 끝내면 앞쪽 grep 이 Broken pipe 로 실패하고, pipefail 때문에 diff 가 클 때
# '갱신 시각만 바뀜'으로 잘못 보고 커밋을 건너뛰었다. 끝까지 읽는 grep -c 로 센다.
if [ "${SKIP_IF_ONLY_UPDATED:-0}" = "1" ]; then
  changed=$(git diff --cached -U0 | grep -E '^[+-] ' | grep -vc '"updated"' || true)
  if [ "${changed:-0}" = "0" ]; then
    echo "No changes (갱신 시각만 바뀜)."
    exit 0
  fi
fi
git commit -q -m "$MESSAGE"

# 재시도 때 다시 얹을 수 있도록 결과 파일을 따로 보관한다.
SAVE_DIR="$(mktemp -d)"
trap 'rm -rf "$SAVE_DIR"' EXIT
cp -a --parents -- "${EXISTING[@]}" "$SAVE_DIR/"

for attempt in $(seq 1 "$MAX_ATTEMPTS"); do
  if git push -q origin "HEAD:$BRANCH"; then
    echo "푸시 완료 ($attempt/$MAX_ATTEMPTS): $(git rev-parse --short HEAD)"
    exit 0
  fi

  if [ "$attempt" -eq "$MAX_ATTEMPTS" ]; then
    break
  fi

  # 여러 워크플로가 같은 순간에 다시 몰리지 않도록 대기 시간을 늘리고 흩뜨린다.
  wait_s=$(( attempt * 5 + RANDOM % 10 ))
  echo "푸시 거절됨 ($attempt/$MAX_ATTEMPTS). ${wait_s}초 뒤 최신 $BRANCH 위에 다시 얹어 재시도합니다."
  sleep "$wait_s"

  if ! git fetch -q origin "$BRANCH"; then
    echo "fetch 실패, 다음 시도에서 다시 받습니다."
    continue
  fi
  git reset -q --hard "origin/$BRANCH"
  cp -a "$SAVE_DIR/." .
  git add -- "${EXISTING[@]}"
  if git diff --cached --quiet; then
    echo "최신 $BRANCH 에 이미 같은 내용이 있습니다. 푸시할 것이 없습니다."
    exit 0
  fi
  git commit -q -m "$MESSAGE"
done

echo "::error::$MAX_ATTEMPTS 번 시도했지만 $BRANCH 에 푸시하지 못했습니다."
exit 1
