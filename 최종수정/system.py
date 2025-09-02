from servo_module import Servo, ServoController, FixedMode, RotateMode, SynchronizedRotateMode
from fan_module import Fan, FanController, FixedSpeed
from automation import IRSensor, Auto_Head, Auto_Fan, AutomationModule
from config import save_cf, reset_to_initial, apply_config_to_system
import threading
from gpiozero import Button, RotaryEncoder
from signal import pause
import time
import json

class CirculatorSystem:
    def __init__(self):
        # PWM 장치 연결
        self.servo_vert_left = Servo("Circulator Vertical Left", "circulator", "vert", channel=0)
        self.servo_vert_right = Servo("Circulator Vertical Right", "circulator", "vert", channel=1)
        self.servo_horiz = Servo("Circulator Horizontal Servo", "circulator", "horiz", channel=2)
        self.ir_vert = Servo("IR Vertical Servo", "ir", "vert", channel=3)
        self.ir_horiz = Servo("IR Horizontal Servo", "ir", "horiz", channel=4)

        self.servo_controllers = [
            ServoController(self.servo_vert_left),
            ServoController(self.servo_vert_right),
            ServoController(self.servo_horiz),
            ServoController(self.ir_vert),  
            ServoController(self.ir_horiz),
        ]

        # 동기화된 회전을 위한 새로운 컨트롤러
        self.synchronized_vert_controller = SynchronizedRotateMode(
            self.servo_vert_left, 
            self.servo_vert_right, 
            120  # 기본 회전 범위
        )

        self.fan = Fan("Cooling Fan")
        self.fan_controller = FanController(self.fan)

        # 자동화 모듈 - IR 센서 서보 사용
        self.sensor = IRSensor()
        self.head = Auto_Head(
            controller_horiz=self.servo_controllers[4],
            controller_vert=self.servo_controllers[3],
            sensor=self.sensor,
            fan_horiz_controller=self.servo_controllers[2],
            fan_vert_pair_func=self.move_vertical_pair
        )
        self.auto_fan = Auto_Fan(self.fan_controller)
        self.automation = AutomationModule(self.sensor, self.head, self.auto_fan)
        self.automation_thread = None

        # 상태 변수
        self._fan_speed = 50
        self._power_on = False
        self._horiz_rotating = False
        self._vert_rotating = False
        self._fan_speed_apply_timer = None  # 팬 속도 디바운싱

        self._init_input_devices()

    def move_vertical_pair(self, angle):
        """수직 서보 쌍을 특정 각도로 이동 (미러링)"""
        if self._vert_rotating:
            self.synchronized_vert_controller.stop()
            time.sleep(0.1)
        
        self.servo_controllers[0].move_to(FixedMode(angle))
        self.servo_controllers[1].move_to(FixedMode(180 - angle))
        print(f"[쌍서보] 수직 각도 설정: 좌측={angle}°, 우측={180 - angle}°")

    def load_config(self):
        """config.json 파일에서 설정 로드"""
        apply_config_to_system(self)
        self.synchronized_vert_controller.delta_angle = getattr(self, "vert_rotate_range", 60)

    def _init_input_devices(self):
        """입력 장치 초기화"""
        try:
            self.encoder = RotaryEncoder(a=23, b=24, max_steps=0)
            self.encoder.when_rotated = self._handle_encoder

            self.power_button = Button(22, bounce_time=0.1)
            self.power_button.when_pressed = self._toggle_power

            self.horiz_button = Button(17, bounce_time=0.1)
            self.horiz_button.when_pressed = self._toggle_horiz

            self.vert_button = Button(27, bounce_time=0.1)
            self.vert_button.when_pressed = self._toggle_vert
            
            print("[System] 입력 장치 초기화 완료")
        except Exception as e:
            print(f"[System] 입력 장치 초기화 실패: {e}")

    def _toggle_power(self):
        if self._power_on:
            print("\n🟥 [전원] OFF 요청")
            self.power_off()
        else:
            print("\n🟩 [전원] ON 요청")
            self.power_on()
    
    def _handle_encoder(self):
        """팬 속도 디바운싱이 적용된 엔코더 처리"""
        if not self._power_on:
            return

        current_steps = self.encoder.steps
        self.encoder.steps = 0
        
        if abs(current_steps) < 1:
            return
        
        old_speed = self._fan_speed
        
        if current_steps > 0:
            self._fan_speed = min(100, self._fan_speed + current_steps)
            print(f"[Encoder ⏩] +{current_steps} → 팬 속도: {old_speed}% → {self._fan_speed}%")
        elif current_steps < 0:
            self._fan_speed = max(0, self._fan_speed + current_steps)
            print(f"[Encoder ⏪] {current_steps} → 팬 속도: {old_speed}% → {self._fan_speed}%")
        
        # 디바운싱 적용
        self._schedule_fan_speed_apply()

    def _schedule_fan_speed_apply(self, delay=0.3):
        """팬 속도 적용 디바운싱"""
        if self._fan_speed_apply_timer:
            self._fan_speed_apply_timer.cancel()
        self._fan_speed_apply_timer = threading.Timer(delay, self._apply_fan_speed)
        self._fan_speed_apply_timer.daemon = True
        self._fan_speed_apply_timer.start()

    def _apply_fan_speed(self):
        """최종 팬 속도 적용"""
        print(f"[Fan] 최종 팬 속도 적용: {self._fan_speed}%")
        self.manual_fan(speed=self._fan_speed)

    def _toggle_horiz(self):
        if not self._power_on:
            print("[버튼 무시] 전원 OFF 상태")
            return
            
        ctrl = self.servo_controllers[2]  # horiz controller
        if self._horiz_rotating:
            ctrl.move_to(FixedMode(self.horiz_fixed_angle))
            print(f"[버튼] 수평 고정 ({self.horiz_fixed_angle}도)")
        else:
            ctrl.move_to(FixedMode(90))
            time.sleep(0.5)
            ctrl.move_to(RotateMode(self.horiz_rotate_range))
            print("[버튼] 수평 회전 시작")
        self._horiz_rotating = not self._horiz_rotating

    def _toggle_vert(self):
        """동기화된 수직 회전 토글"""
        if not self._power_on:
            print("[버튼 무시] 전원 OFF 상태")
            return
            
        if self._vert_rotating:
            print("[버튼] 수직 회전 중지")
            self.synchronized_vert_controller.stop()
            time.sleep(0.2)
            self.move_vertical_pair(self.vert_fixed_angle)
            self._vert_rotating = False
        else:
            print("[버튼] 수직 회전 시작 (동기화 모드)")
            self.move_vertical_pair(90)
            time.sleep(1.0)
            
            self.synchronized_vert_controller.delta_angle = self.vert_rotate_range
            self.synchronized_vert_controller.start()
            self._vert_rotating = True

    def manual_servo(self, device_type, orientation, mode, value):
        """서보모터 수동 제어"""
        if device_type == "circulator" and orientation == "vert":
            if mode == "fixed":
                self.move_vertical_pair(value)
                self.vert_fixed_angle = value
                save_cf("vert_fixed_angle",value)
            elif mode == "rotate":
                # 회전 범위 저장
                self.vert_rotate_range = value   
                save_cf("vert_rotate_range",value)
                
                # 1. 회전 중이면 멈춤
                if self._vert_rotating:
                    self.synchronized_vert_controller.stop()
                    time.sleep(0.2)
                # 2. 항상 정면(90도)으로 정렬
                self.move_vertical_pair(90)
                time.sleep(1.0)
                # 3. 새 회전 범위 설정 및 시작
                self.synchronized_vert_controller.delta_angle = value
                self.synchronized_vert_controller.start()
                self._vert_rotating = True
            return True

        for controller in self.servo_controllers:
            servo = controller.device
            if servo.device_type == device_type and servo.orientation == orientation:
                if mode == "fixed":
                    controller.move_to(FixedMode(value))
                    self.horiz_fixed_angle = value
                    save_cf("horiz_fixed_angle",value)
                elif mode == "rotate":
                    # 회전 범위 저장
                    if orientation == "horiz":
                        self.horiz_rotate_range = value
                        save_cf("horiz_rotate_range",value)
                    controller.move_to(FixedMode(90))  # 90도로 정렬
                    time.sleep(1.0)
                    controller.move_to(RotateMode(value))
                return True
        print("❌ 일치하는 서보모터 없음")
        return False

    def manual_fan(self, speed=None):
        if speed is not None:
            self._fan_speed = max(0, min(100, speed))
            self.fan_controller.move_to(FixedSpeed(self._fan_speed))
            save_cf("fan_speed", self._fan_speed)
            return True
        return False


    def estimate_scan_range(self, step_angle=10):
        """스캔 범위 자동 계산 (서보의 실제 회전 범위 사용)"""
        vert_servo = self.servo_controllers[3].device  # ir_vert
        horiz_servo = self.servo_controllers[4].device  # ir_horiz

        vert_range = vert_servo.get_max_angle() - vert_servo.get_min_angle()
        horiz_range = horiz_servo.get_max_angle() - horiz_servo.get_min_angle()

        v_steps = max(1, vert_range // step_angle)
        h_steps = max(1, horiz_range // step_angle)

        return v_steps, h_steps

    def start_automation(self):
        if self.automation_thread and self.automation_thread.is_alive():
            print("자동화 이미 실행 중")
            return

        v_range = self.vert_rotate_range
        h_range = self.horiz_rotate_range
        print(f"[자동화] config 설정 회전 범위 사용: V={v_range}도, H={h_range}도")

        def run_auto():
            self.automation.activate(rotationRangeVert=v_range, rotationRangeHoriz=h_range)

        self.automation_thread = threading.Thread(target=run_auto)
        self.automation_thread.daemon = True
        self.automation_thread.start()
        print(f"자동화 시작 (범위: V={v_range}, H={h_range})")

    def stop_automation(self):
        self.automation.stop()
        if self.automation_thread and self.automation_thread.is_alive():
            self.automation_thread.join(timeout=3.0)
        print("자동화 중지")

    def power_on(self):
        if self._power_on:
            print("[System] 이미 전원이 켜져 있습니다.")
            return
        
        self.load_config()
        self._power_on = True
        self.manual_fan(speed=self._fan_speed)
        print(f"🟢 팬 속도 초기 설정: {self._fan_speed}%\n")
        self.move_vertical_pair(getattr(self, "vert_fixed_angle", 90))
        self.servo_controllers[2].move_to(FixedMode(getattr(self, "horiz_fixed_angle", 90)))

    def power_off(self):
        if not self._power_on:
            print("[System] 이미 전원이 꺼져 있습니다.")
            return

        # 동기화된 회전 중지
        if self._vert_rotating:
            self.synchronized_vert_controller.stop()

        # 모든 서보를 90도 위치로 이동
        for controller in self.servo_controllers:
            controller.move_to(FixedMode(90))
        self.fan_controller.move_to(FixedSpeed(0))
        self.stop_automation()
        
        self._power_on = False
        self._horiz_rotating = False
        self._vert_rotating = False

        print("🛑 모든 장치 정지 완료\n")

    def close(self):
        try:
            self.stop_automation()
            
            if hasattr(self, 'synchronized_vert_controller'):
                self.synchronized_vert_controller.stop()
            
            # 팬 속도 타이머 정리
            if self._fan_speed_apply_timer:
                self._fan_speed_apply_timer.cancel()
            
            for controller in self.servo_controllers:
                controller.move_to(FixedMode(90))
            self.fan_controller.move_to(FixedSpeed(0))
            time.sleep(1.0)
            
            for controller in self.servo_controllers:
                controller.stop()
            self.fan_controller.stop()
            
            if hasattr(self.sensor, 'close'):
                self.sensor.close()
            from pwm_manager import PWMManager
            pwm_manager = PWMManager()
            pwm_manager.cleanup()
        except Exception as e:
            print(f"[System] 종료 중 오류: {e}")

    @property
    def auto_mode(self):
        return self.automation.running if self.automation else False

if __name__ == "__main__":
    try:
        system = CirculatorSystem()
        print("[CirculatorSystem] 시스템 초기화 완료")
        
        import bluetooth_receiver
        bluetooth_receiver.main(system)
        
    except KeyboardInterrupt:
        print("\n[종료] 사용자 중단")
        system.close()
    except Exception as e:
        print(f"[오류] 시스템 오류: {e}")
        if 'system' in locals():
            system.close()
