#pragma once
#include "Arduino.h"
class MFRC522 {
public:
  struct UID { byte size = 4; byte uidByte[10] = {0x23, 0x1b, 0xb5, 0xfa}; } uid;
  bool card = false;
  MFRC522(int, int) {}
  void PCD_Init() {}
  bool PICC_IsNewCardPresent() { yield(); return card; }
  bool PICC_ReadCardSerial() { return true; }
  void PICC_HaltA() { card = false; }
  void PCD_StopCrypto1() {}
};
