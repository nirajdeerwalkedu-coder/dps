#include <Servo.h>

const int WATER_PIN  = A0;
const int BUZZER     = 8;
const int SERVO_PIN  = 9;

const int LED_GREEN  = 5;
const int LED_RED    = 7;

const int ADC_MAX         = 1023;
const float FLOOD_PERCENT = 50.0;
const float CLEAR_PERCENT = 35.0;

const int GATE_OPEN   = 0;
const int GATE_CLOSED = 90;

// Set to 0 for instant auto switching, or keep 1000/5000 to ignore brief splashes
const unsigned long CONFIRM_TIME = 0;
const unsigned long CLEAR_TIME   = 0;

Servo gate;

bool gateClosed = false;
bool manual     = false;
int  lastAngle  = -1;

unsigned long highSince = 0, lowSince = 0;
unsigned long lastBeep  = 0;
bool beepOn = false;

void setLeds(bool green, bool red) {
  digitalWrite(LED_GREEN, green ? HIGH : LOW);
  digitalWrite(LED_RED,   red   ? HIGH : LOW);
}

void applyGateState(bool closed) {
  gateClosed = closed;
  int angle = gateClosed ? GATE_CLOSED : GATE_OPEN;
  if (angle != lastAngle) {
    gate.write(angle);
    lastAngle = angle;
  }
  // Update LEDs immediately on every state change
  if (gateClosed) {
    setLeds(false, true);
  } else {
    setLeds(true, false);
  }
}

void setup() {
  Serial.begin(9600);
  pinMode(BUZZER, OUTPUT);
  pinMode(LED_GREEN, OUTPUT);
  pinMode(LED_RED, OUTPUT);

  gate.attach(SERVO_PIN, 544, 2400);
  applyGateState(false); // Starts open at 0° with green LED on
}

void loop() {
  unsigned long now = millis();

  while (Serial.available()) {
    char c = Serial.read();
    if (c == 'C') { manual = true;  highSince = 0; lowSince = 0; applyGateState(true);  }
    if (c == 'O') { manual = true;  highSince = 0; lowSince = 0; applyGateState(false); }
    if (c == 'A') { manual = false; highSince = 0; lowSince = 0; }
  }

  int water = analogRead(WATER_PIN);
  float waterPct = (water / (float)ADC_MAX) * 100.0;

  if (!manual) {
    if (waterPct >= FLOOD_PERCENT) {
      lowSince = 0;
      if (highSince == 0) highSince = now;
      if (!gateClosed && (now - highSince >= CONFIRM_TIME)) {
        applyGateState(true);
      }
    } else if (waterPct <= CLEAR_PERCENT) {
      highSince = 0;
      if (lowSince == 0) lowSince = now;
      if (gateClosed && (now - lowSince >= CLEAR_TIME)) {
        applyGateState(false);
      }
    } else {
      highSince = 0;
      lowSince = 0;
    }
  }

  if (gateClosed) {
    if (now - lastBeep >= 250) {
      lastBeep = now;
      beepOn = !beepOn;
      if (beepOn) tone(BUZZER, 2000);
      else noTone(BUZZER);
    }
  } else {
    noTone(BUZZER);
    beepOn = false;
  }
}
