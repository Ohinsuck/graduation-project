# bluetooth_receiver.py 개선 버전
import serial
import time
from digitalio import DigitalInOut

BT_PORT = "/dev/rfcomm0"

def wait_for_rfcomm():
    while True:
        try:
            bt = serial.Serial(BT_PORT, baudrate=9600, timeout=1)
            print("[BT] 연결 성공 → 수신 시작")
            return bt
        except serial.SerialException:
            print("[BT] rfcomm0 대기 중... (앱에서 먼저 연결 필요)")
            time.sleep(1)

def send_response(bt, message):
    """안전한 응답 전송"""
    try:
        bt.write((message + "\n").encode())
        print(f"[BT 응답] {message}")
        return True
    except Exception as e:
        print(f"[BT 응답 오류] {e}")
        return False

def is_connection_alive(bt):
    try:
        return bt.is_open and bt.writable()
    except:
        return False

def parse_command(line):
    parts = line.split(":")
    if len(parts) < 2:
        raise ValueError(f"잘못된 명령 형식: {line}")
    return parts

def main(system):
    print("[BT] 블루투스 수신 대기 준비 중...")
    bt = None

    try:
        while True:
            if bt is None or not is_connection_alive(bt):
                if bt:
                    try:
                        bt.close()
                    except:
                        pass
                print("[BT] 연결 재시도...")
                bt = wait_for_rfcomm()

            try:
                try:
                    if bt.in_waiting:
                        line = bt.readline().decode("utf-8").strip()
                        if not line:
                            continue
                        print(f"[BT 수신] {line}")
                        response = process_command(line, system)
                        if response:
                            send_response(bt, response)
                except (OSError, serial.SerialException) as e:
                    print(f"[BT 연결 오류] 연결 끊김: {e}")
                    bt = None
                    time.sleep(1)

            except Exception as e:
                print(f"[BT 처리 오류] {e}")
                if bt:
                    send_response(bt, f"ERROR:{str(e)}")

            time.sleep(0.1)

    except KeyboardInterrupt:
        print("\n[종료] Bluetooth 수신 종료")

    finally:
        if system:
            system.close()
        if bt and bt.is_open:
            bt.close()
        print("[정리] 모든 리소스 해제 완료")

def process_command(line, system):
    try:
        if line == "POWER:ON":
            system.power_on()
            return "POWER:ON:OK"

        elif line == "POWER:OFF":
            system.power_off()
            return "POWER:OFF:OK"

        elif line == "STATUS":
            response = f"STATUS:FAN:{system._fan_speed},POWER:{system._power_on},AUTO:{system.auto_mode}"
            return response

        if not system._power_on:
            return ERROR

        if line.startswith("FAN:"):
            parts = parse_command(line)
            speed = int(parts[1])
            if not (0 <= speed <= 100):
                raise ValueError(f"팬 속도 범위 오류: {speed} (0-100)")
            system.manual_fan(speed=speed)
            return f"FAN:OK:{speed}"

        elif line.startswith("SERVO:"):
            parts = parse_command(line)
            if len(parts) != 4:
                raise ValueError("SERVO 명령 형식: SERVO:축:모드:값")
            _, axis, mode, val = parts
            orientation = "vert" if axis.upper() == "VERT" else "horiz"
            value = int(val)
            system.manual_servo("circulator", orientation, mode.lower(), value)
            return f"SERVO:OK:{axis}:{mode}:{value}"

        elif line == "AUTO:ON":
            system.start_automation()
            return "AUTO:ON:OK"

        elif line == "AUTO:OFF":
            system.stop_automation()
            return "AUTO:OFF:OK"

        else:
            return f"ERROR:알 수 없는 명령:{line}"

    except ValueError as e:
        return f"ERROR:값 오류:{str(e)}"
    except Exception as e:
        return f"ERROR:처리 오류:{str(e)}"

if __name__ == "__main__":
    from system import CirculatorSystem
    system = CirculatorSystem()
    main(system)
