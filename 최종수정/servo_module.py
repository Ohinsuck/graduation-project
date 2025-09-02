import threading
import time
from abc import ABC, abstractmethod
from pwm_manager import PWMManager


pwm_manager = PWMManager()

class Command(ABC):
    @abstractmethod
    def execute(self, device, stop_event):
        pass

class Device:
    def __init__(self, name, device_type, orientation, channel):
        self.name = name
        self.device_type = device_type
        self.orientation = orientation
        self.channel = channel

class Servo(Device):
    def __init__(self, name, device_type, orientation, channel):
        super().__init__(name, device_type, orientation, channel)
        
        if device_type == "circulator":  # MG996R
            self.min_pulse = 500   # 0.5ms
            self.max_pulse = 2500   # 2.5ms
        elif device_type == "ir":  # MG90S
            self.min_pulse = 500   # 0.5ms
            self.max_pulse = 2500   # 2.5ms

        self.min_angle = 0
        self.max_angle = 180
        
        self.angle = 90
        initial_duty = self.angle_to_pwm(90)
        pwm_manager.set_channel_duty_cycle(self.channel, initial_duty)

    def get_min_angle(self):
        return self.min_angle

    def get_max_angle(self):
        return self.max_angle

    def angle_to_pwm(self, angle):
        """테스트 코드와 동일한 계산 방식 사용"""
        angle = max(0, min(180, angle))
        pulse_width = self.min_pulse + (angle /180.0) * (self.max_pulse - self.min_pulse)
        duty_cycle = int(pulse_width * 65535 / 20000)  # 20ms 주기
        return duty_cycle

    def set_angle_gradually(self, target_angle, step=1, delay=0.02, stop_event=None):
        target_angle = max(0, min(180, target_angle))
        print(f"[{self.name}] ({self.device_type}, {self.orientation}) Moving from {self.angle}° to {target_angle}°")
        
        current_angle = self.angle
        direction = 1 if target_angle > current_angle else -1
        
        while current_angle != target_angle and (stop_event is None or not stop_event.is_set()):
            current_angle += direction * step
            if direction > 0:
                current_angle = min(current_angle, target_angle)
            else:
                current_angle = max(current_angle, target_angle)
            
            self.angle = current_angle
            duty_cycle = self.angle_to_pwm(current_angle)
            pwm_manager.set_channel_duty_cycle(self.channel, duty_cycle)
            time.sleep(delay)

    def get_angle(self):
        return self.angle

class FixedMode(Command):
    def __init__(self, angle):
        self.angle = max(0, min(180, angle))

    def execute(self, servo: Servo, stop_event):
        servo.set_angle_gradually(self.angle, stop_event=stop_event)

class RotateMode(Command):
    def __init__(self, delta_angle, on_angle_change=None):
        self.delta_angle = abs(delta_angle)
        self.on_angle_change = on_angle_change

    def execute(self, servo: Servo, stop_event):
        center_angle = servo.get_angle()
        half_range = self.delta_angle // 2
        min_angle = max(0, center_angle - half_range)
        max_angle = min(180, center_angle + half_range)

        print(f"[{servo.name}] 회전 범위: {min_angle}° ~ {max_angle}°")
        
        current_angle = center_angle
        direction = -1 if current_angle > min_angle else 1

        while not stop_event.is_set():
            current_angle += direction
            
            if current_angle <= min_angle:
                current_angle = min_angle
                direction = 1
            elif current_angle >= max_angle:
                current_angle = max_angle
                direction = -1

            servo.angle = current_angle
            duty_cycle = servo.angle_to_pwm(current_angle)
            pwm_manager.set_channel_duty_cycle(servo.channel, duty_cycle)
            
            if self.on_angle_change:
                self.on_angle_change(current_angle)
            time.sleep(0.03)

# 새로운 동기화된 회전 모드
class SynchronizedRotateMode:
    def __init__(self, servo_left, servo_right, delta_angle):
        self.servo_left = servo_left
        self.servo_right = servo_right
        self.delta_angle = abs(delta_angle)
        self.stop_event = threading.Event()
        self.thread = None

    def start(self):
        if self.thread and self.thread.is_alive():
            self.stop()
        
        self.stop_event.clear()
        self.thread = threading.Thread(target=self._synchronized_rotate)
        self.thread.daemon = True
        self.thread.start()

    def stop(self):
        self.stop_event.set()
        if self.thread and self.thread.is_alive():
            self.thread.join(timeout=2.0)

    def _synchronized_rotate(self):
        center_left = self.servo_left.get_angle()
        center_right = self.servo_right.get_angle()
        
        half_range = self.delta_angle // 2
        min_left = max(0, center_left - half_range)
        max_left = min(180, center_left + half_range)
        min_right = max(0, center_right - half_range)
        max_right = min(180, center_right + half_range)
        
        print(f"[동기화 회전] 좌측: {min_left}°~{max_left}°, 우측: {min_right}°~{max_right}°")
        
        current_left = center_left
        current_right = center_right
        direction = 1
        
        while not self.stop_event.is_set():
            current_left += direction
            current_right -= direction  # 미러링
            
            left_at_boundary = current_left <= min_left or current_left >= max_left
            right_at_boundary = current_right <= min_right or current_right >= max_right
            
            if left_at_boundary or right_at_boundary:
                current_left = max(min_left, min(current_left, max_left))
                current_right = max(min_right, min(current_right, max_right))
                direction = -direction
            
            self.servo_left.angle = current_left
            self.servo_right.angle = current_right
            
            duty_left = self.servo_left.angle_to_pwm(current_left)
            duty_right = self.servo_right.angle_to_pwm(current_right)
            
            pwm_manager.set_channel_duty_cycle(self.servo_left.channel, duty_left)
            pwm_manager.set_channel_duty_cycle(self.servo_right.channel, duty_right)
            
            time.sleep(0.05)

class BaseController:
    def __init__(self, device: Device):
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

class ServoController(BaseController):
    pass
