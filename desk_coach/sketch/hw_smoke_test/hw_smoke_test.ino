// 부품 점검용 스케치: 카메라, 파이썬, Bridge 없이 MCU 쪽만 확인한다.
// 확인하는 것: 버튼 2개, 조도센서(폰 올림 감지), 서보 1개
//
// 배선: 버튼1 D2 -- GND, 버튼2 D3 -- GND (내부 풀업 사용)
//       조도센서: 3V3 -- 포토레지스터 -- A0 -- 10kΩ -- GND
//       서보 신호선 D9, 서보 전원(빨강)은 5V, 갈색선은 GND (UNO Q GND와 공통)
//
// 동작: - 켤 때 센서가 노출된 밝기를 기준으로 저장 (폰을 치운 상태로 켤 것)
//       - 센서를 손이나 폰으로 가리면 내장 LED가 켜짐 (기준의 35% 미만), 떼면 꺼짐
//       - 버튼1을 누르면 서보가 60도, 버튼2를 누르면 120도, 둘 다 안 누르면 90도
// 내장 LED가 안 켜지는 보드 버전이면 LED_BUILTIN 줄을 바꿔야 할 수 있음.

#include <Servo.h>

#define PIN_BTN_CAL 2
#define PIN_BTN_POMO 3
#define PIN_LIGHT A0
#define PIN_PAN 9

Servo pan;
float baseLight = 1;
float lightEma = 0;

void setup() {
  pinMode(LED_BUILTIN, OUTPUT);
  pinMode(PIN_BTN_CAL, INPUT_PULLUP);
  pinMode(PIN_BTN_POMO, INPUT_PULLUP);
  pan.attach(PIN_PAN);
  pan.write(90);

  // 시작 신호: 내장 LED 2번 깜빡임
  for (int i = 0; i < 2; i++) {
    digitalWrite(LED_BUILTIN, HIGH);
    delay(150);
    digitalWrite(LED_BUILTIN, LOW);
    delay(150);
  }
  delay(500);
  baseLight = max(1, analogRead(PIN_LIGHT));   // 기준 밝기
  lightEma = baseLight;
}

void loop() {
  int raw = analogRead(PIN_LIGHT);
  lightEma = lightEma * 0.9 + raw * 0.1;
  bool covered = lightEma < baseLight * 0.35;
  digitalWrite(LED_BUILTIN, covered ? HIGH : LOW);

  if (digitalRead(PIN_BTN_CAL) == LOW) pan.write(60);
  else if (digitalRead(PIN_BTN_POMO) == LOW) pan.write(120);
  else pan.write(90);

  delay(20);
}
