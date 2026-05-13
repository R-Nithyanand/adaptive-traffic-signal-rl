/*
  uno_a_traffic_lights.ino
  ------------------------
  Arduino Uno A: drives 12 traffic LEDs (N/S/E/W each has R, Y, G).

  Serial commands:
    PHASE,0     -> NS green, EW red
    PHASE,1     -> EW green, NS red
    YELLOW,NS   -> NS yellow, EW red
    YELLOW,EW   -> EW yellow, NS red
    ALL_RED     -> all directions red
*/

const int N_R = 10;
const int N_Y = 6;
const int N_G = 2;

const int S_R = 11;
const int S_Y = 7;
const int S_G = 3;

const int E_R = 12;
const int E_Y = 8;
const int E_G = 4;

const int W_R = 13;
const int W_Y = 9;
const int W_G = 5;

String lineBuf = "";

void setupPins() {
  const int pins[] = {N_R, N_Y, N_G, S_R, S_Y, S_G, E_R, E_Y, E_G, W_R, W_Y, W_G};
  for (int i = 0; i < 12; i++) {
    pinMode(pins[i], OUTPUT);
    digitalWrite(pins[i], LOW);
  }
}

void allRed() {
  digitalWrite(N_R, HIGH); digitalWrite(N_Y, LOW);  digitalWrite(N_G, LOW);
  digitalWrite(S_R, HIGH); digitalWrite(S_Y, LOW);  digitalWrite(S_G, LOW);
  digitalWrite(E_R, HIGH); digitalWrite(E_Y, LOW);  digitalWrite(E_G, LOW);
  digitalWrite(W_R, HIGH); digitalWrite(W_Y, LOW);  digitalWrite(W_G, LOW);
}

void phaseNS() {
  digitalWrite(N_R, LOW);  digitalWrite(N_Y, LOW);  digitalWrite(N_G, HIGH);
  digitalWrite(S_R, LOW);  digitalWrite(S_Y, LOW);  digitalWrite(S_G, HIGH);
  digitalWrite(E_R, HIGH); digitalWrite(E_Y, LOW);  digitalWrite(E_G, LOW);
  digitalWrite(W_R, HIGH); digitalWrite(W_Y, LOW);  digitalWrite(W_G, LOW);
}

void phaseEW() {
  digitalWrite(N_R, HIGH); digitalWrite(N_Y, LOW);  digitalWrite(N_G, LOW);
  digitalWrite(S_R, HIGH); digitalWrite(S_Y, LOW);  digitalWrite(S_G, LOW);
  digitalWrite(E_R, LOW);  digitalWrite(E_Y, LOW);  digitalWrite(E_G, HIGH);
  digitalWrite(W_R, LOW);  digitalWrite(W_Y, LOW);  digitalWrite(W_G, HIGH);
}

void yellowNS() {
  digitalWrite(N_R, LOW);  digitalWrite(N_Y, HIGH); digitalWrite(N_G, LOW);
  digitalWrite(S_R, LOW);  digitalWrite(S_Y, HIGH); digitalWrite(S_G, LOW);
  digitalWrite(E_R, HIGH); digitalWrite(E_Y, LOW);  digitalWrite(E_G, LOW);
  digitalWrite(W_R, HIGH); digitalWrite(W_Y, LOW);  digitalWrite(W_G, LOW);
}

void yellowEW() {
  digitalWrite(N_R, HIGH); digitalWrite(N_Y, LOW);  digitalWrite(N_G, LOW);
  digitalWrite(S_R, HIGH); digitalWrite(S_Y, LOW);  digitalWrite(S_G, LOW);
  digitalWrite(E_R, LOW);  digitalWrite(E_Y, HIGH); digitalWrite(E_G, LOW);
  digitalWrite(W_R, LOW);  digitalWrite(W_Y, HIGH); digitalWrite(W_G, LOW);
}

void handleCommand(String cmd) {
  cmd.trim();
  if (cmd.length() == 0) return;

  if (cmd == "ALL_RED") {
    allRed();
    Serial.println("ACK,ALL_RED");
    return;
  }

  if (cmd == "PING") {
    Serial.println("ACK,PONG");
    return;
  }

  if (cmd.startsWith("PHASE,")) {
    int phase = cmd.substring(6).toInt();
    if (phase == 0) {
      phaseNS();
      Serial.println("ACK,PHASE,0");
    } else if (phase == 1) {
      phaseEW();
      Serial.println("ACK,PHASE,1");
    }
    return;
  }

  if (cmd == "YELLOW,NS") {
    yellowNS();
    Serial.println("ACK,YELLOW,NS");
    return;
  }

  if (cmd == "YELLOW,EW") {
    yellowEW();
    Serial.println("ACK,YELLOW,EW");
    return;
  }
}

void setup() {
  Serial.begin(115200);
  setupPins();
  allRed();
  Serial.println("READY,UNO_A_TRAFFIC_LIGHTS");
}

void loop() {
  while (Serial.available() > 0) {
    char c = (char)Serial.read();
    if (c == '\n') {
      handleCommand(lineBuf);
      lineBuf = "";
    } else if (c != '\r') {
      lineBuf += c;
    }
  }
}
