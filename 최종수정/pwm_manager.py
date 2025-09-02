from config import load_config
import threading
import busio
from board import SCL, SDA
from adafruit_pca9685 import PCA9685

class PWMManager:
    _instance = None
    _initialized = False
    _lock = threading.Lock()

    def __new__(cls):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        if not PWMManager._initialized:
            with PWMManager._lock:
                if not PWMManager._initialized:
                    try:
                        self.i2c = busio.I2C(SCL, SDA)
                        self.pwm = PCA9685(self.i2c)
                        config = load_config()
                        self.pwm.frequency = config.get("pwm_frequency", 50)
                        self._channel_locks = {i: threading.Lock() for i in range(16)}
                        PWMManager._initialized = True
                        print(f"[PWMManager] PCA9685 초기화 완료 ({self.pwm.frequency}Hz)")
                    except Exception as e:
                        print(f"[PWMManager] 초기화 실패: {e}")
                        raise

    def set_channel_duty_cycle(self, channel, duty_cycle):
        if 0 <= channel < 16:
            with self._channel_locks[channel]:
                try:
                    duty_cycle = max(0, min(65535, int(duty_cycle)))
                    self.pwm.channels[channel].duty_cycle = duty_cycle
                    # print(f"[PWM] 채널 {channel}: {duty_cycle} 설정")
                except Exception as e:
                    print(f"[PWMManager] 채널 {channel} 설정 실패: {e}")

    def cleanup(self):
        for i in range(16):
            with self._channel_locks[i]:
                try:
                    self.pwm.channels[i].duty_cycle = 0
                except Exception as e:
                    print(f"[PWMManager] 채널 {i} 정리 실패: {e}")

        try:
            self.pwm.deinit()
            print("[PWMManager] PCA9685 정리 완료")
        except Exception as e:
            print(f"[PWMManager] 정리 중 오류: {e}")
