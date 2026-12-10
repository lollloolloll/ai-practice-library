# 자동 실제 결과

PC가 켜져 있을 때 하루 10개씩, ChatGPT 구독(Codex CLI)으로 이미지 용어의 실제 결과를 만들어 사이트에 올려요.

## 흐름

1. **고르기** (`run.py`): 실제 결과가 없는 이미지 용어를 고르고, 이론 결과와 같은 원본(`js/r-image.js`의 PRIM)을 정해요. 프롬프트는 `원본 프롬프트, 용어`로 고정해요.
2. **만들기** (GPT): 원본 이미지를 함께 주고 그 용어 하나만 적용하게 해요. 규칙은 [AGENTS.md](AGENTS.md), 답 형식은 [schema.json](schema.json)이에요. 작업 폴더 밖에는 쓸 수 없어요.
3. **검사** (`run.py`): 파일, 크기, 원본과 같은지 확인해요. 실패 2번이거나 GPT가 건너뛰면 [skipped.json](skipped.json)에 남기고 다시 하지 않아요.
4. **올리기** (`run.py`): `assets/results/image/`에 넣고 `data/results-media.*`에 등록해서 `main`에 푸시해요. 사이트에는 "GPT 자동 생성"으로 표시돼요.

## 분해실 주간 개선 (`improve.py`)

마지막 개선에서 7일이 지났으면 매일 실행의 맨 앞에서 한 번 돌아요. 별도 예약은 없어요.

1. **써 보기**: 크롬으로 모든 화면을 찍어 GPT에게 보여 줘요. 주마다 살펴볼 곳이 바뀌어요(`FOCUS`: 처음 10초 → 순서 → 문법 → 조립대 → 휴대폰 → 다시 오기).
2. **고치기** (GPT): 복사본에서 한 가지만 고쳐요. 규칙은 [improve/AGENTS.md](improve/AGENTS.md). 고칠 게 없으면 건너뛰어요.
3. **검사** (`improve.py`): 고친 파일·분량·바깥 주소, 모든 화면과 링크, 장면 넘기기, 담기 → 주문서 흐름을 확인해요.
4. **검토** (다른 GPT): 전후 화면과 바뀐 코드를 보고 통과나 반려를 정해요. 걸리면 한 번 더 고치고, 또 걸리면 버려요.
5. **올리기**: 전후 사진과 이유를 [docs/weekly/](../../docs/weekly/README.md)에 남기고 푸시해요.

- 지금 한 번 실행: `python tools/auto/run.py --improve` (`--dry`를 붙이면 올리지 않아요)
- 되돌리기: `git log --grep="분해실 주간 개선"`에서 찾아 `git revert <커밋>`
- 방향 바꾸기: `improve/AGENTS.md`, `FOCUS`. 주기는 `EVERY`
- 새 작품 추가나 체험 내용은 건드리지 않아요. 직접 겪어야 하는 일이라서요.

## 어디서 도나

- 작업 폴더가 아니라 `%USERPROFILE%\lexicon-auto\repo` 복사본에서 돌아요. 원래 폴더는 `git pull`만 하면 결과가 따라와요.
- 예약 작업 `LexiconAuto`: 로그인 10분 뒤, 매일 20시(놓치면 켜졌을 때). 사용자는 주로 19~24시에 PC를 켜요. 하루 몫을 채웠으면 바로 끝나요.
- 기록: `%USERPROFILE%\lexicon-auto\logs\날짜.log`, 저장소에는 [log.md](log.md)

## 손볼 때

- 하루 분량, 분야 순서: `run.py`의 `DAILY`, `ORDER`, `SKIP_CATS`
- 다시 시도: `skipped.json`에서 그 용어를 지워요
- 결과 지우기: `python -I tools/add_result.py image <용어id> --remove`
- 끄기: `Unregister-ScheduledTask -TaskName LexiconAuto -Confirm:$false`
