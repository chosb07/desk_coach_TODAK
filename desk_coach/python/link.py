"""MCU와 연결하는 방식 3가지
- BridgeLink : UNO Q (App Lab의 Bridge)
- SerialLink : 일반 아두이노 우노 + USB 시리얼 (노트북에서 실행할 때). 실행 전 set SERIAL_PORT=COM5
- PrintLink  : 하드웨어 없이 상태 변화를 화면에 출력
프로토콜(시리얼): 파이썬->우노 "S<상태코드>\n", "P<진행도 0~100>\n", 우노->파이썬 "B1\n"/"B2\n"(버튼), "L<밝기>\n"(조도)
"""
import threading
import time

from state_machine import NAMES


class BridgeLink:
    def __init__(self, bridge):
        self.bridge = bridge

    def send_state(self, s):
        try:
            self.bridge.notify("set_state", int(s))
        except Exception as e:
            print("[bridge error]", e)


    def send_progress(self, pct):
        try:
            self.bridge.notify("set_progress", int(pct))
        except Exception as e:
            print("[bridge error]", e)


class PrintLink:
    def __init__(self):
        self.last = None

    def send_progress(self, pct):
        pass

    def send_state(self, s):
        if s != self.last:
            print("[상태 변경]", NAMES[int(s)])
            self.last = s


class SerialLink:
    def __init__(self, port, on_button, on_light, baud=115200):
        import serial  # pip install pyserial
        self.ser = serial.Serial(port, baud, timeout=0.2)
        self.on_button, self.on_light = on_button, on_light
        time.sleep(2.0)   # 우노는 시리얼을 열면 재부팅됨
        threading.Thread(target=self._reader, daemon=True).start()
        print(f"[coach] 시리얼 연결: {port}")

    def send_state(self, s):
        try:
            self.ser.write(f"S{int(s)}\n".encode())
        except Exception as e:
            print("[serial error]", e)

    def send_progress(self, pct):
        try:
            self.ser.write(f"P{int(pct)}\n".encode())
        except Exception as e:
            print("[serial error]", e)

    def _reader(self):
        while True:
            try:
                line = self.ser.readline().decode(errors="ignore").strip()
                if line.startswith("B") and line[1:].isdigit():
                    self.on_button(int(line[1:]))
                elif line.startswith("L") and line[1:].isdigit():
                    self.on_light(int(line[1:]))
            except Exception:
                time.sleep(0.2)
