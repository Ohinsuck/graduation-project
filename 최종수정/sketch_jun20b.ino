#include <TimerOne.h>

int currentSpeed = 0;

void setup() {
  Serial.begin(9600);
  Timer1.initialize(0);  // 초기값 50Hz
  Timer1.pwm(9, 512);        // 50% duty
}

void loop() {
  if (Serial.available()) {
    int input = Serial.parseInt();

    // ✅ 유효한 입력인지 확인
    if (input >= 0 && input <= 100) {
      currentSpeed = input;

      if (currentSpeed == 0) {
        Timer1.disablePwm(9);  // PWM 신호 끄기
        Serial.println("Speed: 0% → Frequency: 0 Hz");
      } else {
        int freq = map(currentSpeed, 1, 100, 50, 400);  // 1~100을 50~500Hz로 매핑
        long period = 1000000L / freq;

        Timer1.setPeriod(period);
        Timer1.pwm(9, 512);  // 듀티 50%

        Serial.print("Speed: ");
        Serial.print(currentSpeed);
        Serial.print("% → Frequency: ");
        Serial.print(freq);
        Serial.println(" Hz");
        delay(1);
      }
    } else {
      Serial.println("⚠️ 무효한 입력 무시");
    }

    // ✅ 남은 입력 버퍼 정리
    while (Serial.available()) Serial.read();
  }
}
