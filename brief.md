Flood Monitoring and Early Warning System with Live Web Dashboard

Team: Deerwalk — 
Shuprabh S. Bhanddari, 
Niraj Bhandari, 
Noble Kshetri, 
Prabesh Gurung

Problem: Late flood warnings leave communities little time to protect homes, roads, crops, and lives.

Solution: Real-time water-level sensing paired with local alarms, a servo-actuated barrier, and a live browser dashboard for earlier warnings.
Stack

Layer	Components

Hardware:	
Arduino Uno, Water Level Sensor, LED, Buzzer, Servo Motor, Breadboard, Jumper Wires, USB Cable

Software:
Arduino IDE, Web Browser (Live Web Dashboard)

Limitations & Risks
Sensor corrosion: Exposed water-level traces oxidize quickly under continuous submersion or electrolysis; treat this as a bench/demo prototype unless isolated or swapped for ultrasonic/sealed sensing.

Power & link fragility: USB tethering to a laptop fails during grid outages or flooded access; field deployment requires battery backup and telemetry beyond a local browser.

Barrier reliability: A servo cannot hold back moving floodwater and can jam on debris.

Working Principle:

Our Flood Detection and Alert System works by using a water level sensor connected to an Arduino UNO. When water comes in contact with the sensor, it detects the presence of water and sends a signal to the Arduino. The Arduino processes the signal and activates an alarm to warn people. At the same time, the sensor data is sent to a computer through a USB connection, where a Python program processes it and updates the Firebase database. Our website receives the updated information and displays a water detection alert. This helps people become aware of possible flooding and take necessary precautions.

