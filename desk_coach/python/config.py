"""모든 설정값. 튜닝은 여기서만 한다."""
import os

# DEMO=1 이면 타이머를 짧게 (발표/시연용)
DEMO = os.environ.get("DEMO") == "1"

CAMERA_INDEX = int(os.environ.get("CAM", 0))
FRAME_W, FRAME_H = 640, 480
TARGET_FPS = 6            # UNO Q는 5~8fps면 충분
POSE_EVERY_N = 2          # 포즈 모델은 무거워서 N프레임마다 1번

CALIB_SEC = 3.0           # 바른 자세 기준값 측정 시간

# 민감도 배수 (기본 1.8). 실행할 때 바꾸려면: set SENS=1.4
SENS = float(os.environ.get("SENS", 1.8))

# 구부정 판정 허용치: 기준값 대비 변화율. 작을수록 민감
SCALE_TOL = 0.08 / SENS   # 얼굴이 8% 커지면 구부정 점수 1.0
ASPECT_TOL = 0.05 / SENS  # 얼굴 세로/가로 비가 5% 줄면 1.0 (고개 숙임)
NECK_TOL = 0.12 / SENS    # 코-어깨 거리가 12% 줄면 1.0
# 눈 감김 민감도: 기준 대비 눈 크기가 (0.30 / EYE_SENS)만큼 줄면 감긴 것으로 판정.
# 클수록 민감. 실행 시 바꾸려면: set EYE_SENS=1.6   (1.3 -> 기준의 약 77% 미만이면 감김)
EYE_SENS = float(os.environ.get("EYE_SENS", 1.3))
EAR_RATIO = 1 - 0.30 / EYE_SENS
EAR_ABS = 0.15            # 기준값과 상관없이 눈 종횡비가 이보다 작으면 감긴 것 (안경, 보정 오류 대비)
PERCLOS_WINDOW = 3.0      # 최근 몇 초 동안의
PERCLOS_THRESH = 0.6      # 눈 감김 비율이 이 이상이면 졸음 (깜빡임은 무시, 느리게 감기는 졸음은 잡음)
EYE_LOST_GRACE = 3.0      # 눈을 감아서 얼굴 인식이 끊겨도 이 시간 안이면 계속 감은 것으로 봄

# 심각한 구부정: score가 이 값 이상으로 SEVERE_SEC 이상 이어지면 2단계 경고
SEVERE_SCORE = 3.0
SEVERE_SEC = 4 if DEMO else 15

# 폰 거치 감지 (조도센서). 값은 "주변 밝기 대비 비율"
PHONE_COVER_RATIO = 0.35     # 이보다 어두워지면 폰이 올려진 것
PHONE_UNCOVER_RATIO = 0.60   # 이보다 밝아지면 폰을 든 것 (두 값 사이는 현재 상태 유지)
PHONE_COVER_SEC = 1.0
PHONE_UNCOVER_SEC = 1.5      # 이 시간 이상 밝아야 경고 (잠깐 가린 건 무시)
PHONE_ADAPT = 0.01           # 주변 밝기 추적 속도
LIGHT_STALE_SEC = 3.0        # 센서 값이 이 시간 넘게 안 오면 폰 기능 끔
SERIAL_PORT = os.environ.get("SERIAL_PORT", "")   # 일반 우노 시리얼 연결 시: set SERIAL_PORT=COM5

# 스트레칭 영상 안내 (포모도로 STRETCH_EVERY번째 완료마다, 휴식 시작 때). 영상은 python/media/ 에 넣는다.
STRETCH_EVERY = 2            # 2 -> 2, 4, 6번째 포모도로 뒤
MEDIA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "media")
# 내 컴퓨터의 영상 파일(또는 폴더) 경로. 스트레칭 시간에 컴퓨터 기본 재생기로 자동 실행된다.
# 실행 전에 환경변수로 줘도 됨:  set STRETCH_VIDEO=C:\\Users\\내이름\\Videos\\stretch.mp4  (큰따옴표 없이)
STRETCH_VIDEO = MEDIA_DIR  # media 폴더의 MP4를 스트레칭 시작 때마다 번갈아 재생
STRETCH_LOCAL_DEFAULT_SEC = 120   # 영상 길이를 못 읽을 때 스트레칭 시간(초)
STRETCH_CLIP_DEMO_SEC = 6    # DEMO=1 이면 클립당 6초
# 아래 동작 이름과 설명은 예시 문구다. 전문가(물리치료/재활) 감수를 받아 확정할 것.
STRETCH_CLIPS = [
    {"file": "chin_tuck.mp4", "title": "턱 당기기", "sec": 40,
     "text": "정면을 보고 턱을 뒤로 살짝 당겨 5초 유지하세요. 5회 반복합니다."},
    {"file": "neck_side.mp4", "title": "목 옆 스트레칭", "sec": 40,
     "text": "어깨는 내리고 고개를 한쪽으로 천천히 기울여 15초 유지하세요. 반대쪽도 같게 합니다."},
    {"file": "scapular.mp4", "title": "어깨뼈 모으기", "sec": 40,
     "text": "양 어깨뼈를 뒤쪽 아래로 모으듯 5초 유지하세요. 5회 반복합니다."},
    {"file": "chest_open.mp4", "title": "가슴 열기", "sec": 30,
     "text": "양손을 등 뒤에서 깍지 끼고 가슴을 열어 20초 유지하세요."},
]

# --- 아래는 실험용(자세 점수 방식, stretch.py). 현재 main.py 에서는 쓰지 않는다 ---
STRETCH_PREP_SEC = 3.0       # 시작 전 편하게 앉은 자세 기준 측정
STRETCH_HOLD_SEC = 4 if DEMO else 10     # 옆으로 기울이기 유지 시간
STRETCH_ARMS_SEC = 3 if DEMO else 8      # 팔 뻗기 유지 시간
STRETCH_EX_TIMEOUT = 25      # 한 동작 최대 시간 (못 따라 해도 넘어감)
STRETCH_NO_POSE_SEC = 10     # 상체가 이 시간 이상 안 보이면 중단
STRETCH_OK = 0.6             # 이 정확도 이상으로 따라 하는 시간만 인정
STRETCH_TILT_TARGET = 25.0   # 목 기울기 목표(도)
STRETCH_TILT_TOL = 15.0      # 목표에서 이만큼 벗어나면 0점
SHRUG_REPS = 3
SHRUG_UP = 0.08              # 목 길이가 8% 줄면 으쓱한 것
SHRUG_DOWN = 0.03            # 3% 이내로 돌아오면 내린 것 (1회)
SHRUG_FULL = 0.12            # 12% 줄면 만점

# 지속 시간 (오탐 방지)
SLOUCH_SEC = 3 if DEMO else 8
DROWSY_SEC = 0.5          # 감김 비율(PERCLOS)이 이미 시간을 반영하므로 짧게
AWAY_SEC = 5
RECOVER_SEC = 2           # 나쁜 상태에서 회복 판정까지

# 포모도로
FOCUS_MIN = 1 if DEMO else 25
BREAK_MIN = 0.25 if DEMO else 5

SMOOTH_ALPHA = 0.4        # 이동평균 계수 (클수록 반응 빠름)
DASH_PORT = 8000
LOG_DIR = "logs"
MODEL_PATH = "model.pkl"  # tools/train.py가 만들면 자동으로 사용
