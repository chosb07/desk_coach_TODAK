// Desk Coach - UNO 2 (서보 전용 보드)
// UNO 1에서 SoftwareSerial로 전달하는 "A각도\n" 명령을 받아 SG90을 움직인다.
//
// 배선:
//   UNO 1 D11 (TX) -> UNO 2 D10 (RX)
//   UNO 1 GND      -> UNO 2 GND
//   SG90 갈색      -> UNO 2 GND
//   SG90 빨강      -> UNO 2 5V
//   SG90 노랑/주황 -> UNO 2 D9
//
// UNO 2의 USB는 전원 공급 및 업로드에 사용한다.
// 두 보드의 5V 핀끼리는 연결하지 않는다.

#include <SoftwareSerial.h>
#include <Servo.h>

const byte LINK_RX = 10;
const byte LINK_TX = 11; // 이 보드에서는 송신하지 않지만 SoftwareSerial 생성자에 필요
const byte SERVO_PIN = 9;

SoftwareSerial linkFromMain(LINK_RX, LINK_TX);
Servo panServo;

char buffer[8];
byte length = 0;

void setup() {
  linkFromMain.begin(9600);
  panServo.attach(SERVO_PIN);
  panServo.write(90);
}

void loop() {
  while (linkFromMain.available() > 0) {
    char c = (char)linkFromMain.read();

    if (c == '\n') {
      buffer[length] = '\0';

      if (length >= 2 && buffer[0] == 'A') {
        int angle = atoi(buffer + 1);
        angle = constrain(angle, 55, 125);
        panServo.write(angle);
      }

      length = 0;
    } else if (c != '\r' && length < sizeof(buffer) - 1) {
      buffer[length++] = c;
    } else if (length >= sizeof(buffer) - 1) {
      length = 0; // 잘못되거나 너무 긴 명령은 버림
    }
  }
}
