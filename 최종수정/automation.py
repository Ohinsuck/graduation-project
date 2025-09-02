from config import load_config, save_cf
import time
import serial
from typing import List, Tuple
from servo_module import FixedMode
from fan_module import FixedSpeed

class IRSensor:
    def __init__(self, h_steps: int = 5, v_steps: int = 5, port: str = "/dev/ttyAMA0", baudrate: int = 19200):
        self.h_steps = h_steps
        self.v_steps = v_steps
        self.temp_map: List[List[float]] = []
        self.circulator_position = (0, 0)

        try:
            self.ser = serial.Serial(port, baudrate=baudrate, timeout=1)
            time.sleep(0.2)  # 센서 안정화 대기
            print(f"[IRSensor] 시리얼 포트 {port} 연결 성공 (19200 baud)")
        except serial.SerialException as e:
            print(f"[IRSensor] 시리얼 포트 연결 실패: {e}")
            self.ser = None

    def measure_temperature(self) -> float:
        if not self.ser:
            return 0.0

        try:
            self.ser.reset_input_buffer()
            request_cmd = bytes([0x11, 0x03, 0x01, 0x98])
            self.ser.write(request_cmd)
            self.ser.flush()
            time.sleep(0.1)
            response = self.ser.read(8)

            if len(response) != 8:
                print(f"[IRSensor] 응답 길이 오류: {response.hex()} ({len(response)}B)")
                return 0.0

            if response[0] != 0x16 or response[1] != 0x04 or response[7] != 0x9C:
                print("[IRSensor] 응답 포맷 오류")
                return 0.0

            checksum = sum(response[0:6]) & 0xFF
            if checksum != response[6]:
                print(f"[IRSensor] 체크섬 불일치: {checksum:02X} != {response[6]:02X}")
                return 0.0

            object_raw = (response[2] << 8) | response[3]
            if object_raw >= 0x8000:
                object_raw -= 0x10000
            object_temp = object_raw / 10.0

            print(f"[IRSensor] 측정 온도: {object_temp:.1f}°C")
            return object_temp

        except Exception as e:
            print(f"[IRSensor] 온도 측정 오류: {e}")
            return 0.0

    def set_scan_range(self, h_steps: int, v_steps: int):
        self.h_steps = max(1, h_steps)
        self.v_steps = max(1, v_steps)

    def init_array(self):
        self.temp_map = [[0.0 for _ in range(self.h_steps)] for _ in range(self.v_steps)]

    def send_value(self, x: int, y: int, value: float):
        if 0 <= y < self.v_steps and 0 <= x < self.h_steps:
            self.temp_map[y][x] = value

    def receive_circulator_position(self, x: int, y: int):
        self.circulator_position = (x, y)

    def get_top_coords(self) -> Tuple[int, int, float]:
        max_temp = -float("inf")
        top_x, top_y = 0, 0
        for y, row in enumerate(self.temp_map):
            for x, temp in enumerate(row):
                if temp > max_temp:
                    max_temp = temp
                    top_x, top_y = x, y
        return top_x, top_y, max_temp

    def print_temp_map(self):
        print("[IRSensor] 온도 맵:")
        for row in self.temp_map:
            print("  ", [f"{t:.1f}" for t in row])

    def clear_array(self):
        self.temp_map = []

    def close(self):
        if self.ser:
            self.ser.close()

class Auto_Head:
    def __init__(self, controller_horiz, controller_vert, sensor: IRSensor, fan_horiz_controller=None, fan_vert_pair_func=None):
        self.x = 0
        self.y = 0
        self.controller_horiz = controller_horiz
        self.controller_vert = controller_vert
        self.sensor = sensor
        self.fan_horiz_controller = fan_horiz_controller
        self.fan_vert_pair_func = fan_vert_pair_func

        # 중심 각도와 회전 범위 저장
        self.center_angle_h = 90
        self.center_angle_v = 90
        self.delta_angle_h = 120
        self.delta_angle_v = 60

    def set_scan_params(self, center_h=90, center_v=90, delta_h=120, delta_v=60):
        """스캔 매개변수 설정 (앱에서 받은 회전 범위 사용)"""
        self.center_angle_h = center_h
        self.center_angle_v = center_v
        self.delta_angle_h = delta_h
        self.delta_angle_v = delta_v
        print(f"[Auto_Head] 스캔 범위 설정: H={delta_h}도, V={delta_v}도")
    

    def index_to_angle(self, center_angle, delta_angle, idx, n_steps):
        half_range = delta_angle // 2
        min_angle = max(0, center_angle - half_range)
        max_angle = min(180, center_angle + half_range)
        
        if n_steps == 1:
            return center_angle
        
        # 실제 각도 범위를 스텝 수로 나누어 계산
        step_size = (max_angle - min_angle) / (n_steps - 1)
        angle = min_angle + idx * step_size
        return min(angle, max_angle)

    def move_to(self, x: int, y: int, is_scan=True):
        h_steps = self.sensor.h_steps
        v_steps = self.sensor.v_steps
        
        angle_x = self.index_to_angle(self.center_angle_h, self.delta_angle_h, x, h_steps)
        angle_y = self.index_to_angle(self.center_angle_v, self.delta_angle_v, y, v_steps)
        
        # ★ 디버그 출력 추가
        print(f"[Debug] move_to({x}, {y}) → 실제각도: X={angle_x:.1f}°, Y={angle_y:.1f}°")
        print(f"[Debug] 사용된 범위: H={self.delta_angle_h}°, V={self.delta_angle_v}°")
        
        self.x = x
        self.y = y


        if is_scan:
            self.controller_horiz.move_to(FixedMode(angle_x))
            self.controller_vert.move_to(FixedMode(angle_y))

        if not is_scan:

            if self.fan_horiz_controller:
                self.fan_horiz_controller.move_to(FixedMode(angle_x))
            if self.fan_vert_pair_func:
                           self.fan_vert_pair_func(angle_y)


        self.sensor.receive_circulator_position(x, y)

class Auto_Fan:
    def __init__(self, controller):
        self.controller = controller
        self.last_mode = None

    def set_mode(self, mode: int):
        base_speed = self.controller.device.get_base_speed()
        if mode == 1:
            # 목표 도달: 기준 속도 +10%로 고정 
            self.controller.move_to(FixedSpeed(min(100, base_speed + 10)))
        elif mode == 2:
            # 목표 접근: 기준 속도 -10%로 고정
            self.controller.move_to(FixedSpeed(max(0, base_speed - 10)))
        elif mode == 0:
            # 자동화 종료: 기준 속도로 복귀
            self.controller.move_to(FixedSpeed(base_speed))
        else:
            print(f"[Auto_Fan] 잘못된 모드: {mode}")

class AutomationModule:
    def __init__(self, sensor: IRSensor, head: Auto_Head, fan: Auto_Fan):
        self.sensor = sensor
        self.head = head
        self.fan = fan
        self.rotation_range_vert = 0
        self.rotation_range_horiz = 0
        self.prev_coords = (-1, -1)
        self.running = False

    def activate(self, rotationRangeVert, rotationRangeHoriz):
        self.rotation_range_vert = rotationRangeVert
        self.rotation_range_horiz = rotationRangeHoriz
        self.running = True
        print("[Automation] 자동화 시작")

        # 3도 간격으로 스캔 범위 설정
        h_steps = max(1, (self.rotation_range_horiz // 3) + 1)  # 수평 범위 → 수평 스텝
        v_steps = max(1, (self.rotation_range_vert // 3) + 1) 
        print(f"[DEBUG] 계산된 스텝: h_steps={h_steps}, v_steps={v_steps}")
        
        self.sensor.set_scan_range(h_steps, v_steps)
        print(f"[DEBUG] 센서 스텝 확인: h_steps={self.sensor.h_steps}, v_steps={self.sensor.v_steps}")
        self.sensor.init_array()
        
        # ★ 중요: Auto_Head에 회전 범위 설정을 activate 호출 직후에 확실히 적용
        print(f"[Debug] 설정할 회전 범위: H={self.rotation_range_horiz}도, V={self.rotation_range_vert}도")
        # Auto_Head에 앱에서 받은 회전 범위 설정
        self.head.set_scan_params(
            center_h=90, 
            center_v=90, 
            delta_h=self.rotation_range_horiz,
            delta_v=self.rotation_range_vert
        )
        
        self.scan_and_update(delay=0.1)

    def stop(self):
        self.running = False
        print("[Automation] 자동화 중지 요청됨")
        self.sensor.print_temp_map()
        self.sensor.clear_array()

    def request_temp(self, x: int, y: int) -> float:
        self.head.move_to(x, y)
        time.sleep(0.5)
        temp = self.sensor.measure_temperature()
        self.sensor.send_value(x, y, temp)
        return temp

    def get_top_coords(self):
        return self.sensor.get_top_coords()

    def scan_and_update(self, delay=0.1):
        while self.running:
            for y in range(self.sensor.v_steps):
                for x in range(self.sensor.h_steps):
                    if not self.running:
                        break
                    print(f"[Scan] 위치: x={x}, y={y}")
                    self.request_temp(x, y)
                    time.sleep(delay)

            # 온도 맵 완성 후 최고 온도 위치 계산
            top_x, top_y, top_temp = self.get_top_coords()
            print(f"[Top] 최고 온도 위치: ({top_x}, {top_y}) → {top_temp:.1f}°C")
            
            # 현재 위치와 목표 위치 비교
            current_x, current_y = self.head.x, self.head.y
            
            if current_x == top_x and current_y == top_y:
                # 목표에 도달: +10% 증가
                print("[Automation] 목표 도달 → 팬 속도 +10%")
                self.fan.set_mode(1)
                # 일정 시간 유지
                print("[Automation] 바람 유지 (20초)")
                for _ in range(20):
                    if not self.running:
                        break
                    time.sleep(1)
            else:
                # 목표에 접근 중: -10% 감소
                print("[Automation] 목표 접근 중 → 팬 속도 -10%")
                self.fan.set_mode(2)
                self.head.move_to(top_x, top_y, is_scan=False)
                time.sleep(2)  # 이동 시간 대기

        self.fan.set_mode(0)
        print("[Automation] 자동화 종료")
