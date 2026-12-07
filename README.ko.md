[English](README.md) | **한국어**

# SWMM Live

[![SWMM Live smoke test](https://github.com/ParkYoungJeKU/swmm-live/actions/workflows/smoke.yml/badge.svg)](https://github.com/ParkYoungJeKU/swmm-live/actions/workflows/smoke.yml)

EPA SWMM 기반 도시 배수·우수 유출 및 수리·수문 모델링을 위한 오픈소스 Python 웹 GUI로, PySWMM 시뮬레이션 및 MCP 기반 AI 모델 편집을 지원합니다.

EPA SWMM 5.2 GUI 화면 구성을 그대로 따라가는 웹 GUI. inp 파일 하나를 원본으로 삼아,
GUI에서 고쳐도 Claude(또는 텍스트 편집기)가 고쳐도 같은 화면에 바로 반영된다.
계산은 실제 SWMM 엔진(pyswmm)이 하므로 SWMM이 지원하는 기능은 전부 그대로 돌아간다.

## 실행 영상

![관망 유량 시각화 시연](docs/demo.gif)

[MP4 영상 보기 또는 다운로드](docs/demo.mp4)

## 결과 색상 표시 (Thematic Map)

시뮬레이션 실행 후 왼쪽 패널의 **Map → Themes**에서 Nodes의 Depth/Head/Flooding 또는 Links의 Flow/Velocity/Capacity 등을 선택합니다.
Time Period 및 Animator로 시간별 결과를 확인하고, 범례를 클릭해 색상 구간을 변경할 수 있습니다.

**Project Details – All Sections**의 `[MAP]`은 색상 설정 메뉴가 아니라 INP 원문 섹션입니다.
회색 섹션은 현재 모델에 없으며, `[MAP]` 전용 그래픽 설정창은 아직 제공하지 않습니다.

## System Architecture

![SWMM Live architecture and simulation pipeline](docs/pipeline.svg)

GUI와 Claude Code는 로컬 HTTP 서버를 통해 동일한 INP 모델을 편집합니다.
외부 편집은 파일 변경 감시로 반영되며, PySWMM의 실제 시뮬레이션 결과는 서버를 통해 관망, 보고서, 그래프 및 MCP 응답에 반영됩니다.

## 설치와 실행

Python 3.12를 권장합니다. 프로젝트 루트(서버 파일이 있는 폴더)에서 실행합니다.
macOS Apple Silicon에서 Python 3.12와 SWMM Toolkit 0.16.0 조합의 엔진 로딩 및 서버 실행을 확인했습니다.
Windows x64 및 Intel Mac은 해당 버전의 공식 wheel이 제공되지만 실제 GUI 실행 검증은 아직 필요합니다.
Linux x64에서도 예제 시뮬레이션과 HTTP API를 검증했습니다.

### macOS (Apple Silicon / Intel)

Homebrew가 설치되어 있다면:

```bash
brew install python@3.12
bash setup_mac.sh
.venv/bin/python server.py example.inp
```

직접 설치하려면:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip setuptools wheel
python -m pip install -r requirements.txt
python -m pip check
python check_environment.py
python server.py example.inp
```

### Windows (x64)

[Python 공식 다운로드](https://www.python.org/downloads/)에서 Python 3.12 x64와 Python Launcher를 설치합니다.
PowerShell 또는 명령 프롬프트에서 프로젝트 폴더를 열고 실행합니다.

```bat
setup_windows.bat
.venv\Scripts\python.exe server.py example.inp
```

PowerShell에서는 스크립트 실행 시 `.\setup_windows.bat`를 사용합니다.
직접 설치하는 경우:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip setuptools wheel
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe check_environment.py
.\.venv\Scripts\python.exe server.py example.inp
```

가상환경 활성화 없이 전용 Python을 실행하므로 PowerShell 실행 정책을 변경할 필요가 없습니다.

### GUI 접속 및 조작

서버가 실행되면 Chrome, Edge 또는 Safari에서 [http://localhost:8765](http://localhost:8765)를 엽니다.
VS Code의 Simple Browser가 있는 경우에도 접속할 수 있습니다. 별도 앱 창은 자동으로 열리지 않습니다.
서버가 실행되는 터미널은 열어 두고 종료할 때 Ctrl+C를 누릅니다.

예제 파일은 이미 포함되어 있습니다. 새로 만들려면 가상환경 Python으로 `make_example.py`를 실행합니다(기존 예제 파일을 덮어쓸 수 있음).
자신의 모델은 `python server.py "model.inp"`로 실행합니다(가상환경 활성화 상태 기준).
`--no-autorun`을 주면 SWMM처럼 수동 실행(F5)만 합니다.

### 오류 해결

| 증상 | 해결 |
|---|---|
| macOS: `zsh: killed`, `Code Signature Invalid` | Python 3.12 가상환경 사용 및 requirements.txt의 SWMM Toolkit 0.16.0 설치 |
| `ModuleNotFoundError` (networkx, matplotlib, plotly 등) | 가상환경 Python으로 `python -m pip install -r requirements.txt` 실행 |
| 관망이나 차트가 표시되지 않음 | `python check_environment.py`에서 Plotly 검사 확인 후 서버 재시작 및 브라우저 강력 새로고침 |
| `python: command not found` | 가상환경 활성화 또는 위 OS별 전용 Python 경로 사용 |
| localhost 접속 실패 | 서버가 실행 중인지, 포트 번호가 맞는지 확인 |

macOS ARM64에서 SWMM Toolkit 0.17.0의 일부 dylib 서명이 유효하지 않아 Python이 SIGKILL로 종료되는 사례를 실제 확인했습니다.
0.16.0으로 변경하면 이 환경에서 정상 로딩됩니다. macOS 보안 설정을 해제할 필요는 없습니다.

### 설치 검증 (개발자용)

가상환경의 Python에서 다음을 실행하면 임시 예제 복사본을 사용해 실제 SWMM 계산, 관망 API, Plotly 및 GUI HTML 응답을 확인합니다.
원본 example.inp는 수정하지 않습니다.

```bash
python smoke_test.py
```

GitHub Actions의 macOS, Windows, Linux 테스트는 push 또는 pull request 시 자동 실행됩니다.
브라우저에서 실제 관망 렌더링은 별도로 확인합니다.

## Claude 연동 (토큰 최적)

Claude는 파일을 읽지 않고 MCP 도구 6개로 모델을 다룬다. `server.py`를 띄운 상태에서 이 폴더의
`.mcp.json`이 `mcp_server.py`를 등록한다 (requirements.txt에 포함). Claude Code는 가상환경을 활성화한 동일 터미널에서 시작해야 `.mcp.json`의 `python` 명령이 해당 환경을 사용합니다.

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
| `requirements.txt` | 실행 및 MCP 의존성 |
| `setup_mac.sh`, `setup_windows.bat` | OS별 자동 설치 |
| `check_environment.py` | SWMM 엔진 및 GUI 의존성 검사 |

## 현재 한계

1. Inflows, Treatment, LID Usage 같은 객체별 하위 편집 대화상자는 섹션 원문 편집기로 대신한다
2. 지도에서 끌어서 객체 옮기기는 아직 없다 (Property Editor의 X/Y 좌표로 이동)
3. 배경 지도(Backdrop) 이미지 표시는 아직 없다
4. 요소가 수만 개인 모델에서는 지도 갱신이 느릴 수 있다

## 라이선스

MIT. EPA SWMM은 미국 환경보호청(EPA)의 프로그램이며, 이 프로젝트는 EPA와 관련 없는 독립 프로젝트입니다.

## 소프트웨어 인용

연구에서 SWMM Live를 사용하는 경우 [CITATION.cff](CITATION.cff)의 인용 정보를 참고하세요. 연구용 소프트웨어 메타데이터는 [codemeta.json](codemeta.json)에 있습니다.
