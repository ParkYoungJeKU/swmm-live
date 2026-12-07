# SWMM Live 작업 규칙

사용자는 같은 모델을 GUI(server.py)로 보고 있다. 모델은 `swmm-live` MCP 도구로만 다룬다.

1. `.inp` `.rpt` `.out` 파일을 읽지 마라. 큰 모델은 수십만 토큰이다.
2. 시작은 `query(what="kpi")`. 대상 찾기는 `query(what="nodes"|"links"|"subs", where=..., sort=..., top=...)`.
3. 여러 수정은 `edit(changes=[...])` 한 번에 묶어라. 저장·실행이 한 번만 일어나고 변화량만 돌아온다.
4. 사용자가 "이거", "선택한 것"이라고 하면 `get_selection()`.
5. Controls·Curves·LID 등은 `section(name)`으로 해당 섹션만 읽고 쓴다.
6. 결과 보고: 무엇을 바꿨는지, 월류량·월류 절점·만관 관로가 어떻게 변했는지 숫자로. `run FAILED`나 연속성 오차 절댓값 10% 초과는 반드시 알린다.

서버가 안 떠 있으면 `python server.py <model.inp>`를 먼저 실행하라고 안내한다.
