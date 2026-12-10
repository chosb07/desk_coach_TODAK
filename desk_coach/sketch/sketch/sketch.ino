// Desk Coach - MCU 쪽
// 파이썬이 보내는 상태 코드(set_state)에 맞춰 눈(OLED) / LED 링 / 서보를 움직이고,
// 버튼 입력(on_button)과 조도센서 밝기(on_light)를 파이썬으로 보낸다.
//
// 필요 라이브러리: U8g2, Adafruit NeoPixel, SoftwareSerial
// 일반 Arduino UNO 배선: OLED(I2C)=SDA/SCL, NeoPixel 링 DIN=D6, 좌우 서보=D9,
//       버튼 보정=D2, 버튼 포모도로=D3 (반대쪽은 GND, 내부 풀업 사용)
//       조도센서: 5V -- 포토레지스터 -- A0 -- 10kΩ -- GND
//       폰 거치 패드의 센서는 2선 케이블로 연장해서 위 회로에 연결
// 부저(스트레칭 알람): D5 (액티브 부저, 1천 원 이하)
// 네오픽셀은 USB 전원 한계에 주의. 서보는 두 번째 UNO에서 별도 제어한다.
// UNO 1 D11(TX) -> UNO 2 D10(RX), GND끼리 공통 연결. 5V끼리는 연결하지 않는다.

// === 연결 방식 ===
// 일반 Arduino UNO + 노트북 USB 시리얼 연결용 설정
#define USE_SERIAL_LINK

#ifndef USE_SERIAL_LINK
#include <Arduino_RouterBridge.h>
#endif
#include <Wire.h>
#include <U8g2lib.h>
#include <Adafruit_NeoPixel.h>
#include <SoftwareSerial.h>

#define OLED_ADDR 0x3C      // 2.42인치 모듈은 0x3D 인 경우가 있음. 화면이 안 나오면 바꿔보기
#define PIN_RING 6
#define N_PIXELS 16
#define SERVO_LINK_RX 10
#define SERVO_LINK_TX 11
#define SERVO_LINK_BAUD 9600
#define PIN_BTN_CAL 2
#define PIN_BTN_POMO 3
#define PIN_LIGHT A0
#define PIN_BUZZER 5        // 액티브 부저 (+ 쪽을 D5, - 쪽을 GND). 패시브 부저면 tone()으로 바꿔야 함

#define PHONE_PAN 112       // 폰 쪽을 째려볼 때 고개 각도 (거치대 위치에 맞게 조정)

enum State { GOOD = 0, SLOUCH, DROWSY, AWAY, BREAK, CALIB, SEVERE, PHONE, STRETCH };

U8G2_SSD1306_128X64_NONAME_1_HW_I2C oled(U8G2_R0, U8X8_PIN_NONE);
Adafruit_NeoPixel ring(N_PIXELS, PIN_RING, NEO_GRB + NEO_KHZ800);
SoftwareSerial servoLink(SERVO_LINK_RX, SERVO_LINK_TX); // UNO 1 D11(TX) -> UNO 2 D10(RX)

int g_state = CALIB;
int g_progress = 0;            // 스트레칭 진행도 0~100 (LED 링 게이지)
bool g_buzzing = false;
unsigned long g_buzzStart = 0;
bool g_ready = false;          // 파이썬에서 첫 상태를 받으면 true
bool g_oledReady = false;      // OLED 초기화 성공 여부
unsigned long g_lastCmd = 0;
float panCur = 90;

// ---------- 파이썬 <-> MCU ----------
void set_state(int s) {
  if (s < 0 || s > STRETCH) return;
  if (s == STRETCH && g_state != STRETCH) {   // 스트레칭 시작 알람: 삑 삑 삑
    g_buzzing = true;
    g_buzzStart = millis();
  }
  g_state = s;
  g_ready = true;
  g_lastCmd = millis();
}

void set_progress(int p) {
  g_progress = constrain(p, 0, 100);
}

void updateBuzzer(unsigned long t) {
  if (!g_buzzing) {
    digitalWrite(PIN_BUZZER, LOW);
    return;
  }
  unsigned long dt = t - g_buzzStart;
  if (dt > 700) {
    g_buzzing = false;
    digitalWrite(PIN_BUZZER, LOW);
    return;
  }
  digitalWrite(PIN_BUZZER, (dt % 240) < 120 ? HIGH : LOW);   // 120ms 켬 / 120ms 끔 x 3
}

void sendButton(int id) {
#ifdef USE_SERIAL_LINK
  Serial.print("B");
  Serial.println(id);
#else
  if (g_ready) Bridge.call("on_button", id);   // 1=보정, 2=포모도로
#endif
}

void sendLight(int v) {
#ifdef USE_SERIAL_LINK
  Serial.print("L");
  Serial.println(v);
#else
  if (g_ready) Bridge.call("on_light", v);
#endif
}

#ifdef USE_SERIAL_LINK
void pollSerial() {
  static char buf[8];
  static uint8_t n = 0;
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n') {
      buf[n] = 0;
      if (n >= 2 && buf[0] == 'S') set_state(atoi(buf + 1));
      if (n >= 2 && buf[0] == 'P') set_progress(atoi(buf + 1));
      n = 0;
    } else if (c != '\r' && n < sizeof(buf) - 1) {
      buf[n++] = c;
    }
  }
}
#endif

// ---------- 조도센서 ----------
float lightEma = -1;

void updateLight(unsigned long t) {
  static unsigned long tRead = 0, tSend = 0;
  if (t - tRead >= 20) {
    tRead = t;
    int raw = analogRead(PIN_LIGHT);
    lightEma = (lightEma < 0) ? raw : lightEma * 0.9 + raw * 0.1;
  }
  if (t - tSend >= 250) {          // 초당 4번 파이썬으로 보냄
    tSend = t;
    if (lightEma >= 0) sendLight((int)lightEma);
  }
}

// ---------- 눈 ----------
const int EX[2] = {36, 92};
const int EY = 30;

void drawEyes(unsigned long t) {
  bool blink = (t % 4200) < 150;
  oled.firstPage();
  do {
    for (int i = 0; i < 2; i++) {
      int cx = (i == 0) ? 36 : 92;
      int dir = (i == 0) ? -1 : 1;
      switch (g_state) {
        case GOOD: {
          int h = blink ? 4 : 38;
          int look = (int)(4 * sin(t / 1800.0));
          oled.drawRBox(cx - 17 + look, EY - h / 2, 34, h, 8);
          break;
        }
        case SLOUCH: {
          oled.drawRBox(cx - 17, EY - 17, 34, 34, 8);
          int ox = cx + dir * 19;
          // Adafruit의 검은색 채움 삼각형을 U8g2의 굵은 선으로 근사
          for (int k = -2; k <= 2; k++)
            oled.drawLine(ox, EY - 20 + k, cx - dir * 7, EY - 2 + k);
          break;
        }
        case DROWSY: {
          oled.drawDisc(cx, EY, 20);
          int shake = ((t / 120) % 2) ? 3 : -3;
          oled.setDrawColor(0);
          oled.drawDisc(cx + shake, EY, 6);
          oled.setDrawColor(1);
          break;
        }
        case AWAY:
          oled.drawRBox(cx - 17, EY + 4, 34, 8, 4);
          break;
        case BREAK:
          for (int k = -1; k <= 1; k++) {
            oled.drawLine(cx - 16, EY + 10 + k, cx, EY - 8 + k);
            oled.drawLine(cx, EY - 8 + k, cx + 16, EY + 10 + k);
          }
          break;
        case SEVERE: {
          oled.drawRBox(cx - 17, EY - 17, 34, 34, 8);
          int ix = cx - dir * 19;
          for (int k = -2; k <= 2; k++)
            oled.drawLine(ix, EY - 20 + k, cx + dir * 7, EY - 2 + k);
          break;
        }
        case PHONE:
          oled.drawRBox(cx - 17, EY - 14, 34, 30, 8);
          oled.setDrawColor(0);
          oled.drawBox(cx - 18, EY - 15, 36, 14);
          oled.drawDisc(cx + 6, EY + 6, 5);
          oled.setDrawColor(1);
          break;
        case STRETCH:
          oled.drawRBox(cx - 17, EY - 20, 34, 40, 10);
          oled.setDrawColor(0);
          oled.drawDisc(cx + 6, EY - 8, 3);
          oled.setDrawColor(1);
          break;
        default: {
          oled.drawCircle(cx, EY, 18);
          float a = t / 200.0 + i * PI;
          oled.drawDisc(cx + (int)(16 * cos(a)), EY + (int)(16 * sin(a)), 3);
          break;
        }
      }
    }
    if (g_state == AWAY) {
      oled.setFont(u8g2_font_ncenB14_tr);
      oled.drawStr(106, 18 + (int)(3 * sin(t / 500.0)), "z");
    }
  } while (oled.nextPage());
}

// ---------- LED 링 ----------
uint32_t col(int r, int g, int b, float k) {
  return ring.Color((uint8_t)(r * k), (uint8_t)(g * k), (uint8_t)(b * k));
}

void fillRing(uint32_t c) {
  for (int i = 0; i < N_PIXELS; i++) ring.setPixelColor(i, c);
}

void updateRing(unsigned long t) {
  float breath = 0.3 + 0.7 * (sin(t / 600.0) * 0.5 + 0.5);
  switch (g_state) {
    case GOOD:   fillRing(col(0, 70, 255, breath)); break;                                  // 푸른 숨쉬기
    case SLOUCH: fillRing(col(255, 90, 0, 0.75 + 0.25 * sin(t / 350.0))); break;            // 주황
    case DROWSY: fillRing(((t / 125) % 2) ? col(255, 0, 0, 1.0) : 0); break;                // 빨강 점멸
    case AWAY:   fillRing(0); break;
    case BREAK:  fillRing(col(0, 220, 60, breath)); break;                                  // 초록
    case SEVERE: fillRing(col(255, 0, 0, 0.45 + 0.55 * (sin(t / 110.0) * 0.5 + 0.5))); break; // 빨강 빠른 맥동
    case PHONE:  fillRing(((t / 160) % 2) ? col(170, 0, 255, 1.0) : col(170, 0, 255, 0.15)); break; // 보라 점멸
    case STRETCH: {                                                                         // 진행도 게이지
      fillRing(0);
      int n = (g_progress * N_PIXELS) / 100;
      for (int i = 0; i < n && i < N_PIXELS; i++) ring.setPixelColor(i, col(0, 220, 60, 1.0));
      if (n < N_PIXELS) ring.setPixelColor(n, ((t / 200) % 2) ? col(255, 255, 255, 0.5) : 0);
      break;
    }
    default: {                                                                              // 흰색 스피너
      fillRing(0);
      int idx = (t / 60) % N_PIXELS;
      for (int k = 0; k < 4; k++)
        ring.setPixelColor((idx - k + N_PIXELS) % N_PIXELS, col(255, 255, 255, 1.0 - k * 0.25));
    }
  }
  ring.show();
}

// ---------- 서보 ----------
float approach(float c, float target, float step) {
  if (c < target) return min(c + step, target);
  return max(c - step, target);
}

void updateServos(unsigned long t) {
  // 서보 1개만 사용: 상태별 반응을 좌우 회전으로 표현
  float panT = 90;
  switch (g_state) {
    case GOOD:    panT = 90 + 5 * sin(t / 2000.0); break;          // 천천히 주변 살피기
    case SLOUCH:  panT = 72; break;                               // 왼쪽으로 주의 표시
    case DROWSY:  panT = 90 + 12 * sin(t / 350.0); break;          // 졸음: 느린 좌우 흔들림
    case AWAY:    panT = 90; break;                               // 정면 대기
    case BREAK:   panT = 90 + 22 * sin(t / 250.0); break;          // 좌우 흔들기
    case SEVERE:  panT = 90 + 20 * sin(t / 160.0); break;          // 빠른 좌우 경고
    case PHONE:   panT = PHONE_PAN + 3 * sin(t / 200.0); break;    // 폰 쪽 바라보기
    case STRETCH: panT = 90 + 18 * sin(t / 900.0); break;          // 천천히 좌우 움직이기
    default: break;
  }
  panT = constrain(panT, 55, 125);   // 기구 간섭 방지용 가동 범위
  panCur = approach(panCur, panT, 2.0);
  // 각도를 두 번째 UNO로 전달한다. 서보 자체는 UNO 2의 D9에 연결.
  static int lastSentAngle = -1;
  int angle = (int)panCur;
  if (angle != lastSentAngle) {
    servoLink.print('A');
    servoLink.println(angle);
    lastSentAngle = angle;
  }
}

// ---------- 버튼 ----------
unsigned long lastPress[2] = {0, 0};

void checkButtons(unsigned long t) {
  const int pins[2] = {PIN_BTN_CAL, PIN_BTN_POMO};
  for (int i = 0; i < 2; i++) {
    if (digitalRead(pins[i]) == LOW && t - lastPress[i] > 300) {
      lastPress[i] = t;
      sendButton(i + 1);
    }
  }
}

void setup() {
#ifdef USE_SERIAL_LINK
  Serial.begin(115200);       // 노트북 Python과 통신
  servoLink.begin(SERVO_LINK_BAUD); // 두 번째 UNO와 통신
#else
  Bridge.begin();
  Bridge.provide_safe("set_state", set_state);
  Bridge.provide_safe("set_progress", set_progress);
#endif
  pinMode(PIN_BUZZER, OUTPUT);
  Wire.begin();
  // U8g2 페이지 버퍼 방식: 전체 프레임 버퍼 대신 약 128바이트 사용
  oled.setI2CAddress(0x3C * 2); // U8g2는 8비트 형식 주소를 사용
  oled.begin();
  g_oledReady = true;
#ifdef USE_SERIAL_LINK
  Serial.println("[OLED] U8g2 started");
#endif
  ring.begin();
  ring.setBrightness(80);
  pinMode(PIN_BTN_CAL, INPUT_PULLUP);
  pinMode(PIN_BTN_POMO, INPUT_PULLUP);
}

void loop() {
  static unsigned long tEye = 0, tRing = 0, tServo = 0;
  unsigned long t = millis();

#ifdef USE_SERIAL_LINK
  pollSerial();
#endif
  // 파이썬 연결이 10초 넘게 끊기면 졸린 눈으로 대기
  if (g_ready && t - g_lastCmd > 10000) g_state = AWAY;

  // U8g2 페이지 버퍼 방식으로 OLED 메모리 사용량을 줄인다.
  if (g_oledReady && t - tEye >= 150) { tEye = t; drawEyes(t); }
  if (t - tRing >= 20)  { tRing = t;  updateRing(t); }
  if (t - tServo >= 15) { tServo = t; updateServos(t); }
  updateLight(t);
  updateBuzzer(t);
  checkButtons(t);
}