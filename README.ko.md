[English](README.md) | **한국어**

# SWMM Live

EPA SWMM 5.2 GUI 화면 구성을 그대로 따라가는 웹 GUI. inp 파일 하나를 원본으로 삼아,
GUI에서 고쳐도 Claude(또는 텍스트 편집기)가 고쳐도 같은 화면에 바로 반영된다.
계산은 실제 SWMM 엔진(pyswmm)이 하므로 SWMM이 지원하는 기능은 전부 그대로 돌아간다.

## 설치와 실행

```bash
pip install swmm-api pyswmm plotly mcp
python make_example.py              # 예제 모델 (본인 inp가 있으면 생략)
python server.py example.inp        # http://localhost:8765
```

VS Code에서는 명령 팔레트 → **Simple Browser: Show** → `http://localhost:8765`.
옆 패널의 Claude Code에 수정을 요청하면 inp 저장 → 자동 재실행 → 화면 갱신이 일어난다.
`--no-autorun`을 주면 SWMM처럼 수동 실행(F5)만 한다.

## Claude 연동 (토큰 최적)

Claude는 파일을 읽지 않고 MCP 도구 6개로 모델을 다룬다. `server.py`를 띄운 상태에서 이 폴더의
`.mcp.json`이 `mcp_server.py`를 등록한다 (`pip install mcp` 필요).

| 도구 | 역할 |
|---|---|
| `query` | KPI, 절점·링크·유역 표 (필터·정렬·상위 N), 객체 속성, 연결 관계 |
| `edit` | 여러 수정을 한 번에 적용 → 저장 1회, 실행 1회 → 변화량만 반환 |
| `run` | 실행 후 직전 대비 변화량 |
| `get_selection` | GUI에서 선택한 객체와 지도 시점의 값 |
| `section` | Controls·Curves 등 원문 섹션 하나만 읽기/쓰기 |
| `profile` | 경로 종단 요약 (최대 HGL, 월류·과부하 표시) |

같은 작업(관경 하나 바꾸고 효과 확인)에 드는 양을 절점 400개 모델에서 비교한 값 (토큰은 글자 수 ÷ 3.5 추정):

| 방식 | 대략 토큰 |
|---|---|
| inp·rpt 파일 직접 읽기 | 약 102,000 |
| GUI용 API (속성 + 전체 Summary) | 약 50,000 |
| 에이전트 도구 (kpi + object + edit) | 약 230 |

수정 응답 예:
```
run ok 0.75s | flood 42.2→42.18 | flooded_nodes 199→195 | surcharged 277 | ...
changed objects:
  C10_5h  qmax 0.553→0.557 | vmax 1.4→1.32 | qfull 0.26→0.17 | yfull 0.62→0.51
largest flood changes elsewhere: J10_19 2.315→2.323, ...
```

## SWMM GUI와 대응

| SWMM 5.2 | SWMM Live |
|---|---|
| 메뉴 File/Edit/View/Project/Report/Window/Help | 같은 메뉴 |
| 툴바 (Run, Report, 객체 추가 버튼) | 같은 배치. Rain Gage, Subcatchment, Junction, Outfall, Divider, Storage, Conduit, Pump, Orifice, Weir, Outlet |
| Project Browser (트리 + 목록 + 추가/편집/삭제) | 같은 구조 |
| Map Browser (Themes, Time Period, Animator) | 같은 구조. 범례 클릭 시 구간 편집 |
| Study Area Map | 같은 기호, SWMM 기본 범례 색(파랑·청록·초록·노랑·빨강) |
| Property Editor | 같은 항목 이름·순서, 값 클릭 후 편집 |
| Simulation Options 대화상자 | General / Dates / Time Steps / Dynamic Wave |
| Run Status 창 | 성공 여부, 연속성 오차, 오류·경고 |
| Report ▸ Status / Summary | 같은 기능, Summary 열 정렬 |
| Graph ▸ Profile / Time Series / Scatter | 같은 기능, 지도 시간과 연동 |
| Table ▸ by Object | 같은 기능, CSV 복사 |
| Curves, Time Series, Controls, LID, 오염물질 등 편집기 | 섹션 원문 편집기 (Time Series·Curves는 그래프 미리보기) |

## 조작

1. 지도: 드래그 이동, 휠 확대, 클릭 선택, 더블클릭으로 Property Editor
2. 객체 추가: 툴바 버튼 → 지도 클릭. 링크는 시작 절점 → 꺾은점 → 끝 절점. 유역은 꼭짓점을 찍고 더블클릭(또는 우클릭, Enter)
3. 단축키: F5 실행, Del 삭제, Esc 취소

## 파일

| 파일 | 역할 |
|---|---|
| `server.py` | inp 읽기·쓰기, 객체 추가/삭제/편집, 섹션 편집, 모의 실행, 결과·보고서·종단면 API, 외부 수정 감시 |
| `agent.py` | Claude용 압축 질의·일괄 편집·변화량 계산 (`/api/agent/*`) |
| `mcp_server.py`, `.mcp.json` | 위 기능을 MCP 도구 6개로 노출 |
| `static/` | GUI (index.html, app.js, style.css) |
| `CLAUDE.md` | Claude가 모델을 수정할 때 지킬 규칙 |
| `make_example.py` | 예제 모델 생성 |

## 현재 한계

1. Inflows, Treatment, LID Usage 같은 객체별 하위 편집 대화상자는 섹션 원문 편집기로 대신한다
2. 지도에서 끌어서 객체 옮기기는 아직 없다 (Property Editor의 X/Y 좌표로 이동)
3. 배경 지도(Backdrop) 이미지 표시는 아직 없다
4. 요소가 수만 개인 모델에서는 지도 갱신이 느릴 수 있다

## 라이선스

MIT. EPA SWMM은 미국 환경보호청(EPA)의 프로그램이며, 이 프로젝트는 EPA와 관련 없는 독립 오픈소스다.
