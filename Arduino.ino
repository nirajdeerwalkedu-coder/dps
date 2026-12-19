#include <Servo.h>

const int WATER_PIN = A0;
const int BUZZER    = 8;
const int SERVO_PIN = 9;

const int FLOOD_LEVEL = 300;   
const int CLEAR_LEVEL = 200;  

const int GATE_OPEN   = 90;    
const int GATE_CLOSED = 0;     

const unsigned long CONFIRM_TIME = 1000;  
const unsigned long CLEAR_TIME   = 5000;  

Servo gate;

bool gateClosed = false;
bool manual     = false;       
int  lastAngle  = -1;

unsigned long highSince = 0, lowSince = 0;
unsigned long lastBeep = 0, lastPrint = 0;
bool beepOn = false;

void setup() {
  Serial.begin(9600);
  pinMode(BUZZER, OUTPUT);
  gate.attach(SERVO_PIN);
  gate.write(GATE_OPEN);
  lastAngle = GATE_OPEN;
}

void loop() {
  unsigned long now = millis();


  while (Serial.available()) {
    char c = Serial.read();
    if (c == 'C') { manual = true;  gateClosed = true;  }
    if (c == 'O') { manual = true;  gateClosed = false; }
    if (c == 'A') { manual = false; highSince = 0; lowSince = 0; }
  }

  int water = analogRead(WATER_PIN);


  if (!manual) {
    if (water >= FLOOD_LEVEL) {
      lowSince = 0;
      if (highSince == 0) highSince = now;
      if (!gateClosed && now - highSince >= CONFIRM_TIME) gateClosed = true;
    } else if (water <= CLEAR_LEVEL) {
      highSince = 0;
      if (lowSince == 0) lowSince = now;
      if (gateClosed && now - lowSince >= CLEAR_TIME) gateClosed = false;
    } else {
      highSince = 0;
      lowSince = 0;
    }
  }


  int angle = gateClosed ? GATE_CLOSED : GATE_OPEN;
  if (angle != lastAngle) {
    gate.write(angle);
    lastAngle = angle;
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


  if (now - lastPrint >= 200) {
    lastPrint = now;
    Serial.print("W:");
    Serial.print(water);
    Serial.print(",G:");
    Serial.print(gateClosed ? "CLOSED" : "OPEN");
    Serial.print(",M:");
    Serial.println(manual ? "MANUAL" : "AUTO");
  }
}
