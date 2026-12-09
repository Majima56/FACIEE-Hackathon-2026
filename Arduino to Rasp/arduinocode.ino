/*
  Osoyoo Smart Home IoT Kit - Arduino Mega 2560
  MOD: ACHIZITIE DE DATE pentru Raspberry Pi (USB serial)

  Arduino nu ia nicio decizie. Doar:
    - citeste senzorii si trimite evenimente ca linii JSON (cate una pe linie)
    - executeaza comenzile primite de la Raspberry Pi (releul)

  Serial: 115200 baud, 8N1, linii terminate cu \n

  ---- Arduino -> Raspberry Pi (o linie JSON per eveniment) ----
  {"ts":123456,"type":"boot"}
  {"ts":125000,"type":"dht","temp":23.5,"hum":45}
  {"ts":125000,"type":"dht","error":1}
  {"ts":126000,"type":"gas","raw":187}
  {"ts":127300,"type":"pir","motion":1}          (doar la schimbare + stare initiala)
  {"ts":128500,"type":"rfid","uid":"231BB5FA"}   (la fiecare scanare)
  {"ts":129000,"type":"relay","on":1}            (la fiecare schimbare de stare)
  {"ts":130000,"type":"ack","cmd":"PING"}
  {"ts":130000,"type":"error","msg":"comanda necunoscuta"}

  "ts" = milisecunde de la pornirea placii (millis()).

  ---- Raspberry Pi -> Arduino (comenzi text, terminate cu \n) ----
  RELAY 1      porneste releul
  RELAY 0      opreste releul
  PING         raspunde cu {"type":"ack","cmd":"PING"}

  Biblioteci necesare (Library Manager):
    - "DHT sensor library" (Adafruit) + "Adafruit Unified Sensor"
    - "MFRC522" (GithubCommunity)
*/

#include <SPI.h>
#include <MFRC522.h>
#include <DHT.h>

// ---------- PINI (conform schemei oficiale Osoyoo Mega2560 + Yun Shield) ----------
#define PIN_GAZ_ANALOG   A1   // MQ-2 AO
#define PIN_PIR          2    // PIR HC-SR501 (SIG)
#define PIN_DHT          5    // DHT11 (SIG)
#define PIN_RELEU        4    // Releu canal 1 (IN1)

// RC522: SCK=52, MOSI=51, MISO=50 (SPI hardware, fixi pe Mega)
#define PIN_RFID_SS      48   // SDA / SS
#define PIN_RFID_RST     49   // RST

// ---------- CONFIG ----------
#define BAUD_RATE        115200
#define DHTTYPE          DHT11
#define RELEU_ACTIV_LOW  true   // multe module releu se activeaza cu LOW
#define INTERVAL_DHT_MS  2000   // DHT11: minim ~1 s intre citiri
#define INTERVAL_GAZ_MS  1000

DHT dht(PIN_DHT, DHTTYPE);
MFRC522 rfid(PIN_RFID_SS, PIN_RFID_RST);

bool ultimaStarePIR = false;
unsigned long tDHT = 0, tGaz = 0;

char cmdBuf[24];
byte cmdLen = 0;

// ---------- Helper: inceputul unei linii JSON ----------
void inceputEveniment(const __FlashStringHelper *tip) {
  Serial.print(F("{\"ts\":"));
  Serial.print(millis());
  Serial.print(F(",\"type\":\""));
  Serial.print(tip);
  Serial.print('"');
}

void sfarsitEveniment() {
  Serial.println('}');
}

// ---------- Releu ----------
void setReleu(bool pornit) {
  if (RELEU_ACTIV_LOW) digitalWrite(PIN_RELEU, pornit ? LOW : HIGH);
  else                 digitalWrite(PIN_RELEU, pornit ? HIGH : LOW);
  inceputEveniment(F("relay"));
  Serial.print(F(",\"on\":"));
  Serial.print(pornit ? 1 : 0);
  sfarsitEveniment();
}

// ---------- Senzori ----------
void citesteDHT() {
  float h = dht.readHumidity();
  float t = dht.readTemperature();
  inceputEveniment(F("dht"));
  if (isnan(h) || isnan(t)) {
    Serial.print(F(",\"error\":1"));
  } else {
    Serial.print(F(",\"temp\":"));
    Serial.print(t, 1);
    Serial.print(F(",\"hum\":"));
    Serial.print(h, 0);
  }
  sfarsitEveniment();
}

void citesteGaz() {
  inceputEveniment(F("gas"));
  Serial.print(F(",\"raw\":"));
  Serial.print(analogRead(PIN_GAZ_ANALOG));
  sfarsitEveniment();
}

void trimitePIR(bool miscare) {
  inceputEveniment(F("pir"));
  Serial.print(F(",\"motion\":"));
  Serial.print(miscare ? 1 : 0);
  sfarsitEveniment();
}

void citestePIR() {
  bool miscare = digitalRead(PIN_PIR) == HIGH;
  if (miscare != ultimaStarePIR) {   // doar la schimbare
    ultimaStarePIR = miscare;
    trimitePIR(miscare);
  }
}

void citesteRFID() {
  if (!rfid.PICC_IsNewCardPresent() || !rfid.PICC_ReadCardSerial()) return;

  inceputEveniment(F("rfid"));
  Serial.print(F(",\"uid\":\""));
  for (byte i = 0; i < rfid.uid.size; i++) {
    if (rfid.uid.uidByte[i] < 0x10) Serial.print('0');
    Serial.print(rfid.uid.uidByte[i], HEX);
  }
  Serial.print('"');
  sfarsitEveniment();

  rfid.PICC_HaltA();
  rfid.PCD_StopCrypto1();
}

// ---------- Comenzi de la Raspberry Pi ----------
void proceseazaComanda(const char *c) {
  if (strcmp(c, "RELAY 1") == 0) {
    setReleu(true);
  } else if (strcmp(c, "RELAY 0") == 0) {
    setReleu(false);
  } else if (strcmp(c, "PING") == 0) {
    inceputEveniment(F("ack"));
    Serial.print(F(",\"cmd\":\"PING\""));
    sfarsitEveniment();
  } else {
    inceputEveniment(F("error"));
    Serial.print(F(",\"msg\":\"comanda necunoscuta\""));
    sfarsitEveniment();
  }
}

void citesteComenzi() {
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n' || c == '\r') {
      if (cmdLen > 0) {
        cmdBuf[cmdLen] = 0;
        proceseazaComanda(cmdBuf);
        cmdLen = 0;
      }
    } else if (cmdLen < sizeof(cmdBuf) - 1) {
      cmdBuf[cmdLen++] = c;
    } else {
      cmdLen = 0;   // linie prea lunga: o ignoram
    }
  }
}

// ---------- Setup / Loop ----------
void setup() {
  Serial.begin(BAUD_RATE);

  pinMode(PIN_PIR, INPUT);
  pinMode(PIN_RELEU, OUTPUT);

  dht.begin();
  SPI.begin();
  rfid.PCD_Init();

  inceputEveniment(F("boot"));
  sfarsitEveniment();

  setReleu(false);                 // stare sigura la pornire; Pi-ul decide
  ultimaStarePIR = digitalRead(PIN_PIR) == HIGH;
  trimitePIR(ultimaStarePIR);      // stare initiala PIR
}

void loop() {
  unsigned long acum = millis();

  if (acum - tDHT >= INTERVAL_DHT_MS) {
    tDHT = acum;
    citesteDHT();
  }
  if (acum - tGaz >= INTERVAL_GAZ_MS) {
    tGaz = acum;
    citesteGaz();
  }

  citestePIR();
  citesteRFID();
  citesteComenzi();
}
