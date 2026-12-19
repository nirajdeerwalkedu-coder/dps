# Architecture

```mermaid
flowchart LR
  S[Water sensor] --> A[Arduino UNO]
  A --> G[Buzzer, LEDs, gate]
  A -- USB JSON, 9600 baud --> P[Python server]
  P --> F[(Firebase Realtime Database)]
  F -- live updates --> W[Website]
  P -- browser push --> U[Users' devices]
  P --> M[Open-Meteo weather]
```

1. The Arduino sends one JSON line each second. It closes the gate at 50% by itself, even with no laptop.
2. `src/hakathon.py` validates the reading, marks anything above 30% as WARNING and uploads it.
3. An alert is created only when the level gets worse, and resets after several NORMAL readings.
4. The website listens to Firebase. Browsers cannot write to the database.
5. Accounts and push subscriptions sit in paths that browsers cannot read.
