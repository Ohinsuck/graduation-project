import threading
import time
import serial
from abc import ABC, abstractmethod

class Command(ABC):
    @abstractmethod
    def execute(self, device, stop_event):
        pass

class Fan:
    def __init__(self, name="Fan", port="/dev/ttyACM0", baudrate=9600):
        self.name = name
        self.speed = 0
        self.base_speed = 50

        try:
            self.ser = serial.Serial(port, baudrate=baudrate, timeout=1)
            time.sleep(2)  # 아두이노 초기화 대기
            print(f"[{self.name}] 시리얼 연결됨: {port} @ {baudrate}bps")
        except serial.SerialException as e:
            print(f"[{self.name}] 시리얼 연결 실패: {e}")
            self.ser = None

    def send_speed(self, speed):
        if not self.ser or not self.ser.is_open:
            print(f"[{self.name}] 시리얼 포트가 닫혀있음")
            return
        try:
            message = f"{int(speed)}\n"
            self.ser.write(message.encode('utf-8'))
            print(f"[{self.name}] 전송: {message.strip()}")
        except Exception as e:
            print(f"[{self.name}] 전송 오류: {e}")

    def set_speed_gradually(self, target_speed, step=2, delay=0.05, stop_event=None):
        target_speed = max(0, min(100, target_speed))
        print(f"[{self.name}] 속도 변경: {self.speed}% → {target_speed}%")

        current_speed = self.speed
        direction = 1 if target_speed > current_speed else -1

        while current_speed != target_speed and (stop_event is None or not stop_event.is_set()):
            current_speed += direction * step
            if direction > 0:
                current_speed = min(current_speed, target_speed)
            else:
                current_speed = max(current_speed, target_speed)

            self.speed = current_speed
            self.send_speed(current_speed)
            time.sleep(delay)

    def set_base_speed(self, value):
        self.base_speed = max(0, min(100, value))
        print(f"[{self.name}] 기준 속도 설정: {self.base_speed}%")

    def get_base_speed(self):
        return self.base_speed

    def stop(self):
        self.send_speed(0)
        self.speed = 0
        if self.ser and self.ser.is_open:
            self.ser.close()
            print(f"[{self.name}] 시리얼 포트 종료됨")

class FixedSpeed(Command):
    def __init__(self, speed):
        self.speed = max(0, min(100, speed))

    def execute(self, fan: Fan, stop_event):
        fan.set_base_speed(self.speed)
        fan.set_speed_gradually(self.speed, stop_event=stop_event)

class BaseController:
    def __init__(self, device):
        self.device = device
        self.thread = None
        self.stop_event = threading.Event()

    def move_to(self, mode: Command):
        if self.thread and self.thread.is_alive():
            self.stop_event.set()
            self.thread.join(timeout=2.0)

        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self._run_command, args=(mode, self.stop_event))
        self.thread.daemon = True
        self.thread.start()

    def _run_command(self, mode: Command, stop_event):
        try:
            mode.execute(self.device, stop_event)
        except Exception as e:
            print(f"[{self.device.name}] 명령 실행 오류: {e}")

    def stop(self):
        if self.thread and self.thread.is_alive():
            self.stop_event.set()
            self.thread.join(timeout=2.0)

class FanController(BaseController):
    pass
